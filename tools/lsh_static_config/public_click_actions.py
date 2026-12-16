"""Resolve human-readable actions once, before the firmware generator sees them."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import values
from .constants import (
    LONG_CLICK_TYPES,
    NETWORK_FALLBACKS,
    SUPER_LONG_CLICK_TYPES,
    UINT16_MAX,
)
from .errors import fail
from .models import ActionStep, ClickAction
from .validation import validate_target_set

if TYPE_CHECKING:
    from .models import TomlTable, TomlValue


@dataclass(frozen=True)
class ActionAliasContext:
    """Names are local to one controller. Groups contain only physical relays."""

    actuator_names: set[str]
    groups: dict[str, list[str]]
    scenes: dict[str, list[ActionStep]]

    def expand(self, raw: TomlValue, path: str) -> list[str]:
        """Resolve local relays and groups in declaration order."""
        targets = []
        for name in target_list(raw, path):
            targets.extend(self.groups.get(name, [name]))
        validate_target_set(targets, self.actuator_names, path)
        return targets


def target_list(raw: TomlValue, path: str) -> list[str]:
    """Accept a single name or a non-empty list. An empty selection never means all."""
    if isinstance(raw, str):
        return [values.expect_string(raw, path)]
    names = values.strings(raw, path)
    if not names:
        fail(f"{path} must contain at least one target.")
    return names


def action_names(
    table: TomlTable, path: str, actuators: set[str]
) -> ActionAliasContext:
    """Resolve and check groups and scenes even when no button uses them yet."""
    aliases = ActionAliasContext(actuators, {}, {})
    for name, raw in values.expect_table(
        table.get("groups", {}), f"{path}.groups"
    ).items():
        source = f"{path}.groups.{name}"
        if name in actuators:
            fail(f"{source} is ambiguous. A relay already uses this name.")
        if not name.strip():
            fail(f"{source} needs a non-empty group name.")
        members = target_list(raw, source)
        validate_target_set(members, actuators, source)
        aliases.groups[name] = members
    for name, raw in values.expect_table(
        table.get("scenes", {}), f"{path}.scenes"
    ).items():
        source = f"{path}.scenes.{name}"
        if not name.strip():
            fail(f"{source} needs a non-empty scene name.")
        aliases.scenes[name] = _scene(values.expect_table(raw, source), source, aliases)
    return aliases


def _scene(
    table: TomlTable, path: str, aliases: ActionAliasContext
) -> list[ActionStep]:
    """Turn outputs off before switching others on, independent of TOML key order."""
    values.reject_unknown(table, {"off", "on", "toggle"}, path)
    assigned: dict[str, str] = {}
    steps: list[ActionStep] = []
    for key in ("off", "on", "toggle"):
        if key not in table:
            continue
        targets = aliases.expand(table[key], f"{path}.{key}")
        for target in targets:
            if target in assigned:
                fail(
                    f"{path} assigns actuator {target!r} to both "
                    f"{assigned[target]} and {key}."
                )
            assigned[target] = key
        steps.append(ActionStep(operation=key.upper(), targets=targets))
    if not steps:
        fail(f"{path} must contain at least one of off/on/toggle.")
    return steps


def _action_table(
    raw: TomlValue, kind: str, path: str, aliases: ActionAliasContext
) -> TomlTable:
    """Expand a compact assignment without interpreting a relay name as a command."""
    if raw is True:
        fail(f"{path}=true is ambiguous. Set a target, a scene or an explicit action.")
    if isinstance(raw, (str, list)):
        table: TomlTable = {"targets": raw}
        if kind == "super_long" and raw == "all_off":
            if raw in aliases.actuator_names or raw in aliases.groups:
                fail(f"{path} is ambiguous. Specify targets or action.")
            table = {"action": "all_off"}
    else:
        table = values.expect_table(raw, path)
    fields = {"targets", "scene"}
    if kind != "short":
        fields.update({"network", "fallback", "action", "after"})
    values.reject_unknown(table, fields, path)
    return table


def parse_click_action(
    raw: TomlValue,
    button: str,
    kind: str,
    aliases: ActionAliasContext,
    default_ms: int | None = None,
) -> ClickAction:
    """Short and timed actions use the same local names and scene rules."""
    path = f"{button}.{kind}"
    if raw is None or raw is False:
        return ClickAction()
    table = _action_table(raw, kind, path, aliases)
    result = ClickAction(enabled=True, time_ms=default_ms)
    if "after" in table:
        result.time_ms = values.parse_duration_ms(
            table["after"], f"{path}.after", maximum=UINT16_MAX
        )
    if "scene" in table:
        if "targets" in table or "action" in table:
            fail(f"{path}.scene cannot be combined with targets or action.")
        name = values.expect_string(table["scene"], f"{path}.scene")
        if name not in aliases.scenes:
            fail(f"{path}.scene references unknown scene {name!r}.")
        result.steps = aliases.scenes[name]
    elif "targets" in table:
        result.targets = aliases.expand(table["targets"], f"{path}.targets")

    if kind == "short":
        if not result.targets and not result.steps:
            fail(f"{path} needs targets or a scene.")
        return result

    _timed_action(result, table, path, kind)
    return result


def _timed_action(action: ClickAction, table: TomlTable, path: str, kind: str) -> None:
    """Require explicit whole-house actions, including when a network call times out."""
    network = values.get_bool(table, "network", path)
    if "fallback" in table and not network:
        fail(f"{path}.fallback requires network=true.")
    fallback = values.get_string(table, "fallback", path, "local")
    if fallback not in NETWORK_FALLBACKS:
        fail(f"{path}.fallback must be local or do_nothing.")
    action.network = network
    action.fallback = NETWORK_FALLBACKS[fallback]
    if fallback == "do_nothing":
        if action.targets or action.steps or "action" in table:
            fail(f"{path} has an unused local action. Use local fallback.")
        return
    if action.steps:
        return
    operations = LONG_CLICK_TYPES if kind == "long" else SUPER_LONG_CLICK_TYPES
    operation = values.get_string(
        table, "action", path, "toggle" if kind == "long" else "off"
    )
    if operation not in operations:
        fail(f"{path}.action must be one of {', '.join(operations)}.")
    if operation == "all_off" and action.targets:
        fail(f'{path}.action="all_off" cannot also list targets.')
    if operation != "all_off" and not action.targets:
        fail(
            f"{path} needs at least one target. "
            'For a network-only action use network=true and fallback="do_nothing".'
        )
    action.click_type = operations[operation]
