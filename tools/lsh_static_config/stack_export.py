"""Export controller facts for the launcher, without choosing a deployment."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

from . import protocol_manifest as wire
from .constants import UINT16_MAX
from .doctor import SEMANTIC_DEFINE_HINTS
from .errors import fail
from .platformio import merged_defines, raw_build_flags
from .profile import collect_static_profile_data

if TYPE_CHECKING:
    from collections.abc import Sequence

    from .models import DeviceConfig, ProjectConfig


def build_stack_config(
    project: ProjectConfig,
    selected_devices: Sequence[str],
) -> dict[str, Any]:
    """Keep controller order, IDs and serial settings independent of MQTT."""
    devices = [project.devices[device_key] for device_key in selected_devices]
    names: dict[str, str] = {}
    for device in devices:
        canonical_name = device.device_name.lower()
        if canonical_name in names:
            fail(
                f"devices.{device.key}.name duplicates "
                f"devices.{names[canonical_name]}.name: {device.device_name!r}."
            )
        names[canonical_name] = device.key
    return {
        "schema": "lsh-core-config/v1",
        "source": str(project.source_path),
        "wire": {
            "major": wire.WIRE_PROTOCOL_MAJOR,
            "deviceDetails": wire.DEVICE_DETAILS,
            "actuatorsState": wire.ACTUATORS_STATE,
            "ping": wire.PING,
        },
        "controllers": {
            device.key: {
                **_controller_contract(device),
                "serial": _serial_contract(project, device),
            }
            for device in devices
        },
        "networkClicks": [
            click for device in devices for click in _network_click_placeholders(device)
        ],
        "footprint": {device.key: _footprint(device) for device in devices},
    }


def render_stack_config_json(
    project: ProjectConfig,
    selected_devices: Sequence[str],
) -> str:
    """Preserve the selected order so the first controller remains the default."""
    return (
        json.dumps(
            build_stack_config(project, selected_devices),
            indent=2,
        )
        + "\n"
    )


def render_stack_report(project: ProjectConfig, selected_devices: Sequence[str]) -> str:
    """Summarize local resources and the serial interface for each controller."""
    stack = build_stack_config(project, selected_devices)
    lines = [f"LSH Core export: {stack['source']}", "", "Devices"]
    footprint = stack["footprint"]
    for device_key in selected_devices:
        device = project.devices[device_key]
        device_footprint = footprint[device_key]
        lines.extend(
            [
                (
                    f"- {device_key} ({device.device_name}): "
                    f"{device_footprint['actuators']} actuators, "
                    f"{device_footprint['buttons']} buttons, "
                    f"{device_footprint['indicators']} indicators"
                ),
                (
                    f"  state bytes: {device_footprint['packedStateBytes']}, "
                    f"network slots: {device_footprint['networkClickSlots']}, "
                    f"auto-off: {device_footprint['autoOffActuators']}, "
                    f"pulse: {device_footprint['pulseActuators']}, "
                    f"interlock edges: {device_footprint['interlockEdges']}"
                ),
                (
                    "  estimated core dynamic bytes: "
                    f"{device_footprint['estimatedCoreDynamicBytes']}"
                ),
            ]
        )
        serial = stack["controllers"][device_key]["serial"]
        lines.append(f"  serial: {serial['codec']}, {serial['baud']} baud")

    if stack["networkClicks"]:
        lines.append("Network clicks needing an action in the launcher")
        lines.extend(
            f"- {click['device']} button {click['buttonId']} {click['clickType']}"
            for click in stack["networkClicks"]
        )
    return "\n".join(lines) + "\n"


def _controller_contract(device: DeviceConfig) -> dict[str, object]:
    """Expose stable controller ids so stack composers can accept friendly names."""
    return {
        "deviceName": device.device_name,
        "actuators": [
            {"name": actuator.name, "id": actuator.actuator_id}
            for actuator in device.actuators
        ],
        "buttons": [
            {"name": clickable.name, "id": clickable.clickable_id}
            for clickable in device.clickables
        ],
        "indicators": [{"name": indicator.name} for indicator in device.indicators],
    }


def _serial_contract(project: ProjectConfig, device: DeviceConfig) -> dict[str, object]:
    """Report the effective heartbeat, including the firmware's derived timeout."""
    fields = (
        ("baud", "CONFIG_COM_SERIAL_BAUD", 250000),
        ("timeoutMs", "CONFIG_COM_SERIAL_TIMEOUT_MS", 5),
        ("bootRetryMs", "CONFIG_BRIDGE_BOOT_RETRY_INTERVAL_MS", 250),
        ("frameIdleTimeoutMs", "CONFIG_COM_SERIAL_MSGPACK_FRAME_IDLE_TIMEOUT_MS", None),
        ("maxRxBytesPerLoop", "CONFIG_COM_SERIAL_MAX_RX_BYTES_PER_LOOP", None),
    )
    # PlatformIO also passes raw flags to the compiler. A second board cannot
    # infer their precedence or evaluate C++ expressions from the typed export.
    flags = " ".join(raw_build_flags(project, device))
    for macro in re.findall(r"(?:^|\s)-[DU]\s*(CONFIG_\w+)", flags):
        if macro in {
            "CONFIG_MSG_PACK",
            "CONFIG_PING_INTERVAL_MS",
            "CONFIG_CONNECTION_TIMEOUT_MS",
            *(name for _, name, _ in fields),
        }:
            fail(
                f"devices.{device.key}: raw {macro} in advanced.build_flags. "
                f"Use {SEMANTIC_DEFINE_HINTS[macro]} so the Bridge uses the same value."
            )
    defines = {define.name: define.value for define in merged_defines(project, device)}
    ping = _uint_value(
        defines.get("CONFIG_PING_INTERVAL_MS", 10000), field="timing.ping_interval"
    )
    timeout = _uint_value(
        defines.get("CONFIG_CONNECTION_TIMEOUT_MS", ping + 200),
        field="timing.connection_timeout",
    )
    if not 0 < ping < timeout <= UINT16_MAX:
        fail(
            f"devices.{device.key}: stack export requires 0 < timing.ping_interval "
            f"< timing.connection_timeout <= {UINT16_MAX}."
        )

    serial: dict[str, object] = {
        "codec": "msgpack" if "CONFIG_MSG_PACK" in defines else "json",
        "pingIntervalMs": ping,
        "connectionTimeoutMs": timeout,
    }
    for field, name, default in fields:
        value = defines.get(name, default)
        if value is not None:
            serial[field] = _uint_value(value, field=f"devices.{device.key}: {name}")
    return serial


def _network_click_placeholders(device: DeviceConfig) -> list[dict[str, object]]:
    """List network clicks that still need coordinator-side actor targets."""
    clicks: list[dict[str, object]] = []
    for clickable in device.clickables:
        if clickable.long.enabled and clickable.long.network:
            clicks.append(
                {
                    "device": device.device_name,
                    "buttonId": clickable.clickable_id,
                    "button": clickable.name,
                    "clickType": "long",
                }
            )
        if clickable.super_long.enabled and clickable.super_long.network:
            clicks.append(
                {
                    "device": device.device_name,
                    "buttonId": clickable.clickable_id,
                    "button": clickable.name,
                    "clickType": "superLong",
                }
            )
    return clicks


def _footprint(device: DeviceConfig) -> dict[str, int]:
    """Return compact footprint facts for one static profile."""
    profile = collect_static_profile_data(device)
    packed_state_bytes = (len(device.actuators) + 7) >> 3
    auto_off_bytes = len(profile.auto_off_indexes) * 4
    pulse_bytes = len(profile.pulse_indexes) * 2
    network_click_bytes = len(profile.network_click_slots) * 6
    interlock_edges = sum(
        len(actuator.interlock_targets) for actuator in device.actuators
    )
    return {
        "actuators": len(device.actuators),
        "buttons": len(device.clickables),
        "indicators": len(device.indicators),
        "packedStateBytes": packed_state_bytes,
        "networkClickSlots": len(profile.network_click_slots),
        "autoOffActuators": len(profile.auto_off_indexes),
        "pulseActuators": len(profile.pulse_indexes),
        "interlockEdges": interlock_edges,
        "shortLinks": profile.short_links,
        "longLinks": profile.long_links,
        "superLongLinks": profile.super_long_links,
        "indicatorLinks": profile.indicator_links,
        "estimatedCoreDynamicBytes": (
            packed_state_bytes + auto_off_bytes + pulse_bytes + network_click_bytes
        ),
    }


def _uint_value(value: object, *, field: str) -> int:
    """Decode the unsigned C++ literal before comparing or exporting it."""
    match = re.fullmatch(
        r"(0[xX][0-9a-fA-F]+|0[bB][01]+|0[0-7]*|[1-9][0-9]*)"
        r"(?:[uU](?:ll|LL|[lL])?|(?:ll|LL|[lL])[uU]?)?",
        str(value).strip(),
    )
    if match is None:
        fail(
            f"{field} must be an unsigned C++ integer literal "
            f"for stack export, got {value!r}."
        )
    digits = match[1]
    base = 8 if digits.startswith("0") and digits.isdigit() else 0
    return int(digits, base)
