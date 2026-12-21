#!/usr/bin/env python3
"""Command-line entry point for the TOML static configuration generator."""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.lsh_static_config import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
