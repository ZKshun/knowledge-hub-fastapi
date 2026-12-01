"""Real isolated RabbitMQ; source-equivalent graph/reader DI, never a graph database."""

import asyncio
import json
import os
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import aio_pika
import httpx
import pytest
from pydantic import SecretStr

from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.rabbitmq.client import RabbitMqClient
from knowledge_hub.modules.pipeline.models import PipelineDocument
from knowledge_hub.modules.pipeline.orchestrator import PipelineOrchestrator
from knowledge_hub.workers.document_pipeline.consumer import DocumentPipelineConsumer
from knowledge_hub.workers.document_pipeline.topology import DOCUMENT_PIPELINE_TOPOLOGY
from scripts.legacy_v5.mq_probe import AmqpProbeProxy, prepare_vhost, wait_until

ORIGINAL = json.loads(Path("tests/fixtures/contracts/v5/mq/broker.json").read_bytes())
pytestmark = pytest.mark.skipif(os.getenv("KH_RUN_MQ_TESTS") != "1", reason="isolated MQ opt-in")


def terminals(proxy, start):
    return [
        item
        for item in proxy.methods[start:]
        if item["direction"] == "client" and item["classId"] == 60 and item["methodId"] in {80, 120}
    ]


@pytest.fixture
async def broker():
    url = await prepare_vhost()
    proxy = AmqpProbeProxy(55672)
    port = await proxy.start()
    parts = urlsplit(url)
    proxied = urlunsplit(parts._replace(netloc=parts.netloc.rsplit(":", 1)[0] + f":{port}"))
    connection = await aio_pika.connect(url)
    channel = await connection.channel()
    rabbit = RabbitMqClient(
        Settings(_env_file=None, rabbitmq_url=SecretStr(proxied), rabbitmq_connect_timeout_ms=5000),
        DOCUMENT_PIPELINE_TOPOLOGY,
    )
    try:
        yield rabbit, channel, proxy, url
    finally:
        await rabbit.close()
        await connection.close()
        await proxy.close()


def make_reader(trace, state):
    def document(identity):
        return PipelineDocument(
            id=identity,
            title="Synthetic " + identity,
            content="Synthetic body",
            status=0 if identity == "1" else 1,
        )

    class Reader:
        async def get_document(self, identity):
            trace.append(["pg", identity])
            if state["failure"] == "load":
                raise RuntimeError("synthetic load failure")
            if identity not in ["1", "2"]:
                return None
            trace.append(["mongo", identity])
            return document(identity)

        async def list_published_documents(self):
            trace.append(["all-pg"])
            if state["failure"] == "load":
                raise RuntimeError("synthetic load failure")
            trace.append(["mongo", "2"])
            return [document("2")]

    return Reader()


def make_graph(trace, state):
    class Graph:
        async def delete_for_document(self, identity):
            trace.append(["delete", identity])
            if state["failure"] == "delete" and identity == "2":
                raise RuntimeError("synthetic delete rejection")

        async def build_batch(self, documents):
            trace.append(["batch", [[item.id, item.status] for item in documents]])
            if state["failure"] == "batch":
                raise RuntimeError("synthetic batch rejection")

    return Graph()


async def test_original_v5_six_bindings_kg_raw_dispatch_and_terminal_flags(broker):
    rabbit, channel, proxy, url = broker
    trace, state = [], {"failure": None}

    DocumentPipelineConsumer(
        rabbit,
        PipelineOrchestrator(
            make_reader(trace, state),
            object(),
            object(),
            object(),
            object(),
            make_graph(trace, state),
        ),
    )
    await rabbit.initialize()
    async with httpx.AsyncClient(
        auth=(os.environ["KH_MQ_MANAGEMENT_USER"], os.environ["KH_MQ_MANAGEMENT_PASSWORD"])
    ) as client:
        response = await client.get("http://127.0.0.1:55673/api/bindings/" + urlsplit(url).path[1:])
        response.raise_for_status()
    actual = [
        {key: item[key] for key in ("source", "destination", "routing_key")}
        for item in response.json()
        if item["source"] in {group.exchange for group in DOCUMENT_PIPELINE_TOPOLOGY}
    ]
    assert sorted(actual, key=str) == sorted(ORIGINAL["topology"], key=str)
    exchange = await channel.get_exchange("kg.graph.exchange")
    for case in ORIGINAL["observations"]:
        state["failure"] = case.get("failure")
        start, start_trace = len(proxy.methods), len(trace)
        await exchange.publish(
            aio_pika.Message(
                bytes.fromhex(case["bodyHex"]), content_type="application/json", delivery_mode=2
            ),
            case["routingKey"],
        )
        await wait_until(lambda start=start: bool(terminals(proxy, start)))
        terminal = terminals(proxy, start)[0]
        assert {key: terminal[key] for key in ("methodId", "flags")} == case["terminal"], case["id"]
        assert trace[start_trace:] == case["trace"], case["id"]
    assert not any(item["classId"] == 60 and item["methodId"] == 10 for item in proxy.methods)


async def test_original_v5_three_queues_four_deliveries_run_before_gate_release(broker):
    rabbit, channel, proxy, _ = broker
    starts, finishes = [], []
    gate = asyncio.Event()

    async def handler(body):
        starts.append(body.decode())
        await gate.wait()
        finishes.append(body.decode())

    for topology in DOCUMENT_PIPELINE_TOPOLOGY:
        rabbit.register_handler(topology.queue, handler)
    await rabbit.initialize()
    for exchange, route, value in [
        ("rag.reindex.exchange", "rag.reindex.by_ids", "rag"),
        ("search.index.exchange", "search.index.document", "search"),
        ("kg.graph.exchange", "kg.graph.build.by_ids", "kg1"),
        ("kg.graph.exchange", "kg.graph.delete", "kg2"),
    ]:
        target = await channel.get_exchange(exchange)
        await target.publish(aio_pika.Message(value.encode()), route)
    try:
        await wait_until(lambda: len(starts) == 4)
        assert sorted(starts) == sorted(ORIGINAL["concurrency"]["startsBeforeRelease"])
        assert finishes == ORIGINAL["concurrency"]["finishesBeforeRelease"]
    finally:
        gate.set()
    await wait_until(lambda: len(terminals(proxy, 0)) == 4)
