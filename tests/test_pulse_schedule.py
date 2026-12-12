"""Run the actual scheduler with simulated UART, buttons and clock."""

import shutil
import subprocess
from pathlib import Path


def test_new_pulses_receive_the_full_interval(tmp_path: Path) -> None:
    """Exercise both the UART rescue path and the regular post-scan receive path."""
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
        "core/network_clicks.hpp",
        "internal/user_config_bridge.hpp",
        "util/constants/timing.hpp",
        "util/debug/debug.hpp",
        "util/time_keeper.hpp",
    ):
        stub = tmp_path / header
        stub.parent.mkdir(exist_ok=True, parents=True)
        stub.touch()
    binary = tmp_path / "pulse-schedule"
    subprocess.run(  # noqa: S603 - compile the repository host fixture.
        [
            compiler,
            "-std=c++17",
            "-I",
            str(tmp_path),
            "-I",
            str(root / "src"),
            str(root / "tests/pulse_schedule.cpp"),
            "-o",
            str(binary),
        ],
        check=True,
    )
    subprocess.run([str(binary)], check=True)  # noqa: S603 - local fixture.
