"""No Node/database calls: launcher status and actual child-environment boundaries."""

import argparse
import io
import json
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO

import pytest

from scripts.legacy_v9 import http_launch as launch
from scripts.legacy_v9 import http_sdk_capture as sdk


@pytest.mark.parametrize("child_code,postflight_fails", [(7, False), (0, True)])
def test_launch_failure_retains_completed_then_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, child_code: int, postflight_fails: bool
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
    monkeypatch.setattr(launch, "digest", lambda p: "a" * 64)
    monkeypatch.setattr(launch, "check_port", lambda *a: None)
    monkeypatch.setattr(launch, "prepare_databases", lambda *a, **kw: None)
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **kw: "v22.23.2")
    checks = 0

    def verify(*args: object) -> None:
        nonlocal checks
        checks += 1
        if checks == 2 and postflight_fails:
            raise ValueError("synthetic launcher postflight failure")

    class Child:
        pid = 12345

        def wait(self) -> int:
            return child_code

    monkeypatch.setattr(launch, "verify_source", verify)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: Child())
    with pytest.raises((subprocess.CalledProcessError, ValueError)):
        launch.main()
    completed = json.loads((output / "completed.json").read_text())
    assert completed["exitCode"] == child_code and completed["finished"]
    assert (output / "stdout.log").exists() and (output / "stderr.log").exists()
    if postflight_fails:
        assert "postflight failure" in completed["error"]["message"]


@pytest.mark.parametrize("mode", ["default", "email-verify", "no-review"])
def test_http_environment_removes_node_preload_controls(
    monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    monkeypatch.setenv("NODE_OPTIONS", "--require=C:/synthetic-unbound.cjs")
    monkeypatch.setenv("NODE_PATH", "C:/synthetic-modules")
    environment = launch.synthetic_environment(mode)
    preload_flags = ("NODE_OPTIONS" in environment, "NODE_PATH" in environment)
    assert preload_flags == (False, False)
    owned_ports = environment["REDIS_PORT"] == "56380" and environment["MAIL_PORT"] == "58118"
    assert owned_ports


def test_sdk_actual_child_and_version_environments_remove_preloads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NODE_OPTIONS", "--require=C:/synthetic-unbound.cjs")
    monkeypatch.setenv("NODE_PATH", "C:/synthetic-modules")
    output = tmp_path / "sdk"
    output.mkdir()
    args = argparse.Namespace(
        output=output, node="mock-node", manifest_sha256=launch.BUILD_MANIFEST_SHA256
    )
    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", lambda *a, **kw: args)
    monkeypatch.setattr(sdk, "digest", lambda p: "a" * 64)
    monkeypatch.setattr(sdk, "verify_source", lambda *a: None)
    monkeypatch.setattr(sdk, "verify_sdk_bindings", lambda *a: None)
    monkeypatch.setattr(sdk, "inputs", lambda: {"dtos": []})

    @contextmanager
    def evidence(*args: object) -> Iterator[tuple[TextIO, TextIO]]:
        yield io.StringIO(), io.StringIO()

    monkeypatch.setattr(sdk, "evidence_run", evidence)
    checked: list[str] = []

    def check_env(name: str, kwargs: dict[str, object]) -> None:
        env = kwargs.get("env")
        if not isinstance(env, dict):
            raise AssertionError("Expected an explicit child environment mapping")
        preload_flags = ("NODE_OPTIONS" in env, "NODE_PATH" in env)
        assert preload_flags == (False, False)
        checked.append(name)

    def version(*args: object, **kwargs: object) -> str:
        check_env("version", kwargs)
        return "v22.23.2"

    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        check_env("collector", kwargs)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "check_output", version)
    monkeypatch.setattr(subprocess, "run", run)
    sdk.main()
    assert checked == ["version", "collector"]


def test_redis_owner_actual_child_environment_removes_preloads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NODE_OPTIONS", "--require=C:/synthetic-unbound.cjs")
    monkeypatch.setenv("NODE_PATH", "C:/synthetic-modules")

    class StopBeforeDatabase(Exception):
        pass

    def run(*args: object, **kwargs: object) -> None:
        env = kwargs.get("env")
        if not isinstance(env, dict):
            raise AssertionError("Expected an explicit child environment mapping")
        preload_flags = ("NODE_OPTIONS" in env, "NODE_PATH" in env)
        assert preload_flags == (False, False)
        raise StopBeforeDatabase

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(StopBeforeDatabase):
        launch.prepare_databases(tmp_path, "default", initialize=False)
