"""Exercise the examples as a user would, without a checkout full of output."""

import re
import shlex
import shutil
from pathlib import Path

import pytest

from tools import generate_lsh_static_config as gen

ROOT = Path(__file__).parents[1]
COOKBOOK = (ROOT / "docs/cookbook.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "example",
    ["all-options-toml", "avr-board-matrix", "cookbook", "multi-device-project"],
)
def test_regenerate_example(tmp_path: Path, example: str) -> None:
    """The public TOML and ID lock must suffice for a repeatable rebuild."""
    source = ROOT / "examples" / example
    config = str(shutil.copy(source / "lsh_devices.toml", tmp_path))
    lock = shutil.copy(source / "lsh_devices.lock.toml", tmp_path)
    assert gen.main([config]) == 0
    assert gen.main([config, "--check"]) == 0
    assert gen.main([config, "--doctor"]) == 0
    assert Path(lock).read_bytes() == (source / "lsh_devices.lock.toml").read_bytes()
    if example == "cookbook":
        assert gen.main([config, "--check-format"]) == 0


def test_cookbook(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Combine the Maxi examples and run the published checklist in order."""
    maxi, rest = COOKBOOK.split("## Generic Arduino AVR Board")
    config = tmp_path / "lsh_devices.toml"
    snippets = re.findall(r"^```toml\n(.*?)^```", maxi, re.MULTILINE | re.DOTALL)
    config.write_text("\n".join(snippets), encoding="utf-8")
    original = config.read_bytes()
    checklist = rest.split("## Check changes before building")[1]
    commands = re.findall(
        r'^python3 "\$GENERATOR" lsh_devices.toml(.*)$', checklist, re.MULTILINE
    )
    assert commands
    for flags in commands:
        # Recipes are in teaching order. The optional style check can report
        # that order without changing the wiring or invalidating the project.
        expected = 1 if flags.strip() == "--check-format" else 0
        assert gen.main([str(config), *shlex.split(flags)]) == expected
    result, errors = capsys.readouterr()
    assert "stale-format:" in errors
    assert "after=900ms (button override)" in result
    assert "after=700ms (device timing.long_click)" in result
    assert "after=2s (global timing.super_long_click)" in result
    assert "(scene cooking)" in result
    assert "on press" in result
    assert config.read_bytes() == original
    generic = rest.split("```toml\n")[1].split("```")[0]
    config.write_text(generic, encoding="utf-8")
    assert gen.main([str(config), "--doctor"]) == 0
