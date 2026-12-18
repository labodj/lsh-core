"""Translate named device resources to their typed firmware model."""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import values
from .constants import INDICATOR_MODES, MAX_AUTO_OFF_MS, UINT8_MAX, UINT16_MAX
from .errors import fail
from .models import ActuatorConfig, ClickableConfig, IndicatorConfig
from .presets import MAXI_PIN_BANKS
from .public_click_actions import action_names, parse_click_action, target_list
from .validation import validate_target_set

if TYPE_CHECKING:
    from collections.abc import Iterator

    from .models import TomlTable
    from .public_schema import TimingDefaults

CONTROLLINO_PIN_PREFIXES = tuple(sorted(MAXI_PIN_BANKS, key=len, reverse=True))
MIN_INTERLOCK_GROUP_ACTUATORS = 2


def read_resources(
    table: TomlTable, path: str, timing: TimingDefaults, *, pin_aliases: bool
) -> tuple[list[ActuatorConfig], list[ClickableConfig], list[IndicatorConfig]]:
    """Resolve relays first so buttons and indicators can reference them by name."""
    actuators = parse_actuators(table, path, pin_aliases=pin_aliases)
    names = {a.name for a in actuators}
    _apply_interlocks(table, path, actuators, names)
    aliases = action_names(table, path, names)
    buttons = []
    for name, item, source in _resources(table, path, "buttons"):
        values.reject_unknown(
            item, {"id", "pin", "short", "long", "super_long"}, source
        )
        short = parse_click_action(item.get("short"), source, "short", aliases)
        buttons.append(
            ClickableConfig(
                name=name,
                clickable_id=values.expect_int(
                    item.get("id"), f"{source}.id", 1, UINT8_MAX
                ),
                pin=_pin(item, source, pin_aliases=pin_aliases),
                short_enabled=short.enabled,
                short_targets=short.targets,
                short_steps=short.steps,
                long=parse_click_action(
                    item.get("long"), source, "long", aliases, timing.long_click_ms
                ),
                super_long=parse_click_action(
                    item.get("super_long"),
                    source,
                    "super_long",
                    aliases,
                    timing.super_long_click_ms,
                ),
            )
        )
    indicators = []
    for name, item, source in _resources(table, path, "indicators"):
        values.reject_unknown(item, {"pin", "when"}, source)
        when = item.get("when")
        if when is None:
            fail(f"{source}.when is required.")
        mode = "any"
        if isinstance(when, dict):
            if len(when) != 1 or not INDICATOR_MODES.keys() >= when.keys():
                fail(f"{source}.when must contain exactly one of any, all, majority.")
            mode, when = next(iter(when.items()))
        indicators.append(
            IndicatorConfig(
                name=name,
                pin=_pin(item, source, pin_aliases=pin_aliases),
                targets=aliases.expand(when, f"{source}.when"),
                mode=INDICATOR_MODES[mode],
            )
        )
    return actuators, buttons, indicators


def _resources(
    table: TomlTable, path: str, kind: str
) -> Iterator[tuple[str, TomlTable, str]]:
    """Keep resource names in errors even after the firmware uses numeric indexes."""
    for name, raw in values.expect_table(table.get(kind, {}), f"{path}.{kind}").items():
        source = f"{path}.{kind}.{name}"
        yield (
            values.validate_identifier(name, source),
            values.expect_table(raw, source),
            source,
        )


def parse_actuators(
    table: TomlTable, path: str, *, pin_aliases: bool
) -> list[ActuatorConfig]:
    """Read the public relay settings and validate duration widths."""
    result = []
    for name, item, source in _resources(table, path, "actuators"):
        values.reject_unknown(
            item,
            {
                "id",
                "pin",
                "default",
                "protected",
                "auto_off",
                "pulse",
                "interlock",
                "directed_interlock",
            },
            source,
        )
        relay = ActuatorConfig(
            name=name,
            actuator_id=values.expect_int(item.get("id"), f"{source}.id", 1, UINT8_MAX),
            pin=_pin(item, source, pin_aliases=pin_aliases),
            default_state=values.get_bool(item, "default", source),
            protected=values.get_bool(item, "protected", source),
            directed_interlock=values.get_bool(item, "directed_interlock", source),
        )
        if "auto_off" in item:
            relay.auto_off_ms = values.parse_duration_ms(
                item["auto_off"], f"{source}.auto_off", maximum=MAX_AUTO_OFF_MS
            )
        if "pulse" in item:
            relay.pulse_ms = values.parse_duration_ms(
                item["pulse"], f"{source}.pulse", maximum=UINT16_MAX
            )
        if "interlock" in item:
            relay.interlock_targets = target_list(
                item["interlock"], f"{source}.interlock"
            )
        result.append(relay)
    return result


def _apply_interlocks(
    table: TomlTable, path: str, actuators: list[ActuatorConfig], names: set[str]
) -> None:
    """Add every group peer once, after any explicit interlocks."""
    peers = {a.name: a.interlock_targets for a in actuators}
    for key, raw in values.expect_table(
        table.get("interlocks", {}), f"{path}.interlocks"
    ).items():
        source = f"{path}.interlocks.{key}"
        item = values.expect_table(raw, source)
        values.reject_unknown(item, {"actuators"}, source)
        group = target_list(item.get("actuators"), f"{source}.actuators")
        if len(group) < MIN_INTERLOCK_GROUP_ACTUATORS:
            fail(f"{source}.actuators must contain at least two actuators.")
        validate_target_set(group, names, f"{source}.actuators")
        for name in group:
            peers[name].extend(t for t in group if t != name and t not in peers[name])


def _pin(item: TomlTable, source: str, *, pin_aliases: bool) -> str:
    """Validate the pin after prefix removal or alias expansion."""
    path = f"{source}.pin"
    raw = values.expect_string(item.get("pin"), path)
    return values.validate_cpp_expr(
        _normalize_pin(raw, controllino_aliases=pin_aliases), path
    )


def _normalize_pin(value: str, *, controllino_aliases: bool) -> str:
    """Expand public Controllino pin aliases while preserving raw C++ pins."""
    if value.startswith("raw:"):
        return value.removeprefix("raw:")
    if not controllino_aliases:
        return value
    upper = value.upper()
    for prefix in CONTROLLINO_PIN_PREFIXES:
        suffix = upper.removeprefix(prefix)
        if suffix != upper and suffix.isdigit():
            return f"CONTROLLINO_{prefix}{suffix}"
    return value
