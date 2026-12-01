import asyncio
import json
import os
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import aio_pika
import pytest
from pydantic import SecretStr

from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.rabbitmq.client import RabbitInitializationError, RabbitMqClient
from knowledge_hub.workers.document_pipeline.topology import DOCUMENT_PIPELINE_TOPOLOGY as TOPOLOGY
from scripts.legacy_v3.mq_probe import AmqpProbeProxy, prepare_vhost, wait_until

ROOT = Path(__file__).parents[2] / "fixtures/contracts/v3/mq/broker-002"
ORIGINAL = json.loads((ROOT / "broker.json").read_text("utf-8"))
pytestmark = pytest.mark.skipif(os.getenv("KH_RUN_MQ_TESTS") != "1", reason="isolated MQ opt-in")


@pytest.fixture
async def broker():
    url = await prepare_vhost()
    control = await aio_pika.connect(url)
    channel = await control.channel()
    exchange = await channel.declare_exchange(TOPOLOGY.exchange, "topic", durable=True)
    queue = await channel.declare_queue(TOPOLOGY.queue, durable=True)
    await queue.bind(exchange, TOPOLOGY.routing_key)
    await queue.purge()
    proxy = AmqpProbeProxy(urlsplit(url).port)
    port = await proxy.start()
    parts = urlsplit(url)
    proxied = urlunsplit(parts._replace(netloc=parts.netloc.rsplit(":", 1)[0] + f":{port}"))
    config = Settings(rabbitmq_url=SecretStr(proxied), rabbitmq_connect_timeout_ms=2000)
    clients = []

    def make(settings=None):
        client = RabbitMqClient(settings or config, TOPOLOGY)
        clients.append(client)
        return client

    try:
        yield make, queue, exchange, channel, proxy, config
    finally:
        for client in clients:
            await client.close()
        await control.close()
        await proxy.close()


async def test_real_broker_publish_matches_original_bytes_properties_and_confirm(broker):
    make, queue, _, channel, proxy, _ = broker
    client = make()
    assert (
        await client.publish(TOPOLOGY.exchange, TOPOLOGY.routing_key, {})
        is ORIGINAL["beforeInitialize"]
    )
    await client.initialize()
    payload = {"taskId": "synthetic", "type": "BY_DOC_IDS", "documentIds": ["42"]}
    assert (
        await client.publish(TOPOLOGY.exchange, TOPOLOGY.routing_key, payload)
        is ORIGINAL["basic"]["published"]
    )
    message = await (await channel.get_underlay_channel()).basic_get(TOPOLOGY.queue, no_ack=True)
    expected = ORIGINAL["basic"]["messages"][0]
    assert message.body.hex() == expected["bodyHex"]
    properties = message.header.properties
    raw_properties = {
        name.split("_")[0] + "".join(part.title() for part in name.split("_")[1:]): getattr(
            properties, name
        )
        for name in properties.__slots__
        if getattr(properties, name) is not None and getattr(properties, name) != ""
    }
    assert raw_properties == expected["properties"]
    assert not any(x["classId"] == 60 and x["methodId"] == 10 for x in proxy.methods)
    assert any(x.get("heartbeat") == 5 for x in proxy.methods)
    assert any(x["classId"] == 85 and x["methodId"] == 10 for x in proxy.methods)
    proxy.hold_confirms = True
    pending = asyncio.create_task(client.publish(TOPOLOGY.exchange, TOPOLOGY.routing_key, {}))
    await wait_until(lambda: bool(proxy.held))
    assert pending.done() is ORIGINAL["confirm"]["beforeRelease"]["settled"]
    await proxy.release_confirms()
    assert await pending is ORIGINAL["confirm"]["afterRelease"]


async def test_real_broker_unroutable_confirm_nack_and_encoding_error(broker):
    make, queue, exchange, channel, _, _ = broker
    client = make()
    await client.initialize()
    assert (
        await client.publish(TOPOLOGY.exchange, "unroutable", {})
        is ORIGINAL["unroutable"]["published"]
    )
    assert await queue.get(no_ack=True, fail=False) is None
    reject = await channel.declare_queue(
        "probe.reject", arguments={"x-max-length": 0, "x-overflow": "reject-publish"}
    )
    await reject.bind(exchange, "probe.reject")
    assert await client.publish(TOPOLOGY.exchange, "probe.reject", {}) is ORIGINAL["brokerNack"]
    circular = []
    circular.append(circular)
    assert await client.publish(TOPOLOGY.exchange, TOPOLOGY.routing_key, circular) is False


async def test_real_disconnect_preserves_unsent_queue_but_rejects_unconfirmed(broker):
    make, queue, _, _, proxy, _ = broker
    client = make()
    await client.initialize()
    proxy.hold_confirms = True
    in_flight = asyncio.create_task(
        client.publish(TOPOLOGY.exchange, TOPOLOGY.routing_key, {"id": "unconfirmed"})
    )
    await wait_until(lambda: bool(proxy.held))
    await proxy.disconnect()
    # Fault timing barrier corresponding to the original manager disconnect event.
    await wait_until(client._lost.is_set)
    proxy.hold_confirms = False
    start = time.monotonic()
    queued = asyncio.create_task(
        client.publish(TOPOLOGY.exchange, TOPOLOGY.routing_key, {"id": "offline"})
    )
    await wait_until(in_flight.done, deadline_seconds=1)
    assert await in_flight is ORIGINAL["reconnect"]["values"][0]
    assert queued.done() is ORIGINAL["reconnect"]["beforeReconnect"]["settled"]
    assert await asyncio.wait_for(queued, 8) is ORIGINAL["reconnect"]["values"][1]
    assert 4.5 <= time.monotonic() - start < 8
    messages = [await queue.get(no_ack=True), await queue.get(no_ack=True)]
    assert [message.body.hex() for message in messages] == [
        item["bodyHex"] for item in ORIGINAL["reconnect"]["messages"]
    ]
    assert await queue.get(no_ack=True, fail=False) is None


async def test_real_late_registration_and_existing_closure_wait_for_reconnect(broker):
    make, _, _, _, proxy, _ = broker
    client = make()
    await client.initialize()
    old, replacement = [], []

    async def original(body):
        old.append(body)

    async def changed(body):
        replacement.append(body)

    client.register_handler(TOPOLOGY.queue, original)
    await client.publish(TOPOLOGY.exchange, TOPOLOGY.routing_key, {"id": "late-handler"})
    assert len(old) == ORIGINAL["lateRegistration"]["beforeReconnect"]
    await proxy.disconnect()
    await wait_until(lambda: len(old) == 1)
    assert [item.decode() for item in old] == ORIGINAL["lateRegistration"]["afterReconnect"]
    client.register_handler(TOPOLOGY.queue, changed)
    await client.publish(TOPOLOGY.exchange, TOPOLOGY.routing_key, {"id": "old-closure"})
    await wait_until(lambda: len(old) == 2)
    assert {"old": len(old), "replacement": len(replacement)} == ORIGINAL[
        "replacementBeforeReconnect"
    ]


async def test_real_consumer_no_prefetch_concurrent_delivery_ack_and_nack(broker):
    make, queue, _, _, proxy, _ = broker
    client = make()
    gate = asyncio.Event()
    starts, finishes = [], []

    async def handler(body):
        value = json.loads(body)["id"]
        starts.append(value)
        await gate.wait()
        finishes.append(value)
        if value == "fail":
            raise ValueError("synthetic handler failure")

    client.register_handler(TOPOLOGY.queue, handler)
    await client.initialize()
    await asyncio.gather(
        *[
            client.publish(TOPOLOGY.exchange, TOPOLOGY.routing_key, {"id": value})
            for value in ("ok", "fail")
        ]
    )
    await wait_until(lambda: len(starts) == 2)
    assert starts == ORIGINAL["consumer"]["startedBeforeRelease"]
    assert finishes == ORIGINAL["consumer"]["finishedBeforeRelease"]
    gate.set()
    await wait_until(
        lambda: any(
            x["direction"] == "client" and x["classId"] == 60 and x["methodId"] == 120
            for x in proxy.methods
        )
    )
    assert finishes == ORIGINAL["consumer"]["after"]["finishes"]
    assert await queue.get(no_ack=True, fail=False) is None
    confirms = [
        (x["methodId"], x["flags"])
        for x in proxy.methods
        if x["direction"] == "client" and x["classId"] == 60 and x["methodId"] in (80, 120)
    ]
    assert confirms == [(80, 0), (120, 0)]
    assert not any(x["classId"] == 60 and x["methodId"] == 10 for x in proxy.methods)


async def test_real_close_resolves_pending_but_future_publish_stays_pending(broker):
    make, _, _, _, proxy, _ = broker
    client = make()
    await client.initialize()
    await proxy.disconnect()
    await wait_until(client._lost.is_set)
    pending = asyncio.create_task(client.publish(TOPOLOGY.exchange, TOPOLOGY.routing_key, {}))
    done, _ = await asyncio.wait([pending], timeout=0.1)
    assert bool(done) is ORIGINAL["close"]["before"]["settled"]
    await client.close()
    assert await pending is ORIGINAL["close"]["pendingResult"]
    later = asyncio.create_task(client.publish(TOPOLOGY.exchange, TOPOLOGY.routing_key, {}))
    done, _ = await asyncio.wait([later], timeout=0.1)
    assert bool(done) is ORIGINAL["close"]["publishAfterClose"]["settled"]
    later.cancel()
    await asyncio.gather(later, return_exceptions=True)


async def test_real_channel_error_does_not_reconnect_channel_automatically(broker):
    make, _, _, _, _, _ = broker
    client = make()
    await client.initialize()
    assert (
        await client.publish("probe.does-not-exist", TOPOLOGY.routing_key, {})
        is ORIGINAL["channelClosed"]["firstPublish"]["value"]
    )
    later = asyncio.create_task(client.publish(TOPOLOGY.exchange, TOPOLOGY.routing_key, {}))
    done, _ = await asyncio.wait([later], timeout=0.2)
    assert bool(done) is ORIGINAL["channelClosed"]["nextPublish"]["settled"]
    await client.close()
    assert await later is False


@pytest.mark.parametrize("original", ORIGINAL["initialTimeouts"], ids=lambda case: case["timeout"])
async def test_real_initial_timeout_uses_total_node_timer_and_clears_wrapper(original):
    url = (await prepare_vhost()).replace(f":{os.getenv('KH_MQ_PORT', '55672')}/", ":1/")
    client = RabbitMqClient(
        Settings(rabbitmq_url=SecretStr(url), rabbitmq_connect_timeout_ms=original["timeout"]),
        TOPOLOGY,
    )
    started = time.monotonic()
    with pytest.raises(RabbitInitializationError) as failure:
        await client.initialize()
    expected = original["message"].replace("mq-probe-original", "mq-probe-python")
    assert str(failure.value) == expected
    elapsed = time.monotonic() - started
    assert elapsed < 1.5
    if original["timeout"] == "80":
        assert elapsed >= 0.06
    assert (
        await client.publish(TOPOLOGY.exchange, TOPOLOGY.routing_key, {})
        is original["publishAfterFailure"]
    )
    await client.close()


@pytest.mark.parametrize("recover", [True, False])
async def test_real_initial_retry_and_total_deadline(broker, recover):
    make, _, _, _, proxy, config = broker
    original = next(
        item
        for item in json.loads((ROOT.parent / "initial.json").read_text("utf-8"))
        if item["recover"] is recover
    )
    proxy.reject_connections = 1 if recover else None
    client = make(
        config.model_copy(update={"rabbitmq_connect_timeout_ms": 6500 if recover else 5400})
    )
    if recover:
        await client.initialize()
        proxy.hold_confirms = True
        pending = asyncio.create_task(client.publish(TOPOLOGY.exchange, "unroutable", {}))
        await wait_until(lambda: bool(proxy.held))
        await client.close()
        assert await pending is original["closeUnconfirmed"]
    else:
        with pytest.raises(RabbitInitializationError):
            await client.initialize()
    assert len(proxy.connection_attempts) == len(original["attempts"]) == 2
    assert 4.5 <= proxy.connection_attempts[1] - proxy.connection_attempts[0] < 6


@pytest.mark.parametrize(
    "original",
    json.loads((ROOT.parent / "heartbeat.json").read_text("utf-8")),
    ids=lambda case: f"heartbeat-{case['heartbeat']}",
)
async def test_real_url_heartbeat_negotiation_matches_original(broker, original):
    make, _, _, _, proxy, config = broker
    url = config.rabbitmq_url.get_secret_value() + "?heartbeat=" + original["heartbeat"]
    client = make(
        config.model_copy(
            update={"rabbitmq_url": SecretStr(url), "rabbitmq_connect_timeout_ms": 500}
        )
    )
    if original["initialized"]:
        await client.initialize()
    else:
        with pytest.raises(RabbitInitializationError):
            await client.initialize()
    assert [x["heartbeat"] for x in proxy.methods if "heartbeat" in x] == original["negotiated"]
