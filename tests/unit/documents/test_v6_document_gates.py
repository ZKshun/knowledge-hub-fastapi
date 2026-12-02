import asyncio
import json
from pathlib import Path

import pytest

from knowledge_hub.workers.document_pipeline.publisher import DocumentPipelinePublisher
from tests.unit.documents.test_v6_document_flow import ControlledStore, invoke, projected

ORIGINAL = json.loads(Path("tests/fixtures/contracts/v6/documents/gates.json").read_bytes())


@pytest.mark.parametrize("case", ORIGINAL["observations"], ids=lambda case: case["operation"])
async def test_v6_document_waits_for_three_confirms_at_original_stage(case):
    before = case["beforeRelease"]
    recipe = {"operation": case["operation"], "status": 1, "approval": False}
    trace = [["pg.save", {"publishTime": before["metadata"]["publishTime"]}]]
    if case["operation"] == "create":
        recipe["dto"] = {"title": "Synthetic created", "content": "Created body", "status": 1}
        trace.insert(0, ["mongo.create", {"documentId": before["metadata"]["id"]}])
    replay = {"recipe": recipe, "requestId": "9007199254741003", "trace": trace}
    store, entered, release, wire = ControlledStore(replay), asyncio.Event(), asyncio.Event(), []

    class Rabbit:
        async def publish(self, exchange, route, payload):
            wire.append((exchange, route, payload))
            if len(wire) == before["wireCount"]:
                entered.set()
            await release.wait()
            return True

    task = asyncio.create_task(invoke(replay, store, DocumentPipelinePublisher(Rabbit())))
    try:
        await asyncio.wait_for(entered.wait(), 2)
        assert not task.done() and before["result"] is None
        assert [item[0] for item in store.trace] == before["trace"]
        assert projected(store.current) == {
            name: before["metadata"][name] for name in ["id", "status", "deleted", "publishTime"]
        }
        release.set()
        await task
        assert [item[0] for item in store.trace] == case["afterRelease"]["trace"]
        assert len(wire) == case["afterRelease"]["wireCount"] == 3
    finally:
        release.set()
        await asyncio.gather(task, return_exceptions=True)
