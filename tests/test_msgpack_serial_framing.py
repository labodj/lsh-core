"""Host-side regression tests for the MsgPack serial frame receiver."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from tests.host_cpp import build_cpp, run_cpp


def test_msgpack_receiver_ignores_noise_and_requires_opening_delimiter(
    tmp_path: Path,
) -> None:
    """Compile the receiver on host and exercise strict frame-start handling."""
    run_cpp(tmp_path, "msgpack_framing")


def test_v3_inbound_command_capacity(tmp_path: Path) -> None:
    """Accept complete ACK and packed SET_STATE commands at wire-width transitions."""
    binary = build_cpp(tmp_path, "msgpack_command_sizes")
    root = Path(__file__).resolve().parents[1]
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
