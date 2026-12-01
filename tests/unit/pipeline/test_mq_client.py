import hashlib
import json
from pathlib import Path

import pytest

from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.rabbitmq.client import RabbitMqClient
from knowledge_hub.workers.document_pipeline.topology import DOCUMENT_PIPELINE_TOPOLOGY

ROOT = Path(__file__).parents[2] / "fixtures/contracts/v3/mq"


def test_shared_json_boundary_keeps_the_same_undefined_and_callable_exports():
    from knowledge_hub.core import json_values
    from knowledge_hub.integrations.rabbitmq import json_codec

    for name in ("UNDEFINED", "decode_json", "encode_json", "number_text"):
        assert getattr(json_codec, name) is getattr(json_values, name)


async def test_disabled_client_does_not_connect_or_accept_publications():
    original = json.loads((ROOT / "broker-002/broker.json").read_text("utf-8"))["disabled"]
    client = RabbitMqClient(Settings(rabbitmq_enabled=False), DOCUMENT_PIPELINE_TOPOLOGY)
    assert client.is_enabled is original["enabled"]
    await client.initialize()
    assert await client.publish("unused", "unused", {}) is original["published"]
    await client.close()


def test_broker_evidence_and_recording_recipe_hashes():
    manifest = json.loads((ROOT / "broker-002/broker-manifest.json").read_text("utf-8"))
    assert manifest["sourceSha"] == "96707be645ed649dbf306b2c8585016dbb4f7ebc"
    assert (
        hashlib.sha256((ROOT / "broker-002/broker.json").read_bytes()).hexdigest()
        == manifest["evidenceSha256"]
    )
    scripts = Path(__file__).parents[3] / "scripts/legacy_v3"
    for record in manifest["scripts"]:
        assert (
            hashlib.sha256((scripts / record["file"]).read_bytes()).hexdigest() == record["sha256"]
        )


@pytest.mark.parametrize("name", ["messages", "initial", "heartbeat"])
def test_supplemental_original_evidence_and_recipe_hashes(name):
    manifest = json.loads((ROOT / f"{name}-manifest.json").read_text("utf-8"))
    assert manifest["sourceSha"] == "96707be645ed649dbf306b2c8585016dbb4f7ebc"
    assert (
        hashlib.sha256((ROOT / f"{name}.json").read_bytes()).hexdigest()
        == manifest["evidenceSha256"]
    )
    scripts = Path(__file__).parents[3] / "scripts/legacy_v3"
    records = manifest.get("scripts") or [
        {"file": f"mq_{name}_capture.cjs", "sha256": manifest["scriptSha256"]}
    ]
    for record in records:
        assert (
            hashlib.sha256((scripts / record["file"]).read_bytes()).hexdigest() == record["sha256"]
        )
