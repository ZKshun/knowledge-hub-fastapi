import json
from dataclasses import asdict
from datetime import UTC, datetime

import pytest
from bson import json_util
from bson.errors import InvalidId
from sqlalchemy.exc import DBAPIError

from knowledge_hub.core.identifiers import DocumentId
from tests.support.storage import Databases
from tests.support.v3_publish_evidence import checked_artifact
from tests.support.v3_publish_replay import EVIDENCE, seed, snapshot

UTC_EVIDENCE = EVIDENCE.with_name("original-utc")
MANIFEST = json.loads((UTC_EVIDENCE / "manifest.json").read_bytes())
QUERIES = json.loads(
    checked_artifact(UTC_EVIDENCE, "reader.stdout.bin", MANIFEST["files"]["reader.stdout.bin"])
)["results"]
RECORDS = {}
for label in MANIFEST["cases"]:
    if not label.endswith("-1"):
        continue
    record = json_util.loads(
        checked_artifact(UTC_EVIDENCE, label + ".json", MANIFEST["files"][label + ".json"])
    )
    RECORDS[record["document_id"]] = record


def wire(document: object) -> dict[str, object]:
    values = asdict(document)
    result = {}
    for key, value in values.items():
        parts = key.split("_")
        name = parts[0] + "".join(part.title() for part in parts[1:])
        if isinstance(value, datetime):
            value = value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        result[name] = value
    return result


@pytest.mark.parametrize("query", QUERIES, ids=[item["name"] for item in QUERIES])
async def test_reader_matches_original_loose_loading(storage: Databases, query: dict) -> None:
    from knowledge_hub.modules.documents.pipeline_reader import PostgresMongoDocumentReader

    records = [RECORDS[key] for key in dict.fromkeys(query["ids"]) if key in RECORDS]
    for record in records:
        await seed(storage, record)
    before = [await snapshot(storage, record) for record in records]
    reader = PostgresMongoDocumentReader(storage.postgres, storage.collection)

    async def load() -> list[dict[str, object]]:
        # The protocol loads one ID; orchestration owns the same sequential list loop.
        result = []
        for identifier in query["ids"]:
            document = await reader.get_document(DocumentId(identifier))
            if document is not None:
                result.append(wire(document))
        return result

    if query["ok"]:
        assert json.dumps(await load(), sort_keys=True) == json.dumps(
            query["value"], sort_keys=True
        )
    else:
        error = InvalidId if query["error"]["name"] == "CastError" else DBAPIError
        with pytest.raises(error):
            await load()
    after = [await snapshot(storage, record) for record in records]
    assert before == after
