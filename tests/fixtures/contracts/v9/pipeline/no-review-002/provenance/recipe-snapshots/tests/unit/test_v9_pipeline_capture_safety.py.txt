"""Pipeline recipes retain failed attempts without Node or service access."""

import argparse
import base64
import json
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest

from scripts.legacy_v9 import pipeline_capture as capture
from scripts.legacy_v9 import pipeline_http, pipeline_identity
from scripts.legacy_v9 import pipeline_launch as launch


@pytest.mark.parametrize("mode", ["default", "no-review"])
async def test_authentication_reads_only_current_owned_redis_scope(
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    database = launch.REDIS_DATABASES[mode]
    owner = launch.DATABASES[mode][1]
    calls: list[tuple[str, int, int]] = []

    class FakeRedis:
        def __init__(self, *, host: str, port: int, db: int, **kwargs: Any) -> None:
            calls.append((host, port, db))

        async def __aenter__(self) -> "FakeRedis":
            return self

        async def __aexit__(self, *args: object) -> None:
            pass

        async def get(self, key: str) -> str:
            return owner if key == "_v9_pipeline_owner" else "synthetic-activation-token"

    async def request(*args: Any, **kwargs: Any) -> Any:
        if args[3] == "register-author":
            return {"userId": "synthetic-user", "emailVerificationRequired": True}
        assert args[3] == "activate-author"
        raise RuntimeError("scope checked; stop before remaining authentication")

    async def snapshot() -> dict[str, Any]:
        return {}

    monkeypatch.setattr(pipeline_identity, "Redis", FakeRedis)
    monkeypatch.setattr(pipeline_identity, "capture_request", request)
    state = pipeline_identity.Authentication({}, [], None, "synthetic-author", database)
    async with httpx.AsyncClient() as client:
        with pytest.raises(RuntimeError, match="scope checked"):
            await pipeline_identity.authenticate(
                client,
                "http://127.0.0.1",
                state,
                snapshot=snapshot,
                checkpoint=lambda: None,
            )
    assert calls == [("127.0.0.1", 56380, 5 if mode == "default" else 6)]


def test_pipeline_launch_preflight_retains_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "startup"
    args = argparse.Namespace(
        source_export=tmp_path / "export",
        manifest=tmp_path / "manifest",
        manifest_sha256=launch.BUILD_MANIFEST_SHA256,
        node="mock-node",
        mode="default",
        initialize_databases=True,
        prepare_only=False,
        output=output,
    )
    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", lambda *a, **kw: args)

    def fail(*args: object) -> None:
        raise ValueError("synthetic preflight mismatch")

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("No service may run after failed source preflight")

    monkeypatch.setattr(launch, "verify_source", fail)
    monkeypatch.setattr(launch, "prepare_databases", forbidden)
    monkeypatch.setattr(launch, "prepare_vhost", forbidden)
    with pytest.raises(ValueError, match="synthetic preflight"):
        launch.main()
    record = json.loads((output / "completed.json").read_text(encoding="utf-8"))
    assert record["error"]["message"] == "synthetic preflight mismatch"
    assert record["started"] and record["finished"]
    run = json.loads((output / "launcher-evidence/capture-run.json").read_text(encoding="utf-8"))
    assert run["status"] == "failed" and run["bindingsBefore"] and run["bindingsAfter"]


@pytest.mark.parametrize("mode", ["default", "no-review"])
def test_pipeline_environment_is_loopback_and_has_no_node_preload(
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    monkeypatch.setenv("NODE_OPTIONS", "--require=C:/synthetic-unbound.cjs")
    monkeypatch.setenv("NODE_PATH", "C:/synthetic-modules")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    monkeypatch.setenv("LANGSMITH_ENDPOINT", "https://synthetic.invalid")
    environment = launch.synthetic_environment(mode)
    preload = ("NODE_OPTIONS" in environment, "NODE_PATH" in environment)
    assert preload == (False, False)
    tracing_keys = [key for key in environment if key.startswith(("LANGCHAIN_", "LANGSMITH_"))]
    assert tracing_keys == []
    ports = tuple(environment[key] for key in ("PORT", "REDIS_PORT", "REDIS_DB", "MAIL_PORT"))
    assert ports == (
        ("43127", "56380", "5", "58118") if mode == "default" else ("43128", "56380", "6", "58118")
    )
    endpoints = tuple(
        environment[key].startswith(prefix)
        for key, prefix in (
            ("EMBEDDING_BASE_URL", "http://127.0.0.1:58113/"),
            ("OPENAI_BASE_URL", "http://127.0.0.1:58114/"),
            ("ELASTICSEARCH_NODE", "http://127.0.0.1:59202"),
            ("NEO4J_URI", "bolt://127.0.0.1:57687"),
        )
    )
    assert endpoints == (True, True, True, True)


async def test_http_raw_failure_is_checkpointed_before_status_assertion() -> None:
    records: list[dict[str, Any]] = []
    saved: list[dict[str, Any]] = []

    async def snapshot() -> dict[str, Any]:
        return {"postgres": {"teams": []}}

    def checkpoint() -> None:
        saved.append(json.loads(json.dumps(records[-1])))

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                500,
                content=b'{"message":"synthetic failure"}',
                headers={"content-type": "application/json"},
            )
        )
    ) as client:
        with pytest.raises(httpx.HTTPStatusError):
            await pipeline_http.request(
                client,
                "http://synthetic.invalid",
                records,
                "fail",
                "POST",
                "/teams",
                {},
                snapshot=snapshot,
                checkpoint=checkpoint,
                phase="management-before",
            )
    record = records[0]
    assert base64.b64decode(record["responseBase64"]) == b'{"message":"synthetic failure"}'
    assert record["phase"] == "management-before" and record["before"] == record["after"]
    assert any(item.get("stage") == "response" and "failure" not in item for item in saved)
    assert record["failure"]["type"] == "HTTPStatusError" and record["finished"]


async def test_http_network_error_survives_after_snapshot_error() -> None:
    records: list[dict[str, Any]] = []
    calls = 0

    async def snapshot() -> dict[str, Any]:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("secondary snapshot error")
        return {}

    def network(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("primary network error", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(network)) as client:
        with pytest.raises(httpx.ConnectError, match="primary network"):
            await pipeline_http.request(
                client,
                "http://synthetic.invalid",
                records,
                "fail",
                "GET",
                "/auth/me",
                snapshot=snapshot,
                checkpoint=lambda: None,
            )
    assert records[0]["failure"]["message"] == "primary network error"
    assert records[0]["afterFailure"]["message"] == "secondary snapshot error"


@pytest.mark.parametrize("phase", ["body", "postflight", "cleanup", "recipe-drift"])
async def test_pipeline_failure_retains_run_raw_and_all_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    phase: str,
) -> None:
    recipe = tmp_path / "recipe.py"
    recipe.write_text("before\n", encoding="utf-8")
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
    closed: list[str] = []

    def close(name: str) -> None:
        closed.append(name)
        if phase in ("body", "cleanup") and name == "second":
            raise RuntimeError("secondary cleanup error")

    async def run(args: Any, record: Any, cleanup: Any) -> None:
        record["raw"] = {"status": 500, "responseBase64": "dHJ1ZQ=="}
        cleanup.extend([("first", lambda: close("first")), ("second", lambda: close("second"))])
        capture.persist(args.output, record)
        print("synthetic progress retained")
        if phase == "body":
            raise ValueError("primary body error")
        if phase == "recipe-drift":
            recipe.write_text("after\n", encoding="utf-8")

    def verify(*args: Any) -> None:
        if phase in ("body", "postflight"):
            raise RuntimeError("secondary source postflight error")

    monkeypatch.setattr(capture, "_run", run)
    monkeypatch.setattr(capture, "verify_source", verify)
    monkeypatch.setattr(capture, "verify_runtime", lambda *a: {"runtime": "same"})
    with pytest.raises((ValueError, RuntimeError)) as error:
        await capture.capture(args)
    if phase == "body":
        assert str(error.value) == "primary body error"
    record = json.loads((args.output / "observed.json").read_text(encoding="utf-8"))
    run_record = json.loads((args.output / "capture-run.json").read_text(encoding="utf-8"))
    assert record["status"] == run_record["status"] == "failed"
    assert record["raw"]["status"] == 500 and closed == ["second", "first"]
    assert record["started"] and record["finished"]
    assert run_record["bindingsBefore"] and run_record["bindingsAfter"]
    assert not (args.output / "manifest.json").exists()
    assert "synthetic progress retained" in (args.output / "stdout.log").read_text(encoding="utf-8")
    if phase == "recipe-drift":
        assert run_record["bindingDrift"] is True


def test_pipeline_child_exit_is_recorded_and_nonzero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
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
            return 7

    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: Child())
    with pytest.raises(subprocess.CalledProcessError):
        launch.main()
    completed = json.loads((output / "completed.json").read_text(encoding="utf-8"))
    assert completed["exitCode"] == 7 and completed["nodePid"] == 12345
    assert (output / "stdout.log").exists() and (output / "stderr.log").exists()


async def test_management_plan_has_valid_dtos_real_permission_and_ordered_cleanup() -> None:
    from scripts.legacy_v9 import pipeline_management
    from scripts.legacy_v9.pipeline_identity import Authentication

    class Plan:
        def __init__(self) -> None:
            self.authentication = Authentication({}, [], "author-id", "synthetic-author", 5)
            self.bindings: dict[str, str] = {}
            self.calls: list[dict[str, Any]] = []

        def checkpoint(self) -> None:
            pass

        async def manage(
            self,
            name: str,
            method: str,
            path: str,
            body: Any = None,
            *,
            actor: str | None = "admin",
            expected_status: int | None = None,
        ) -> Any:
            self.calls.append(
                {
                    "name": name,
                    "method": method,
                    "path": path,
                    "body": body,
                    "actor": actor,
                    "status": expected_status,
                }
            )
            if name == "login-admin":
                return {
                    "accessToken": "synthetic-admin",
                    "userInfo": {"userId": "admin-id", "roles": ["ROLE_ADMIN"]},
                }
            if name.startswith("create-permission"):
                return {"id": name, "permissionCode": body["permissionCode"]}
            if name.startswith("create-"):
                return {"id": name}
            if name == "old-bearer-union-permissions":
                return {
                    "permissions": [
                        self.bindings["firstPermissionCode"],
                        self.bindings["secondPermissionCode"],
                        "system:permission",
                    ]
                }
            if name in ("leader-is-not-member", "member-count-one"):
                return {"memberCount": 0 if name == "leader-is-not-member" else 1}
            return {}

    plan = Plan()
    await pipeline_management.setup(plan)
    await pipeline_management.cleanup(plan)
    calls = {row["name"]: row for row in plan.calls}
    assert len(calls) == len(plan.calls) == 31
    for name in ("first", "second"):
        assert calls["create-permission-" + name]["body"]["permissionType"] == 3
    direct = calls["assign-author-direct-permissions"]["body"]["permissionIds"]
    assert direct == ["create-permission-second", "create-permission-first", "4000000000000000023"]
    denied = calls["permission-code-does-not-bypass-role"]
    assert (denied["path"], denied["actor"], denied["status"]) == ("/permissions/list", "user", 403)
    names = list(calls)
    assert (
        names.index("clear-author-custom-role")
        < names.index("role-fk-remains-after-user-unbind")
        < names.index("clear-role-permissions")
        < names.index("delete-custom-role")
    )
    assert calls["role-fk-remains-after-user-unbind"]["status"] == 500
    assert names.index("delete-child-team") < names.index("delete-parent-team")


@pytest.mark.parametrize("kind", ["embedding", "chat"])
def test_model_provider_matches_existing_controlled_result(kind: str) -> None:
    from scripts.legacy_v3.embedding_server import synthetic_vector
    from scripts.legacy_v5.chat_server import synthetic_response
    from scripts.legacy_v9.pipeline_model_server import result

    if kind == "chat":
        request = {"model": "qwen-plus", "messages": [{"role": "user", "content": "synthetic"}]}
        assert result(kind, "/v1/chat/completions", request) == synthetic_response(request)
    else:
        status, response = result(
            kind, "/v1/embeddings", {"model": "synthetic-v9", "input": "synthetic", "dimensions": 4}
        )
        assert status == 200
        assert response["data"] == [
            {"object": "embedding", "index": 0, "embedding": synthetic_vector("synthetic", 4)}
        ]


@pytest.mark.parametrize("kind", ["embedding", "chat"])
def test_model_provider_preserves_intended_failures(kind: str) -> None:
    from scripts.legacy_v9.pipeline_model_server import result

    body = (
        {"model": "synthetic-v9", "input": "__KH_SYNTHETIC_EMBEDDING_ERROR__"}
        if kind == "embedding"
        else {"model": "qwen-plus", "messages": [{"content": "__KH_SYNTHETIC_KG_ERROR__"}]}
    )
    status, response = result(
        kind, "/v1/chat/completions" if kind == "chat" else "/v1/embeddings", body
    )
    assert status == 400 and response["error"]["type"] == "fixture_error"
