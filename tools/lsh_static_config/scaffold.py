"""Guided starter TOML scaffolding for new lsh-core consumer projects."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .constants import IDENTIFIER_RE
from .emitter import write_text
from .errors import fail
from .formatter import _quote as _toml_string
from .json_schema import default_vscode_schema_path, write_schema_for_project
from .parser import parse_project_table, read_config
from .presets import MAXI_PIN_BANKS, PRESETS
from .public_schema import SCHEMA_VERSION
from .validation import validate_output_paths

if TYPE_CHECKING:
    from pathlib import Path

MAX_SCAFFOLD_RESOURCES = 64
MIN_GROUP_RELAYS = 2


@dataclass(frozen=True)
class ScaffoldOptions:
    """User-facing knobs for the non-interactive config scaffold."""

    preset: str = "controllino-maxi/fast-msgpack"
    device_key: str = "my_device"
    device_name: str | None = None
    relays: int = 4
    buttons: int = 4
    indicators: int = 1
    force: bool = False
    write_schema: bool = True


def render_scaffold(options: ScaffoldOptions) -> str:
    """Render a small, valid, production-shaped TOML profile."""
    _validate_options(options)
    device_name = (
        options.device_key if options.device_name is None else options.device_name
    )
    relay_names = [f"relay{index}" for index in range(1, options.relays + 1)]
    button_names = [f"button{index}" for index in range(1, options.buttons + 1)]
    indicator_names = [
        f"indicator{index}" for index in range(1, options.indicators + 1)
    ]

    lines = [
        *(
            ["#:schema ./.vscode/lsh_devices.schema.json", ""]
            if options.write_schema
            else []
        ),
        f"schema_version = {SCHEMA_VERSION}",
        f"preset = {_toml_string(options.preset)}",
        "",
        "[generator]",
        'output_dir = "include"',
        'config_dir = "lsh_configs"',
        "",
        f"[devices.{options.device_key}]",
        f"name = {_toml_string(device_name)}",
    ]
    _append_actuators(lines, options, relay_names)
    _append_groups(lines, options, relay_names)
    _append_buttons(lines, options, relay_names, button_names)
    _append_indicators(lines, options, relay_names, indicator_names)
    return "\n".join(lines).rstrip() + "\n"


def write_scaffold(path: Path, options: ScaffoldOptions) -> Path:
    """Write a starter config and its editor schema, returning the TOML path."""
    config_path = path.resolve()
    outputs = [path]
    if options.write_schema:
        outputs.append(default_vscode_schema_path(config_path))
    if not options.force:
        for output in outputs:
            if output.exists() or output.is_symlink():
                fail(f"{output} already exists; pass --force to overwrite it.")
    elif path.exists() or path.is_symlink():
        read_config(path)
    content = render_scaffold(options)
    project = parse_project_table(config_path, tomllib.loads(content))
    if not path.exists() and project.settings.id_lock_file.exists():
        fail("This folder already contains a Core ID lock. Start in a new folder.")
    if options.write_schema:
        validate_output_paths(project, default_vscode_schema_path(config_path))
    config_path.parent.mkdir(parents=True, exist_ok=True)
    write_text(config_path, content)
    if options.write_schema:
        write_schema_for_project(project)
    return config_path


def _validate_options(options: ScaffoldOptions) -> None:
    """Validate scaffold knobs before writing files."""
    if options.preset not in PRESETS:
        choices = ", ".join(sorted(PRESETS))
        fail(f"--preset must be one of: {choices}.")
    _validate_identifier(options.device_key, "--device-key")
    maxi = options.preset.startswith("controllino-maxi/")
    for field_name, value, bank in (
        ("--relays", options.relays, "R"),
        ("--buttons", options.buttons, "A"),
        ("--indicators", options.indicators, "D"),
    ):
        limit = MAXI_PIN_BANKS[bank][1] if maxi else MAX_SCAFFOLD_RESOURCES
        if isinstance(value, bool) or value < 0 or value > limit:
            fail(f"{field_name} must be between 0 and {limit} for {options.preset}.")
    if not options.relays and (options.buttons or options.indicators):
        fail("Starter buttons and indicators require at least one relay.")


def _validate_identifier(value: str, path: str) -> None:
    """Keep generated table keys compatible with C++ object names."""
    if not IDENTIFIER_RE.fullmatch(value):
        fail(f"{path} must be a valid C++ identifier.")


def _append_actuators(
    lines: list[str],
    options: ScaffoldOptions,
    relay_names: list[str],
) -> None:
    """Append relay actuator tables."""
    for index, relay_name in enumerate(relay_names):
        lines.extend(
            [
                "",
                f"[devices.{options.device_key}.actuators.{relay_name}]",
                f"pin = {_toml_string(_relay_pin(options.preset, index))}",
            ]
        )


def _append_groups(
    lines: list[str],
    options: ScaffoldOptions,
    relay_names: list[str],
) -> None:
    """Append a useful room-level group when there is more than one relay."""
    if len(relay_names) < MIN_GROUP_RELAYS:
        return
    lines.extend(
        [
            "",
            f"[devices.{options.device_key}.groups]",
            f"all_relays = {_toml_array(relay_names)}",
        ]
    )


def _append_buttons(
    lines: list[str],
    options: ScaffoldOptions,
    relay_names: list[str],
    button_names: list[str],
) -> None:
    """Append button tables with safe defaults and a group-off example."""
    for index, button_name in enumerate(button_names):
        lines.extend(
            [
                "",
                f"[devices.{options.device_key}.buttons.{button_name}]",
                f"pin = {_toml_string(_button_pin(options.preset, index))}",
            ]
        )
        target = relay_names[index % len(relay_names)]
        lines.append(f"short = {_toml_string(target)}")
        if index == 0 and len(relay_names) > 1:
            lines.append('long = { action = "off", targets = "all_relays" }')


def _append_indicators(
    lines: list[str],
    options: ScaffoldOptions,
    relay_names: list[str],
    indicator_names: list[str],
) -> None:
    """Append indicator tables only when there is a relay state to mirror."""
    for index, indicator_name in enumerate(indicator_names):
        lines.extend(
            [
                "",
                f"[devices.{options.device_key}.indicators.{indicator_name}]",
                f"pin = {_toml_string(_indicator_pin(options.preset, index))}",
            ]
        )
        if index < len(relay_names):
            lines.append(f"when = {_toml_string(relay_names[index])}")
        elif len(relay_names) >= MIN_GROUP_RELAYS:
            lines.append('when = { any = "all_relays" }')
        else:
            lines.append(f"when = {_toml_string(relay_names[0])}")


def _relay_pin(preset: str, index: int) -> str:
    """Return a readable relay pin for the selected board family."""
    if preset.startswith("controllino-"):
        return f"R{index}"
    return str(6 + index)


def _button_pin(preset: str, index: int) -> str:
    """Return a readable input pin for the selected board family."""
    if preset.startswith("controllino-"):
        return f"A{index}"
    return str(2 + index)


def _indicator_pin(preset: str, index: int) -> str:
    """Return a readable indicator pin for the selected board family."""
    if preset.startswith("controllino-"):
        return f"D{index}"
    return str(13 - index)


def _toml_array(values: list[str]) -> str:
    """Render a compact TOML string array."""
    return "[" + ", ".join(_toml_string(value) for value in values) + "]"
