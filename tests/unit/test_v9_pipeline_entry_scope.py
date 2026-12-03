"""Run the actual entry against a tiny synthetic export, never the original Nest app."""

import argparse
import importlib
import json
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest

from scripts.legacy_v9 import pipeline_capture as capture
from scripts.legacy_v9 import pipeline_launch as launch


def test_import_preserves_python_plane_index_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts.legacy_v5 import pipeline_capture as legacy

    monkeypatch.setattr(legacy, "ES", "http://127.0.0.1:59201")
    importlib.reload(capture)
    assert legacy.ES == "http://127.0.0.1:59201"


@pytest.mark.parametrize("mode", ["default", "no-review"])
def test_actual_launcher_entry_accepts_owned_pipeline_scope_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    exported, output = tmp_path / "export", tmp_path / "startup"
    (exported / "dist").mkdir(parents=True)
    output.mkdir()
    (exported / "package.json").write_text('{"type":"commonjs"}', encoding="utf-8")
    main = exported / "dist/main.js"
    main.write_text(
        'require("node:fs").writeFileSync(process.env.PIPELINE_PROBE_MARKER, "loaded");\n',
        encoding="utf-8",
    )
    args = argparse.Namespace(
        source_export=exported,
        manifest=tmp_path / "manifest",
        manifest_sha256=launch.BUILD_MANIFEST_SHA256,
        node="node",
        mode=mode,
        initialize_databases=False,
        prepare_only=False,
        output=output,
    )
    command: list[str] = []

    class Child:
        pid = 12345

        def wait(self) -> int:
            return 0

    def popen(value: list[str], **kwargs: Any) -> Child:
        command.extend(value)
        return Child()

    with monkeypatch.context() as patch:
        patch.setattr(launch, "verify_source", lambda *a: None)
        patch.setattr(launch, "digest", lambda *a: "a" * 64)
        patch.setattr(launch, "check_port", lambda *a: None)
        patch.setattr(launch, "prepare_databases", lambda *a, **kw: None)
        patch.setattr(launch, "prepare_vhost", lambda *a, **kw: None)
        patch.setattr(subprocess, "check_output", lambda *a, **kw: "v22.23.2")
        patch.setattr(subprocess, "Popen", popen)
        launch.launch(args, exported)
    marker = tmp_path / "main-loaded"
    environment = launch.synthetic_environment(mode) | {"PIPELINE_PROBE_MARKER": str(marker)}
    result = subprocess.run(
        command, cwd=exported, env=environment, capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
    assert marker.read_text(encoding="utf-8") == "loaded"
    runtime = json.loads((output / "runtime-start.json").read_text(encoding="utf-8"))
    assert "dist/main.js" in runtime["files"]
    ending = json.loads((output / "runtime-ending.json").read_text(encoding="utf-8"))
    assert ending["changed"] == []
    marker.unlink()
    rejected = subprocess.run(
        command,
        cwd=exported,
        env=environment
        | {
            "PORT": "43124",
            "POSTGRES_DB": "knowledge_hub_legacy_v9_http",
        },
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert rejected.returncode != 0
    assert not marker.exists(), "A rejected scope must fail before loading main"
    old_scope = environment | {
        "PORT": "43127",
        "POSTGRES_DB": "knowledge_hub_legacy_v9_pipeline",
        "MONGO_URI": "mongodb://127.0.0.1:57017/knowledge_hub_legacy_v9_pipeline?appName=kh-v9-pipeline-default",
        "RABBITMQ_URL": "amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/legacy-v9-pipeline",
        "REDIS_DB": "13",
    }
    historical = [
        old_scope,
        old_scope
        | {
            "POSTGRES_DB": "knowledge_hub_legacy_v9_pipeline_r002",
            "MONGO_URI": "mongodb://127.0.0.1:57017/knowledge_hub_legacy_v9_pipeline_r002?appName=kh-v9-pipeline-default",
            "RABBITMQ_URL": "amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/legacy-v9-pipeline-r002",
            "REDIS_DB": "4",
        },
        old_scope
        | {
            "PORT": "43128",
            "POSTGRES_DB": "knowledge_hub_legacy_v9_pipeline_no_review",
            "MONGO_URI": "mongodb://127.0.0.1:57017/knowledge_hub_legacy_v9_pipeline_no_review?appName=kh-v9-pipeline-no-review",
            "RABBITMQ_URL": "amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/legacy-v9-pipeline-no-review",
            "REDIS_DB": "14",
        },
    ]
    for prior in historical:
        rejected = subprocess.run(
            command, cwd=exported, env=prior, capture_output=True, text=True, timeout=10
        )
        assert rejected.returncode != 0
        assert not marker.exists(), "A preserved historical scope must fail before main"


@pytest.mark.parametrize(
    ("database", "owner"),
    [
        (5, "knowledge_hub_legacy_v9_pipeline_r003"),
        (6, "knowledge_hub_legacy_v9_pipeline_no_review_r002"),
    ],
)
def test_actual_redis_owner_entry_accepts_only_current_scopes(
    tmp_path: Path,
    database: int,
    owner: str,
) -> None:
    sdk = tmp_path / "node_modules/ioredis"
    sdk.mkdir(parents=True)
    (sdk / "index.js").write_text(
        "module.exports = class Redis {\n"
        ' constructor(options) { require("node:fs").writeFileSync(process.env.PIPELINE_REDIS_PROBE, JSON.stringify(options)); }\n'
        " async connect() {} async get() { return null; } async dbsize() { return 0; }\n"
        ' async set() { return "OK"; } disconnect() {}\n'
        "};\n",
        encoding="utf-8",
    )
    marker = tmp_path / "redis-options.json"
    environment = launch.node_environment() | {"PIPELINE_REDIS_PROBE": str(marker)}
    command = [
        "node",
        str(Path(launch.__file__).with_name("pipeline_redis_owner.cjs")),
        str(tmp_path),
    ]
    result = subprocess.run(
        [*command, str(database), owner, "initialize"],
        env=environment,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    options = json.loads(marker.read_text(encoding="utf-8"))
    assert (options["host"], options["port"], options["db"]) == ("127.0.0.1", 56380, database)
    marker.unlink()
    for old_db, old_owner in [
        (13, "knowledge_hub_legacy_v9_pipeline"),
        (4, "knowledge_hub_legacy_v9_pipeline_r002"),
        (14, "knowledge_hub_legacy_v9_pipeline_no_review"),
    ]:
        rejected = subprocess.run(
            [*command, str(old_db), old_owner, "verify"],
            env=environment,
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert rejected.returncode != 0
        assert not marker.exists(), "Historical Redis scope must fail before SDK construction"


async def test_all_reused_original_index_helpers_use_new_owned_es() -> None:
    from scripts.legacy_v5 import pipeline_capture as legacy

    old = legacy.ES
    requests: list[tuple[str, int | None]] = []

    def reply(request: httpx.Request) -> httpx.Response:
        requests.append((request.url.host, request.url.port))
        if request.method == "POST":
            return httpx.Response(200, json={"hits": {"hits": []}})
        return httpx.Response(404, json={"found": False})

    restore = capture.configure_index_scope()
    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
            await legacy.indexes(client, "synthetic-id")
            await legacy.await_index_state(client, "synthetic-id", None, "delete")
    finally:
        restore()
    assert requests == [("127.0.0.1", 59202)] * 4
    assert legacy.ES == old
