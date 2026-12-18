"""Export controller facts for the launcher, without choosing a deployment."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from . import protocol_manifest as wire
from .errors import fail
from .profile import collect_static_profile_data
from .public_schema import heartbeat_ms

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
        "schema": "lsh-core-config/v2",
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
        for button in stack["controllers"][device_key]["buttons"]:
            lines.extend(
                f"  network: {device_key}.{button['name']} {gesture} "
                f"(button {button['id']})"
                for gesture in button["networkClicks"]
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
            {
                "name": clickable.name,
                "id": clickable.clickable_id,
                "networkClicks": [
                    gesture
                    for gesture, action in (
                        ("long", clickable.long),
                        ("super_long", clickable.super_long),
                    )
                    if action.enabled and action.network
                ],
            }
            for clickable in device.clickables
        ],
        "indicators": [{"name": indicator.name} for indicator in device.indicators],
    }


def _serial_contract(project: ProjectConfig, device: DeviceConfig) -> dict[str, object]:
    """Report the effective heartbeat, including the firmware's derived timeout."""
    defines = project.common_defines | device.defines
    ping, timeout = heartbeat_ms(defines)
    return {
        "baud": defines.get("CONFIG_COM_SERIAL_BAUD", 250000),
        "codec": "msgpack" if defines.get("CONFIG_MSG_PACK") else "json",
        "pingIntervalMs": ping,
        "connectionTimeoutMs": timeout,
    }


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
