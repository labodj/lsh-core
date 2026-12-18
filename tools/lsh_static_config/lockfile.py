"""Stable public-ID lockfile support for device profiles.

The user-facing TOML may omit actuator and button IDs while sketching a device.
This module keeps those IDs stable across later edits by storing the assigned
wire IDs in a small generated lockfile beside `lsh_devices.toml`.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

from .constants import UINT8_MAX
from .errors import fail

if TYPE_CHECKING:
    from pathlib import Path

    from .models import TomlTable, TomlValue

LOCK_SCHEMA_VERSION = 1
LOCKED_RESOURCE_GROUPS = ("actuators", "buttons")

DeviceLocks = dict[str, dict[str, dict[str, int]]]


def _toml_key(value: str) -> str:
    """Quote dotted keys so TOML keeps them as one resource name."""
    return json.dumps(value) if "." in value else value


@dataclass(frozen=True)
class IdLockResult:
    """Result of applying the stable-ID lockfile to one public TOML tree."""

    content: str
    auto_id_paths: list[str] = field(default_factory=list)


def apply_id_lock(root: TomlTable, lock_path: Path) -> IdLockResult:
    """Apply stable IDs to resources that omit an explicit public ID."""
    locked_devices = read_lock(lock_path)
    devices = _table(root.get("devices"), "devices")
    rendered_devices: DeviceLocks = {}
    auto_id_paths: list[str] = []
    for device_key, raw_device in devices.items():
        device = _table(raw_device, f"devices.{device_key}")
        locked_device = locked_devices.get(device_key.lower(), {})
        rendered_devices[device_key] = {}
        for group_name in LOCKED_RESOURCE_GROUPS:
            rendered_group, group_auto_paths = _apply_group_lock(
                device.get(group_name),
                locked_device.get(group_name, {}),
                f"devices.{device_key}.{group_name}",
            )
            if rendered_group:
                rendered_devices[device_key][group_name] = rendered_group
                auto_id_paths.extend(group_auto_paths)

    return IdLockResult(
        content=_render_lock(rendered_devices),
        auto_id_paths=auto_id_paths,
    )


def read_lock(path: Path) -> DeviceLocks:
    """Index validated IDs by local device key without folding resource names."""
    if not path.exists():
        return {}
    try:
        with path.open("rb") as file_obj:
            root = tomllib.load(file_obj)
    except (OSError, UnicodeError) as exc:
        fail(f"Cannot read {path}: {exc}")
    except tomllib.TOMLDecodeError as exc:
        fail(f"Invalid TOML in {path}: {exc}")
    table = _table(root, "lock")
    version = table.get("schema_version")
    if set(table) - {"schema_version", "devices"} or not table:
        fail(f"{path} is not an lsh-core ID lockfile.")
    if type(version) is not int or version != LOCK_SCHEMA_VERSION:
        fail(f"{path.name}.schema_version must be {LOCK_SCHEMA_VERSION}.")
    # A truncated copy may still parse as TOML. Empty projects have devices = {}
    # and the writer never emits a device or resource group without entries.
    if "devices" not in table:
        fail(f"{path} contains no ID table. Restore the ID lock.")
    devices = _table(table["devices"], str(path))
    spellings: dict[str, str] = {}
    locked: DeviceLocks = {}
    for key, device in devices.items():
        local = key.lower()
        if local in spellings:
            fail(
                f"{path}: ambiguous device keys {spellings[local]!r} and {key!r}. "
                "Restore the ID lock."
            )
        spellings[local] = key
        locked[local] = _device_ids(device, f"{path}: devices.{key}")
    return locked


def _device_ids(device: TomlValue, path: str) -> dict[str, dict[str, int]]:
    """Only complete nonempty tables can come from the lock writer."""
    groups = _table(device, path)
    if not groups:
        fail(f"{path} is empty. Restore the ID lock.")
    result = {}
    for group, values in groups.items():
        if group not in LOCKED_RESOURCE_GROUPS:
            fail(f"{path}: unrecognized lock group {group!r}.")
        entries = _table(values, f"{path}.{group}")
        if not entries:
            fail(f"{path}.{group} is empty. Restore the ID lock.")
        ids = {
            name: _public_id(value, f"{path}.{group}.{name}")
            for name, value in entries.items()
        }
        if len(set(ids.values())) != len(ids):
            fail(f"{path}.{group} has duplicate IDs. Restore the ID lock.")
        result[group] = ids
    return result


def _apply_group_lock(
    raw_resources: TomlValue | None,
    locked_group: dict[str, int],
    path: str,
) -> tuple[dict[str, int], list[str]]:
    """Apply one actuator/button lock table and return the new lock entries."""
    if raw_resources is None:
        return {}, []
    resources = _table(raw_resources, path)
    used_ids: set[int] = set()
    rendered: dict[str, int] = {}
    auto_paths: list[str] = []

    automatic: dict[str, TomlTable] = {}
    for name, raw_resource in resources.items():
        resource = _table(raw_resource, f"{path}.{name}")
        if "id" not in resource:
            automatic[name] = resource
            auto_paths.append(f"{path}.{name}.id")
            continue
        explicit_id = _public_id(resource["id"], f"{path}.{name}.id")
        if explicit_id in used_ids:
            fail(f"{path}.{name}.id duplicates another ID: {explicit_id}.")
        used_ids.add(explicit_id)
        rendered[name] = explicit_id

    # Reserve every live lock before allocating IDs, regardless of TOML order.
    for name, resource in automatic.items():
        locked_id = locked_group.get(name)
        if locked_id is None:
            continue
        if locked_id in used_ids:
            fail(f"{path}.{name} lock ID {locked_id} conflicts with another ID.")
        resource["id"] = locked_id
        used_ids.add(locked_id)

    for name, resource in automatic.items():
        if "id" not in resource:
            assigned_id = _next_free_id(used_ids, path)
            resource["id"] = assigned_id
            used_ids.add(assigned_id)
        rendered[name] = cast("int", resource["id"])

    return rendered, auto_paths


def _next_free_id(used_ids: set[int], path: str) -> int:
    """Return the smallest free public ID in the uint8 wire range."""
    for candidate in range(1, UINT8_MAX + 1):
        if candidate not in used_ids:
            return candidate
    fail(f"{path} cannot allocate more than {UINT8_MAX} public IDs.")
    raise AssertionError


def _public_id(value: TomlValue, path: str) -> int:
    """Validate one public ID value."""
    if isinstance(value, bool) or not isinstance(value, int):
        fail(f"{path} must be an integer.")
    if value < 1 or value > UINT8_MAX:
        fail(f"{path} must be between 1 and {UINT8_MAX}.")
    return value


def _table(value: TomlValue | None, path: str) -> TomlTable:
    """Return a TOML table from the user config or lockfile."""
    if not isinstance(value, dict):
        fail(f"{path} must be a TOML table.")
    return cast("TomlTable", value)


def _render_lock(devices: DeviceLocks) -> str:
    """Render the canonical generated ID lockfile."""
    lines = [
        "# Generated by lsh-core. Keep this file committed with lsh_devices.toml.",
        f"schema_version = {LOCK_SCHEMA_VERSION}",
        "",
    ]
    if not any(devices.values()):
        lines.append("devices = {}")
    for device_key, groups in devices.items():
        for group_name in LOCKED_RESOURCE_GROUPS:
            entries = groups.get(group_name, {})
            if not entries:
                continue
            lines.append(f"[devices.{_toml_key(device_key)}.{group_name}]")
            for resource_name, resource_id in entries.items():
                lines.append(f"{resource_name} = {resource_id}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"
