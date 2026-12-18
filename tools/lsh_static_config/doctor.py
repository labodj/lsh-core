"""Advisory checks for public `lsh_devices.toml` profiles."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .constants import DEFAULT_LONG_CLICK_MS, DEFAULT_SUPER_LONG_CLICK_MS
from .platformio import merged_defines
from .presets import MAXI_PIN_BANKS
from .public_click_actions import target_list
from .values import expect_table, format_duration

if TYPE_CHECKING:
    from .models import (
        ActionStep,
        ActuatorConfig,
        ClickableConfig,
        ClickAction,
        DeviceConfig,
        ProjectConfig,
        TomlTable,
    )

MIN_RECOMMENDED_CLICK_THRESHOLD_GAP_MS = 250


@dataclass(frozen=True)
class Diagnostic:
    """One non-fatal configuration finding."""

    level: str
    path: str
    message: str


def diagnose_project(project: ProjectConfig) -> list[Diagnostic]:
    """Return non-fatal adoption and maintainability findings."""
    diagnostics: list[Diagnostic] = []
    _diagnose_lockfile(project, diagnostics)
    for device in project.devices.values():
        _diagnose_fast_io(project, device, diagnostics)
        _diagnose_clicks(device, diagnostics)
    return diagnostics


def render_diagnostics(diagnostics: list[Diagnostic]) -> str:
    """Render diagnostics in a stable, CLI-friendly format."""
    if not diagnostics:
        return "No doctor findings.\n"
    return "".join(
        f"{diagnostic.level}: {diagnostic.path}: {diagnostic.message}\n"
        for diagnostic in diagnostics
    )


def _describe(
    outputs: dict[str, str], targets: list[str], steps: list[ActionStep]
) -> str:
    if steps:
        return " then ".join(
            f"{s.operation.lower()} " + ", ".join(outputs[t] for t in s.targets)
            for s in steps
        )
    return ", ".join(outputs[t] for t in targets) or "do nothing"


def _timed_action(
    outputs: dict[str, str], unprotected: set[str], label: str, click: ClickAction
) -> str:
    targets = click.targets
    if label == "super_long" and not click.steps:
        candidates = outputs if click.click_type == "ALL_OFF" else targets
        targets = [name for name in candidates if name in unprotected]
    local = _describe(outputs, targets, click.steps)
    if targets and not click.steps:
        if click.click_type == "ALL_OFF":
            local = f"off all unprotected outputs, currently {local}"
        elif label == "super_long":
            local = f"off {local}"
        elif click.click_type != "NORMAL":
            local = f"{click.click_type.removesuffix('_ONLY').lower()} {local}"
        elif len(targets) == 1:
            local = f"toggle {local}"
        else:
            local = f"switch together {local} (ON below half, OFF on ties or above)"
    if click.network:
        fallback = local if click.fallback == "LOCAL_FALLBACK" else "do nothing"
        return f"network, fallback: {fallback}"
    return f"{local} [local]"


def _pin_label(pin: str) -> str:
    """Use board labels for numbered terminals. Preserve arbitrary C++ expressions."""
    label = pin.removeprefix("CONTROLLINO_")
    bank = label.rstrip("0123456789")
    return label if bank in MAXI_PIN_BANKS and label != bank else pin


def _relay_settings(relay: ActuatorConfig) -> str:
    settings = [f"id={relay.actuator_id}"]
    if relay.protected:
        settings.append("protected")
    if relay.default_state:
        settings.append("default=on")
    if relay.auto_off_ms:
        settings.append(f"auto_off={format_duration(relay.auto_off_ms)}")
    if relay.pulse_ms:
        settings.append(f"pulse={format_duration(relay.pulse_ms)}")
    if relay.interlock_targets:
        settings.append(f"interlock={','.join(relay.interlock_targets)}")
    return ", ".join(settings)


def _source_name(raw: object, groups: TomlTable) -> str:
    """Different groups can contain the same relays. Keep the written name."""
    if isinstance(raw, dict):
        if "scene" in raw:
            return f" (scene {raw['scene']})"
        raw = raw.get("targets")
    names = raw if isinstance(raw, list) else [raw]
    used = [name for name in names if isinstance(name, str) and name in groups]
    return f" (group {', '.join(used)})" if used else ""


def _threshold(label: str, click: ClickAction, raw: object, timing: TomlTable) -> str:
    field = f"{label}_click"
    if click.time_ms is None:
        ms = DEFAULT_LONG_CLICK_MS if label == "long" else DEFAULT_SUPER_LONG_CLICK_MS
        return f"after={format_duration(ms)} (default)"
    if isinstance(raw, dict) and "after" in raw:
        origin = "button override"
    else:
        scope = "device" if field in timing else "global"
        origin = f"{scope} timing.{field}"
    return f"after={format_duration(click.time_ms)} ({origin})"


def _explain_button(
    button: ClickableConfig,
    outputs: dict[str, str],
    unprotected: set[str],
    groups: TomlTable,
    device: DeviceConfig,
) -> list[str]:
    buttons = expect_table(device.source.get("buttons", {}), "buttons")
    timing = expect_table(device.source.get("timing", {}), "timing")
    source = expect_table(buttons.get(button.name, {}), button.name)
    lines = [f"- {button.name} ({_pin_label(button.pin)}) id={button.clickable_id}"]
    if button.short_enabled:
        local = _describe(outputs, button.short_targets, button.short_steps)
        if not button.short_steps:
            local = f"toggle each {local}"
        edge = "on press"
        if button.long.enabled or button.super_long.enabled:
            edge = "on release if no timed action fired"
        lines.append(
            f"  short={local}{_source_name(source.get('short'), groups)}"
            f" [local, {edge}]"
        )
    for label, click in (("long", button.long), ("super_long", button.super_long)):
        if click.enabled:
            raw = source.get(label)
            description = _timed_action(outputs, unprotected, label, click)
            lines.append(
                f"  {label}={description}{_source_name(raw, groups)} "
                f"{_threshold(label, click, raw, timing)}"
            )
    if button.long.enabled and button.super_long.enabled:
        lines.append("  A held press can trigger both long and super_long, in order.")
    return lines


def render_wiring(device: DeviceConfig) -> str:
    """Use the same resolved groups, scenes and protection flags as the emitter."""
    outputs = {a.name: f"{a.name} ({_pin_label(a.pin)})" for a in device.actuators}
    unprotected = {a.name for a in device.actuators if not a.protected}
    groups = expect_table(device.source.get("groups", {}), "groups")
    title = device.key
    if device.device_name != device.key:
        title += f" ({device.device_name})"
    lines = [title]
    for name, members in groups.items():
        lines.append(f"- group {name} = {', '.join(target_list(members, name))}")
    for button in device.clickables:
        lines.extend(_explain_button(button, outputs, unprotected, groups, device))
    lines.extend(
        f"- actuator {outputs[relay.name]} [{_relay_settings(relay)}]"
        for relay in device.actuators
    )
    indicators = expect_table(device.source.get("indicators", {}), "indicators")
    for item in device.indicators:
        raw = expect_table(indicators.get(item.name, {}), item.name).get("when")
        # The mode table contains one key. Only label groups actually referenced.
        targets = next(iter(raw.values())) if isinstance(raw, dict) else raw
        lines.append(
            f"- indicator {item.name} ({_pin_label(item.pin)}) when "
            f"{item.mode.lower()}({', '.join(item.targets)})"
            f"{_source_name(targets, groups)}"
        )
    return "\n".join(lines) + "\n"


def _diagnose_lockfile(
    project: ProjectConfig,
    diagnostics: list[Diagnostic],
) -> None:
    """Warn when a profile relies on automatic IDs."""
    if not project.auto_id_paths:
        return
    if not project.settings.id_lock_file.exists():
        diagnostics.append(
            Diagnostic(
                "warning",
                str(project.settings.id_lock_file),
                "Some automatic IDs are used. Generate this lockfile and keep it "
                "with the wiring file to preserve public IDs.",
            )
        )
    diagnostics.extend(
        Diagnostic(
            "info",
            path,
            f"ID is managed by {project.settings.id_lock_file.name}.",
        )
        for path in project.auto_id_paths
    )


def _diagnose_fast_io(
    project: ProjectConfig,
    device: DeviceConfig,
    diagnostics: list[Diagnostic],
) -> None:
    """Warn when a Controllino profile disables fast I/O."""
    if "controllino" not in device.hardware_include.lower():
        return
    define_map = {
        define.name: define.value for define in merged_defines(project, device)
    }
    for define_name, resource_name in (
        ("CONFIG_USE_FAST_CLICKABLES", "buttons"),
        ("CONFIG_USE_FAST_ACTUATORS", "actuators"),
        ("CONFIG_USE_FAST_INDICATORS", "indicators"),
    ):
        if define_name not in define_map:
            diagnostics.append(
                Diagnostic(
                    "warning",
                    f"devices.{device.key}.features",
                    f"Controllino profile has fast I/O disabled for {resource_name}.",
                )
            )


def _diagnose_clicks(device: DeviceConfig, diagnostics: list[Diagnostic]) -> None:
    """Warn about network-click and threshold choices worth reviewing."""
    for clickable in device.clickables:
        _diagnose_network_click(device, clickable, diagnostics)
        _diagnose_threshold_gap(device, clickable, diagnostics)


def _diagnose_network_click(
    device: DeviceConfig,
    clickable: ClickableConfig,
    diagnostics: list[Diagnostic],
) -> None:
    """Warn when a network click deliberately has no local fallback."""
    for action_name, action in (
        ("long", clickable.long),
        ("super_long", clickable.super_long),
    ):
        if action.network and action.fallback == "DO_NOTHING":
            diagnostics.append(
                Diagnostic(
                    "info",
                    f"devices.{device.key}.buttons.{clickable.name}.{action_name}",
                    "network action has fallback = do_nothing; verify the "
                    "button may legitimately do nothing when offline.",
                )
            )


def _diagnose_threshold_gap(
    device: DeviceConfig,
    clickable: ClickableConfig,
    diagnostics: list[Diagnostic],
) -> None:
    """Warn when long and super-long thresholds are close but still valid."""
    if not (clickable.long.enabled and clickable.super_long.enabled):
        return
    long_ms = clickable.long.time_ms or DEFAULT_LONG_CLICK_MS
    super_long_ms = clickable.super_long.time_ms or DEFAULT_SUPER_LONG_CLICK_MS
    gap_ms = super_long_ms - long_ms
    if gap_ms < MIN_RECOMMENDED_CLICK_THRESHOLD_GAP_MS:
        diagnostics.append(
            Diagnostic(
                "info",
                f"devices.{device.key}.buttons.{clickable.name}.super_long",
                f"super-long threshold is only {gap_ms} ms after long-click; "
                "verify the UX intentionally feels that tight.",
            )
        )
