"""Final diagnostic writes must not replace the original failing operation."""

import argparse
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from scripts.legacy_v9 import pipeline_capture as capture
from scripts.legacy_v9 import pipeline_launch as launch


@pytest.mark.parametrize("primary", [True, False])
async def test_capture_final_write_is_secondary_when_primary_exists(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    primary: bool,
) -> None:
    recipe = tmp_path / "recipe.py"
    recipe.write_text("synthetic recipe\n", encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text('{"source_files":[],"compiled_files":[]}', encoding="utf-8")
    args = argparse.Namespace(
        output=tmp_path / "evidence",
        source_export=tmp_path / "export",
        manifest=manifest,
        manifest_sha256=launch.BUILD_MANIFEST_SHA256,
        startup=tmp_path / "startup",
        mode="default",
    )
    monkeypatch.setattr(capture, "RECIPES", (str(recipe),))
    monkeypatch.setattr(capture, "verify_source", lambda *a: None)
    monkeypatch.setattr(capture, "verify_runtime", lambda *a: {"runtime": "same"})
    closed: list[bool] = []

    async def run(args: Any, record: Any, cleanup: Any) -> None:
        record["raw"] = "synthetic partial result"
        cleanup.append(("resource", lambda: closed.append(True)))
        capture.persist(args.output, record)
        if primary:
            raise ValueError("primary body error")

    original = capture.persist

    def persist(output: Path, record: dict[str, Any]) -> None:
        if record["status"] != "running":
            raise OSError("final observed write failed")
        original(output, record)

    monkeypatch.setattr(capture, "_run", run)
    monkeypatch.setattr(capture, "persist", persist)
    with pytest.raises(ValueError if primary else OSError):
        await capture.capture(args)
    assert closed == [True]
    run_record = json.loads((args.output / "capture-run.json").read_text(encoding="utf-8"))
    assert run_record["error"]["type"] == ("ValueError" if primary else "OSError")
    secondary = json.loads((args.output / "finalization-errors.json").read_text(encoding="utf-8"))
    assert secondary[-1]["phase"] == "observedWrite"
    assert secondary[-1]["type"] == "OSError"


@pytest.mark.parametrize("child_code", [7, 0])
def test_launcher_completed_write_preserves_child_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    child_code: int,
) -> None:
    output = tmp_path / "startup"
    args = argparse.Namespace(
        source_export=tmp_path / "export",
        manifest=tmp_path / "manifest",
        manifest_sha256=launch.BUILD_MANIFEST_SHA256,
        node="mock-node",
        mode="default",
        initialize_databases=False,
        prepare_only=False,
        output=output,
    )
    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", lambda *a, **kw: args)
    monkeypatch.setattr(launch, "verify_source", lambda *a: None)
    monkeypatch.setattr(launch, "digest", lambda *a: "a" * 64)
    monkeypatch.setattr(launch, "check_port", lambda *a: None)
    monkeypatch.setattr(launch, "prepare_databases", lambda *a, **kw: None)
    monkeypatch.setattr(launch, "prepare_vhost", lambda *a, **kw: None)
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: "v22.23.2")

    class Child:
        pid = 12345

        def wait(self) -> int:
            return child_code

    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: Child())
    original = launch.write_json

    def write(path: Path, value: object) -> None:
        if path.name == "completed.json":
            raise OSError("completed write failed")
        original(path, value)

    monkeypatch.setattr(launch, "write_json", write)
    with pytest.raises(subprocess.CalledProcessError if child_code else OSError):
        launch.main()
    run = json.loads((output / "launcher-evidence/capture-run.json").read_text(encoding="utf-8"))
    assert run["error"]["type"] == ("CalledProcessError" if child_code else "OSError")
    secondary = json.loads((output / "completion-errors.json").read_text(encoding="utf-8"))
    assert secondary[-1]["phase"] == "completedWrite" and secondary[-1]["type"] == "OSError"
