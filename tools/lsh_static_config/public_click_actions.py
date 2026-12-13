"""Translate public click action names to controller semantics."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .errors import fail

if TYPE_CHECKING:
    from .models import TomlValue

LONG_ACTION_MAP = {
    "toggle": "normal",
    "on": "on_only",
    "off": "off_only",
}

SUPER_LONG_ACTION_MAP = {
    "all_off": "normal",
    "off": "selective",
}


def normalize_string_action(raw: str, action_name: str) -> TomlValue:
    """Normalize compact string click actions."""
    value = raw.lower()
    if action_name == "super_long":
        if value in SUPER_LONG_ACTION_MAP:
            return {"type": SUPER_LONG_ACTION_MAP[value]}
        if value in {"none", "disabled"}:
            return {"enabled": False}
    return [raw]


def click_type_from_action(
    action: str,
    path: str,
    action_name: str,
    *,
    has_targets: bool,
) -> str:
    """Map public action names onto the internal click type vocabulary."""
    if action_name == "long":
        if action not in LONG_ACTION_MAP:
            choices = ", ".join(sorted(LONG_ACTION_MAP))
            fail(f"{path}.action must be one of: {choices}.")
        return LONG_ACTION_MAP[action]
    if action not in SUPER_LONG_ACTION_MAP:
        choices = ", ".join(sorted(SUPER_LONG_ACTION_MAP))
        fail(f"{path}.action must be one of: {choices}.")
    click_type = SUPER_LONG_ACTION_MAP[action]
    if click_type == "normal" and has_targets:
        fail(f'{path}.action="{action}" cannot also list targets.')
    return click_type
