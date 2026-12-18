"""Shared constants and accepted TOML vocabulary for the generator."""

from __future__ import annotations

import re

UINT8_MAX = 255
UINT16_MAX = 65535
UINT32_MAX = 4294967295
MAX_AUTO_OFF_MS = UINT32_MAX >> 1
DEFAULT_LONG_CLICK_MS = 400
DEFAULT_SUPER_LONG_CLICK_MS = 1000
MAX_INLINE_SUM_TERMS = 2
CLANG_FORMAT_COLUMN_LIMIT = 140
MSGPACK_POSITIVE_FIXINT_MAX = 0x7F
MSGPACK_FIXSTR_MAX_LENGTH = 31
MSGPACK_FIXARRAY_MAX_LENGTH = 15

IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
BUILD_MACRO_RE = re.compile(r"^LSH_BUILD_[A-Za-z0-9_]+$")
DURATION_UNIT = r"(ms|s|m|h)"
DURATION_RE = re.compile(rf"^([0-9]+){DURATION_UNIT}$")
SAFE_CPP_EXPR_FORBIDDEN = set("{};#\"'\n\r")

LONG_CLICK_TYPES = {"toggle": "NORMAL", "on": "ON_ONLY", "off": "OFF_ONLY"}
SUPER_LONG_CLICK_TYPES = {"all_off": "ALL_OFF", "off": "SELECTIVE"}

NETWORK_FALLBACKS = {
    "local": "LOCAL_FALLBACK",
    "do_nothing": "DO_NOTHING",
}

INDICATOR_MODES = {
    "any": "ANY",
    "all": "ALL",
    "majority": "MAJORITY",
}
