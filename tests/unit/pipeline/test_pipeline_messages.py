import hashlib
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.integrations.rabbitmq.json_codec import UNDEFINED, encode_json
from knowledge_hub.modules.documents.models import Document
from knowledge_hub.workers.document_pipeline.consumer import DocumentPipelineConsumer
from knowledge_hub.workers.document_pipeline.publisher import DocumentPipelinePublisher

ROOT = Path(__file__).parents[2] / "fixtures/contracts/v3/mq"
ORIGINAL = json.loads((ROOT / "messages.json").read_text("utf-8"))


def _tag(value):
    if value is UNDEFINED:
        return {"$js": "undefined"}
    if isinstance(value, float) and not math.isfinite(value):
        return {"$js": "NaN" if math.isnan(value) else "Infinity" if value > 0 else "-Infinity"}
    if isinstance(value, list | tuple):
        return [_tag(item) for item in value]
    if isinstance(value, dict):
        return {key: _tag(item) for key, item in value.items()}
    return value


def _untag(value):
    if isinstance(value, dict) and set(value) == {"$js"}:
        return float(value["$js"])
    if isinstance(value, list):
        return [_untag(item) for item in value]
    if isinstance(value, dict):
        return {key: _untag(item) for key, item in value.items()}
    return value


class RecordingRabbit:
    def __init__(self, result=True):
        self.result = result
        self.registrations = {}
        self.published = []

    def register_handler(self, queue, handler):
        self.registrations[queue] = handler

    async def publish(self, exchange, routing_key, payload):
        self.published.append((exchange, routing_key, payload))
        return self.result


class RecordingOrchestrator:
    def __init__(self):
        self.calls = []

    async def handle_rag_reindex(self, message_type, document_ids=None):
        self.calls.append(_tag([message_type, document_ids]))


@pytest.mark.parametrize("case", ORIGINAL["observations"], ids=lambda case: case["id"])
async def test_original_callback_arguments_and_failure_boundary(case):
    rabbit, orchestrator = RecordingRabbit(), RecordingOrchestrator()
    DocumentPipelineConsumer(rabbit, orchestrator)
    # v4 adds the separately tested Search registration; retain the v3 RAG sub-contract.
    assert list(rabbit.registrations)[:1] == case["registrations"]
    callback = next(iter(rabbit.registrations.values()))
    if case["ok"]:
        await callback(bytes.fromhex(case["bodyHex"]))
    else:
        # Syntax failure is internal: preserve rejection/no invocation rather than
        # exporting Python JSONDecodeError wording as an HTTP error contract.
        with pytest.raises((ValueError, TypeError)):
            await callback(bytes.fromhex(case["bodyHex"]))
    assert orchestrator.calls == case["calls"]


@pytest.mark.parametrize("case", ORIGINAL["publisher"])
async def test_original_publisher_shape_uuid_and_false_transport_result(case, caplog):
    caplog.set_level("INFO", logger="knowledge_hub.workers.document_pipeline.publisher")
    rabbit = RecordingRabbit(case["transportResult"])
    result = await DocumentPipelinePublisher(rabbit).after_publish(
        Document(
            id=DocumentId("18446744073709551615"),
            title="Synthetic publication",
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
            updated_at=datetime(2026, 1, 1, tzinfo=UTC),
        ),
        "Synthetic content",
    )
    assert result is None
    assert len(rabbit.published) == 3
    kg_exchange, kg_route, kg_payload = rabbit.published[2]
    assert (kg_exchange, kg_route) == ("kg.graph.exchange", "kg.graph.build.by_ids")
    assert kg_payload["type"] == "BUILD_BY_DOC_IDS"
    assert kg_payload["documentIds"] == ["18446744073709551615"]
    assert UUID(kg_payload["taskId"]).version == 4
    exchange, routing, payload = rabbit.published[0]
    original_exchange, original_routing, original_payload = case["calls"][0]
    assert (exchange, routing) == (original_exchange, original_routing)
    assert list(payload) == list(original_payload)
    assert UUID(payload["taskId"]).version == UUID(original_payload["taskId"]).version == 4
    assert {key: value for key, value in payload.items() if key != "taskId"} == {
        key: value for key, value in original_payload.items() if key != "taskId"
    }
    outcome = "已投递" if case["transportResult"] else "投递失败"
    assert (
        f"RAG 重建索引{outcome}：documentId=18446744073709551615, taskId={payload['taskId']}"
        in caplog.messages
    )


@pytest.mark.parametrize("case", ORIGINAL["encoded"])
def test_original_channel_wrapper_json_bytes(case):
    assert encode_json(_untag(case["value"])) == bytes.fromhex(case["bodyHex"])


def test_original_message_evidence_hash():
    manifest = json.loads((ROOT / "messages-manifest.json").read_text("utf-8"))
    assert (
        hashlib.sha256((ROOT / "messages.json").read_bytes()).hexdigest()
        == manifest["evidenceSha256"]
    )
