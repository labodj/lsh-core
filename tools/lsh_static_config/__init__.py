"""Public API for the lsh-core TOML static configuration generator."""

from __future__ import annotations

import sys

if sys.version_info < (3, 11):  # noqa: UP036 - before importing tomllib
    sys.exit(
        "The lsh-core generator needs Python 3.11 or newer. "
        "For PlatformIO builds, check the Python interpreter used by PlatformIO."
    )

from .cli import main, parse_args
from .doctor import diagnose_project, render_diagnostics
from .emitter import generate
from .errors import ConfigError
from .formatter import format_config_file
from .headers import (
    generated_files,
    render_device_config,
    render_static_config,
    render_user_config,
)
from .json_schema import (
    default_vscode_schema_path,
    project_schema,
    project_schema_json,
    schema,
    schema_json,
)
from .models import (
    ActuatorConfig,
    ClickableConfig,
    ClickAction,
    DefineValue,
    DeviceConfig,
    GeneratorSettings,
    IndicatorConfig,
    ProjectConfig,
    StaticProfileData,
)
from .parser import parse_project
from .platformio import (
    define_needs_escaped_build_flag,
    merged_defines,
    raw_build_flags,
    render_escaped_build_flag_define,
    resolve_device_key,
)
from .scaffold import ScaffoldOptions, render_scaffold, write_scaffold
from .stack_export import (
    build_stack_config,
    render_stack_config_json,
    render_stack_report,
)

__all__ = [
    "ActuatorConfig",
    "ClickAction",
    "ClickableConfig",
    "ConfigError",
    "DefineValue",
    "DeviceConfig",
    "GeneratorSettings",
    "IndicatorConfig",
    "ProjectConfig",
    "ScaffoldOptions",
    "StaticProfileData",
    "build_stack_config",
    "default_vscode_schema_path",
    "define_needs_escaped_build_flag",
    "diagnose_project",
    "format_config_file",
    "generate",
    "generated_files",
    "main",
    "merged_defines",
    "parse_args",
    "parse_project",
    "project_schema",
    "project_schema_json",
    "raw_build_flags",
    "render_device_config",
    "render_diagnostics",
    "render_escaped_build_flag_define",
    "render_scaffold",
    "render_stack_config_json",
    "render_stack_report",
    "render_static_config",
    "render_user_config",
    "resolve_device_key",
    "schema",
    "schema_json",
    "write_scaffold",
]
