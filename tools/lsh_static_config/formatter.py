"""Canonical TOML formatter for configuration files."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

from .emitter import write_text
from .errors import fail
from .parser import read_config

if TYPE_CHECKING:
    from pathlib import Path

    from .models import TomlTable, TomlValue

CLICK_ACTION_KEYS = {"short", "long", "super_long"}
BUTTON_ACTION_PATH_DEPTH = 4


def format_config_file(path: Path, *, check: bool) -> bool:
    """Format one TOML file, returning true when it was stale."""
    root, existing = read_config(path)
    formatted = render_toml(root, schema_directive=_schema_directive(existing))
    if existing == formatted:
        return False
    if not check:
        write_text(path.resolve(), formatted)
    return True


def render_toml(root: TomlTable, *, schema_directive: str | None = None) -> str:
    """Render a public TOML tree in deterministic table order."""
    lines: list[str] = []
    if schema_directive is not None:
        lines.extend((schema_directive, ""))

    scalar_items = [(key, value) for key, value in root.items() if not _is_table(value)]
    table_items = [(key, value) for key, value in root.items() if _is_table(value)]

    for key, value in scalar_items:
        lines.append(f"{_toml_key(key)} = {_render_value(value)}")
    if scalar_items and table_items:
        lines.append("")
    for index, (key, value) in enumerate(table_items):
        if index > 0:
            lines.append("")
        _render_table(lines, [key], _as_table(value))
    return "\n".join(lines).rstrip() + "\n"


def _schema_directive(existing: str) -> str | None:
    """Preserve Taplo/VS Code schema hints across canonical formatting."""
    for line in existing.splitlines():
        stripped = line.strip()
        if stripped.startswith("#:schema"):
            return stripped
        if stripped and not stripped.startswith("#"):
            return None
    return None


def _render_table(lines: list[str], path: list[str], table: TomlTable) -> None:
    """Render one TOML table and its children."""
    scalar_items: list[tuple[str, TomlValue]] = []
    child_items: list[tuple[str, TomlTable]] = []
    for key, value in table.items():
        # Keep gesture and indicator tables inline without interpreting their data.
        inline = len(path) == BUTTON_ACTION_PATH_DEPTH and (
            (path[-2] == "buttons" and key in CLICK_ACTION_KEYS)
            or (path[-2] == "indicators" and key == "when")
        )
        if _is_table(value) and not inline:
            child_items.append((key, _as_table(value)))
        else:
            scalar_items.append((key, value))

    rendered_header = bool(scalar_items or not child_items)
    if rendered_header:
        lines.append(f"[{'.'.join(_toml_key(part) for part in path)}]")
    for key, value in scalar_items:
        lines.append(f"{_toml_key(key)} = {_render_value(value)}")
    for index, (key, value) in enumerate(child_items):
        if rendered_header or index > 0:
            lines.append("")
        _render_table(lines, [*path, key], value)


def _render_value(value: TomlValue) -> str:
    """Render one TOML scalar or array value."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return _quote(value)
    if isinstance(value, list):
        return "[" + ", ".join(_render_value(item) for item in value) + "]"
    if isinstance(value, dict):
        return _render_inline_table(_as_table(value))
    fail(f"Cannot format TOML value of type {type(value).__name__}.")
    raise AssertionError


def _render_inline_table(table: TomlTable) -> str:
    """Render one compact TOML inline table."""
    items = [
        f"{_toml_key(key)} = {_render_value(value)}" for key, value in table.items()
    ]
    return "{ " + ", ".join(items) + " }"


def _toml_key(value: str) -> str:
    """Quote keys that are not valid TOML bare keys."""
    return value if re.fullmatch(r"[A-Za-z0-9_-]+", value) else _quote(value)


def _quote(value: str) -> str:
    """Return a TOML basic string."""
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def _is_table(value: TomlValue) -> bool:
    """Return true when a parsed TOML value is a table."""
    return isinstance(value, dict)


def _as_table(value: TomlValue) -> TomlTable:
    """Cast parsed TOML dictionaries for type checkers."""
    if not isinstance(value, dict):
        fail("expected a TOML table.")
    return value
