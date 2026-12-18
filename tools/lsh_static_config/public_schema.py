"""Resolve the board preset and build settings shared by projects and devices."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from . import values
from .constants import UINT8_MAX, UINT16_MAX, UINT32_MAX
from .errors import fail
from .presets import resolve_preset

if TYPE_CHECKING:
    from .models import TomlTable, TomlValue

SCHEMA_VERSION = 3


CODECS = {
    "json": False,
    "msgpack": True,
}

FEATURE_DEFINE_MAP = {
    "fast_buttons": "CONFIG_USE_FAST_CLICKABLES",
    "fast_actuators": "CONFIG_USE_FAST_ACTUATORS",
    "fast_indicators": "CONFIG_USE_FAST_INDICATORS",
    "bench": "CONFIG_LSH_BENCH",
}

TIMING_DEFINE_MAP = {
    "actuator_debounce": ("CONFIG_ACTUATOR_DEBOUNCE_TIME_MS", True, UINT8_MAX),
    "button_debounce": ("CONFIG_CLICKABLE_DEBOUNCE_TIME_MS", True, UINT8_MAX),
    "scan_interval": ("CONFIG_CLICKABLE_SCAN_INTERVAL_MS", False, UINT16_MAX),
    "long_click": ("CONFIG_CLICKABLE_LONG_CLICK_TIME_MS", False, UINT16_MAX),
    "super_long_click": (
        "CONFIG_CLICKABLE_SUPER_LONG_CLICK_TIME_MS",
        False,
        UINT16_MAX,
    ),
    "network_click_ack_timeout": (
        "CONFIG_NETWORK_CLICK_ACK_TIMEOUT_MS",
        False,
        UINT16_MAX,
    ),
    "network_click_confirm_retry_timeout": (
        "CONFIG_NETWORK_CLICK_CONFIRM_RETRY_TIMEOUT_MS",
        False,
        UINT16_MAX,
    ),
    "ping_interval": ("CONFIG_PING_INTERVAL_MS", False, UINT16_MAX - 1),
    "connection_timeout": ("CONFIG_CONNECTION_TIMEOUT_MS", False, UINT16_MAX),
    "bridge_boot_retry": ("CONFIG_BRIDGE_BOOT_RETRY_INTERVAL_MS", False, UINT16_MAX),
    "bridge_state_timeout": ("CONFIG_BRIDGE_AWAIT_STATE_TIMEOUT_MS", False, UINT16_MAX),
    "post_receive_delay": ("CONFIG_DELAY_AFTER_RECEIVE_MS", True, UINT8_MAX),
    "network_click_check_interval": (
        "CONFIG_NETWORK_CLICK_CHECK_INTERVAL_MS",
        False,
        UINT8_MAX,
    ),
    "auto_off_check_interval": (
        "CONFIG_ACTUATORS_AUTO_OFF_CHECK_INTERVAL_MS",
        False,
        UINT16_MAX,
    ),
}

SERIAL_DEFINE_MAP = {
    "debug_baud": "CONFIG_DEBUG_SERIAL_BAUD",
    "bridge_baud": "CONFIG_COM_SERIAL_BAUD",
    "msgpack_frame_idle_timeout": "CONFIG_COM_SERIAL_MSGPACK_FRAME_IDLE_TIMEOUT_MS",
    "max_rx_payloads_per_loop": "CONFIG_COM_SERIAL_MAX_RX_PAYLOADS_PER_LOOP",
    "max_rx_bytes_per_loop": "CONFIG_COM_SERIAL_MAX_RX_BYTES_PER_LOOP",
    "flush_after_send": "CONFIG_COM_SERIAL_FLUSH_AFTER_SEND",
}

SERIAL_INTEGER_LIMITS = {
    "debug_baud": UINT32_MAX,
    "bridge_baud": UINT32_MAX,
    "max_rx_payloads_per_loop": UINT8_MAX,
    "max_rx_bytes_per_loop": UINT16_MAX,
    "tx_buffer_size": UINT16_MAX,
    "rx_buffer_size": UINT16_MAX,
}

SERIAL_BUFFER_FLAG_MAP = {
    "rx_buffer_size": "SERIAL_RX_BUFFER_SIZE",
    "tx_buffer_size": "SERIAL_TX_BUFFER_SIZE",
}


@dataclass(frozen=True)
class PublicDefaults:
    """Resolved project-level defaults for a device profile."""

    hardware_include: str | None = None
    debug_serial: str = "Serial"
    bridge_serial: str = "Serial"
    disable_rtc: bool = False
    disable_eth: bool = False
    controllino_pin_aliases: bool = False


@dataclass(frozen=True)
class TimingDefaults:
    """Resolved click timing defaults that affect generated static scanners."""

    long_click_ms: int | None = None
    super_long_click_ms: int | None = None


@dataclass(frozen=True)
class BuildOptions:
    """Firmware flags and click thresholds derived from the same settings."""

    defines: TomlTable
    flags: list[str]
    timing: TimingDefaults


def project_defaults(root: TomlTable, defines: TomlTable) -> PublicDefaults:
    """Start from the board preset and apply only explicit controller overrides."""
    defaults = PublicDefaults()
    if "preset" in root:
        preset = resolve_preset(values.expect_string(root["preset"], "preset"))
        defaults = PublicDefaults(
            hardware_include=preset.hardware_include,
            debug_serial=preset.debug_serial,
            bridge_serial=preset.bridge_serial,
            controllino_pin_aliases=preset.controllino_pin_aliases,
        )
        _set_codec(defines, use_msgpack=preset.codec == "msgpack")
        _set_fast_io(defines, enabled=preset.fast_io)
    controller = values.expect_table(root.get("controller", {}), "controller")
    values.reject_unknown(
        controller,
        {
            "hardware_include",
            "debug_serial",
            "bridge_serial",
            "disable_rtc",
            "disable_eth",
            "controllino_pin_aliases",
        },
        "controller",
    )
    return controller_options(controller, defaults, "controller")


def controller_options(
    table: TomlTable, defaults: PublicDefaults, path: str
) -> PublicDefaults:
    """Infer pin aliases from the most specific board header."""
    hardware = defaults.hardware_include
    aliases = defaults.controllino_pin_aliases
    if "hardware_include" in table:
        hardware = values.expect_string(
            table["hardware_include"], f"{path}.hardware_include"
        )
        aliases = "controllino" in hardware.lower()
    return PublicDefaults(
        hardware_include=hardware,
        debug_serial=values.get_string(
            table, "debug_serial", path, defaults.debug_serial
        ),
        bridge_serial=values.get_string(
            table, "bridge_serial", path, defaults.bridge_serial
        ),
        disable_rtc=values.get_bool(
            table, "disable_rtc", path, default=defaults.disable_rtc
        ),
        disable_eth=values.get_bool(
            table, "disable_eth", path, default=defaults.disable_eth
        ),
        controllino_pin_aliases=values.get_bool(
            table, "controllino_pin_aliases", path, default=aliases
        ),
    )


def build_options(
    table: TomlTable,
    prefix: str,
    defines: TomlTable,
    inherited: TimingDefaults = TimingDefaults(),
) -> BuildOptions:
    """Read project and device sections in the same order, with expert flags last."""

    def section(key: str) -> TomlTable:
        return values.expect_table(table.get(key, {}), prefix + key)

    flags: list[str] = []
    _apply_features(section("features"), defines, prefix + "features")
    timing = _apply_timing(section("timing"), defines, prefix + "timing", inherited)
    _apply_serial(section("serial"), defines, prefix + "serial")
    _apply_advanced(section("advanced"), defines, flags, prefix + "advanced")
    return BuildOptions(defines, flags, timing)


def _apply_features(table: TomlTable, defines: TomlTable, path: str) -> None:
    """Translate semantic feature toggles into lsh-core compile-time defines."""
    values.reject_unknown(
        table,
        {
            "codec",
            "fast_io",
            "fast_buttons",
            "fast_actuators",
            "fast_indicators",
            "bench",
            "bench_iterations",
            "aggressive_constexpr_ctors",
            "etl_profile_override_header",
        },
        path,
    )
    if "codec" in table:
        codec = values.expect_string(table["codec"], f"{path}.codec")
        if codec not in CODECS:
            choices = ", ".join(sorted(CODECS))
            fail(f"{path}.codec must be one of: {choices}.")
        _set_codec(defines, use_msgpack=CODECS[codec])
    if "fast_io" in table:
        _set_fast_io(
            defines,
            enabled=values.expect_bool(table["fast_io"], f"{path}.fast_io"),
        )
    for field_name, define_name in FEATURE_DEFINE_MAP.items():
        if field_name in table:
            defines[define_name] = values.expect_bool(
                table[field_name],
                f"{path}.{field_name}",
            )
    if "bench_iterations" in table:
        defines["CONFIG_BENCH_ITERATIONS"] = values.expect_int(
            table["bench_iterations"],
            f"{path}.bench_iterations",
            1,
        )
    if "aggressive_constexpr_ctors" in table:
        _apply_constexpr_ctor_policy(
            table["aggressive_constexpr_ctors"],
            defines,
            f"{path}.aggressive_constexpr_ctors",
        )
    if "etl_profile_override_header" in table:
        defines["LSH_ETL_PROFILE_OVERRIDE_HEADER"] = _include_define_value(
            table["etl_profile_override_header"],
            f"{path}.etl_profile_override_header",
        )


def _set_codec(defines: TomlTable, *, use_msgpack: bool) -> None:
    """Set the generated serial codec flag."""
    defines["CONFIG_MSG_PACK"] = use_msgpack


def _set_fast_io(defines: TomlTable, *, enabled: bool) -> None:
    """Apply one coarse fast-I/O policy to all supported resource families."""
    defines["CONFIG_USE_FAST_CLICKABLES"] = enabled
    defines["CONFIG_USE_FAST_ACTUATORS"] = enabled
    defines["CONFIG_USE_FAST_INDICATORS"] = enabled


def _apply_constexpr_ctor_policy(
    value: TomlValue,
    defines: TomlTable,
    path: str,
) -> None:
    """Translate the public constexpr-constructor policy into expert defines."""
    if isinstance(value, str):
        if value != "auto":
            fail(f'{path} must be true, false, or "auto".')
        defines["LSH_ENABLE_AGGRESSIVE_CONSTEXPR_CTORS"] = False
        defines["LSH_DISABLE_AGGRESSIVE_CONSTEXPR_CTORS"] = False
        return
    enabled = values.expect_bool(value, path)
    defines["LSH_ENABLE_AGGRESSIVE_CONSTEXPR_CTORS"] = enabled
    defines["LSH_DISABLE_AGGRESSIVE_CONSTEXPR_CTORS"] = not enabled


def _include_define_value(value: TomlValue, path: str) -> TomlValue:
    """Normalize a user header name into a C++ include-operand define value."""
    if value is False:
        return False
    header = values.expect_string(value, path)
    if header.startswith(("<", '"')):
        return header
    return f'"{header}"'


def heartbeat_ms(defines: TomlTable) -> tuple[int, int]:
    """Mirror the firmware defaults after merging the per-device overrides."""
    ping = cast("int", defines.get("CONFIG_PING_INTERVAL_MS", 10000))
    timeout = cast("int", defines.get("CONFIG_CONNECTION_TIMEOUT_MS", ping + 200))
    return ping, timeout


def _apply_timing(
    table: TomlTable,
    defines: TomlTable,
    path: str,
    inherited: TimingDefaults,
) -> TimingDefaults:
    """Device thresholds inherit their project values when omitted."""
    values.reject_unknown(table, set(TIMING_DEFINE_MAP), path)
    long_click_ms = inherited.long_click_ms
    super_long_click_ms = inherited.super_long_click_ms
    for field_name, (define_name, allow_zero, maximum) in TIMING_DEFINE_MAP.items():
        if field_name in table:
            milliseconds = values.parse_duration_ms(
                table[field_name],
                f"{path}.{field_name}",
                allow_zero=allow_zero,
                maximum=maximum,
            )
            if field_name == "long_click":
                long_click_ms = milliseconds
            elif field_name == "super_long_click":
                super_long_click_ms = milliseconds
            else:
                defines[define_name] = milliseconds
    return TimingDefaults(
        long_click_ms=long_click_ms,
        super_long_click_ms=super_long_click_ms,
    )


def _apply_serial(
    table: TomlTable,
    defines: TomlTable,
    path: str,
) -> None:
    """Translate serial transport tuning into defines and build flags."""
    values.reject_unknown(
        table,
        set(SERIAL_DEFINE_MAP) | set(SERIAL_BUFFER_FLAG_MAP),
        path,
    )
    for field_name, define_name in SERIAL_DEFINE_MAP.items():
        if field_name not in table:
            continue
        value = table[field_name]
        if field_name == "flush_after_send":
            flush_after_send = values.expect_bool(value, f"{path}.{field_name}")
            defines[define_name] = 1 if flush_after_send else 0
        elif field_name == "msgpack_frame_idle_timeout":
            defines[define_name] = values.parse_duration_ms(
                value, f"{path}.{field_name}", allow_zero=True, maximum=UINT8_MAX
            )
        else:
            defines[define_name] = values.expect_int(
                value, f"{path}.{field_name}", 1, SERIAL_INTEGER_LIMITS[field_name]
            )
    for field_name, flag_name in SERIAL_BUFFER_FLAG_MAP.items():
        if field_name in table:
            defines[flag_name] = values.expect_int(
                table[field_name],
                f"{path}.{field_name}",
                2,
                SERIAL_INTEGER_LIMITS[field_name],
            )


# The parser must be the single authority for settings also used by the
# generated scanner, the AVR framework or the exported serial contract.
STANDARD_FIELDS = {
    **{macro: f"features.{key}" for key, macro in FEATURE_DEFINE_MAP.items()},
    **{spec[0]: f"timing.{key}" for key, spec in TIMING_DEFINE_MAP.items()},
    **{
        macro: f"serial.{key}"
        for key, macro in (SERIAL_DEFINE_MAP | SERIAL_BUFFER_FLAG_MAP).items()
    },
    "CONFIG_MSG_PACK": "features.codec",
    "CONFIG_BENCH_ITERATIONS": "features.bench_iterations",
    "LSH_ENABLE_AGGRESSIVE_CONSTEXPR_CTORS": "features.aggressive_constexpr_ctors",
    "LSH_DISABLE_AGGRESSIVE_CONSTEXPR_CTORS": "features.aggressive_constexpr_ctors",
    "LSH_ETL_PROFILE_OVERRIDE_HEADER": "features.etl_profile_override_header",
    "LSH_CUSTOM_USER_CONFIG_HEADER": "generator.user_config_header",
    "LSH_CUSTOM_STATIC_CONFIG_ROUTER_HEADER": "generator.static_config_router_header",
    "LSH_HARDWARE_INCLUDE": "controller.hardware_include",
    "CONFIG_COM_SERIAL_TIMEOUT_MS": "serial.msgpack_frame_idle_timeout",
    "CONFIG_LCNB_TIMEOUT_MS": (
        "timing.network_click_ack_timeout and "
        "timing.network_click_confirm_retry_timeout"
    ),
}
UNSUPPORTED_MACROS = {"LSH_NETWORK_CLICKS", "LSH_COMPACT_ACTUATOR_SWITCH_TIMES"}


def _check_extension_macro(name: str, path: str) -> None:
    if name in STANDARD_FIELDS:
        fail(f"{path}: use {STANDARD_FIELDS[name]} instead of {name}.")
    if name.startswith("LSH_BUILD_"):
        fail(f"{path}: {name} is reserved for device selection.")
    if name in UNSUPPORTED_MACROS:
        fail(f"{path}: {name} is not supported.")


def _apply_advanced(
    table: TomlTable,
    defines: TomlTable,
    raw_flags: list[str],
    path: str,
) -> None:
    """Allow extensions without overriding settings resolved from the TOML."""
    values.reject_unknown(table, {"defines", "build_flags"}, path)
    advanced = values.expect_table(table.get("defines", {}), f"{path}.defines")
    for name, value in advanced.items():
        field_path = f"{path}.defines.{name}"
        values.validate_macro(name, field_path)
        _check_extension_macro(name, field_path)
        if not isinstance(value, (str, bool, int)):
            fail(f"{field_path} must be a string, boolean or integer.")
        defines[name] = value

    flags = values.strings(table.get("build_flags", []), f"{path}.build_flags")
    # PlatformIO accepts both "-DFOO" and "-D", "FOO" in the flags list.
    for name in re.findall(
        r"""(?:^|\s)["']?-[DU]\s*["']?([A-Za-z_][A-Za-z0-9_]*)""", " ".join(flags)
    ):
        _check_extension_macro(name, f"{path}.build_flags")
    raw_flags.extend(flags)
