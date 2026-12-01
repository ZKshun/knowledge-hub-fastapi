import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from bson import json_util
from bson.codec_options import DatetimeConversion

from knowledge_hub.modules.documents.pipeline_reader import PostgresMongoDocumentReader
from knowledge_hub.modules.pipeline.orchestrator import PipelineOrchestrator
from tests.integration.pipeline.test_publish_http import RecordingPublisher, publish_app
from tests.support.v3_publish_evidence import checked_artifact
from tests.support.v3_publish_replay import observation, seed

ROOT = Path("tests/fixtures/contracts/v3/publish/bson-boundaries")
MANIFEST = json.loads((ROOT / "manifest.json").read_bytes())
CASES = json.loads(checked_artifact(ROOT, "cases.json", MANIFEST["files"]["cases.json"]))


def test_bson_boundary_source_observations_are_unchanged():
    assert MANIFEST["sourceCommit"] == "96707be645ed649dbf306b2c8585016dbb4f7ebc"
    for name, digest in MANIFEST["files"].items():
        checked_artifact(ROOT, name, digest)
    for name, digest in MANIFEST["scripts"].items():
        assert hashlib.sha256((Path("scripts/legacy_v3") / name).read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
async def test_real_bson_code_and_date_publication_reader_boundaries(storage, case):
    record, _ = observation("draft-1")
    await seed(storage, record)
    content = json_util.loads(
        case["inputEjson"],
        json_options=json_util.CANONICAL_JSON_OPTIONS.with_options(
            datetime_conversion=DatetimeConversion.DATETIME_AUTO
        ),
    )
    await storage.collection.update_one({"_id": record["mongo_id"]}, {"$set": {"content": content}})
    original_response = json.loads(
        checked_artifact(ROOT, case["responseFile"], MANIFEST["files"][case["responseFile"]])
    )
    original_pipeline = json.loads(
        checked_artifact(ROOT, case["readerFile"], MANIFEST["files"][case["readerFile"]])
    )
    publisher = RecordingPublisher()
    app = publish_app(storage, publisher)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://python.test",
    ) as client:
        response = await client.put("/documents/" + record["document_id"] + "/publish")
    assert response.status_code == case["status"]
    assert response.json()["content"] == original_response["content"]
    assert publisher.ids == [record["document_id"]]

    reader = PostgresMongoDocumentReader(storage.postgres, storage.collection)
    document = await reader.get_document(record["document_id"])
    assert document is not None
    calls = []

    async def delete(document_id):
        calls.append("delete")

    async def chunk(params):
        calls.append("chunk")
        return []

    async def unexpected_search(value):
        pytest.fail("The existing RAG BSON failure must not invoke Search")

    pipeline = PipelineOrchestrator(
        reader,
        SimpleNamespace(chunk=chunk),
        None,
        SimpleNamespace(delete_by_doc_id=delete),
        SimpleNamespace(index_document=unexpected_search, delete_document=unexpected_search),
        object(),  # Historical RAG failure must never enter KG.
    )
    assert original_pipeline["ok"] is False
    with pytest.raises(TypeError) as error:
        await pipeline._reindex_one(document)
    assert str(error.value) == original_pipeline["error"]
    assert calls == original_pipeline["calls"] == []
    # with_options must leave the old CRUD collection's decoding behavior intact.
    assert storage.collection.codec_options.datetime_conversion is DatetimeConversion.DATETIME
