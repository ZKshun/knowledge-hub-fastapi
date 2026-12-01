"""Hash the actual fixed-source records and separately check unchanged v4 submessages."""

import hashlib
import json
from pathlib import Path

import pytest

ROOT = Path("tests/fixtures/contracts/v5")


@pytest.mark.parametrize(
    "directory,name",
    [
        ("publish", "direct"),
        ("mq", "consumer"),
        ("mq", "broker"),
        ("orchestrator", "original"),
        ("reader", "original"),
    ],
)
def test_original_v5_artifacts_bind_fixed_build_lock_harness_and_input_bytes(directory, name):
    folder = ROOT / directory
    manifest = json.loads((folder / f"{name}-manifest.json").read_bytes())
    assert manifest["sourceCommit"] == "bb867d5e75d1c62d0d25243dd2f636492663b0fa"
    assert (
        hashlib.sha256((folder / f"{name}.json").read_bytes()).hexdigest()
        == manifest["evidenceSha256"]
    )
    build_bytes = (folder / "source-build-manifest.json").read_bytes()
    assert hashlib.sha256(build_bytes).hexdigest() == manifest["buildManifestSha256"]
    build = json.loads(build_bytes)
    assert build["source_commit"] == manifest["sourceCommit"]
    sources = {item["path"]: item for item in build["source_files"]}
    assert {"package.json", "pnpm-lock.yaml"} <= sources.keys()
    assert {
        "dist/mq/document-pipeline.publisher.js",
        "dist/mq/document-pipeline.consumer.js",
        "dist/mq/rabbitmq.service.js",
        "dist/pipeline/pipeline.orchestrator.js",
    } <= {item["path"] for item in build["compiled_files"]}
    for name, digest in manifest["gitSourceSha256"].items():
        assert sources[name]["git_blob_sha256"] == digest
    for item in manifest["scripts"]:
        assert (
            hashlib.sha256((Path("scripts/legacy_v5") / item["file"]).read_bytes()).hexdigest()
            == item["sha256"]
        )
    for item in manifest.get("inputs", []):
        assert hashlib.sha256(Path(item["file"]).read_bytes()).hexdigest() == item["sha256"]
    if "proxy" in manifest:
        assert (
            hashlib.sha256(Path(manifest["proxy"]["file"]).read_bytes()).hexdigest()
            == manifest["proxy"]["sha256"]
        )


def test_v5_source_recapture_preserves_v4_input_semantics_and_prior_submessages():
    current = json.loads((ROOT / "publish/direct.json").read_bytes())["observations"]
    prior_root = Path("tests/fixtures/contracts/v4/publish")
    prior = [
        *json.loads((prior_root / "direct.json").read_bytes())["observations"],
        *json.loads((prior_root / "length.json").read_bytes())["observations"],
    ]
    assert len(current) == len(prior) == 65
    for actual, original in zip(current, prior, strict=True):
        assert actual["inputCase"] == original
        calls = [item for item in actual["calls"] if item["exchange"] != "kg.graph.exchange"]
        assert len(calls) == len(original["calls"])
        for new_call, old_call in zip(calls, original["calls"], strict=True):
            assert (new_call["exchange"], new_call["routingKey"]) == (
                old_call["exchange"],
                old_call["routingKey"],
            )
            new_body, old_body = (
                bytes.fromhex(new_call["bodyHex"]),
                bytes.fromhex(old_call["bodyHex"]),
            )
            # Only the three independently generated task UUIDs vary between captures.
            new_uuid, old_uuid = json.loads(new_body)["taskId"], json.loads(old_body)["taskId"]
            assert new_body.replace(new_uuid.encode(), old_uuid.encode(), 1) == old_body, original[
                "name"
            ]


def test_supplemental_installed_sdk_inventory_is_hash_bound():
    data = (ROOT / "mq/dependencies.json").read_bytes()
    assert (
        hashlib.sha256(data).hexdigest()
        == "b28be600347f760efe64de9f68c829dab10d1b93ab768c85dfe630348e08f324"
    )
    inventory = json.loads(data)
    assert inventory["sourceCommit"] == "bb867d5e75d1c62d0d25243dd2f636492663b0fa"
    assert (
        inventory["recipeSha256"]
        == hashlib.sha256(
            Path("scripts/legacy_v5/mq_dependency_manifest.cjs").read_bytes()
        ).hexdigest()
    )
    assert [(item["name"], item["version"]) for item in inventory["packages"]] == [
        ("amqp-connection-manager", "5.0.0"),
        ("amqplib", "2.0.1"),
        ("typeorm", "0.3.27"),
        ("mongoose", "9.7.4"),
    ]
