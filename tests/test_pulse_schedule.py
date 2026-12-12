"""Run the actual scheduler with simulated UART, buttons and clock."""

import shutil
import subprocess
from pathlib import Path


def test_new_pulses_receive_the_full_interval(tmp_path: Path) -> None:
    """Exercise both UART dispatch paths and a busy line."""
    run_fixture(
        tmp_path,
        "pulse_schedule",
        ("core/network_clicks.hpp", "util/constants/timing.hpp"),
    )


def test_click_deadlines(tmp_path: Path) -> None:
    """Compile the real click state machine and network timer sweep."""
    run_fixture(
        tmp_path,
        "click_timers",
        (
            "internal/cpp_features.hpp",
            "internal/etl_array.hpp",
            "util/constants/config.hpp",
        ),
    )


def run_fixture(tmp_path: Path, name: str, overrides: tuple[str, ...]) -> None:
    """Replace board-only headers without replacing the code under test."""
    root = Path(__file__).parents[1]
    compiler = shutil.which("g++")
    assert compiler is not None
    # Keep the real loop and saturating clock arithmetic. Its board interfaces
    # are supplied by the test translation unit instead of Arduino headers.
    for header in (
        "lsh.hpp",
        "communication/bridge_serial.hpp",
        "communication/bridge_sync.hpp",
        "communication/serializer.hpp",
        "config/configurator.hpp",
        "config/static_config.hpp",
        *overrides,
        "internal/user_config_bridge.hpp",
        "util/debug/debug.hpp",
        "util/time_keeper.hpp",
    ):
        stub = tmp_path / header
        stub.parent.mkdir(exist_ok=True, parents=True)
        stub.touch()
    binary = tmp_path / name
    subprocess.run(  # noqa: S603 - compile the repository host fixture.
        [
            compiler,
            "-std=c++17",
            "-I",
            str(tmp_path),
            "-I",
            str(root / "src"),
            str(root / "tests" / f"{name}.cpp"),
            "-o",
            str(binary),
        ],
        check=True,
    )
    subprocess.run([str(binary)], check=True)  # noqa: S603 - local fixture.
