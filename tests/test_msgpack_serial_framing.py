"""Host-side regression tests for the MsgPack serial frame receiver."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest


def test_msgpack_receiver_ignores_noise_and_requires_opening_delimiter(
    tmp_path: Path,
) -> None:
    """Compile the receiver on host and exercise strict frame-start handling."""
    compiler = shutil.which("g++")
    if compiler is None:
        pytest.skip("g++ is required for host-side framing regression tests.")

    repo_root = Path(__file__).resolve().parents[1]
    source = repo_root / "tests/msgpack_framing.cpp"
    binary = tmp_path / "msgpack_framing_test"
    compile_result = subprocess.run(  # noqa: S603 - compiler path comes from shutil.which.
        [
            compiler,
            "-std=c++17",
            "-I",
            str(repo_root / "src"),
            str(source),
            str(repo_root / "src" / "communication" / "msgpack_serial_framing.cpp"),
            "-o",
            str(binary),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert compile_result.returncode == 0, compile_result.stderr

    run_result = subprocess.run(  # noqa: S603 - binary is compiled into tmp_path above.
        [str(binary)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert run_result.returncode == 0, run_result.stderr + run_result.stdout


def test_v3_inbound_command_capacity(tmp_path: Path) -> None:
    """Accept complete ACK and packed SET_STATE commands at wire-width transitions."""
    compiler = shutil.which("g++")
    assert compiler is not None
    root = Path(__file__).resolve().parents[1]
    binary = tmp_path / "command_sizes"
    subprocess.run(  # noqa: S603
        [
            compiler,
            "-std=c++17",
            "-I",
            str(root / "src"),
            str(root / "tests/msgpack_command_sizes.cpp"),
            str(root / "src/communication/msgpack_serial_framing.cpp"),
            "-o",
            str(binary),
        ],
        check=True,
    )
    golden = root / "vendor/lsh-protocol/shared/lsh_protocol_golden_payloads.json"
    fixtures = json.loads(golden.read_text())
    vectors = fixtures["wireVectors"].values()
    stream = b"".join(bytes.fromhex(v["uart"]) for v in vectors)
    payloads = [bytes.fromhex(v["msgpack"]) for v in vectors]
    assert payloads
    result = subprocess.run(  # noqa: S603 - the binary was built in tmp_path above.
        [str(binary)], input=stream, capture_output=True, check=True
    )
    assert result.stdout == b"".join(bytes([len(raw)]) + raw for raw in payloads)

    for name, trace in fixtures["uartRecovery"].items():
        result = subprocess.run(  # noqa: S603 - same test binary as above.
            [str(binary), "--trace"],
            input=bytes.fromhex(trace["uart"]),
            capture_output=True,
            check=True,
        )
        expected = trace["events"].encode("ascii") + bytes.fromhex(trace["recovered"])
        assert result.stdout == expected, name
