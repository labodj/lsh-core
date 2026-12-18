"""PlatformIO-facing define and environment helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .errors import fail
from .models import DefineValue
from .public_schema import SERIAL_BUFFER_FLAG_MAP

if TYPE_CHECKING:
    from .models import DeviceConfig, ProjectConfig

DEFAULT_USER_CONFIG_HEADER = "lsh_user_config.hpp"
DEFAULT_STATIC_CONFIG_ROUTER_HEADER = "lsh_static_config_router.hpp"


def _quoted_header_value(header_name: str) -> str:
    """Return a command-line define value suitable for a C++ #include operand."""
    return f'"{header_name}"'


def define_needs_escaped_build_flag(define: DefineValue) -> bool:
    """Return true when SCons CPPDEFINES would lose meaningful token syntax.

    Most lsh-core defines are plain booleans or integers and should stay in
    CPPDEFINES so PlatformIO can manage them normally. Include-operand defines
    are different: shell-based AVR commands consume unescaped quotes and angle
    brackets before the preprocessor sees them. Those values must be emitted as
    raw build flags with the delimiters escaped.
    """
    if define.value is None:
        return False
    return any(character in define.value for character in ('"', "<", ">"))


def render_escaped_build_flag_define(define: DefineValue) -> str:
    """Render one define as a raw `-D` flag preserving C preprocessor tokens."""
    if define.value is None:
        return f"-D{define.name}"
    value = (
        define.value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("<", "\\<")
        .replace(">", "\\>")
    )
    return f"-D{define.name}={value}"


def merged_defines(project: ProjectConfig, device: DeviceConfig) -> list[DefineValue]:
    """Merge common and device defines into PlatformIO-compatible values."""
    merged = dict(project.common_defines)
    merged.update(device.defines)
    defines = [DefineValue(device.build_macro)]
    if project.settings.user_config_header != DEFAULT_USER_CONFIG_HEADER:
        defines.append(
            DefineValue(
                "LSH_CUSTOM_USER_CONFIG_HEADER",
                _quoted_header_value(project.settings.user_config_header),
            )
        )
    if (
        project.settings.static_config_router_header
        != DEFAULT_STATIC_CONFIG_ROUTER_HEADER
    ):
        defines.append(
            DefineValue(
                "LSH_CUSTOM_STATIC_CONFIG_ROUTER_HEADER",
                _quoted_header_value(project.settings.static_config_router_header),
            )
        )
    for name in sorted(merged):
        value = merged[name]
        if value is False or name in SERIAL_BUFFER_FLAG_MAP.values():
            continue
        if value is True:
            defines.append(DefineValue(name))
        elif isinstance(value, int) and not isinstance(value, bool):
            defines.append(DefineValue(name, str(value)))
        elif isinstance(value, str):
            defines.append(DefineValue(name, value))
        else:
            fail(f"define {name} must be boolean, integer, or string.")
    return defines


def raw_build_flags(project: ProjectConfig, device: DeviceConfig) -> list[str]:
    """Return common plus device-specific raw build flags."""
    # AVR HardwareSerial must see the same buffer sizes as the application.
    settings = project.common_defines | device.defines
    buffers = [
        f"-D {name}={settings[name]}"
        for name in SERIAL_BUFFER_FLAG_MAP.values()
        if name in settings
    ]
    return buffers + project.common_raw_build_flags + device.raw_build_flags


def resolve_device_key(project: ProjectConfig, requested: str) -> str:
    """Resolve a CLI/PlatformIO device selector to a normalized device key."""
    normalized = requested.lower()
    if normalized in project.devices:
        return normalized
    choices = ", ".join(project.devices)
    fail(f"Unknown lsh-core device {requested!r}. Available devices: {choices}.")
    raise AssertionError
