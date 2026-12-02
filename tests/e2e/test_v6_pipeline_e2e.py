import base64
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import aio_pika
import pytest

from tests.e2e.test_v5_pipeline_e2e import await_graph, await_state, check_messages
from tests.support.v6_pipeline import Correspondence

FIXTURES = Path("tests/fixtures/contracts/v6/pipeline")


def stored_index_state(state):
    return {
        **state,
        "chunks": [
            {key: value for key, value in hit.items() if key != "_score"} for hit in state["chunks"]
        ],
    }


def check_retained_state(step, identity, state, graph, previous, previous_graph):
    if identity not in previous:
        return
    state, before = stored_index_state(state), stored_index_state(previous[identity])
    if not step["messages"]:
        assert state == before, step["name"]
    if not step["messages"] or step.get("mode") == "empty":
        assert graph == previous_graph[identity], step["name"]
    if step.get("mode") == "empty":
        assert state["chunks"] == before["chunks"]


async def replay_steps(source, client, external, probe, exchange, storage, graph, observer=None):
    correspondence = Correspondence()
    previous, previous_graph, snapshots, first_index = {}, {}, {}, {}
    for step in source["steps"]:
        started = datetime.now(UTC)
        response = None
        if step["kind"] == "http":
            request = step["request"]
            result = await client.request(
                request["method"],
                correspondence.replace_ids(request["path"]),
                **({"json": request["body"]} if request["body"] is not None else {}),
            )
            assert result.status_code == step["status"], (step["name"], result.text)
            assert result.headers.get("content-type") == step["contentType"]
            response = result.json() if result.content else None
            if step["documentId"] not in correspondence.ids:
                correspondence.bind(step["documentId"], response["id"])
            identity = correspondence.ids[step["documentId"]]
        else:
            identity = correspondence.ids[step["documentId"]]
            await exchange.publish(
                aio_pika.Message(
                    first_index[identity], content_type="application/json", delivery_mode=2
                ),
                routing_key="search.index.document",
            )
        finished = datetime.now(UTC)
        await correspondence.storage(storage, identity, step, started, finished)
        if step["kind"] == "http":
            correspondence.response(response, step["response"])
        document_response = (
            response if isinstance(response, dict) and "publishTime" in response else None
        )
        snapshot, message = await check_messages(probe, step, identity, document_response)
        if step["kind"] == "replay-index":
            assert message == first_index[identity]
        if snapshot is not None:
            snapshots[identity] = snapshot
            first_index.setdefault(identity, message)
        state = await await_state(
            external, identity, step, snapshots.get(identity), previous.get(identity)
        )
        current_graph = await await_graph(graph, identity, step)
        check_retained_state(step, identity, state, current_graph, previous, previous_graph)
        if step.get("mode") == "index":
            assert snapshot is not None
            assert all(
                item["_source"]["publish_time"] == snapshot["publishTime"]
                for item in state["chunks"]
            )
        previous[identity], previous_graph[identity] = state, current_graph
        if observer is not None:
            await observer(step, identity, state, current_graph)
    return list(previous)


@pytest.mark.parametrize("mode", ["default", "no-review"])
async def test_historical_v6_review_modes_through_real_consumers(storage, mode):
    if (
        os.environ.get("KH_RUN_PIPELINE_TESTS") != "1"
        or os.environ.get("KH_RUN_GRAPH_NEO4J_TESTS") != "1"
    ):
        pytest.skip("Requires isolated services and the historical pipeline switches")
    from tests.support.v6_historical_pipeline import replay_history

    source = json.loads((FIXTURES / f"{mode}.json").read_text("utf-8"))
    expected_chat = [
        json.loads(line)["body"]
        for line in (FIXTURES / f"{mode}-chat-requests.jsonl").read_text("utf-8").splitlines()
    ]
    await replay_history(
        storage,
        6,
        source=source,
        expected_chat=expected_chat,
        expected_calls=3 if mode == "default" else 6,
    )


def test_original_v6_pipeline_provenance_and_raw_messages():
    manifest = json.loads((FIXTURES / "manifest.json").read_text("utf-8"))
    for path, digest in manifest["files"].items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    for mode, count, messages in (("default", 19, 18), ("no-review", 16, 35)):
        source = json.loads((FIXTURES / f"{mode}.json").read_text("utf-8"))
        assert (
            source["sourceCommit"]
            == manifest["sourceCommit"]
            == "95917a30f695cb8df97e1f7f0060aeba033b50ab"
        )
        assert len(source["steps"]) == count
        assert sum(len(step["messages"]) for step in source["steps"]) == messages
        for path, digest in source["recipeHashes"].items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
        for step in source["steps"]:
            if step["kind"] == "http":
                raw = base64.b64decode(step["responseBase64"])
                assert hashlib.sha256(raw).hexdigest() == step["responseSha256"]
                assert (json.loads(raw) if raw else None) == step["response"]
            for message in step["messages"]:
                raw = base64.b64decode(message["bodyBase64"])
                assert hashlib.sha256(raw).hexdigest() == message["bodySha256"]
                assert json.loads(raw) == message["body"]
