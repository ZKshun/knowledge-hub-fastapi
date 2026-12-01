import asyncio
import hashlib
import json
from uuid import UUID

import pytest

from knowledge_hub.core.json_values import encode_json
from knowledge_hub.workers.document_pipeline.publisher import DocumentPipelinePublisher
from tests.support.v4_publish_evidence import ARCHIVE, DIRECT, ROOT, direct_input
from tests.support.v5_publish import assert_kg_and_prior_messages


class RecordingRabbit:
    def __init__(self) -> None:
        self.calls = []

    async def publish(self, exchange, routing_key, payload):
        self.calls.append((exchange, routing_key, encode_json(payload)))
        return True


def fixed_uuids(case, monkeypatch):
    identifiers = [json.loads(bytes.fromhex(call["bodyHex"]))["taskId"] for call in case["calls"]]
    identifiers.extend(["00000000-0000-4000-8000-000000000000"] * 3)
    iterator = iter(identifiers)
    monkeypatch.setattr(
        "knowledge_hub.workers.document_pipeline.publisher.uuid4", lambda: UUID(next(iterator))
    )


def assert_wire(case, calls):
    # The full v5 third branch is asserted first; old bytes remain immutable.
    calls = assert_kg_and_prior_messages(calls)
    assert len(calls) == len(case["calls"])
    for actual, expected in zip(calls, case["calls"], strict=True):
        assert actual == (
            expected["exchange"],
            expected["routingKey"],
            bytes.fromhex(expected["bodyHex"]),
        )


@pytest.mark.parametrize(
    "case",
    [*DIRECT["observations"], *json.loads((ARCHIVE / "length.json").read_bytes())["observations"]],
    ids=lambda case: case["name"],
)
async def test_raw_preview_and_message_bytes_match_fixed_original(case, monkeypatch):
    fixed_uuids(case, monkeypatch)
    document, content = direct_input(case)
    rabbit = RecordingRabbit()
    publisher = DocumentPipelinePublisher(rabbit)
    if case["ok"]:
        assert await publisher.after_publish(document, content) is None
    else:
        with pytest.raises((TypeError, ValueError), match=case["message"].replace("?", r"\?")):
            await publisher.after_publish(document, content)
    await asyncio.sleep(0)
    assert_wire(case, rabbit.calls)


@pytest.mark.parametrize("case", DIRECT["concurrency"], ids=lambda case: case["mode"])
async def test_two_branches_start_before_confirm_and_first_error_keeps_sibling(case, monkeypatch):
    fixed_uuids(case, monkeypatch)
    release = asyncio.Event()
    entered = asyncio.Event()
    calls = []
    completed = []
    expected_count = case["beforeRelease"]["callCount"] + 1

    class GatedRabbit:
        async def publish(self, exchange, routing_key, payload):
            calls.append((exchange, routing_key, encode_json(payload)))
            if len(calls) == expected_count:
                entered.set()
            if case["mode"] == "rag-reject-search-held" and routing_key.startswith("rag."):
                return False  # Source RabbitMqService catches the controlled confirm rejection.
            await release.wait()
            completed.append(routing_key)
            return True

    publisher = DocumentPipelinePublisher(GatedRabbit())
    document, content = direct_input(DIRECT["observations"][0])
    if case["mode"] == "search-build-error":
        content = [1] * 1001
    operation = (
        publisher.after_unpublish("000101")
        if case["mode"] == "delete-held"
        else publisher.after_publish(document, content)
    )
    task = asyncio.create_task(operation)
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        if case["beforeRelease"]["outcome"] is not None:
            with pytest.raises(TypeError, match="content.substring is not a function"):
                await asyncio.wait_for(asyncio.shield(task), timeout=2)
        else:
            await asyncio.sleep(0)
            assert not task.done()
        assert completed == []
        release.set()
        if case["outcome"]["ok"]:
            assert await task is None
        else:
            # First failure must not cancel the still-waiting RAG branch.
            for _ in range(10):
                await asyncio.sleep(0)
                if len(completed) == 2:
                    break
            assert completed == ["rag.reindex.by_ids", "kg.graph.build.by_ids"]
        assert_wire(case, calls)
    finally:
        release.set()
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def test_original_capture_recipe_and_build_manifest_are_bound():
    manifest = json.loads((ARCHIVE / "direct-manifest.json").read_bytes())
    assert manifest["sourceCommit"] == DIRECT["sourceCommit"]
    for name, digest in manifest["artifacts"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest
    assert DIRECT["recipeSha256"] == manifest["artifacts"]["scripts/legacy_v4/publish_capture.cjs"]
    assert (
        DIRECT["buildManifestSha256"]
        == manifest["artifacts"]["tests/fixtures/contracts/v4/publish/build-manifest.json"]
    )


def test_length_supplement_is_hash_bound():
    manifest = json.loads((ARCHIVE / "length-manifest.json").read_bytes())
    for name, digest in manifest["artifacts"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest
