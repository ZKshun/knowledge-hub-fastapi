import json
from pathlib import Path

import pytest

from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.rabbitmq.client import RabbitMqClient
from knowledge_hub.workers.document_pipeline.consumer import DocumentPipelineConsumer
from knowledge_hub.workers.document_pipeline.topology import DOCUMENT_PIPELINE_TOPOLOGY
from tests.support.v4_mq import tag

ORIGINAL = json.loads(Path("tests/fixtures/contracts/v5/mq/consumer.json").read_bytes())


async def test_original_v5_topology_has_three_groups_and_six_bindings_in_order():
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
        Settings(_env_file=None, rabbitmq_enabled=False), DOCUMENT_PIPELINE_TOPOLOGY
    )
    await client._setup(Channel())
    assert trace == ORIGINAL["topology"]


@pytest.mark.parametrize("case", ORIGINAL["observations"], ids=lambda item: item["id"])
async def test_original_v5_raw_callbacks_and_log_interpolation(case, caplog):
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

        async def handle_kg_build(self, *args):
            calls.append(["kg", *tag(list(args))])

    DocumentPipelineConsumer(Rabbit(), Handler())
    assert list(callbacks) == case["registrations"]
    route_index = ["rag", "search", "kg"].index(case["route"])
    callback = callbacks[case["registrations"][route_index]]
    if case["result"]["kind"] == "success":
        await callback(bytes.fromhex(case["bodyHex"]))
    else:
        with pytest.raises((TypeError, ValueError)) as caught:
            await callback(bytes.fromhex(case["bodyHex"]))
        if case["result"]["name"] == "TypeError":
            assert str(caught.value) == case["result"]["message"]
    assert calls == case["calls"]
    assert [
        item.message
        for item in caplog.records
        if item.name == "knowledge_hub.workers.document_pipeline.consumer"
    ] == case["logs"]
