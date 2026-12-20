"""Cleanup must remain retryable after refusing operator-owned root entries."""

import json
import os

import pytest

from aag.adapters.lab.storage import snapshot
from aag.interfaces.cli import main


@pytest.mark.parametrize(
    "state",
    [
        "prepared",
        "cancelled",
        pytest.param(
            "completed",
            marks=pytest.mark.skipif(
                os.environ.get("AAG_LAB_WHEEL") != "1", reason="installed SDK simulator"
            ),
        ),
    ],
)
def test_purge_rejects_operator_file_before_first_deletion(tmp_path, capsys, state):
    root = tmp_path.resolve()

    def call(*args, code=0):
        result = main(["--runtime-dir", str(root), "lab", *args])
        captured = capsys.readouterr()
        assert result == code
        return json.loads(captured.err if code == 2 else captured.out)

    if state == "completed":
        summary = call("run", "--suite", "sdk", "--provider", "simulator", "--model", "auto")
        assert summary["metrics"]["passed"] == 7
    else:
        summary = call("prepare")
    identifier = summary["id"]
    if state == "cancelled":
        call("cancel", "--id", identifier)
    folder = root / "state" / "lab" / identifier
    extra = folder / "operator.txt"
    extra.write_bytes(b"private operator content")
    before = snapshot(folder)
    purge = ("clean", "--id", identifier, "--purge")
    assert call(*purge, code=2) == {"error": "resource_changed"}
    assert snapshot(folder) == before
    assert call("result", "--id", identifier, code=130 if state == "cancelled" else 0)[
        "state"
    ] == state
    extra.unlink()
    assert call(*purge)["state"] == "cleaned"
    assert not folder.exists()
    assert call(*purge)["state"] == "cleaned"
