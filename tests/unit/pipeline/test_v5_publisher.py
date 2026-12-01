import asyncio
import json
from pathlib import Path
from uuid import UUID

import pytest

from knowledge_hub.core.json_values import encode_json
from knowledge_hub.workers.document_pipeline.publisher import DocumentPipelinePublisher
from tests.support.v4_publish_evidence import direct_input

ORIGINAL = json.loads(Path("tests/fixtures/contracts/v5/publish/direct.json").read_bytes())


def fixed_uuids(case, monkeypatch):
    values = iter(case["uuids"])
    monkeypatch.setattr(
        "knowledge_hub.workers.document_pipeline.publisher.uuid4", lambda: UUID(next(values))
    )


def assert_calls(case, calls):
    assert calls == [
        (item["exchange"], item["routingKey"], bytes.fromhex(item["bodyHex"]))
        for item in case["calls"]
    ]


@pytest.mark.parametrize(
    "case", ORIGINAL["observations"], ids=lambda case: case["inputCase"]["name"]
)
async def test_original_v5_three_message_payloads_and_snapshot_failures(case, monkeypatch):
    fixed_uuids(case, monkeypatch)
    calls = []

    class Rabbit:
        async def publish(self, exchange, route, value):
            calls.append((exchange, route, encode_json(value)))
            return True

    publisher = DocumentPipelinePublisher(Rabbit())
    document, content = direct_input(case["inputCase"])
    if case["result"]["kind"] == "success":
        assert await publisher.after_publish(document, content) is None
    else:
        with pytest.raises((TypeError, ValueError)) as caught:
            await publisher.after_publish(document, content)
        assert str(caught.value) == case["result"]["message"]
    await asyncio.sleep(0)
    assert_calls(case, calls)


@pytest.mark.parametrize("case", ORIGINAL["concurrency"], ids=lambda case: case["mode"])
async def test_original_v5_confirm_gates_and_search_failure_keep_kg_sibling(case, monkeypatch):
    fixed_uuids(case, monkeypatch)
    entered, release = asyncio.Event(), asyncio.Event()
    calls, completed = [], []

    class Rabbit:
        async def publish(self, exchange, route, value):
            calls.append((exchange, route, encode_json(value)))
            if len(calls) == case["beforeRelease"]["callCount"]:
                entered.set()
            if case["mode"] == "kg-reject-others-held" and route.startswith("kg."):
                return False
            await release.wait()
            completed.append(route)
            return True

    publisher = DocumentPipelinePublisher(Rabbit())
    document, content = direct_input(ORIGINAL["observations"][0]["inputCase"])
    if case["mode"] == "search-build-error":
        content = [1] * 1001
    operation = (
        publisher.after_unpublish("000101")
        if case["mode"] == "delete-held"
        else publisher.after_publish(document, content)
    )
    task = asyncio.create_task(operation)
    try:
        await asyncio.wait_for(entered.wait(), 2)
        if case["beforeRelease"]["outcome"] is not None:
            with pytest.raises(TypeError, match="content.substring is not a function"):
                await task
        else:
            await asyncio.sleep(0)
            assert not task.done()
        assert completed == []
        release.set()
        if case["outcome"]["kind"] == "success":
            assert await task is None
        else:
            for _ in range(10):
                await asyncio.sleep(0)
                if len(completed) == 2:
                    break
            assert completed == ["rag.reindex.by_ids", "kg.graph.build.by_ids"]
        assert_calls(case, calls)
    finally:
        release.set()
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
