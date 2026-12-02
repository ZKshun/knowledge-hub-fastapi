import json
from datetime import UTC, datetime
from typing import Any

import pytest
from bson import ObjectId, json_util
from sqlalchemy import update

from knowledge_hub.modules.documents.storage_models import DocumentRow
from tests.integration.pipeline.test_publish_http import RecordingPublisher, publish_app
from tests.support.storage import Databases
from tests.support.v3_publish_evidence import checked_artifact
from tests.support.v3_publish_replay import EVIDENCE, check_result, seed, snapshot
from tests.support.v7_storage_identity import authenticated_storage_client

ARCHIVE = EVIDENCE.with_name("interleavings")
MANIFEST = json.loads((ARCHIVE / "manifest.json").read_bytes())


@pytest.mark.parametrize("action", ["patch", "delete"])
async def test_publication_preserves_original_save_interleaving(
    storage: Databases, action: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = json_util.loads(
        checked_artifact(ARCHIVE, action + ".json", MANIFEST["files"][action + ".json"])
    )
    raw = checked_artifact(
        ARCHIVE, action + ".stdout.bin", MANIFEST["files"][action + ".stdout.bin"]
    )
    original = json.loads(raw.splitlines()[-1])
    assert original["interleaved"] is True
    await seed(storage, record)
    publisher = RecordingPublisher()
    app = publish_app(storage, publisher)
    store = app.state.document_services.store
    save = store._save_publication

    async def interleave(*args: Any):
        # Replay the exact independently committed state observed between the
        # original first read and its save, then call the real Python save.
        values = json.loads(original["middleState"]["postgres"])
        for key in ("created_at", "updated_at", "publish_time"):
            if values[key] is not None:
                values[key] = datetime.fromisoformat(values[key])
        identifier = values.pop("id")
        async with storage.postgres.sessions.begin() as session:
            await session.execute(
                update(DocumentRow).where(DocumentRow.id == identifier).values(**values)
            )
        body = dict(original["middleState"]["mongo"])
        body["_id"] = ObjectId(body["_id"])
        for key in ("createdAt", "updatedAt"):
            body[key] = datetime.fromisoformat(body[key].replace("Z", "+00:00"))
        await storage.collection.replace_one({"_id": body["_id"]}, body)
        return await save(*args)

    monkeypatch.setattr(store, "_save_publication", interleave)
    async with authenticated_storage_client(app, storage) as client:
        started = datetime.now(UTC)
        response = await client.put(f"/documents/{record['document_id']}/publish")
        ended = datetime.now(UTC)
    assert response.status_code == 200
    check_result(
        record, original["value"], response.json(), await snapshot(storage, record), started, ended
    )
    assert publisher.ids == original["published"]
