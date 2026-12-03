"""Replay the actual v9 identity, management and complete document pipeline evidence."""

import base64
import copy
from datetime import UTC, datetime

import aio_pika

from tests.e2e.test_v5_pipeline_e2e import await_graph, await_state, check_messages
from tests.e2e.test_v8_pipeline_e2e import check_retained_state
from tests.support.v8_pipeline import Correspondence as PriorCorrespondence
from tests.support.v8_pipeline import metadata_step
from tests.support.v9_pipeline_auth import assert_mail, authenticate
from tests.support.v9_pipeline_auth import compare_response as compare_auth_response
from tests.support.v9_pipeline_state import OWNER, PipelineState


class Correspondence(PriorCorrespondence):
    def row(self, actual, original, label, started, finished):
        projected = dict(original)
        if projected.get("team_id") is not None:
            value = projected["team_id"]
            mapped = self.ids.get(str(value), str(value))
            projected["team_id"] = int(mapped) if type(value) is int else mapped
        super().row(actual, projected, label, started, finished)

    def message_step(self, step):
        projected = super().message_step(step)
        for message in projected["messages"]:
            if "document" in message["body"]:
                document = message["body"]["document"]
                if "teamId" in document:
                    document["teamId"] = self.values(document["teamId"])
        return projected

    def index_step(self, step):
        projected = super().index_step(step)
        for hit in projected["indexes"]["chunks"]:
            if "team_id" in hit["_source"]:
                hit["_source"]["team_id"] = self.values(hit["_source"]["team_id"])
        return projected

    def graph_step(self, step):
        projected = super().graph_step(step)
        for row in projected["graph"]["documents"]:
            if "teamId" in row["document"]:
                row["document"]["teamId"] = self.values(row["document"]["teamId"])
        return projected


def compare_management_response(record, response, correspondence, after, started, finished):
    assert response.status_code == record["status"], (record["name"], response.text)
    assert response.headers.get("content-type") == record["contentType"], record["name"]
    if not (record["contentType"] or "").startswith("application/json"):
        assert response.content == base64.b64decode(record["responseBase64"])
        headers = dict(record["headers"])
        assert response.headers.get("content-length") == headers.get("content-length")
        return None
    current = response.json()
    if isinstance(record["response"], dict) and "accessToken" in record["response"]:
        compare_auth_response(record, current, correspondence, started, finished)
    else:
        for rows in after["postgres"].values():
            for row in rows:
                correspondence.rows[str(row["id"])] = row
        correspondence.response(current, record["response"])
    return current


async def management(source, phase, client, storage, correspondence, redis, state, probe, tokens):
    original_bearer = next(
        row["response"]["accessToken"]
        for row in source["authentication"]
        if row["name"] == "refresh-author"
    )
    for record in source["management"]:
        if record["phase"] != phase:
            continue
        try:
            before = await state.snapshot(storage, redis)
            await state.compare_before(record["before"], before)
            request = record["request"]
            headers = {
                key: correspondence.replace_ids(value) for key, value in request["headers"].items()
            }
            if request["headers"].get("authorization") == "Bearer " + original_bearer:
                headers["authorization"] = "Bearer " + tokens["user"]
            started = datetime.now(UTC)
            response = await client.request(
                request["method"],
                correspondence.replace_ids(request["path"]),
                headers=headers,
                **(
                    {"json": correspondence.values(request["body"])}
                    if request["body"] is not None
                    else {}
                ),
            )
            finished = datetime.now(UTC)
            after = await state.snapshot(storage, redis)
            await state.compare_after(record, before, after, started=started, finished=finished)
            current = compare_management_response(
                record, response, correspondence, after, started, finished
            )
            if record["name"] == "login-admin":
                tokens["admin"] = current["accessToken"]
            assert record["unexpectedMessages"] == []
            assert await probe.get(fail=False) is None, record["name"]
        except Exception as error:
            error.add_note("v9 management step: " + record["name"])
            raise


async def replay_steps(
    source, client, external, probe, exchange, storage, graph, redis, mail_folder, observer=None
) -> list[str]:
    correspondence = Correspondence()
    owner = await redis.get(OWNER)
    assert isinstance(owner, str)
    state = PipelineState(source, correspondence.ids, owner)
    tokens = await authenticate(source, client, storage, correspondence, redis, state)
    assert_mail(source, mail_folder, correspondence)
    await management(
        source, "management-before", client, storage, correspondence, redis, state, probe, tokens
    )
    attempts = {record["name"]: record for record in source["documentAttempts"]}
    assert len(attempts) == len(source["documentAttempts"]) == len(source["steps"])
    previous, previous_graph, snapshots, first_index = {}, {}, {}, {}
    for step in source["steps"]:
        try:
            attempt = attempts[step["name"]]
            before = await state.snapshot(storage, redis)
            await state.compare_before(attempt["before"], before)
            correspondence.metadata_step = metadata_step(step)
            started = datetime.now(UTC)
            response = None
            if step["kind"] == "http":
                request = step["request"]
                result = await client.request(
                    request["method"],
                    correspondence.replace_ids(request["path"]),
                    headers={"authorization": "Bearer " + tokens[request["actor"]]},
                    **(
                        {"json": correspondence.values(request["body"])}
                        if request["body"] is not None
                        else {}
                    ),
                )
                assert result.status_code == step["status"], (step["name"], result.text)
                assert result.headers.get("content-type") == step["contentType"]
                response = result.json() if result.content else None
            else:
                identity = correspondence.ids[step["documentId"]]
                await exchange.publish(
                    aio_pika.Message(
                        first_index[identity], content_type="application/json", delivery_mode=2
                    ),
                    routing_key="search.index.document",
                )
            finished = datetime.now(UTC)
            after = await state.snapshot(storage, redis)
            await state.compare_after(attempt, before, after, started=started, finished=finished)
            identity = correspondence.ids[step["documentId"]]
            correspondence.database_window = before["databaseStarted"], after["databaseFinished"]
            await correspondence.storage(storage, identity, step, started, finished)
            if step["kind"] == "http":
                correspondence.response(response, step["response"])
            document_response = (
                response if isinstance(response, dict) and "publishTime" in response else None
            )
            snapshot, message = await check_messages(
                probe, correspondence.message_step(step), identity, document_response
            )
            if step["kind"] == "replay-index":
                assert message == first_index[identity]
            if snapshot is not None:
                snapshots[identity] = snapshot
                first_index.setdefault(identity, message)
            indexes = await await_state(
                external,
                identity,
                correspondence.index_step(step),
                snapshots.get(identity),
                previous.get(identity),
            )
            current_graph = await await_graph(graph, identity, correspondence.graph_step(step))
            check_retained_state(step, identity, indexes, current_graph, previous, previous_graph)
            if step.get("mode") == "index":
                assert snapshot is not None
                assert all(
                    item["_source"]["publish_time"] == snapshot["publishTime"]
                    for item in indexes["chunks"]
                )
            previous[identity], previous_graph[identity] = indexes, current_graph
            if observer is not None:
                await observer(step, identity, indexes, current_graph)
        except Exception as error:
            error.add_note("v9 document step: " + step["name"])
            raise
    await management(
        source, "management-after", client, storage, correspondence, redis, state, probe, tokens
    )
    final = await state.snapshot(storage, redis)
    await state.compare_before(source["management"][-1]["after"], final)
    expected = copy.deepcopy(source["management"][-1]["after"]["postgres"])
    assert {key: expected[key] for key in source["identityAfter"]} == source["identityAfter"]
    return list(previous)
