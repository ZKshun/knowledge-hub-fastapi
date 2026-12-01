import json

import pytest
from bson import json_util
from sqlalchemy.exc import DBAPIError

from knowledge_hub.modules.documents.pipeline_reader import PostgresMongoDocumentReader
from tests.integration.pipeline.test_publish_reader import wire
from tests.support.storage import Databases
from tests.support.v3_publish_evidence import checked_artifact
from tests.support.v3_publish_replay import EVIDENCE, seed, snapshot

ARCHIVE = EVIDENCE.with_name("reader-json-ids")
MANIFEST = json.loads((ARCHIVE / "manifest.json").read_bytes())
QUERIES = json.loads(
    checked_artifact(ARCHIVE, "reader.stdout.bin", MANIFEST["files"]["reader.stdout.bin"])
)["results"]
RECORDS = json_util.loads(
    checked_artifact(ARCHIVE, "records.json", MANIFEST["files"]["records.json"])
)


@pytest.mark.parametrize("query", QUERIES, ids=[item["name"] for item in QUERIES])
async def test_reader_accepts_original_json_id_values(storage: Databases, query: dict) -> None:
    if query["ok"]:
        # Null has no deterministic ordering guarantee. Seed exactly its observed
        # selected row, so this checks ignored-id semantics without inventing order.
        ids = [item["id"] for item in query["value"]]
        records = [record for record in RECORDS if record["document_id"] in ids]
    else:
        records = []
    for record in records:
        await seed(storage, record)
    before = [await snapshot(storage, record) for record in records]
    reader = PostgresMongoDocumentReader(storage.postgres, storage.collection)
    if query["ok"]:
        result = await reader.get_document(query["ids"][0])
        actual = [wire(result)] if result is not None else []
        assert json.dumps(actual, sort_keys=True) == json.dumps(query["value"], sort_keys=True)
    else:
        with pytest.raises(DBAPIError) as error:
            await reader.get_document(query["ids"][0])
        assert query["error"]["message"] in str(error.value.orig)
    assert before == [await snapshot(storage, record) for record in records]
