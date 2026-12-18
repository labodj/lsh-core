"""Regression cases for generated actions, project output and AVR field widths."""

from __future__ import annotations

import json
import tomllib
from typing import TYPE_CHECKING

import pytest

from tests.host_cpp import run_cpp
from tools import generate_lsh_static_config as gen
from tools.lsh_static_config.action_bodies import render_majority_on, render_minority_on
from tools.lsh_static_config.click_actions import (
    render_direct_super_long_clicks,
    render_long_click_body,
    render_run_network_click_fallback,
)
from tools.lsh_static_config.click_scan import (
    render_long_local_action,
    render_super_long_local_action,
)
from tools.lsh_static_config.cpp import render_lookup_function
from tools.lsh_static_config.profile import collect_static_profile_data
from tools.lsh_static_config.runtime_paths import render_indicator_case_body

if TYPE_CHECKING:
    from pathlib import Path

BASE = 'schema_version = 3\npreset = "arduino-generic/json"\n'
RELAYS = '[devices.demo.actuators.a]\npin="3"\n[devices.demo.actuators.b]\npin="4"\n'
BUTTON = '[devices.demo.buttons.key]\npin="2"\n'
CONFIG_ERROR = 2


def profile(root: Path, text: str) -> Path:
    """Write one self-contained public TOML profile."""
    path = root / "lsh_devices.toml"
    path.write_text(BASE + text, encoding="utf-8")
    return path


def test_explain_resolves_pins_without_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Resolve grouped actions and show what works if the network is down."""
    config = profile(
        tmp_path,
        RELAYS
        + 'auto_off="30m"\nprotected=true\n'
        + '[devices.demo.groups]\nroom=["a", "b"]\n'
        + BUTTON
        + 'short="b"\n'
        + 'long={targets="room", network=true, fallback="local", after="900ms"}\n'
        + 'super_long={network=true, fallback="do_nothing"}\n'
        + '[devices.demo.indicators.led]\npin="5"\nwhen={any=["a","b"]}\n',
    )
    assert gen.main([str(config), "--explain", "--device=demo"]) == 0
    result = capsys.readouterr().out
    assert "key (2)" in result
    assert "group room = a, b" in result
    assert "short=toggle each b (4) [local, on release" in result
    assert "long=network, fallback: switch together a (3), b (4)" in result
    assert "(group room) after=900ms (button override)" in result
    assert "after=1s (default)" in result
    assert "both long and super_long" in result
    assert "super_long=network, fallback: do nothing" in result
    assert "actuator b (4) [id=2, protected, auto_off=30m]" in result
    assert "indicator led (5) when any(a, b)" in result
    assert gen.main([str(config), "--doctor-json"]) == 0
    warnings = json.loads(capsys.readouterr().out)
    assert any(item["level"] == "warning" for item in warnings)
    assert list(tmp_path.iterdir()) == [config]

    config.write_text(
        config.read_text().replace(
            'super_long={network=true, fallback="do_nothing"}',
            'super_long={action="all_off"}',
        )
    )
    assert gen.main([str(config), "--explain", "--device=demo"]) == 0
    expected = "super_long=off all unprotected outputs, currently a (3) [local]"
    assert expected in capsys.readouterr().out


@pytest.mark.parametrize("value", ['"a"', '["a"]', '{targets="a"}', '"room"'])
def test_super_long_target_shorthand(tmp_path: Path, value: str) -> None:
    """Every target spelling selects precisely the named relay."""
    config = profile(
        tmp_path,
        RELAYS
        + '[devices.demo.groups]\nroom=["a"]\n'
        + BUTTON
        + f"super_long={value}\n",
    )
    action = gen.parse_project(config).devices["demo"].clickables[0].super_long
    assert (action.click_type, action.targets) == ("SELECTIVE", ["a"])


@pytest.mark.parametrize("value", ["[]", "{targets=[]}", "{}", "{network=true}"])
def test_empty_super_long_never_means_all_off(tmp_path: Path, value: str) -> None:
    """An empty selection must never silently expand to every relay."""
    config = profile(tmp_path, RELAYS + BUTTON + f"super_long={value}\n")
    with pytest.raises(gen.ConfigError, match="at least one"):
        gen.parse_project(config)


def test_super_long_scan_and_network_fallback(tmp_path: Path) -> None:
    """Only explicit local actions may change a relay, including via the C++ API."""
    config = profile(
        tmp_path,
        RELAYS + BUTTON + 'super_long={targets="a",network=true,fallback="local"}\n'
        '[devices.demo.buttons.remote]\npin="5"\n'
        'super_long={network=true,fallback="do_nothing"}\n'
        '[devices.demo.buttons.shutdown]\npin="6"\n'
        'super_long={action="all_off"}\n',
    )
    device = gen.parse_project(config).devices["demo"]
    data = collect_static_profile_data(device)
    source = [
        "#include <cassert>",
        "#include <cstdint>",
        "namespace constants { enum class ClickType { LONG, SUPER_LONG }; }",
        "bool a, b; bool actuator0_aActionSet(bool v, uint32_t=0){a=v;return true;}",
        "bool actuator1_bActionSet(bool v, uint32_t=0){b=v;return true;}",
        "bool turnOffUnprotectedActuators(){a=b=false;return true;}",
        *render_direct_super_long_clicks(device, data),
        *render_run_network_click_fallback(device),
        "int main(){a=b=true; uint8_t scanResultFlags=0;",
        "constexpr uint8_t CLICK_SCAN_STATE_CHANGED=1;",
        *render_super_long_local_action(device, data, 0),
        "assert(!a && b && scanResultFlags); a=b=true;",
        "assert(runNetworkClickFallback(0,constants::ClickType::SUPER_LONG));",
        "assert(!a && b);",
        "a=b=true; scanResultFlags=0;",
        "assert(!runNetworkClickFallback(1,constants::ClickType::SUPER_LONG));",
        "assert(!runSuperLongClick(1));",
        *render_super_long_local_action(device, data, 1),
        "assert(a && b && !scanResultFlags);",
        "assert(runSuperLongClick(2) && !a && !b);",
        "}",
    ]
    run_cpp(tmp_path, "actions", source)


@pytest.mark.parametrize("network", ["", ',network=true,fallback="local"'])
def test_shutdown_requires_an_eligible_relay(tmp_path: Path, network: str) -> None:
    """An unrelated short gesture cannot make an empty shutdown valid."""
    config = profile(
        tmp_path,
        RELAYS.replace("pin=", "protected=true\npin=")
        + BUTTON
        + 'short="a"\nsuper_long={action="all_off"'
        + network
        + "}\n",
    )
    with pytest.raises(gen.ConfigError, match="unprotected actuator"):
        gen.parse_project(config)


def test_group_thresholds_at_uint8_boundary(tmp_path: Path) -> None:
    """The generated comparisons must not overflow on large groups."""
    source = ["#include <cassert>", "#include <cstdint>", "int main(){"]
    for total in (1, 2, 3, 127, 128, 129, 254, 255):
        source.extend(
            (
                f"for(unsigned n=0;n<={total};++n){{const uint8_t actuatorsLongOn=n;",
                f"assert(({render_minority_on(total)})==(2*n<{total}));",
                f"assert(({render_majority_on('actuatorsLongOn', total)})"
                f"==(2*n>{total}));}}",
            )
        )
    run_cpp(tmp_path, "groups", [*source, "}"])


@pytest.mark.parametrize(
    "alias", ["header", "schema", "guard", "lock", "symlink", "hardlink"]
)
def test_colliding_output_preserves_input(tmp_path: Path, alias: str) -> None:
    """Reject conflicting destinations before producing any files."""
    settings = {
        "header": 'user_config_header="lsh_devices.toml"',
        "guard": 'user_config_header="lsh-user.hpp"',
        "lock": 'id_lock_file="lsh_user_config.hpp"',
    }.get(alias, "")
    tail = (
        '[devices.demo]\nconfig_include="lsh_user.hpp"\n'
        if alias == "guard"
        else RELAYS
    )
    path = profile(tmp_path, '[generator]\noutput_dir="."\n' + settings + "\n" + tail)
    if alias == "symlink":
        (tmp_path / "lsh_user_config.hpp").symlink_to(path)
    if alias == "hardlink":
        (tmp_path / "lsh_user_config.hpp").hardlink_to(path)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    args = ["--write-vscode-schema", str(path)] if alias == "schema" else []
    assert gen.main([str(path), *args]) == CONFIG_ERROR
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_schema_cannot_overwrite_lock_or_header(tmp_path: Path) -> None:
    """Refuse existing generated artifacts even when using an explicit schema path."""
    path = profile(tmp_path, RELAYS)
    assert gen.main([str(path)]) == 0
    for target in (
        tmp_path / "lsh_devices.lock.toml",
        tmp_path / "include/lsh_user_config.hpp",
    ):
        original = target.read_bytes()
        assert (
            gen.main([str(path), "--write-vscode-schema", str(target)]) == CONFIG_ERROR
        )
        assert target.read_bytes() == original


def test_generate_rechecks_path_aliases(tmp_path: Path) -> None:
    """A cached project must still protect the TOML when its output path changes."""
    path = profile(tmp_path, RELAYS)
    project = gen.parse_project(path)
    project.settings.output_dir.mkdir()
    (project.settings.output_dir / project.settings.user_config_header).hardlink_to(
        path
    )
    original = path.read_bytes()
    with pytest.raises(gen.ConfigError, match="aliases"):
        gen.generate(project, ["demo"])
    assert path.read_bytes() == original
    assert not project.settings.id_lock_file.exists()


def test_insert_before_locked_auto_id(tmp_path: Path) -> None:
    """An inserted resource preserves existing IDs and produces a stable lock."""
    path = profile(tmp_path, RELAYS)
    assert gen.main([str(path)]) == 0
    path = profile(tmp_path, '[devices.demo.actuators.new]\npin="5"\n' + RELAYS)
    assert gen.main([str(path)]) == 0
    assert gen.main([str(path), "--check"]) == 0
    actuators = gen.parse_project(path).devices["demo"].actuators
    assert {a.name: a.actuator_id for a in actuators} == {"new": 3, "a": 1, "b": 2}


def test_runtime_identity_collision_only_in_combined_export(tmp_path: Path) -> None:
    """Alternative profiles may describe the same controller individually."""
    path = profile(tmp_path, '[devices.a]\nname="same"\n[devices.b]\nname="same"\n')
    project = gen.parse_project(path)
    for key in project.devices:
        assert (
            gen.build_stack_config(project, [key])["controllers"][key]["deviceName"]
            == "same"
        )
    with pytest.raises(gen.ConfigError, match=r"devices\.b\.name.*devices\.a\.name"):
        gen.build_stack_config(project, ["a", "b"])


@pytest.mark.parametrize(
    ("section", "field", "limit"),
    [
        ("timing", "actuator_debounce", 255),
        ("serial", "max_rx_payloads_per_loop", 255),
        ("timing", "scan_interval", 65535),
        ("serial", "max_rx_bytes_per_loop", 65535),
    ],
)
def test_field_widths_match_editor_schema(
    tmp_path: Path, section: str, field: str, limit: int
) -> None:
    """Expose and enforce actual upper limits at both project and device level."""
    schema = json.loads(gen.schema_json())
    prop = schema["properties"][section]["properties"][field]
    if section == "timing":
        assert prop["type"] == "string"
        assert f"{limit} ms" in prop["description"]
        highest, overflow = f'"{limit}ms"', f'"{limit + 1}ms"'
    else:
        assert prop["maximum"] == limit
        highest, overflow = str(limit), str(limit + 1)
    for prefix in ("", "devices.demo."):
        header = f"[{prefix}{section}]\n{field}="
        gen.parse_project(profile(tmp_path, header + highest + "\n" + RELAYS))
        config = profile(tmp_path, header + overflow + "\n" + RELAYS)
        with pytest.raises(gen.ConfigError, match=field):
            gen.parse_project(config)


def test_network_slot_limit(tmp_path: Path) -> None:
    """255 transactions fit; a second action on the last button would overflow."""
    buttons = 128
    settings = "".join(
        f'[devices.demo.buttons.b{i}]\npin="{i}"\nlong={{network=true,fallback="do_nothing"}}\n'
        + (
            'super_long={network=true,fallback="do_nothing"}\n'
            if i < buttons - 1
            else ""
        )
        for i in range(buttons)
    )
    gen.parse_project(profile(tmp_path, settings))
    with pytest.raises(gen.ConfigError, match="network_click_slots"):
        gen.parse_project(
            profile(
                tmp_path, settings + 'super_long={network=true,fallback="do_nothing"}\n'
            )
        )


@pytest.mark.parametrize(
    "args",
    [
        ["--relays", "0"],
        ["--relays", "11"],
        ["--buttons", "11"],
        ["--indicators", "13"],
        ["--preset", "arduino-generic/json", "--buttons", "5"],
        ["--device-name", "two\nlines"],
        ["--device-name", ""],
        ["--relays", "0", "--buttons", "0", "--indicators", "1"],
    ],
)
def test_invalid_scaffold_preserves_existing_project(
    tmp_path: Path, args: list[str]
) -> None:
    """Even --force validates the scaffold before replacing the current project."""
    config = profile(tmp_path, RELAYS)
    before = config.read_bytes()
    assert gen.main(["--init-config", str(config), "--force", *args]) == CONFIG_ERROR
    assert config.read_bytes() == before
    assert not (tmp_path / ".vscode").exists()


def test_maxi_limits_and_unicode(tmp_path: Path) -> None:
    """Keep the last real pins and a printable non-BMP controller name."""
    path = tmp_path / "maxi.toml"
    assert (
        gen.main(
            [
                "--init-config",
                str(path),
                "--device-name",
                "Casa 🏠",
                "--relays",
                "10",
                "--buttons",
                "10",
                "--indicators",
                "12",
            ]
        )
        == 0
    )
    assert gen.parse_project(path).devices["my_device"].device_name == "Casa 🏠"
    path.write_text(path.read_text().replace('"D11"', '"D12"'))
    with pytest.raises(gen.ConfigError, match="D12"):
        gen.parse_project(path)


@pytest.mark.parametrize("other", ["--doctor", "--list-devices", "--format-config"])
def test_conflicting_checks_never_write(tmp_path: Path, other: str) -> None:
    """Checking stale output must not silently run another action or reformat."""
    path = profile(tmp_path, RELAYS + "# Keep these notes\n")
    before = path.read_bytes()
    with pytest.raises(SystemExit) as exc:
        gen.main([str(path), "--check", other])
    assert exc.value.code == CONFIG_ERROR
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    ("section", "flag", "hint"),
    [
        ("advanced", '"-DCONFIG_COM_SERIAL_BAUD=115200"', "serial.bridge_baud"),
        ("devices.demo.advanced", '"-D CONFIG_MSG_PACK"', "features.codec"),
        ("advanced", '"-U", "CONFIG_PING_INTERVAL_MS"', "timing.ping_interval"),
        ("devices.demo.advanced", '"-UCONFIG_MSG_PACK"', "features.codec"),
        ("advanced", '"-D", "CONFIG_COM_SERIAL_BAUD=115200"', "serial.bridge_baud"),
        ("advanced", '"-DLSH_BUILD_DEMO"', "device selection"),
        ("advanced", '"-D CONFIG_LCNB_TIMEOUT_MS=200"', "network_click_ack_timeout"),
        ("advanced", '"-U SERIAL_RX_BUFFER_SIZE"', "serial.rx_buffer_size"),
    ],
)
def test_reject_standard_flags_before_generation(
    tmp_path: Path, section: str, flag: str, hint: str
) -> None:
    """Reject ambiguous overrides even when no Bridge is used."""
    path = profile(tmp_path, RELAYS + f"[{section}]\nbuild_flags=[{flag}]\n")
    with pytest.raises(gen.ConfigError, match=hint):
        gen.parse_project(path)


@pytest.mark.parametrize(
    ("key", "field"),
    [
        ("CONFIG_COM_SERIAL_BAUD", "serial.bridge_baud"),
        ("CONFIG_MSG_PACK", "features.codec"),
        ("CONFIG_LCNB_TIMEOUT_MS", "timing.network_click_ack_timeout"),
        ("CONFIG_COM_SERIAL_TIMEOUT_MS", "serial.msgpack_frame_idle_timeout"),
        (
            "LSH_ENABLE_AGGRESSIVE_CONSTEXPR_CTORS",
            "features.aggressive_constexpr_ctors",
        ),
        ("SERIAL_TX_BUFFER_SIZE", "serial.tx_buffer_size"),
        ("LSH_BUILD_OTHER", "device selection"),
    ],
)
def test_reserved_defines(tmp_path: Path, key: str, field: str) -> None:
    """Identify the dedicated setting even for raw C++ expressions."""
    path = profile(
        tmp_path, RELAYS + f'[devices.demo.advanced.defines]\n{key}="F_CPU / 64"\n'
    )
    with pytest.raises(gen.ConfigError, match=field):
        gen.parse_project(path)


def test_four_sparse_ids_avoid_avr_switch_table() -> None:
    """The four-relay Uno must not emit the SRAM-consuming sparse switch."""
    accessor = "\n".join(
        render_lookup_function("index", "id", {1: 0, 9: 1, 17: 2, 25: 3})
    )
    assert "switch" not in accessor
    for relay_id in (1, 9, 17, 25):
        assert f"id == {relay_id}U" in accessor


def test_preflight_preserves_files(tmp_path: Path) -> None:
    """Foreign lockfiles and unreadable headers leave the entire output tree intact."""
    path = profile(tmp_path, RELAYS)
    project = gen.parse_project(path)
    lock = project.settings.id_lock_file
    for foreign in (
        b'[platformio]\nname="test"\n',
        b"[devices.obsolete.unknown]\na=1\n",
        b"",
    ):
        lock.write_bytes(foreign)
        assert gen.main([str(path)]) == CONFIG_ERROR
        with pytest.raises(gen.ConfigError):
            gen.generate(project, ["demo"])
        assert lock.read_bytes() == foreign
        assert not project.settings.output_dir.exists()
    lock.unlink()
    header = project.settings.output_dir / project.settings.user_config_header
    header.parent.mkdir()
    header.write_bytes(b"\xff")
    assert gen.main([str(path)]) == CONFIG_ERROR
    assert header.read_bytes() == b"\xff"
    assert list(header.parent.iterdir()) == [header]
    assert not lock.exists()
    header.write_text("// handmade")
    assert gen.main([str(path)]) == CONFIG_ERROR
    assert header.read_text() == "// handmade"
    assert not lock.exists()
    path.write_bytes(b"\xff")
    assert gen.main([str(path)]) == CONFIG_ERROR


def test_failed_format_keeps_original_wiring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A locked destination must leave the wiring and its comments intact."""
    path = profile(tmp_path, "# Front door\n" + RELAYS)
    original = path.read_bytes()

    def blocked(source: Path, target: Path) -> None:
        assert target == path
        assert source.parent == tmp_path
        raise PermissionError

    monkeypatch.setattr(type(path), "replace", blocked)
    assert gen.main([str(path), "--format-config"]) == CONFIG_ERROR
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]


def test_check_format_and_optional_schema(tmp_path: Path) -> None:
    """Checking a canonical file is read-only and opting out removes the editor hint."""
    path = tmp_path / "new.toml"
    assert gen.main(["--init-config", str(path), "--no-vscode-schema"]) == 0
    assert "#:schema" not in path.read_text()
    assert gen.main([str(path), "--format-config"]) == 0
    assert gen.main([str(path), "--check-format"]) == 0
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("[serial]\nrx_buffer_size=1\n" + RELAYS, "rx_buffer_size"),
        ("[serial]\ntx_buffer_size=1\n" + RELAYS, "tx_buffer_size"),
        (RELAYS + "auto_off='4294967295ms'\n", "auto_off"),
        (RELAYS + "pulse='50ms'\n", "actuator_debounce"),
        (
            "[timing]\nactuator_debounce='150ms'\n" + RELAYS + "pulse='149ms'\n",
            "150 ms",
        ),
        (
            "[advanced.defines]\nCONFIG_CLICKABLE_LONG_CLICK_TIME_MS=1500\n" + RELAYS,
            "timing.long_click",
        ),
        (
            "[advanced]\n"
            'build_flags=["-D CONFIG_CLICKABLE_SUPER_LONG_CLICK_TIME_MS=1600"]\n'
            + RELAYS,
            "timing.super_long_click",
        ),
        (
            RELAYS + BUTTON + 'super_long="all_off"\n',
            "all_off",
        ),
        (
            RELAYS + '[devices.demo.groups]\na=["b"]\n' + BUTTON + 'short="a"\n',
            "ambiguous",
        ),
        (
            RELAYS
            + '[devices.demo.groups]\nroom=["b","a"]\n'
            + BUTTON
            + 'short=["room","a"]\n',
            "more than once",
        ),
        (RELAYS + BUTTON + 'long={targets="a",fallback="local"}\n', "requires network"),
        (
            RELAYS + BUTTON + 'long={targets="a",network=true,fallback="do_nothing"}\n',
            "unused local",
        ),
        ('[generator]\noutut_dir="typo"\n' + RELAYS, "generator.outut_dir"),
        (RELAYS + "auto_off_ms=10\n", "auto_off_ms is not a supported"),
        (
            RELAYS + BUTTON + 'long={targets="a",time_ms=500}\n',
            "time_ms is not a supported",
        ),
        (
            RELAYS
            + 'protected=true\n[devices.demo.scenes.s]\ntoggle="b"\n'
            + BUTTON
            + 'super_long={scene="s"}\n',
            "protected",
        ),
    ],
)
def test_reject_silent_runtime_errors(tmp_path: Path, text: str, error: str) -> None:
    """Unsafe timer, buffer and action options fail before firmware generation."""
    with pytest.raises(gen.ConfigError, match=error):
        gen.parse_project(profile(tmp_path, text))


@pytest.mark.parametrize("operation", ["on", "toggle"])
@pytest.mark.parametrize("network", ["", ',network=true,fallback="local"'])
def test_protected_interlock(tmp_path: Path, operation: str, network: str) -> None:
    """Validate indirect OFF effects for local and fallback scenes."""
    relays = RELAYS.replace('pin="3"', 'pin="3"\nprotected=true')
    scene = f'[devices.demo.scenes.demo]\n{operation}="b"\n'
    key = BUTTON + f'super_long={{scene="demo"{network}}}\n'
    for pair in (
        '[devices.demo.interlocks.pair]\nactuators=["a","b"]\n',
        'interlock="a"\ndirected_interlock=true\n',
    ):
        with pytest.raises(gen.ConfigError, match=r"protected.*interlock"):
            gen.parse_project(profile(tmp_path, relays + pair + scene + key))
        off = '[devices.demo.scenes.demo]\noff="b"\n'
        gen.parse_project(profile(tmp_path, relays + pair + off + key))
    gen.parse_project(profile(tmp_path, relays + scene + key))


def test_export_topic_boundary_and_pulse_override(tmp_path: Path) -> None:
    """Export names accepted by Core even when a Bridge would reject them."""
    name = "Piano / caffè " + "a" * 240
    path = profile(tmp_path, f'[devices.demo]\nname="{name}"\n' + RELAYS)
    project = gen.parse_project(path)
    assert (
        gen.build_stack_config(project, ["demo"])["controllers"]["demo"]["deviceName"]
        == name
    )
    with pytest.raises(gen.ConfigError, match="255 UTF-8 bytes"):
        gen.parse_project(
            profile(tmp_path, f'[devices.demo]\nname="{name}a"\n' + RELAYS)
        )
    text = (
        "[devices.demo.timing]\nactuator_debounce='50ms'\n" + RELAYS + "pulse='50ms'\n"
    )
    gen.parse_project(profile(tmp_path, text))


def test_maxi_alias_and_clock_boundary(tmp_path: Path) -> None:
    """Check the Maxi relay alias and an auto-off deadline across clock wrap."""
    path = profile(tmp_path, RELAYS)
    path.write_text(
        path.read_text()
        .replace("arduino-generic/json", "controllino-maxi/fast-json")
        .replace('"3"', '"R0"')
        .replace('"4"', '"22"')
    )
    with pytest.raises(gen.ConfigError, match="duplicates"):
        gen.parse_project(path)
    path = profile(tmp_path, RELAYS + "auto_off='2147483647ms'\n")
    timer = gen.parse_project(path).devices["demo"].actuators[1].auto_off_ms
    assert timer is not None
    mask = (1 << 32) - 1
    start = mask - timer + 500
    assert ((start + timer - 500) & mask) - start < timer
    assert (((start + timer + 500) & mask) - start) & mask >= timer


@pytest.mark.parametrize(
    ("timing", "expected"),
    [
        ("ping_interval='7000ms'\nconnection_timeout='7300ms'", (7000, 7300)),
        ("ping_interval='20000ms'", (20000, 20200)),
        ("ping_interval='65534ms'\nconnection_timeout='65535ms'", (65534, 65535)),
        ("ping_interval='0ms'", None),
        ("ping_interval='65336ms'", None),
        ("ping_interval='1s'\nconnection_timeout='1000ms'", None),
        ("connection_timeout='9000ms'", None),
    ],
)
def test_bridge_heartbeat_contract(
    tmp_path: Path, timing: str, expected: tuple[int, int] | None
) -> None:
    """A standalone build must reject a heartbeat outside the liveness window."""
    path = profile(tmp_path, "[timing]\n" + timing + "\n" + RELAYS)
    if expected is None:
        with pytest.raises(gen.ConfigError, match="ping_interval"):
            gen.parse_project(path)
        return
    project = gen.parse_project(path)
    serial = gen.build_stack_config(project, ["demo"])["controllers"]["demo"]["serial"]
    assert (serial["pingIntervalMs"], serial["connectionTimeoutMs"]) == expected


def test_long_pair_and_majority_indicator(tmp_path: Path) -> None:
    """The scan and fallback toggle identically; the indicator still counts both."""
    project = gen.parse_project(profile(tmp_path, RELAYS + BUTTON + 'long=["a","b"]\n'))
    device = project.devices["demo"]
    data = collect_static_profile_data(device)
    source = [
        "#include <cassert>",
        "#include <cstdint>",
        "struct Relay { bool value; bool getState(){return value;} };",
        "Relay actuator0_a, actuator1_b;",
        *[
            f"bool {name}ActionSet(bool v,uint32_t){{{name}.value=v;return true;}}"
            for name in ("actuator0_a", "actuator1_b")
        ],
        "bool majority(){",
        *render_indicator_case_body(device, [0, 1], "MAJORITY"),
        "}",
        "bool fallback(){",
        *render_long_click_body(device, data, 0),
        "}",
        "bool scan(){uint8_t scanResultFlags=0; "
        "constexpr int CLICK_SCAN_STATE_CHANGED=1;",
        *render_long_local_action(device, data, 0),
        "return scanResultFlags;}",
        "int main(){bool (*paths[])()={scan,fallback}; for(auto run:paths){",
        "for(int mask=0;mask<4;++mask){",
        "actuator0_a.value=mask&1;actuator1_b.value=mask&2;",
        "assert(majority()==(mask==3));run();",
        "assert(actuator0_a.value==(mask==0)&&actuator1_b.value==(mask==0));}}}",
    ]
    run_cpp(tmp_path, "pair", source)


def test_action_schema_matches_click_kinds(tmp_path: Path) -> None:
    """The editor offers only declared resources for compact assignments."""
    path = profile(tmp_path, RELAYS + BUTTON + 'super_long={action="all_off"}\n')
    schema = json.loads(gen.project_schema_json(path))
    buttons = schema["properties"]["devices"]["properties"]["demo"]["properties"][
        "buttons"
    ]
    actions = buttons["properties"]["key"]["properties"]
    short = actions["short"]["oneOf"][2]["properties"]
    assert "network" not in short
    assert "action" not in short
    assert actions["long"]["oneOf"][0] == {"const": False}
    compact = actions["super_long"]["oneOf"][1]["oneOf"][0]
    assert compact["enum"] == ["a", "b"]
    assert (
        "all_off" in actions["super_long"]["oneOf"][2]["properties"]["action"]["enum"]
    )


@pytest.mark.parametrize("version", ["", "2", "3.0", "true", '"3"'])
def test_incompatible_config_stops_all_writers(
    tmp_path: Path, version: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Even a forced scaffold must leave an unknown file format intact."""
    config = tmp_path / "panel.toml"
    header = f"schema_version = {version}\n" if version else ""
    original = (
        header + '# Keep me\npreset = "arduino-generic/json"\n' + RELAYS
    ).encode()
    config.write_bytes(original)
    for args in (
        [str(config)],
        [str(config), "--regenerate-ids"],
        [str(config), "--format-config"],
        [str(config), "--write-vscode-schema"],
        ["--init-config", str(config), "--force"],
    ):
        assert gen.main(args) == CONFIG_ERROR
        error = capsys.readouterr().err
        assert config.name in error
        assert "schema_version must be 3" in error
        assert config.read_bytes() == original
        assert list(tmp_path.iterdir()) == [config]


def test_scaffold_checks_editor_schema_before_writing_toml(tmp_path: Path) -> None:
    """A new TOML and an existing, edited schema are separate destinations."""
    config = tmp_path / "new.toml"
    schema = tmp_path / ".vscode/lsh_devices.schema.json"
    schema.parent.mkdir()
    original = b'{ "title": "Custom editor schema" }\n'
    schema.write_bytes(original)
    assert gen.main(["--init-config", str(config)]) == CONFIG_ERROR
    assert not config.exists()
    assert schema.read_bytes() == original
    config.write_bytes(b"# keep the original config\n")
    assert gen.main(["--init-config", str(config)]) == CONFIG_ERROR
    assert config.read_bytes() == b"# keep the original config\n"
    assert schema.read_bytes() == original
    config.write_text("schema_version = 3\n", encoding="utf-8")
    assert gen.main(["--init-config", str(config), "--force"]) == 0
    assert "$schema" in json.loads(schema.read_text())


def test_stack_export_rejects_case_colliding_public_names(tmp_path: Path) -> None:
    """The coordinator indexes public device names without case distinctions."""
    config = profile(
        tmp_path, '[devices.one]\nname="Kitchen"\n[devices.two]\nname="kitchen"\n'
    )
    project = gen.parse_project(config)
    with pytest.raises(
        gen.ConfigError, match=r"devices.two.name duplicates devices.one.name"
    ):
        gen.build_stack_config(project, ["one", "two"])
    assert (
        gen.build_stack_config(project, ["one"])["controllers"]["one"]["deviceName"]
        == "Kitchen"
    )


def test_device_case_and_order_preserve_ids(tmp_path: Path) -> None:
    """Changing the spelling of a selector cannot silently rewire the house."""
    original = (
        RELAYS
        + BUTTON
        + 'short="b"\n[devices.demo.buttons.second]\npin="6"\nshort="a"\n'
    )
    config = profile(tmp_path, original.replace("demo", "DEMO"))
    assert gen.main([str(config)]) == 0
    profile(
        tmp_path,
        '[devices.demo.actuators.b]\npin="4"\n[devices.demo.actuators.a]\npin="3"\n'
        '[devices.demo.buttons.second]\npin="6"\nshort="a"\n' + BUTTON + 'short="b"\n',
    )
    device = gen.parse_project(config).devices["demo"]
    assert {a.name: a.actuator_id for a in device.actuators} == {"a": 1, "b": 2}
    assert {b.name: b.clickable_id for b in device.clickables} == {
        "key": 1,
        "second": 2,
    }
    lock = tmp_path / "lsh_devices.lock.toml"
    with lock.open("a", encoding="utf-8") as file:
        file.write("[devices.demo.buttons]\nkey = 7\n")
    with pytest.raises(gen.ConfigError, match="ambiguous device keys"):
        gen.parse_project(config)


def test_check_reports_changes_passed_only_to_platformio(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A local action must not hide a second controller's changed build flags."""
    devices = RELAYS + BUTTON + 'short="a"\n[devices.hall.actuators.light]\npin="3"\n'
    config = profile(tmp_path, devices)
    assert gen.main([str(config)]) == 0
    lock = config.with_suffix(".lock.toml").read_bytes()
    profile(
        tmp_path,
        devices.replace('short="a"', 'short="b"')
        + '[devices.hall.timing]\nbutton_debounce="26ms"\n',
    )
    assert gen.main([str(config), "--check"]) == 1
    assert [
        s for s in capsys.readouterr().err.splitlines() if s.startswith("stale device:")
    ] == [
        "stale device: demo",
        "stale device: hall",
    ]
    assert gen.main([str(config), "--device=demo"]) == 0
    assert gen.main([str(config), "--check"]) == 1
    assert "stale device: hall" in capsys.readouterr().err
    assert gen.main([str(config)]) == 0
    assert gen.main([str(config), "--check"]) == 0
    assert config.with_suffix(".lock.toml").read_bytes() == lock


def test_truncated_lock_is_not_an_empty_controller(tmp_path: Path) -> None:
    """Keep legitimate empty starters distinct from interrupted lockfile copies."""
    config = profile(tmp_path, "[devices.demo]\n")
    assert gen.main([str(config)]) == 0
    profile(tmp_path, RELAYS)
    assert gen.main([str(config)]) == 0
    lock = tmp_path / "lsh_devices.lock.toml"
    profile(
        tmp_path,
        '[devices.demo.actuators.b]\npin="4"\n[devices.demo.actuators.a]\npin="3"\n',
    )
    for partial in (
        "",
        "[devices.demo]\n",
        "[devices.other.actuators]\nlamp=1\n[devices.demo.actuators]\n",
        "[devices.demo.actuators]\na=1\ndeleted_light=1\n",
    ):
        content = "schema_version = 1\n" + partial
        lock.write_text(content)
        with pytest.raises(gen.ConfigError, match="Restore the ID lock"):
            gen.parse_project(config)
        assert lock.read_text() == content


def test_write_options_need_the_full_name(tmp_path: Path) -> None:
    """A partial option must never rewrite the wiring or recreate a lost lock."""
    config = profile(tmp_path, "# Wiring notes\n" + RELAYS)
    original = config.read_bytes()
    assert gen.main([str(config)]) == 0
    lock = tmp_path / "lsh_devices.lock.toml"
    lock.unlink()
    for prefix in ("--reg", "--form"):
        with pytest.raises(SystemExit) as error:
            gen.main([str(config), prefix])
        assert error.value.code == CONFIG_ERROR
    assert not lock.exists()
    assert config.read_bytes() == original


def test_empty_define_query_never_generates_files(tmp_path: Path) -> None:
    """An empty shell variable must not turn a read-only query into generation."""
    config = profile(tmp_path, RELAYS)
    assert gen.main([str(config), "--print-platformio-defines", ""]) == CONFIG_ERROR
    assert list(tmp_path.iterdir()) == [config]


def test_lost_lock_requires_deliberate_recovery(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Protect generation, builds and exports even after a partial restore."""
    config = profile(tmp_path, RELAYS + BUTTON + 'short="a"\n')
    assert gen.main([str(config)]) == 0
    lock = tmp_path / "lsh_devices.lock.toml"
    original = lock.read_bytes()
    assert gen.main([str(config), "--regenerate-ids"]) == CONFIG_ERROR
    assert lock.read_bytes() == original
    lock.unlink()
    for path in (tmp_path / "include").glob("*.hpp"):
        path.unlink()
    for args in (
        [],
        ["--check"],
        ["--print-stack-config"],
        ["--print-platformio-defines", "demo"],
    ):
        assert gen.main([str(config), *args]) == CONFIG_ERROR
        assert "--regenerate-ids" in capsys.readouterr().err
        assert not lock.exists()
    assert gen.main([str(config), "--regenerate-ids", "--device=demo"]) == CONFIG_ERROR
    assert gen.main([str(config), "--regenerate-ids"]) == 0
    assert lock.read_bytes() == original


def test_separate_platformio_project_preserves_missing_lock(tmp_path: Path) -> None:
    """A surviving binary can be outside the directory holding the wiring."""
    plans = tmp_path / "plans"
    plans.mkdir()
    config = profile(plans, RELAYS)
    project = tmp_path / "core"
    binary = project / ".pio/build/demo/firmware.hex"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"old firmware")
    args = [str(config), "--project-dir", str(project)]
    assert gen.main(args) == CONFIG_ERROR
    assert list(plans.iterdir()) == [config]
    assert gen.main([*args, "--regenerate-ids"]) == 0
    assert config.with_suffix(".lock.toml").is_file()
    assert binary.read_bytes() == b"old firmware"
    assert gen.main([str(config), "--check"]) == 0


@pytest.mark.parametrize(
    "evidence",
    [".pio/build/demo/firmware.hex", ".lsh-stack/build.txt", "../.lsh-stack/build.txt"],
)
def test_partial_restore_without_headers(tmp_path: Path, evidence: str) -> None:
    """A missing include directory alone does not mean first use."""
    root = tmp_path
    if evidence.startswith("../"):
        (root / "lsh_stack.toml").touch()
        root = root / "core"
        root.mkdir()
    config = profile(root, RELAYS + BUTTON + 'short="a"\n')
    marker = root / evidence
    marker.parent.mkdir(parents=True)
    marker.touch()
    with pytest.raises(gen.ConfigError, match="Restore the ID lock"):
        gen.parse_project(config)
    assert not (root / "lsh_devices.lock.toml").exists()


@pytest.mark.parametrize("mode", ["any", "all", "majority"])
def test_indicator_tracks_group(
    tmp_path: Path, mode: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Buttons and indicators follow the same group, including later changes."""
    wiring = (
        RELAYS
        + '[devices.demo.groups]\nroom=["a", "b"]\n'
        + BUTTON
        + 'short="room"\n[devices.demo.indicators.led]\npin="5"\n'
        + f'when={{ {mode}="room" }}\n'
    )
    for members in (["a", "b"], ["b"]):
        config = profile(tmp_path, wiring.replace('["a", "b"]', json.dumps(members)))
        device = gen.parse_project(config).devices["demo"]
        assert (
            device.indicators[0].targets
            == device.clickables[0].short_targets
            == members
        )
        assert gen.main([str(config), "--explain"]) == 0
        assert (
            f"when {mode}({', '.join(members)}) (group room)" in capsys.readouterr().out
        )
        assert gen.main([str(config)]) == 0
        assert gen.main([str(config), "--check"]) == 0


@pytest.mark.parametrize(
    ("declarations", "assignment", "relay"),
    [
        (RELAYS.replace(".a]", ".all_off]"), '"all_off"', "all_off"),
        (RELAYS + '[devices.demo.groups]\nall_off=["a"]\n', '"all_off"', "a"),
        (RELAYS + '[devices.demo.groups]\nall_off=["a"]\n', '["all_off"]', "a"),
        (RELAYS + '[devices.demo.scenes.all_off]\noff="a"\n', '{scene="all_off"}', "a"),
    ],
)
def test_all_off_named_resource(
    tmp_path: Path,
    declarations: str,
    assignment: str,
    relay: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A relay, group or scene called all_off can affect just one light."""
    path = profile(tmp_path, declarations + BUTTON + f"super_long={assignment}\n")
    device = gen.parse_project(path).devices["demo"]
    assert gen.main([str(path), "--explain"]) == 0
    assert f"super_long=off {relay} (3)" in capsys.readouterr().out
    if "scenes" in declarations:
        with pytest.raises(gen.ConfigError, match=r"key.super_long.*all_off"):
            gen.parse_project(
                profile(tmp_path, declarations + BUTTON + 'super_long="all_off"\n')
            )
    run_cpp(
        tmp_path,
        "named_shutdown",
        [
            "#include <cassert>",
            "#include <cstdint>",
            "bool a=true,b=true;",
            f"bool actuator0_{relay}ActionSet(bool v,uint32_t=0){{a=v;return true;}}",
            "bool actuator1_bActionSet(bool v,uint32_t=0){b=v;return true;}",
            "bool turnOffUnprotectedActuators(){a=b=false;return true;}",
            *render_direct_super_long_clicks(
                device, collect_static_profile_data(device)
            ),
            "int main(){assert(runSuperLongClick(0) && !a && b);}",
        ],
    )


@pytest.mark.parametrize("version", ["", "2", "3.0", "true", '"3"'])
def test_reject_wrong_version_without_writes(tmp_path: Path, version: str) -> None:
    """Reject missing or non-integer schema versions before touching any output."""
    path = tmp_path / "lsh_devices.toml"
    original = ((f"schema_version={version}\n" if version else "") + RELAYS).encode()
    path.write_bytes(original)
    for args in (
        [],
        ["--format-config"],
        ["--regenerate-ids"],
        ["--write-vscode-schema"],
    ):
        assert gen.main([str(path), *args]) == CONFIG_ERROR
    assert path.read_bytes() == original
    assert list(tmp_path.iterdir()) == [path]


def test_format_preserves_fragments_and_ids(tmp_path: Path) -> None:
    """Formatting must not repair unknown fields, flatten keys or assign IDs."""
    path = profile(
        tmp_path,
        '"timing.long_click"="1s"\n'
        + RELAYS
        + BUTTON
        + 'short={target="a",enabled=true,action="normal"}\n',
    )
    original = tomllib.loads(path.read_text())
    assert gen.format_config_file(path, check=False)
    assert tomllib.loads(path.read_text()) == original
    assert not gen.format_config_file(path, check=False)
    with pytest.raises(gen.ConfigError, match=r"timing\.long_click"):
        gen.parse_project(path)
    path = profile(tmp_path, RELAYS + BUTTON + 'short={targets=["a","b"]}\n')
    original = tomllib.loads(path.read_text())
    assert gen.main([str(path)]) == 0
    lock = path.with_suffix(".lock.toml")
    before = lock.read_bytes()
    assert gen.main([str(path), "--format-config"]) == 0
    assert gen.main([str(path), "--check"]) == 0
    assert tomllib.loads(path.read_text()) == original
    assert lock.read_bytes() == before


@pytest.mark.parametrize(
    ("settings", "message"),
    [
        ('[timing]\nnetwork_click_timeout="1s"', "network_click_timeout"),
        ('[serial]\ntimeout="5ms"', "serial.timeout"),
        ('[devices.demo]\nbuild_macro="CONFIG_MSG_PACK"', "LSH_BUILD_"),
        ('[devices.demo]\nbuild_macro="LSH_BUILD_"', "LSH_BUILD_"),
        ("[timing]\nlong_click=500", "unit"),
        ('[timing]\nlong_click="500"', "unit"),
        ('[timing]\nnetwork_click_ack_timeout="0ms"', "between"),
        ('[timing]\nnetwork_click_confirm_retry_timeout="65536ms"', "between"),
        ("[serial]\nmsgpack_frame_idle_timeout=0", "unit"),
    ],
)
def test_settings_are_unambiguous(tmp_path: Path, settings: str, message: str) -> None:
    """Reject reserved settings and ambiguous durations also in a standalone build."""
    with pytest.raises(gen.ConfigError, match=message):
        gen.parse_project(profile(tmp_path, settings + "\n" + RELAYS))


@pytest.mark.parametrize(("ack", "retry"), [(0, 0), (700, 0), (0, 250), (1, 65535)])
def test_independent_click_deadlines(tmp_path: Path, ack: int, retry: int) -> None:
    """Compile the actual timing constants using only the selected TOML fields."""
    timing = "[timing]\n"
    if ack:
        timing += f'network_click_ack_timeout="{ack}ms"\n'
    if retry:
        timing += f'network_click_confirm_retry_timeout="{retry}ms"\n'
    project = gen.parse_project(profile(tmp_path, timing + RELAYS))
    flags = gen.merged_defines(project, project.devices["demo"])
    run_cpp(
        tmp_path,
        "limits",
        [
            *(f"#define {d.name} {d.value}" for d in flags if d.value is not None),
            '#include "util/constants/timing.hpp"',
            "static_assert(constants::timings::NETWORK_CLICK_ACK_TIMEOUT_MS "
            f"== {ack or 1000});",
            "static_assert(constants::timings::NETWORK_CLICK_CONFIRM_RETRY_TIMEOUT_MS "
            f"== {retry or 1000});",
            "int main(){}",
        ],
    )


def test_local_serial_settings_do_not_change_link(tmp_path: Path) -> None:
    """A buffer override replaces the project value once, independently of the link."""
    path = profile(
        tmp_path,
        "[serial]\nrx_buffer_size=64\ntx_buffer_size=128\nmax_rx_bytes_per_loop=32\n"
        "[devices.demo.serial]\nrx_buffer_size=128\ntx_buffer_size=64\n"
        'msgpack_frame_idle_timeout="0ms"\nmax_rx_bytes_per_loop=64\n'
        "[devices.demo_debug]\n" + RELAYS,
    )
    project = gen.parse_project(path)
    assert gen.raw_build_flags(project, project.devices["demo"]) == [
        "-D SERIAL_RX_BUFFER_SIZE=128",
        "-D SERIAL_TX_BUFFER_SIZE=64",
    ]
    assert gen.resolve_device_key(project, "demo_debug") == "demo_debug"
    controllers = gen.build_stack_config(project, list(project.devices))["controllers"]
    assert (
        controllers["demo"]["serial"]
        == controllers["demo_debug"]["serial"]
        == {
            "baud": 250000,
            "codec": "json",
            "pingIntervalMs": 10000,
            "connectionTimeoutMs": 10200,
        }
    )


def test_wiring_projects_cannot_overwrite_each_other(tmp_path: Path) -> None:
    """Different TOML files in the same folder would share both lock and headers."""
    config = profile(tmp_path, RELAYS)
    assert gen.main([str(config)]) == 0
    other = tmp_path / "second.toml"
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert gen.main(["--init-config", str(other)]) == CONFIG_ERROR
    assert not other.exists()
    other.write_text(BASE + '[devices.demo.actuators.light]\npin="4"\n')
    assert gen.main([str(other)]) == CONFIG_ERROR
    assert {p: p.read_bytes() for p in before} == before


@pytest.mark.parametrize(
    ("relays", "expected"), [(1, "relay1"), (2, {"any": "all_relays"})]
)
def test_extra_indicator_follows_the_group(
    tmp_path: Path, relays: int, expected: object
) -> None:
    """The spare indicator must follow later edits to the starter group."""
    path = tmp_path / "home.toml"
    args = ["--init-config", str(path), "--relays", str(relays), "--indicators", "3"]
    assert gen.main(args) == 0
    indicators = tomllib.loads(path.read_text())["devices"]["my_device"]["indicators"]
    assert list(indicators.values())[-1]["when"] == expected
    gen.parse_project(path)


def test_other_project_export_does_not_block_initial_generation(tmp_path: Path) -> None:
    """Independent plans can live next to a stack without sharing its identity."""
    adjacent = tmp_path / "generated/lsh-stack-config.json"
    adjacent.parent.mkdir()
    adjacent.write_text('{"source":"core/lsh_devices.toml"}')
    other = tmp_path / "other"
    other.mkdir()
    assert gen.main([str(profile(other, RELAYS))]) == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("preset", "ARDUINO-GENERIC/JSON"),
        ("features.codec", "JSON"),
        ("features.aggressive_constexpr_ctors", "AUTO"),
    ],
)
def test_enum_spelling_matches_editor(tmp_path: Path, field: str, value: str) -> None:
    """A spelling rejected by the editor must fail at the command line too."""
    path = tmp_path / "home.toml"
    path.write_text(f'schema_version = 3\n{field} = "{value}"\n' + RELAYS)
    with pytest.raises(gen.ConfigError, match=field):
        gen.parse_project(path)


def test_editor_requires_meaningful_interlocks_and_buttons(tmp_path: Path) -> None:
    """Both the portable schema and project completions match validation."""
    path = profile(tmp_path, RELAYS + BUTTON + 'short="a"\n')
    general = json.loads(gen.schema_json())["properties"]["devices"][
        "additionalProperties"
    ]
    local = json.loads(gen.project_schema_json(path))["properties"]["devices"][
        "properties"
    ]["demo"]
    for schema in (general, local):
        resources = schema["properties"]
        interlock = resources["interlocks"]["additionalProperties"]["properties"][
            "actuators"
        ]
        assert interlock["type"] == "array"
        minimum_peers = 2
        assert interlock["minItems"] == minimum_peers
        assert interlock["uniqueItems"]
        gestures = resources["buttons"]["additionalProperties"]["anyOf"]
        assert [rule["required"] for rule in gestures] == [
            ["short"],
            ["long"],
            ["super_long"],
        ]
        for rule in gestures:
            assert rule["properties"][rule["required"][0]] == {"not": {"const": False}}
