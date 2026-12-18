"""Use picture fallbacks in Doxygen without changing GitHub's responsive README."""

import re
import sys
from pathlib import Path


def keep_lines(match: re.Match[str]) -> str:
    """Keep source locations in documentation warnings accurate."""
    return "\n" * match[0].count("\n")


if __name__ == "__main__":
    text = Path(sys.argv[1]).read_text(encoding="utf-8")
    fallback = re.sub(r"</?picture>|<source\b[^>]*>", keep_lines, text)
    sys.stdout.buffer.write(fallback.encode("utf-8"))
