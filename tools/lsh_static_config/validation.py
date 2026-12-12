"""Cross-resource validation for normalized static TOML profiles."""

from __future__ import annotations

import re
from contextlib import suppress
from typing import TYPE_CHECKING, TypeVar

from .constants import (
    DEFAULT_LONG_CLICK_MS,
    DEFAULT_SUPER_LONG_CLICK_MS,
    UINT8_MAX,
    UINT16_MAX,
)
from .cpp import header_guard
from .errors import fail
from .metrics import count_active_network_clicks

if TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Iterable, Sequence
    from pathlib import Path

    from .models import ActionStep, ClickableConfig, DeviceConfig, ProjectConfig

TConfig = TypeVar("TConfig")
GENERATED_TOP_LEVEL_HEADER_COUNT = 2
MQTT_DEVICE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def validate_unique(
    values: Iterable[TConfig],
    field_name: str,
    path: str,
    value_of: Callable[[TConfig], Hashable],
) -> None:
    """Reject duplicate values while preserving source indexes in the error."""
    seen: dict[Hashable, int] = {}
    for index, item in enumerate(values):
        value = value_of(item)
        if value in seen:
            fail(
                f"{path}[{index}].{field_name} duplicates "
                f"{path}[{seen[value]}].{field_name}: {value!r}."
            )
        seen[value] = index


def _validate_resource_count(count: int, path: str) -> None:
    """Keep every generated index representable as a uint8_t."""
    if count > UINT8_MAX:
        fail(f"{path} cannot contain more than {UINT8_MAX} entries.")


def _validate_resource_counts(device: DeviceConfig) -> None:
    """Validate generated array/index limits for one device."""
    _validate_resource_count(
        count_active_network_clicks(device), f"devices.{device.key}.network_click_slots"
    )
    _validate_resource_count(
        len(device.actuators),
        f"devices.{device.key}.actuators",
    )
    _validate_resource_count(
        len(device.clickables),
        f"devices.{device.key}.clickables",
    )
    _validate_resource_count(
        len(device.indicators),
        f"devices.{device.key}.indicators",
    )


def _validate_unique_fields(device: DeviceConfig) -> None:
    """Validate wire IDs and names inside each resource family."""
    validate_unique(
        device.actuators,
        "name",
        f"devices.{device.key}.actuators",
        lambda actuator: actuator.name,
    )
    validate_unique(
        device.actuators,
        "actuator_id",
        f"devices.{device.key}.actuators",
        lambda actuator: actuator.actuator_id,
    )
    validate_unique(
        device.clickables,
        "name",
        f"devices.{device.key}.clickables",
        lambda clickable: clickable.name,
    )
    validate_unique(
        device.clickables,
        "clickable_id",
        f"devices.{device.key}.clickables",
        lambda clickable: clickable.clickable_id,
    )
    validate_unique(
        device.indicators,
        "name",
        f"devices.{device.key}.indicators",
        lambda indicator: indicator.name,
    )


def _validate_unique_pins(device: DeviceConfig, *, maxi: bool) -> None:
    """Reject two generated peripherals that would reconfigure the same pin."""
    maxi_pins = (
        {
            **{
                f"CONTROLLINO_{prefix}{i}": str(base + i)
                for prefix, base, count in (
                    ("R", 22, 10),
                    ("D", 2, 12),
                    ("A", 54, 10),
                    ("IN", 18, 2),
                )
                for i in range(count)
            },
            "CONTROLLINO_MINUS": "14",
            "CONTROLLINO_PLUS": "15",
        }
        if maxi
        else {}
    )
    owners: dict[str, str] = {}
    resources = (
        (
            "actuators",
            ((actuator.name, actuator.pin) for actuator in device.actuators),
        ),
        (
            "clickables",
            ((clickable.name, clickable.pin) for clickable in device.clickables),
        ),
        (
            "indicators",
            ((indicator.name, indicator.pin) for indicator in device.indicators),
        ),
    )
    for group_name, entries in resources:
        for resource_name, pin in entries:
            path = f"devices.{device.key}.{group_name}.{resource_name}.pin"
            key = maxi_pins.get(pin, pin)
            with suppress(ValueError):
                key = str(int(key, 8 if key.startswith("0") and key.isdigit() else 0))
            previous_owner = owners.get(key)
            if previous_owner is not None:
                fail(f"{path} duplicates {previous_owner}: {pin!r}.")
            owners[key] = path


def validate_target_set(targets: Sequence[str], allowed: set[str], path: str) -> None:
    """Validate target names and reject duplicate actuator links."""
    seen: set[str] = set()
    for target in targets:
        if target not in allowed:
            fail(f"{path} references unknown actuator {target!r}.")
        if target in seen:
            fail(f"{path} references actuator {target!r} more than once.")
        seen.add(target)


def validate_action_steps(
    steps: Sequence[ActionStep],
    allowed: set[str],
    path: str,
) -> None:
    """Validate every target inside deterministic generated action steps."""
    for step_index, step in enumerate(steps):
        validate_target_set(
            step.targets,
            allowed,
            f"{path}.steps[{step_index}].targets",
        )


def _validate_actuator_options(device: DeviceConfig) -> None:
    """Validate advanced actuator features after all actuator names are known."""
    actuator_names = {actuator.name for actuator in device.actuators}
    actuators_by_name = {actuator.name: actuator for actuator in device.actuators}
    for actuator in device.actuators:
        if actuator.pulse_ms is not None and actuator.default_state:
            fail(
                f"devices.{device.key}.actuators.{actuator.name} cannot combine "
                "pulse with default=true; pulse outputs must boot OFF."
            )
        if actuator.pulse_ms is not None and actuator.auto_off_ms is not None:
            fail(
                f"devices.{device.key}.actuators.{actuator.name} cannot combine "
                "pulse with auto_off; use pulse for momentary outputs or "
                "auto_off for latched outputs with a guard timer."
            )
        validate_target_set(
            actuator.interlock_targets,
            actuator_names,
            f"devices.{device.key}.actuators.{actuator.name}.interlock",
        )
        if actuator.name in actuator.interlock_targets:
            fail(
                f"devices.{device.key}.actuators.{actuator.name}.interlock "
                "cannot include the actuator itself."
            )
        if actuator.directed_interlock and not actuator.interlock_targets:
            fail(
                f"devices.{device.key}.actuators.{actuator.name}.directed_interlock "
                "requires at least one interlock target."
            )
        for target in actuator.interlock_targets:
            target_actuator = actuators_by_name[target]
            if actuator.default_state and target_actuator.default_state:
                fail(
                    f"devices.{device.key}.actuators.{actuator.name} and "
                    f"{target!r} are interlocked and cannot both use default=true."
                )
            if (
                not actuator.directed_interlock
                and actuator.name not in target_actuator.interlock_targets
            ):
                fail(
                    f"devices.{device.key}.actuators.{actuator.name}.interlock "
                    f"targets {target!r}, but {target!r} does not target "
                    f"{actuator.name!r}; use [devices.{device.key}.interlocks] "
                    "for reciprocal groups or set directed_interlock = true."
                )


def _check_indirect_off(
    device: DeviceConfig,
    clickable: ClickableConfig,
    step: ActionStep,
    indirect_off: dict[str, set[str]],
) -> None:
    for target in step.targets:
        if indirect_off[target]:
            protected = sorted(indirect_off[target])
            fail(
                f"devices.{device.key}.clickables.{clickable.name}.super_long "
                f"scene may switch off protected {protected} through "
                f"the interlock of {target!r}."
            )


def _validate_clickable_targets(device: DeviceConfig) -> None:
    """Validate clickable local links and ensure every clickable can fire."""
    actuator_names = {actuator.name for actuator in device.actuators}
    protected_actuator_names = {
        actuator.name for actuator in device.actuators if actuator.protected
    }
    # Turning a relay on can switch another one off through its interlock.
    indirect_off = {
        actuator.name: protected_actuator_names.intersection(actuator.interlock_targets)
        for actuator in device.actuators
    }
    for clickable in device.clickables:
        validate_target_set(
            clickable.short_targets,
            actuator_names,
            f"devices.{device.key}.clickables.{clickable.name}.short",
        )
        validate_action_steps(
            clickable.short_steps,
            actuator_names,
            f"devices.{device.key}.clickables.{clickable.name}.short",
        )
        validate_target_set(
            clickable.long.targets,
            actuator_names,
            f"devices.{device.key}.clickables.{clickable.name}.long",
        )
        validate_action_steps(
            clickable.long.steps,
            actuator_names,
            f"devices.{device.key}.clickables.{clickable.name}.long",
        )
        validate_target_set(
            clickable.super_long.targets,
            actuator_names,
            f"devices.{device.key}.clickables.{clickable.name}.super_long",
        )
        validate_action_steps(
            clickable.super_long.steps,
            actuator_names,
            f"devices.{device.key}.clickables.{clickable.name}.super_long",
        )
        if clickable.super_long.click_type == "SELECTIVE":
            for target in clickable.super_long.targets:
                if target in protected_actuator_names:
                    fail(
                        f"devices.{device.key}.clickables.{clickable.name}"
                        ".super_long targets protected actuator "
                        f"{target!r}; protected actuators cannot be switched "
                        "off by super-long actions."
                    )
        for step in clickable.super_long.steps:
            if step.operation != "ON" and protected_actuator_names.intersection(
                step.targets
            ):
                fail(
                    f"devices.{device.key}.clickables.{clickable.name}.super_long "
                    "scene may switch off a protected actuator."
                )
            if step.operation in {"ON", "TOGGLE"}:
                _check_indirect_off(device, clickable, step, indirect_off)
        _validate_click_timing(device, clickable)
        if (
            not _has_effective_short_action(clickable)
            and not _has_effective_long_action(clickable)
            and not _has_effective_super_long_action(device, clickable)
        ):
            fail(
                f"devices.{device.key}.clickables.{clickable.name} has no "
                "effective click action."
            )


def _validate_indicator_targets(device: DeviceConfig) -> None:
    """Validate indicator links and reject inert indicators."""
    actuator_names = {actuator.name for actuator in device.actuators}
    for indicator in device.indicators:
        validate_target_set(
            indicator.targets,
            actuator_names,
            f"devices.{device.key}.indicators.{indicator.name}.actuators",
        )
        if not indicator.targets:
            fail(
                f"devices.{device.key}.indicators.{indicator.name} must "
                "reference at least one actuator."
            )


def validate_device(device: DeviceConfig, *, maxi: bool = False) -> None:
    """Validate cross-resource references and static resource limits."""
    _validate_resource_counts(device)
    _validate_unique_fields(device)
    _validate_unique_pins(device, maxi=maxi)
    _validate_actuator_options(device)
    _validate_clickable_targets(device)
    _validate_indicator_targets(device)


def validate_output_paths(
    project: ProjectConfig, schema_path: Path | None = None
) -> None:
    """Check all destinations before any write, including aliases to existing files."""
    settings = project.settings
    root = project.source_path.parent
    header_names = [settings.user_config_header, settings.static_config_router_header]
    for device in project.devices.values():
        header_names.extend((device.config_include, device.static_config_include))
    paths = [project.source_path.resolve(), settings.id_lock_file.resolve()]
    output_dir = settings.output_dir.resolve()
    if not settings.id_lock_file.resolve().is_relative_to(
        root
    ) or not output_dir.is_relative_to(root):
        fail("Generated output must stay inside the TOML directory.")
    for name in header_names:
        header = (settings.output_dir / name).resolve()
        if not header.is_relative_to(output_dir):
            fail(f"Generated header {name} escapes the output directory.")
        paths.append(header)
    if schema_path is not None:
        paths.append(schema_path.resolve())
    _check_distinct_files(paths)


def _check_distinct_files(paths: list[Path]) -> None:
    """Reject aliases and file/directory conflicts across the complete output set."""
    seen: set[Path] = set()
    inodes: set[tuple[int, int]] = set()
    for path in paths:
        if path in seen:
            fail(f"Generated path collides with another project file: {path}.")
        seen.add(path)
        if path.exists():
            if not path.is_file():
                fail(f"Expected a file at {path}.")
            stat = path.stat()
            identity = (stat.st_dev, stat.st_ino)
            if identity in inodes:
                fail(f"Generated path {path} aliases another project file.")
            inodes.add(identity)
    for parent in {parent for path in paths for parent in path.parents}:
        if parent in seen or (parent.exists() and not parent.is_dir()):
            fail(f"Parent directory {parent} collides with a file.")


def validate_project(project: ProjectConfig) -> None:
    """Validate cross-device generated paths and macro selectors."""
    guards: dict[str, str] = {}
    for include in (
        project.settings.user_config_header,
        project.settings.static_config_router_header,
    ):
        if not include.endswith((".h", ".hpp")):
            fail(f"Generated header {include!r} must end in .h or .hpp.")
    guards[header_guard(project.settings.user_config_header)] = (
        project.settings.user_config_header
    )
    header_names = {
        project.settings.user_config_header,
        project.settings.static_config_router_header,
    }
    if len(header_names) != GENERATED_TOP_LEVEL_HEADER_COUNT:
        fail(
            "generator.user_config_header and "
            "generator.static_config_router_header must be different."
        )

    build_macros: dict[str, str] = {}
    generated_headers: dict[str, str] = {
        project.settings.user_config_header: "generator.user_config_header",
    }
    generated_headers[project.settings.static_config_router_header] = (
        "generator.static_config_router_header"
    )
    for device in project.devices.values():
        _validate_device_name(device)
        _validate_pulse_debounce(project, device)
        _validate_connection_timeout(project, device)
        previous_macro = build_macros.get(device.build_macro)
        if previous_macro is not None:
            fail(
                f"devices.{device.key}.build_macro duplicates "
                f"devices.{previous_macro}.build_macro: {device.build_macro}."
            )
        build_macros[device.build_macro] = device.key

        for field_name, include_path in (
            ("config_include", device.config_include),
            ("static_config_include", device.static_config_include),
        ):
            previous_owner = generated_headers.get(include_path)
            if previous_owner is not None:
                fail(
                    f"devices.{device.key}.{field_name} collides with "
                    f"{previous_owner}: {include_path}."
                )
            generated_headers[include_path] = f"devices.{device.key}.{field_name}"
            suffixes = (
                ("_RESOURCE", "_IMPLEMENTATION")
                if field_name == "static_config_include"
                else ("",)
            )
            for suffix in suffixes:
                guard = header_guard(include_path + suffix)
                if guard in guards:
                    fail(
                        f"Include guard {guard} for {include_path} "
                        f"collides with {guards[guard]}."
                    )
                guards[guard] = include_path
    validate_output_paths(project)


def _validate_pulse_debounce(project: ProjectConfig, device: DeviceConfig) -> None:
    """Check known timing values before generating the C++ static assertion."""
    key = "CONFIG_ACTUATOR_DEBOUNCE_TIME_MS"
    flags = [*project.common_raw_build_flags, *device.raw_build_flags]
    if any(key in flag for flag in flags):
        return  # The compiler resolves raw overrides and expressions.
    debounce = (project.common_defines | device.defines).get(key, 100)
    if type(debounce) is not int:
        return
    for actuator in device.actuators:
        if actuator.pulse_ms is not None and actuator.pulse_ms < debounce:
            fail(
                f"devices.{device.key}.actuators.{actuator.name}.pulse "
                f"must be at least timing.actuator_debounce ({debounce} ms)."
            )


def _validate_connection_timeout(project: ProjectConfig, device: DeviceConfig) -> None:
    """Leave room for the runtime's default ping timeout margin."""
    defines = project.common_defines | device.defines
    ping = defines.get("CONFIG_PING_INTERVAL_MS")
    if (
        isinstance(ping, int)
        and ping > UINT16_MAX - 200
        and not defines.get("CONFIG_CONNECTION_TIMEOUT_MS")
    ):
        fail(
            f"devices.{device.key}.timing.ping_interval leaves no room for "
            "the default connection_timeout (+200 ms)."
        )


def _validate_device_name(device: DeviceConfig) -> None:
    """Validate runtime device names before they become MQTT topic segments."""
    path = f"devices.{device.key}.name"
    if MQTT_DEVICE_NAME_RE.fullmatch(device.device_name) is None:
        fail(
            f"{path} must be a single ASCII MQTT topic segment using only "
            "letters, digits, '_' or '-'."
        )
    name_bytes = len(device.device_name.encode("utf-8"))
    if name_bytes > UINT8_MAX:
        fail(f"{path} must be at most {UINT8_MAX} UTF-8 bytes.")


def _has_effective_short_action(clickable: ClickableConfig) -> bool:
    """Return true when the short-click action can change at least one actuator."""
    return clickable.short_enabled and (
        bool(clickable.short_targets) or bool(clickable.short_steps)
    )


def _has_effective_long_action(clickable: ClickableConfig) -> bool:
    """Return true when the long-click action has a local or network effect."""
    return clickable.long.enabled and (
        clickable.long.network
        or bool(clickable.long.targets)
        or bool(clickable.long.steps)
    )


def _has_effective_super_long_action(
    device: DeviceConfig,
    clickable: ClickableConfig,
) -> bool:
    """Return true when the super-long action has a real local or network effect."""
    if not clickable.super_long.enabled:
        return False
    if clickable.super_long.network:
        return True
    if clickable.super_long.steps:
        return True
    if clickable.super_long.click_type == "NORMAL":
        return any(not actuator.protected for actuator in device.actuators)
    return bool(clickable.super_long.targets)


def _effective_click_time_ms(clickable: ClickableConfig, action_name: str) -> int:
    """Return the effective generated threshold for one timed click action."""
    if action_name == "long":
        return (
            clickable.long.time_ms
            if clickable.long.time_ms is not None
            else DEFAULT_LONG_CLICK_MS
        )
    return (
        clickable.super_long.time_ms
        if clickable.super_long.time_ms is not None
        else DEFAULT_SUPER_LONG_CLICK_MS
    )


def _validate_click_timing(device: DeviceConfig, clickable: ClickableConfig) -> None:
    """Reject timed click thresholds that would make event ordering ambiguous."""
    if not (clickable.long.enabled and clickable.super_long.enabled):
        return
    long_ms = _effective_click_time_ms(clickable, "long")
    super_long_ms = _effective_click_time_ms(clickable, "super_long")
    if super_long_ms <= long_ms:
        fail(
            f"devices.{device.key}.clickables.{clickable.name}.super_long "
            "must be greater than the long-click threshold."
        )
