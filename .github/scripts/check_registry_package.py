"""Validate the exact archive used by the PlatformIO consumer smoke test."""

import posixpath
import re
from pathlib import PurePosixPath
import sys
import tarfile
from urllib.parse import unquote, urlsplit

REQUIRED_FILES = {
    "examples/one-button/platformio.ini",
    "examples/one-button/lsh_devices.toml",
    "examples/one-button/src/main.cpp",
    "examples/cookbook/lsh_devices.lock.toml",
    "tools/platformio_lsh_static_config.py",
    "docs/lsh_devices.schema.json",
    "examples/multi-device-project/platformio.ini",
    "examples/all-options-toml/lsh_devices.toml",
}
FORBIDDEN_DIRS = {".github", ".pio", "vendor", "__pycache__", ".venv"}

inline_link = re.compile(r"!?\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
reference_link = re.compile(r"^\s*\[[^\]]+\]:\s*(\S+)", re.MULTILINE)


def is_external(url: str) -> bool:
    parsed = urlsplit(url)
    return bool(parsed.scheme) or url.startswith("#")


def markdown_links(markdown: str):
    yield from (match.group(1) for match in inline_link.finditer(markdown))
    yield from (match.group(1) for match in reference_link.finditer(markdown))


def verify(package_path: str) -> None:
    errors: list[str] = []
    with tarfile.open(package_path, "r:gz") as package:
        files = {member.name for member in package.getmembers() if member.isfile()}
        for missing in sorted(REQUIRED_FILES - files):
            errors.append(f"missing package file: {missing}")
        for member in package.getmembers():
            path = PurePosixPath(member.name)
            if FORBIDDEN_DIRS.intersection(path.parts):
                errors.append(f"forbidden package path: {path}")
        markdown_members = sorted(name for name in files if name.endswith(".md"))

        for name in markdown_members:
            content = package.extractfile(name).read().decode("utf-8")
            for raw_url in markdown_links(content):
                url = raw_url.strip("<>")
                if is_external(url):
                    continue
                parsed = urlsplit(url)
                if not parsed.path:
                    continue
                if name == "README.md":
                    errors.append(
                        f"{name}: registry README uses relative link {raw_url}"
                    )
                    continue

                target = unquote(parsed.path)
                resolved = posixpath.normpath(
                    posixpath.join(posixpath.dirname(name), target)
                )
                if resolved == ".":
                    resolved = ""
                resolved = resolved.rstrip("/")
                if resolved not in files and not any(
                    member.startswith(resolved + "/") for member in files
                ):
                    errors.append(
                        f"{name}: relative link {raw_url} resolves outside package ({resolved})"
                    )

        if errors:
            raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    verify(sys.argv[1])
