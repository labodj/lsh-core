"""Read the project once. The ID lock is applied before resolving any references."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from .constants import BUILD_MACRO_RE
from .errors import fail
from .lockfile import apply_id_lock
from .models import DeviceConfig, GeneratorSettings, ProjectConfig
from .public_schema import (
    SCHEMA_VERSION,
    build_options,
    controller_options,
    project_defaults,
)
from .resources import read_resources
from .validation import validate_device, validate_project
from .values import (
    expect_table,
    get_string,
    reject_unknown,
    validate_cpp_expr,
)

if TYPE_CHECKING:
    from .models import TomlTable
    from .public_schema import BuildOptions, PublicDefaults


def validate_explicit_include(
    value: str, path: str, closing: str, error_message: str
) -> str:
    """Validate one already-delimited C++ include operand."""
    if not value.endswith(closing) or not value[1:-1]:
        fail(f"{path} {error_message}")
    if re.fullmatch(r"[A-Za-z0-9_./+\-]+", value[1:-1]) is None:
        fail(f"{path} contains unsupported include characters.")
    return value


def normalize_include(value: str, path: str) -> str:
    """Normalize bare hardware include names into angle-bracket includes."""
    if value.strip() != value:
        fail(f"{path} must not be padded with spaces.")
    if value.startswith("<"):
        return validate_explicit_include(
            value, path, ">", "must use a balanced <header.h> include."
        )
    if value.startswith('"'):
        return validate_explicit_include(
            value, path, '"', "must use a balanced quoted include."
        )
    if value.endswith((">", '"')):
        fail(f"{path} has an include delimiter without a matching opener.")
    value = validate_cpp_expr(value, path)
    if "/" in value or "\\" in value:
        fail(f"{path} must be a bare include name or an explicit include operand.")
    if value == "":
        fail(f"{path} must not be empty.")
    return f"<{value}>"


def hardware_include_looks_controllino(value: str) -> bool:
    """Return true if the include operand clearly targets Controllino headers."""
    return "controllino" in value.lower()


def validate_controllino_options(device: DeviceConfig, device_path: str) -> None:
    """Reject Controllino-only setup switches on non-Controllino profiles."""
    if not (device.disable_rtc or device.disable_eth):
        return
    if hardware_include_looks_controllino(device.hardware_include):
        return
    fail(
        f"{device_path}.disable_rtc/disable_eth require a Controllino hardware_include."
    )


def normalize_serial(value: str, path: str) -> str:
    """Normalize serial names into pointer expressions expected by lsh-core."""
    value = validate_cpp_expr(value, path)
    if value.startswith("&"):
        return value
    return f"&{value}"


def safe_path_fragment(value: str, path: str) -> str:
    """Validate one generated directory or file name component."""
    if value == "" or value.startswith(".") or "/" in value or "\\" in value:
        fail(f"{path} must be a simple file or directory name.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", value):
        fail(f"{path} contains unsupported path characters.")
    return value


def safe_relative_dir(value: str, path: str) -> Path:
    """Validate a generated-output directory under the TOML directory."""
    if value == "" or "\\" in value:
        fail(f"{path} must be a relative directory path.")
    posix_path = PurePosixPath(value)
    if posix_path.is_absolute() or any(
        part in ("", ".", "..") or part.startswith(".") for part in posix_path.parts
    ):
        fail(f"{path} must stay inside the TOML directory.")
    for part in posix_path.parts:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", part):
            fail(f"{path} contains unsupported path characters.")
    return Path(*posix_path.parts)


def safe_header_include_path(value: str, path: str) -> str:
    """Validate a relative generated header include path."""
    if "\\" in value:
        fail(f"{path} must use '/' separators.")
    posix_path = PurePosixPath(value)
    if posix_path.is_absolute() or any(
        part in ("", ".", "..") for part in posix_path.parts
    ):
        fail(
            f"{path} must be a relative header path inside the generated "
            "include directory."
        )
    if posix_path.suffix not in (".h", ".hpp"):
        fail(f"{path} must point to a .h or .hpp header.")
    for part in posix_path.parts:
        safe_path_fragment(part, path)
    return str(posix_path)


def sanitized_macro_suffix(value: str) -> str:
    """Convert a device key into a safe default macro suffix."""
    return re.sub(r"[^A-Za-z0-9]+", "_", value).strip("_").upper()


def read_config(path: Path) -> tuple[TomlTable, str]:
    """Read the TOML and its original text together, before any project writes."""
    try:
        text = path.read_text(encoding="utf-8")
        root = expect_table(tomllib.loads(text), "root")
    except (OSError, UnicodeError) as exc:
        fail(f"Cannot read {path}: {exc}")
    except tomllib.TOMLDecodeError as exc:
        fail(f"Invalid TOML in {path}: {exc}")
    version = root.get("schema_version")
    if type(version) is not int or version != SCHEMA_VERSION:
        fail(f"{path}: schema_version must be {SCHEMA_VERSION}.")
    return root, text


def parse_project(
    path: Path,
    *,
    regenerate_ids: bool = False,
    project_dir: Path | None = None,
) -> ProjectConfig:
    """Load, validate and normalize one TOML project file."""
    root, _ = read_config(path)
    project = parse_project_table(path, root)
    _check_missing_lock(project, regenerate_ids=regenerate_ids, project_dir=project_dir)
    return project


def _check_missing_lock(
    project: ProjectConfig,
    *,
    regenerate_ids: bool,
    project_dir: Path | None,
) -> None:
    """Distinguish a fresh project from a lost wire-ID assignment."""
    settings = project.settings
    lock = settings.id_lock_file
    if regenerate_ids:
        if lock.exists():
            fail(
                f"{lock} already exists. --regenerate-ids only recovers a missing lock."
            )
        return
    if lock.exists() or not project.auto_id_paths:
        return
    evidence = _installation_evidence(project, project_dir)
    if evidence is not None:
        fail(
            f"Missing {lock} beside an existing installation ({evidence.name}). "
            "Restore the ID lock. Only if you accept different wire "
            "IDs, run the Core generator with --regenerate-ids on a copy."
        )


def _deployment_matches(deployment: Path, source: Path) -> bool:
    """Distinguish another wiring plan in an adjacent folder."""
    if not deployment.is_file():
        return False
    try:
        manifest = json.loads(deployment.read_text(encoding="utf-8"))
        path = manifest.get("source") if isinstance(manifest, dict) else None
        if isinstance(path, str) and path:
            return (deployment.parent.parent / path).resolve() == source.resolve()
    except (OSError, ValueError, RuntimeError):
        pass
    # A damaged export must not silently turn a restore into a new installation.
    return True


def _installation_evidence(
    project: ProjectConfig, project_dir: Path | None
) -> Path | None:
    """Look for firmware, a receipt or a single header after a partial restore."""
    # An external wiring plan and its PlatformIO project may live apart.
    source = project.source_path.parent
    for root in dict.fromkeys((source, project_dir or source)):
        binaries = (root / ".pio/build").glob("*/firmware.hex")
        if binary := next((p for p in binaries if p.is_file()), None):
            return binary
        for folder in (root, root.parent):
            deployment = folder / "generated/lsh-stack-config.json"
            if _deployment_matches(deployment, project.source_path):
                return deployment
            receipt = folder / ".lsh-stack/build.txt"
            if receipt.is_file() and (
                folder == root or (folder / "lsh_stack.toml").is_file()
            ):
                return receipt

    settings = project.settings
    headers = [settings.user_config_header, settings.static_config_router_header]
    for device in project.devices.values():
        headers.extend((device.config_include, device.static_config_include))
    for name in headers:
        header = settings.output_dir / name
        if not header.is_file():
            continue
        with header.open("rb") as stream:
            if b"// Generated by tools/generate_lsh_static_config.py " in stream.read(
                1024
            ):
                return header
    return None


def _generator_settings(path: Path, table: TomlTable) -> GeneratorSettings:
    """Resolve the lock and output paths with respect to the wiring file."""
    reject_unknown(
        table,
        {
            "id_lock_file",
            "output_dir",
            "config_dir",
            "user_config_header",
            "static_config_router_header",
        },
        "generator",
    )

    def filename(key: str, default: str) -> str:
        return safe_path_fragment(
            get_string(table, key, "generator", default), f"generator.{key}"
        )

    output = safe_relative_dir(
        get_string(table, "output_dir", "generator", "include"), "generator.output_dir"
    )
    return GeneratorSettings(
        output_dir=(path.parent / output).resolve(),
        id_lock_file=(
            path.parent / filename("id_lock_file", "lsh_devices.lock.toml")
        ).resolve(),
        config_dir=filename("config_dir", GeneratorSettings.config_dir),
        user_config_header=filename(
            "user_config_header", GeneratorSettings.user_config_header
        ),
        static_config_router_header=filename(
            "static_config_router_header", GeneratorSettings.static_config_router_header
        ),
    )


def _read_device(
    key: str,
    table: TomlTable,
    settings: GeneratorSettings,
    defaults: PublicDefaults,
    options: BuildOptions,
) -> DeviceConfig:
    """Resolve a controller directly from named TOML tables."""
    path = f"devices.{key}"
    reject_unknown(
        table,
        {
            "name",
            "build_macro",
            "hardware_include",
            "debug_serial",
            "bridge_serial",
            "config_include",
            "static_config_include",
            "disable_rtc",
            "disable_eth",
            "controllino_pin_aliases",
            "features",
            "timing",
            "serial",
            "advanced",
            "actuators",
            "interlocks",
            "groups",
            "scenes",
            "buttons",
            "indicators",
        },
        path,
    )
    safe_key = safe_path_fragment(key.lower(), path)
    controller = controller_options(table, defaults, path)
    if controller.hardware_include is None:
        fail(f"{path}.hardware_include is required without a board default.")
    actuators, buttons, indicators = read_resources(
        table, path, options.timing, pin_aliases=controller.controllino_pin_aliases
    )
    base = f"{settings.config_dir}/{safe_key}"
    macro = get_string(
        table, "build_macro", path, f"LSH_BUILD_{sanitized_macro_suffix(key)}"
    )
    if not BUILD_MACRO_RE.fullmatch(macro):
        fail(f"{path}.build_macro must use LSH_BUILD_ and a valid macro suffix.")
    return DeviceConfig(
        key=safe_key,
        device_name=get_string(table, "name", path, key),
        build_macro=macro,
        hardware_include=normalize_include(
            controller.hardware_include, f"{path}.hardware_include"
        ),
        com_serial=normalize_serial(controller.bridge_serial, f"{path}.bridge_serial"),
        debug_serial=normalize_serial(controller.debug_serial, f"{path}.debug_serial"),
        config_include=safe_header_include_path(
            get_string(table, "config_include", path, base + "_config.hpp"),
            f"{path}.config_include",
        ),
        static_config_include=safe_header_include_path(
            get_string(
                table, "static_config_include", path, base + "_static_config.hpp"
            ),
            f"{path}.static_config_include",
        ),
        disable_rtc=controller.disable_rtc,
        disable_eth=controller.disable_eth,
        defines=options.defines,
        raw_build_flags=options.flags,
        actuators=actuators,
        clickables=buttons,
        indicators=indicators,
        source=table,
    )


def parse_project_table(path: Path, root: TomlTable) -> ProjectConfig:
    """Validate the TOML and render the ID lock in memory. Parsing never writes."""
    reject_unknown(
        root,
        {
            "schema_version",
            "preset",
            "generator",
            "controller",
            "features",
            "timing",
            "serial",
            "advanced",
            "devices",
        },
        "root",
    )
    settings = _generator_settings(
        path, expect_table(root.get("generator", {}), "generator")
    )
    lock = apply_id_lock(root, settings.id_lock_file)
    defines: TomlTable = {}
    defaults = project_defaults(root, defines)
    common = build_options(root, "", defines)
    devices: dict[str, DeviceConfig] = {}
    preset = root.get("preset", "")
    maxi = isinstance(preset, str) and preset.startswith("controllino-maxi/")
    for key, raw in expect_table(root.get("devices"), "devices").items():
        device_path = f"devices.{key}"
        table = expect_table(raw, device_path)
        options = build_options(table, device_path + ".", {}, common.timing)
        device = _read_device(key, table, settings, defaults, options)
        validate_device(
            device, maxi=maxi and "Controllino.h" in device.hardware_include
        )
        validate_controllino_options(device, device_path)
        if device.key in devices:
            fail(f"{device_path} normalizes to duplicate device key {device.key!r}.")
        devices[device.key] = device
    if not devices:
        fail("devices must contain at least one device profile.")
    project = ProjectConfig(
        source_path=path.resolve(),
        settings=settings,
        common_defines=common.defines,
        common_raw_build_flags=common.flags,
        devices=devices,
        id_lock_content=lock.content,
        auto_id_paths=lock.auto_id_paths,
    )
    validate_project(project)
    return project
