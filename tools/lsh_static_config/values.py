"""Shared readers for the public TOML. Always report the original key on failure."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from .constants import (
    DURATION_RE,
    IDENTIFIER_RE,
    MACRO_RE,
    SAFE_CPP_EXPR_FORBIDDEN,
    UINT32_MAX,
)
from .errors import fail

if TYPE_CHECKING:
    from .models import TomlArray, TomlTable, TomlValue


def expect_table(value: TomlValue | None, path: str) -> TomlTable:
    """Return a TOML table or fail with the precise source path."""
    if not isinstance(value, dict):
        fail(f"{path} must be a TOML table.")
    return cast("TomlTable", value)


def expect_list(value: TomlValue | None, path: str) -> TomlArray:
    """Return a TOML array or fail with the precise source path."""
    if not isinstance(value, list):
        fail(f"{path} must be a TOML array.")
    return cast("TomlArray", value)


def expect_bool(value: TomlValue | None, path: str) -> bool:
    """Return a TOML boolean without accepting integer lookalikes."""
    if not isinstance(value, bool):
        fail(f"{path} must be true or false.")
    return value


def expect_string(value: TomlValue | None, path: str) -> str:
    """Return a non-empty TOML string."""
    if not isinstance(value, str) or value == "":
        fail(f"{path} must be a non-empty string.")
    return value


def expect_int(
    value: TomlValue | None, path: str, minimum: int = 0, maximum: int = UINT32_MAX
) -> int:
    """Return an integer in the inclusive range, rejecting booleans."""
    if isinstance(value, bool) or not isinstance(value, int):
        fail(f"{path} must be an integer.")
    if value < minimum or value > maximum:
        fail(f"{path} must be between {minimum} and {maximum}.")
    return value


def get_string(
    table: TomlTable,
    key: str,
    path: str,
    default: str | None = None,
) -> str:
    """Read an optional string key from a TOML table."""
    if key not in table:
        if default is None:
            fail(f"{path}.{key} is required.")
        return default
    return expect_string(table[key], f"{path}.{key}")


def get_bool(
    table: TomlTable,
    key: str,
    path: str,
    *,
    default: bool = False,
) -> bool:
    """Read an optional boolean key from a TOML table."""
    if key not in table:
        return default
    return expect_bool(table[key], f"{path}.{key}")


def validate_identifier(value: str, path: str) -> str:
    """Validate a user-facing name that becomes a C++ object identifier."""
    if not IDENTIFIER_RE.fullmatch(value):
        fail(f"{path} must be a valid C++ identifier.")
    return value


def validate_macro(value: str, path: str) -> str:
    """Validate a preprocessor macro name from TOML."""
    if not MACRO_RE.fullmatch(value):
        fail(f"{path} must be a valid preprocessor macro name.")
    return value


def validate_cpp_expr(value: str, path: str) -> str:
    """Reject obvious code-injection characters from pin and serial expressions."""
    if any(ch in SAFE_CPP_EXPR_FORBIDDEN for ch in value):
        fail(
            f"{path} contains characters that are not allowed in generated "
            "C++ expressions."
        )
    if value.strip() != value or value == "":
        fail(f"{path} must not be empty or padded with spaces.")
    return value


def reject_unknown(table: TomlTable, allowed: set[str], path: str) -> None:
    """Catch typos before generating a profile with a silently ignored setting."""
    for key in table:
        if key not in allowed:
            fail(f"{path}.{key} is not a supported schema v2 field.")


_DURATION_MS = {"h": 3_600_000, "m": 60_000, "s": 1000, "ms": 1}


def format_duration(milliseconds: int) -> str:
    """Use the largest exact unit accepted in the wiring file."""
    for unit, scale in _DURATION_MS.items():
        if milliseconds and milliseconds % scale == 0:
            return f"{milliseconds // scale}{unit}"
    return "0ms"


def parse_duration_ms(
    value: TomlValue, path: str, *, allow_zero: bool = False, maximum: int = UINT32_MAX
) -> int:
    """Parse a public duration value into integer milliseconds."""
    if isinstance(value, bool):
        fail(f"{path} must be a duration, not a boolean.")
    if isinstance(value, int):
        milliseconds = value
    elif isinstance(value, str):
        match = DURATION_RE.fullmatch(value)
        if match is None:
            fail(f"{path} must look like 250ms, 5s, 10m, 1h, or an integer.")
        try:
            amount = int(match.group(1))
        except ValueError:
            fail(f"{path} exceeds {maximum} ms.")
        unit = (match.group(2) or "ms").lower()
        milliseconds = amount * _DURATION_MS[unit]
    else:
        fail(f"{path} must be a duration string or integer milliseconds.")
    minimum = 0 if allow_zero else 1
    if not minimum <= milliseconds <= maximum:
        fail(f"{path} must be between {minimum} and {maximum} ms.")
    return milliseconds


def strings(value: TomlValue, path: str) -> list[str]:
    """Read a list of non-empty strings."""
    return [
        expect_string(item, f"{path}[{index}]")
        for index, item in enumerate(expect_list(value, path))
    ]
