import asyncio
import json
import os
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import aio_pika
import httpx
import pytest
from aiohttp import web
from pydantic import SecretStr

from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.rabbitmq.client import RabbitMqClient
from knowledge_hub.modules.pipeline.orchestrator import PipelineOrchestrator
from knowledge_hub.modules.pipeline.search_index import ElasticsearchSearchIndex
from knowledge_hub.modules.pipeline.vector_index import ElasticsearchVectorIndex
from knowledge_hub.workers.document_pipeline.consumer import DocumentPipelineConsumer
from knowledge_hub.workers.document_pipeline.topology import DOCUMENT_PIPELINE_TOPOLOGY
from scripts.legacy_v4.mq_probe import AmqpProbeProxy, prepare_vhost, wait_until
from tests.support.v4_mq import BrokerSearchEndpoint

ORIGINAL = json.loads(Path("tests/fixtures/contracts/v4/mq/broker.json").read_text("utf-8"))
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
    endpoint = BrokerSearchEndpoint("basic")
    app = web.Application()
    app.router.add_route("*", "/{path:.*}", endpoint.handle)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    node = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    config = Settings(rabbitmq_url=SecretStr(proxied), rabbitmq_connect_timeout_ms=5000)
    rabbit = RabbitMqClient(config, DOCUMENT_PIPELINE_TOPOLOGY)
    search = ElasticsearchSearchIndex(enabled=True, node=node)
    vector = ElasticsearchVectorIndex(enabled=True, node=node, embedding_dimension=4)
    try:
        yield rabbit, search, vector, endpoint, channel, proxy, url, config
    finally:
        await rabbit.close()
        await search.close()
        await vector.close()
        await connection.close()
        await proxy.close()
        await runner.cleanup()


async def test_original_real_broker_topology_and_ack_nack_with_real_search_http(broker):
    rabbit, search, vector, endpoint, channel, proxy, url, _ = broker

    class Poison:
        async def get_document(self, identity):
            pytest.fail("New branches must not load documents")

    DocumentPipelineConsumer(
        rabbit, PipelineOrchestrator(Poison(), Poison(), Poison(), vector, search, Poison())
    )
    await asyncio.gather(search.initialize(), vector.initialize())
    await rabbit.initialize()
    async with httpx.AsyncClient(
        auth=(os.environ["KH_MQ_MANAGEMENT_USER"], os.environ["KH_MQ_MANAGEMENT_PASSWORD"])
    ) as client:
        response = await client.get("http://127.0.0.1:55673/api/bindings/" + urlsplit(url).path[1:])
        response.raise_for_status()
    actual = [
        {key: item[key] for key in ("source", "destination", "routing_key")}
        for item in response.json()
        if item["source"] in {"rag.reindex.exchange", "search.index.exchange"}
    ]
    assert sorted(actual, key=str) == sorted(ORIGINAL["topology"], key=str)
    for case in ORIGINAL["observations"]:
        endpoint.scenario = {
            "index-fail": "index_400",
            "delete-ordinary": "delete_500",
            "delete-false": "delete_false",
            "delete-zero": "delete_zero",
            "delete-number": "delete_number",
        }.get(case["id"], "basic")
        start, start_requests = len(proxy.methods), len(endpoint.requests)
        exchange = await channel.get_exchange(
            "rag.reindex.exchange" if case["route"] == "rag" else "search.index.exchange"
        )
        route = "rag.reindex.delete" if case["route"] == "rag" else "search.index.document"
        await exchange.publish(
            aio_pika.Message(
                bytes.fromhex(case["bodyHex"]), content_type="application/json", delivery_mode=2
            ),
            route,
        )
        await wait_until(lambda start=start: bool(terminals(proxy, start)))
        terminal = terminals(proxy, start)[0]
        assert {key: terminal[key] for key in ("methodId", "flags")} == case["terminal"], case["id"]
        requests = endpoint.requests[start_requests:]
        assert [(item["method"], item["url"]) for item in requests] == [
            (item["method"], item["url"]) for item in case["requests"]
        ], case["id"]
        for actual_request, original in zip(requests, case["requests"], strict=True):
            if not original["body"]:
                assert actual_request["bodyUtf8"] == ""
                continue
            actual_body, expected_body = (
                json.loads(actual_request["bodyUtf8"]),
                json.loads(original["body"]),
            )
            actual_body.pop("indexedAt", None)
            expected_body.pop("indexedAt", None)
            assert actual_body == expected_body
    assert not any(item["classId"] == 60 and item["methodId"] == 10 for item in proxy.methods)


async def test_original_different_queues_and_deliveries_start_before_gate_release(broker):
    rabbit, _, _, _, channel, proxy, _, _ = broker
    starts, finishes = [], []
    gate = asyncio.Event()

    async def handler(body):
        value = body.decode()
        starts.append(value)
        await gate.wait()
        finishes.append(value)

    for topology in DOCUMENT_PIPELINE_TOPOLOGY:
        rabbit.register_handler(topology.queue, handler)
    await rabbit.initialize()
    for exchange, route, value in [
        ("rag.reindex.exchange", "rag.reindex.by_ids", "rag-1"),
        ("rag.reindex.exchange", "rag.reindex.delete", "rag-2"),
        ("search.index.exchange", "search.index.document", "search-1"),
    ]:
        target = await channel.get_exchange(exchange)
        await target.publish(aio_pika.Message(value.encode()), route)
    try:
        await wait_until(lambda: len(starts) == 3)
        assert sorted(starts) == sorted(ORIGINAL["concurrency"]["startsBeforeRelease"])
        assert finishes == ORIGINAL["concurrency"]["finishesBeforeRelease"]
    finally:
        gate.set()
    await wait_until(lambda: len(terminals(proxy, 0)) == 3)
