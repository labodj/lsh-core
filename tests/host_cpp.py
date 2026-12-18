"""Compile host fixtures against Core headers and optional local stand-ins."""

import shutil
import subprocess
from pathlib import Path


def build_cpp(tmp_path: Path, name: str, source: list[str] | None = None) -> Path:
    """Compile a fixture from tests/ or from the generator under test."""
    tests = Path(__file__).parent
    cpp = tests / f"{name}.cpp"
    if source is not None:
        cpp = tmp_path / cpp.name
        cpp.write_text("\n".join(source), encoding="utf-8")
    compiler = shutil.which("c++")
    assert compiler, "Install a C++17 compiler to run the firmware host tests."
    binary = tmp_path / name
    subprocess.run(  # noqa: S603 - compile the local fixture only.
        [
            compiler,
            "-std=c++17",
            "-I",
            tmp_path,
            "-I",
            tests.parent / "src",
            cpp,
            "-o",
            binary,
        ],
        check=True,
    )
    return binary


def run_cpp(tmp_path: Path, name: str, source: list[str] | None = None) -> None:
    """Leave compiler and assertion diagnostics available to pytest."""
    subprocess.run([build_cpp(tmp_path, name, source)], check=True)  # noqa: S603
