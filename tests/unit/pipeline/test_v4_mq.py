import hashlib
import json
from pathlib import Path

import pytest

from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.rabbitmq.client import RabbitMqClient
from knowledge_hub.modules.pipeline import models
from knowledge_hub.workers.document_pipeline import topology
from knowledge_hub.workers.document_pipeline.consumer import DocumentPipelineConsumer
from tests.support.v4_mq import tag

ORIGINAL = json.loads(Path("tests/fixtures/contracts/v4/mq/consumer.json").read_text("utf-8"))


def test_v4_two_ordered_topologies_have_all_original_routes():
    groups = topology.DOCUMENT_PIPELINE_TOPOLOGY[
        :2
    ]  # Immutable v4 subset; v5 tests assert all three.
    assert isinstance(groups, tuple)
    assert [(item.exchange, item.queue, item.routing_keys) for item in groups] == [
        (
            "rag.reindex.exchange",
            "kh.rag.reindex.queue",
            ("rag.reindex.by_ids", "rag.reindex.delete"),
        ),
        (
            "search.index.exchange",
            "kh.search.index.queue",
            ("search.index.document", "search.index.delete"),
        ),
    ]


async def test_v4_declaration_sequence_matches_fixed_original():
    trace = []

    class Queue:
        def __init__(self, name):
            self.name = name

        async def bind(self, exchange, route):
            trace.append(["bindQueue", self.name, exchange, route])

    class Channel:
        async def declare_exchange(self, name, kind, *, durable):
            trace.append(["assertExchange", name, kind, {"durable": durable}])
            return name

        async def declare_queue(self, name, *, durable):
            trace.append(["assertQueue", name, {"durable": durable}])
            return Queue(name)

    client = RabbitMqClient(
        Settings(rabbitmq_enabled=False), topology.DOCUMENT_PIPELINE_TOPOLOGY[:2]
    )
    await client._setup(Channel())
    assert trace == ORIGINAL["topology"]


def test_search_protocol_has_only_required_index_and_delete_methods():
    assert hasattr(models, "SearchIndex")
    assert {name for name in vars(models.SearchIndex) if not name.startswith("_")} == {
        "index_document",
        "delete_document",
    }


@pytest.mark.parametrize("case", ORIGINAL["observations"], ids=lambda case: case["id"])
async def test_v4_consumer_fields_and_log_conversion_before_dispatch(case, caplog):
    caplog.set_level("INFO", logger="knowledge_hub.workers.document_pipeline.consumer")
    callbacks, calls = {}, []

    class Rabbit:
        def register_handler(self, name, callback):
            callbacks[name] = callback

    class Handler:
        async def handle_rag_reindex(self, *args):
            calls.append(["rag", *tag(list(args))])

        async def handle_search_index(self, *args):
            calls.append(["search", *tag(list(args))])

    DocumentPipelineConsumer(Rabbit(), Handler())
    assert list(callbacks)[:2] == case["registrations"]
    assert list(callbacks)[2:] == ["kh.kg.graph.queue"]
    callback = callbacks[case["registrations"][0 if case["route"] == "rag" else 1]]
    if case["result"]["kind"] == "success":
        await callback(bytes.fromhex(case["bodyHex"]))
    else:
        with pytest.raises((TypeError, ValueError)) as caught:
            await callback(bytes.fromhex(case["bodyHex"]))
        if case["result"]["name"] == "TypeError":
            assert str(caught.value) == case["result"]["message"]
    assert calls == case["calls"]
    assert [
        record.message
        for record in caplog.records
        if record.name == "knowledge_hub.workers.document_pipeline.consumer"
    ] == case["logs"]


@pytest.mark.parametrize(
    "directory,name",
    [
        ("mq", "consumer"),
        ("mq", "broker"),
        ("orchestrator", "original"),
        ("orchestrator", "warnings"),
    ],
)
def test_v4_fixed_source_evidence_harness_and_build_provenance(directory, name):
    root = Path("tests/fixtures/contracts/v4")
    manifest = json.loads((root / directory / f"{name}-manifest.json").read_text("utf-8"))
    assert manifest["sourceCommit"] == "3199525bd11e7ea78de1c20217bb0b2ebab44420"
    assert (
        hashlib.sha256((root / directory / f"{name}.json").read_bytes()).hexdigest()
        == manifest["evidenceSha256"]
    )
    build_bytes = (root / "mq/source-build-manifest.json").read_bytes()
    assert hashlib.sha256(build_bytes).hexdigest() == manifest["buildManifestSha256"]
    build = json.loads(build_bytes)
    assert build["source_commit"] == manifest["sourceCommit"]
    records = {item["path"]: item for item in build["source_files"] + build["compiled_files"]}
    for item in manifest["files"] + manifest.get("extraFiles", []):
        assert records[item["file"]]["sha256"] == item["sha256"]
    for item in manifest["scripts"]:
        assert (
            hashlib.sha256((Path("scripts/legacy_v4") / item["file"]).read_bytes()).hexdigest()
            == item["sha256"]
        )
    if "proxy" in manifest:
        assert (
            hashlib.sha256(Path(manifest["proxy"]["file"]).read_bytes()).hexdigest()
            == manifest["proxy"]["sha256"]
        )
