"""Only bounded Windows checkpoint replacement failures may be retried."""

import json
import time
from pathlib import Path
from typing import Any

import pytest

from scripts.legacy_v9 import pipeline_capture as capture


@pytest.mark.parametrize("winerror", [5, 32])
def test_transient_windows_replace_reuses_complete_part(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    winerror: int,
) -> None:
    original = Path.replace
    calls: list[bytes] = []
    clock = [0.0]

    def replace(path: Path, target: Any) -> Path:
        calls.append(path.read_bytes())
        if len(calls) <= 2:
            error = PermissionError("synthetic sharing failure")
            error.winerror = winerror
            raise error
        return original(path, target)

    monkeypatch.setattr(capture, "_WINDOWS", True, raising=False)
    monkeypatch.setattr(Path, "replace", replace)
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(time, "sleep", lambda duration: clock.__setitem__(0, clock[0] + duration))
    capture.persist(tmp_path, {"status": "running", "raw": "complete"})
    assert len(calls) == 3 and calls[0] == calls[1] == calls[2]
    assert json.loads((tmp_path / "observed.json").read_text())["raw"] == "complete"
    rows = [
        json.loads(line) for line in (tmp_path / "checkpoint-io.jsonl").read_text().splitlines()
    ]
    assert [row["winerror"] for row in rows] == [winerror, winerror]
    assert all(not row["retryExhausted"] for row in rows)
    assert clock[0] <= 1.0


@pytest.mark.parametrize(("windows", "winerror"), [(True, 5), (True, 32), (False, 5), (True, 28)])
def test_persistent_or_ineligible_replace_errors_fail_without_losing_part(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    windows: bool,
    winerror: int,
) -> None:
    target = tmp_path / "observed.json"
    target.write_bytes(b"original")
    clock = [0.0]
    errors: list[OSError] = []

    def replace(path: Path, destination: Any) -> Path:
        error = PermissionError("synthetic persistent failure")
        error.winerror = winerror
        errors.append(error)
        raise error

    monkeypatch.setattr(capture, "_WINDOWS", windows, raising=False)
    monkeypatch.setattr(Path, "replace", replace)
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(time, "sleep", lambda duration: clock.__setitem__(0, clock[0] + duration))
    with pytest.raises(PermissionError) as raised:
        capture.persist(tmp_path, {"status": "running", "raw": "complete"})
    assert raised.value is errors[-1]
    assert target.read_bytes() == b"original"
    assert json.loads((tmp_path / "observed.json.part").read_text())["raw"] == "complete"
    if windows and winerror in (5, 32):
        assert 1 < len(errors) <= 40 and clock[0] <= 1.0
        rows = [
            json.loads(line) for line in (tmp_path / "checkpoint-io.jsonl").read_text().splitlines()
        ]
        assert rows[-1]["retryExhausted"] is True
    else:
        assert len(errors) == 1 and clock[0] == 0
        assert not (tmp_path / "checkpoint-io.jsonl").exists()


def test_diagnostic_append_error_preserves_original_replace_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original_open = Path.open
    error = PermissionError("original replace failure")
    error.winerror = 5

    def replace(path: Path, target: Any) -> Path:
        raise error

    def open_file(path: Path, *args: Any, **kwargs: Any) -> Any:
        if path.name == "checkpoint-io.jsonl":
            raise OSError("diagnostic append failure")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(capture, "_WINDOWS", True, raising=False)
    monkeypatch.setattr(Path, "replace", replace)
    monkeypatch.setattr(Path, "open", open_file)
    with pytest.raises(PermissionError) as raised:
        capture.persist(tmp_path, {"status": "running"})
    assert raised.value is error
    assert any("diagnostic append failure" in note for note in error.__notes__)
    assert (tmp_path / "observed.json.part").exists()
