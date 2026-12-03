"""Collector failures retain diagnostics without invoking Node or any service."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.legacy_v9 import http_capture, http_sdk_capture
from scripts.legacy_v9.http_launch import BUILD_MANIFEST_SHA256


@pytest.mark.parametrize("failure", ["child", "postflight", "recipe-drift"])
def test_sdk_failure_retains_run_and_streams(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    output = tmp_path / "evidence"
    module = tmp_path / "scripts/legacy_v9/http_sdk_capture.py"
    for name in (
        "http_sdk_capture.py",
        "http_sdk.cjs",
        "http_dto_cases.py",
        "http_launch.py",
        "http_evidence.py",
    ):
        file = module.with_name(name)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("synthetic recipe\n")
    old = tmp_path / "scripts/legacy_v8/http_dto_cases.py"
    old.parent.mkdir(parents=True)
    old.write_text("synthetic old input recipe\n")
    manifest = tmp_path / ".local/v9-source-build-manifest.json"
    manifest.parent.mkdir()
    manifest.write_text('{"source_files":[],"compiled_files":[]}')
    monkeypatch.setattr(http_sdk_capture, "ROOT", tmp_path)
    monkeypatch.setattr(http_sdk_capture, "__file__", str(module))
    monkeypatch.setattr(http_sdk_capture, "inputs", lambda: {"dtos": []})
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: "v22.23.2\n")
    calls = 0

    def verify(*args: object) -> None:
        nonlocal calls
        calls += 1
        if failure == "postflight" and calls == 2:
            raise ValueError("synthetic postflight source mismatch")

    def child(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        if failure == "child":
            raise subprocess.CalledProcessError(7, command, b"child stdout", b"child stderr")
        Path(command[-1]).write_text("{}\n")
        if failure == "recipe-drift":
            module.write_text("changed during synthetic child\n")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(http_sdk_capture, "verify_source", verify)
    monkeypatch.setattr(subprocess, "run", child)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "sdk",
            "--output",
            str(output),
            "--manifest-sha256",
            BUILD_MANIFEST_SHA256,
        ],
    )
    with pytest.raises((ValueError, RuntimeError, subprocess.CalledProcessError)):
        http_sdk_capture.main()
    record = json.loads((output / "capture-run.json").read_text())
    assert record["status"] == "failed"
    assert record["started"] and record["finished"]
    assert record["bindingsBefore"] and record["bindingsAfter"]
    assert (output / "stdout.log").exists() and (output / "stderr.log").exists()
    assert not (output / "manifest.json").exists()
    if failure == "child":
        assert record["error"]["returncode"] == 7
        assert "child stdout" in (output / "stdout.log").read_text()
        assert "child stderr" in (output / "stderr.log").read_text()
    if failure == "recipe-drift":
        assert record["bindingsBefore"] != record["bindingsAfter"]


def test_http_preflight_failure_retains_record_without_touching_services(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "http-failure"
    monkeypatch.setattr(http_capture, "ROOT", tmp_path)

    def verify(*args: object) -> None:
        raise ValueError("synthetic preflight source mismatch")

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("A preflight failure must not invoke a service")

    monkeypatch.setattr(http_capture, "verify_source", verify)
    monkeypatch.setattr(http_capture, "prepare_databases", forbidden)
    with pytest.raises(ValueError, match="synthetic preflight"):
        http_capture.capture("default", output, "a" * 64, tmp_path / "startup")
    record = json.loads((output / "capture-run.json").read_text())
    assert record["status"] == "failed"
    assert record["bindingsBefore"] and record["bindingsAfter"]
    assert "synthetic preflight" in record["error"]["message"]
    assert (output / "stdout.log").exists() and (output / "stderr.log").exists()


def test_http_recipe_drift_fails_and_retains_both_bindings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = tmp_path / "scripts/legacy_v9/http_capture.py"
    module.parent.mkdir(parents=True)
    module.write_text("before\n")
    monkeypatch.setattr(http_capture, "ROOT", tmp_path)
    monkeypatch.setattr(http_capture, "__file__", str(module))

    def mutate(*args: object) -> None:
        module.write_text("after\n")
        print("synthetic HTTP progress")

    monkeypatch.setattr(http_capture, "_capture", mutate)
    output = tmp_path / "drift"
    with pytest.raises(RuntimeError, match="binding drift"):
        http_capture.capture("default", output, "a" * 64, tmp_path / "startup")
    record = json.loads((output / "capture-run.json").read_text())
    assert record["status"] == "failed" and record["bindingDrift"]
    assert record["bindingsBefore"] != record["bindingsAfter"]
    assert "synthetic HTTP progress" in (output / "stdout.log").read_text()
    assert not (output / "manifest.json").exists()


def test_permission_success_inputs_include_required_type() -> None:
    from scripts.legacy_v9.http_cases import permission_cases
    from scripts.legacy_v9.http_dto_cases import specifications

    creates = [
        case for case in permission_cases() if case.method == "POST" and case.path == "/permissions"
    ]
    assert len(creates) == 3
    assert all(json.loads(bytes.fromhex(case.body_hex))["permissionType"] == 2 for case in creates)
    create = next(spec for spec in specifications() if spec.name == "CreatePermissionDto")
    assert create.base["permissionType"] == 2
