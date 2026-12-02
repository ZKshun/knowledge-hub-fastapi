"""Replay original v4 HTTP/DB records; compare publisher wire before the broker boundary."""

import hashlib
import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from bson import ObjectId, json_util
from bson.codec_options import DatetimeConversion

from knowledge_hub.core.json_values import encode_json
from knowledge_hub.modules.documents.storage_models import DocumentRow
from knowledge_hub.workers.document_pipeline.publisher import DocumentPipelinePublisher
from tests.integration.pipeline.test_publish_http import CURRENT, publish_app
from tests.support.storage import Databases
from tests.support.v4_publish_evidence import ARCHIVE, ROOT
from tests.support.v7_storage_identity import REVIEWER_ID, authenticated_storage_client

SOURCE = json.loads((ARCHIVE / "http.json").read_bytes())
CURRENT_CASES = CURRENT["observations"]["v4"]
JSON_OPTIONS = json_util.JSONOptions(
    tz_aware=True, datetime_conversion=DatetimeConversion.DATETIME_AUTO
)


def parsed_time(value):
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


async def seed_record(storage, case):
    values = dict(case["before"]["postgres"])
    for key in ("publish_time", "created_at", "updated_at"):
        if values[key] is not None:
            values[key] = datetime.fromisoformat(values[key])
    async with storage.postgres.sessions.begin() as session:
        session.add(DocumentRow(**values))
    body = json_util.loads(case["before"]["mongoEjson"], json_options=JSON_OPTIONS)
    if body is not None:
        await storage.collection.insert_one(body)


async def check_stores(storage, case, started, finished, fixed):
    # The accepted v1 recovery protocol retains the row on this pre-Mongo error;
    # source Nest already committed deletion. v4 must preserve that existing boundary.
    expected = deepcopy(case["before"] if case["name"] == "delete-mongo-error" else case["after"])
    if case["request"]["method"] == "PATCH" and case["response"]["status"] == 200:
        expected["postgres"]["update_by"] = int(REVIEWER_ID)
    async with storage.postgres.sessions() as session:
        row = await session.get(DocumentRow, int(case["documentId"]))
        assert row is not None
        for key, value in expected["postgres"].items():
            actual = getattr(row, key)
            if key in ("publish_time", "created_at", "updated_at") and value is not None:
                if key == "updated_at" and value != case["before"]["postgres"][key]:
                    # Source DB-generated time and Python DB-generated time belong
                    # to separate runs. Preserve the write, not a frozen wall clock.
                    if case["request"]["method"] == "PATCH":
                        assert actual == parsed_time(fixed).replace(tzinfo=None)
                    else:
                        assert (
                            (started - timedelta(seconds=1)).replace(tzinfo=None)
                            <= actual
                            <= (finished + timedelta(seconds=1)).replace(tzinfo=None)
                        )
                    continue
                assert actual == datetime.fromisoformat(value)
            else:
                assert actual == value
    collection = storage.collection.with_options(
        codec_options=storage.collection.codec_options.with_options(
            datetime_conversion=DatetimeConversion.DATETIME_AUTO
        )
    )
    actual_body = await collection.find_one({"_id": ObjectId(case["contentId"])})
    expected_body = json.loads(expected["mongoEjson"])
    if expected_body is None:
        assert actual_body is None
        return
    actual_body = json.loads(
        json_util.dumps(actual_body, json_options=json_util.CANONICAL_JSON_OPTIONS)
    )
    before_body = json.loads(case["before"]["mongoEjson"])
    for key, value in expected_body.items():
        if key == "updatedAt" and value != before_body.get(key):
            milliseconds = int(actual_body[key]["$date"]["$numberLong"])
            assert (
                (started.timestamp() - 1) * 1000
                <= milliseconds
                <= (finished.timestamp() + 1) * 1000
            )
            continue
        assert actual_body[key] == value


@pytest.mark.parametrize("case", CURRENT_CASES, ids=lambda case: case["name"])
async def test_original_v4_http_storage_and_message_snapshot(case, storage: Databases, monkeypatch):
    await seed_record(storage, case)
    expected_response = json.loads(bytes.fromhex(case["response"]["bodyHex"]))
    if case["request"]["method"] == "PATCH" and "updateBy" in expected_response:
        expected_response["updateBy"] = REVIEWER_ID
    # Source starts RAG, Search, KG in order. Search creates its UUID before
    # preview conversion can throw; that unused UUID must not consume KG's ID.
    observed_ids = {
        item["exchange"]: json.loads(bytes.fromhex(item["bodyHex"]))["taskId"]
        for item in case["messages"]
    }
    task_ids = [
        observed_ids.get(exchange, "00000000-0000-4000-8000-000000000000")
        for exchange in ("rag.reindex.exchange", "search.index.exchange", "kg.graph.exchange")
    ]
    uuids = iter(task_ids)
    monkeypatch.setattr(
        "knowledge_hub.workers.document_pipeline.publisher.uuid4", lambda: UUID(next(uuids))
    )
    calls = []

    class RecordingRabbit:
        async def publish(self, exchange, routing_key, payload):
            calls.append((exchange, routing_key, encode_json(payload)))
            return True

    app = publish_app(storage, DocumentPipelinePublisher(RecordingRabbit()))
    fixed = case["after"]["postgres"]["updated_at"]
    if case["request"]["method"] == "PUT" or (case["request"]["body"] or {}).get("status") == 1:
        fixed = case["after"]["postgres"]["publish_time"] or fixed
    app.state.document_services.clock = SimpleNamespace(now=lambda: parsed_time(fixed))
    request = case["request"]
    async with authenticated_storage_client(app, storage) as client:
        started = datetime.now(UTC)
        response = (
            await client.request(request["method"], request["path"], json=request["body"])
            if request["body"] is not None
            else await client.request(request["method"], request["path"])
        )
        finished = datetime.now(UTC)
    assert response.status_code == case["response"]["status"]
    actual_response = response.json()
    if "updatedAt" in expected_response:
        expected_response["updatedAt"] = actual_response["updatedAt"]
    assert actual_response == expected_response
    assert len(calls) == len(case["messages"])
    for actual, expected in zip(calls, case["messages"], strict=True):
        assert actual[:2] == (expected["exchange"], expected["routingKey"])
        expected_bytes = bytes.fromhex(expected["bodyHex"])
        if expected["routingKey"] == "search.index.document":
            original_time = json.loads(expected_bytes)["document"]["updatedAt"]
            expected_bytes = expected_bytes.replace(
                original_time.encode(), actual_response["updatedAt"].encode()
            )
        assert actual[2] == expected_bytes
    await check_stores(storage, case, started, finished, fixed)


def test_http_raw_records_and_recipes_are_hash_bound():
    manifest = json.loads((ARCHIVE / "http-manifest.json").read_bytes())
    assert SOURCE["sourceCommit"] == manifest["sourceCommit"]
    for name, digest in manifest["artifacts"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest
