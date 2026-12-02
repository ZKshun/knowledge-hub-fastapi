"""Fixed original service trace; storage/Review ports are controlled separately from DB tests."""

import hashlib
import json
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from bson import Code

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.json_values import UNDEFINED, encode_json
from knowledge_hub.core.text import content_length
from knowledge_hub.modules.documents import service
from knowledge_hub.modules.documents.errors import (
    DocumentContentNotFound,
    DocumentNotFound,
    DocumentPublishNotAllowed,
    DocumentWorkflowRejected,
)
from knowledge_hub.modules.documents.models import (
    CreateDocumentCommand,
    Document,
    DocumentDetail,
    PublishedDocumentDetail,
    UpdateDocumentCommand,
    build_content_summary,
)
from knowledge_hub.workers.document_pipeline.publisher import DocumentPipelinePublisher

ROOT = Path("tests/fixtures/contracts/v6/documents")
ORIGINAL = json.loads((ROOT / "direct.json").read_bytes())
STAMP = datetime.fromisoformat(ORIGINAL["sqlDate"])
# The controlled em.save accepts a NULL title, unlike actual PostgreSQL. These six
# raw observations stay immutable; real DB tests exercise their 500 instead.
CASES = [
    case
    for case in ORIGINAL["observations"]
    if not (
        case["recipe"]["operation"] == "update"
        and case["recipe"].get("dto") == {"title": None}
        and case["recipe"]["status"] != 3
    )
]


def tag(value):
    if value is UNDEFINED:
        return {"$js": "undefined"}
    if isinstance(value, datetime):
        return {
            "$date": value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        }
    if isinstance(value, Code):
        return {"code": str(value), "scope": None}
    if isinstance(value, Document):
        return {
            key.split("_")[0] + "".join(part.title() for part in key.split("_")[1:]): tag(item)
            for key, item in asdict(value).items()
        }
    if isinstance(value, dict):
        return {key: tag(item) for key, item in value.items()}
    if isinstance(value, list):
        return [tag(item) for item in value]
    return value


def initial(status):
    return Document(
        id=DocumentId("9007199254741003"),
        title="Synthetic document",
        content_id="6b0e8a52ae01e5cdcb0dc19d",
        status=status if isinstance(status, int) else 0,
        word_count=2,
        created_at=STAMP,
        updated_at=STAMP,
    )


def projected(document):
    return {
        key: tag(getattr(document, attr))
        for key, attr in [
            ("id", "id"),
            ("status", "status"),
            ("deleted", "deleted"),
            ("publishTime", "publish_time"),
        ]
    }


class ControlledStore:
    def __init__(self, case):
        self.case, self.recipe = case, case["recipe"]
        self.current = initial(self.recipe["status"])
        self.trace, self.gets = [], 0
        body = self.recipe.get("body", "Stored body")
        self.body = (
            Code("synthetic code")
            if body == "code"
            else datetime(2024, 1, 1, tzinfo=UTC)
            if body == "date"
            else body
        )

    def fail(self, stage):
        if self.recipe.get("failure") == stage:
            raise RuntimeError("synthetic " + stage + " failure")

    async def get_metadata(self, identity):
        self.trace.append(["pg.get", {"id": identity, "deleted": False}])
        self.fail("pg-get")
        self.gets += 1
        if self.recipe["status"] in ["missing", "deleted"]:
            return None
        return (
            replace(self.current, status=self.recipe["secondStatus"])
            if self.gets == 2 and "secondStatus" in self.recipe
            else self.current
        )

    async def save_metadata(self, current, target):
        self.trace.append(["pg.save", projected(target)])
        self.fail("pg-save")
        self.current = replace(target, updated_at=STAMP)
        return self.current

    async def load_publication_content(self, content_id):
        self.trace.append(["mongo.get", {"_id": content_id, "deleted": False}])
        self.fail("mongo-get")
        return "" if self.body is None or self.body == "missing" else self.body

    async def create(self, detail):
        self.trace.append(
            [
                "mongo.create",
                {
                    "documentId": detail.document.id,
                    "content": detail.content,
                    "contentLength": content_length(detail.content),
                    "contentSummary": detail.document.summary
                    if detail.document.summary is not None
                    else build_content_summary(detail.content),
                    "version": 1,
                    "deleted": False,
                },
            ]
        )
        self.fail("mongo-create")
        self.body = detail.content
        target = replace(
            detail.document, content_id=self.current.content_id, created_at=STAMP, updated_at=STAMP
        )
        try:
            saved = await self.save_metadata(self.current, target)
        except Exception:
            self.trace.append(["mongo.delete", {"_id": {"$oid": self.current.content_id}}])
            raise
        return DocumentDetail(document=saved, content=detail.content)

    async def mutate(self, identity, transform, *, metadata_check=None, provided_fields=None):
        current = await self.get_metadata(identity)
        if current is None:
            raise DocumentNotFound(identity)
        if metadata_check:
            metadata_check(current)
        mutation = transform(DocumentDetail(document=current, content=self.body))
        fields = mutation.provided_fields
        if "content" in fields:
            summary = mutation.target.document.summary if "summary" in fields else None
            self.trace.append(
                [
                    "mongo.update",
                    {"_id": current.content_id, "deleted": False},
                    {
                        "$set": {
                            "content": mutation.target.content,
                            "contentLength": content_length(mutation.target.content),
                            "contentSummary": summary
                            if summary is not None
                            else build_content_summary(mutation.target.content),
                        },
                        "$inc": {"version": 1},
                    },
                ]
            )
            self.fail("mongo-update")
            if self.recipe.get("matched") == 0:
                raise DocumentContentNotFound(current.content_id)
            self.body = mutation.target.content
        elif "summary" in fields:
            self.trace.append(
                [
                    "mongo.update",
                    {"_id": current.content_id, "deleted": False},
                    {"$set": {"contentSummary": mutation.target.document.summary}},
                ]
            )
            self.fail("mongo-update")
        saved = await self.save_metadata(current, mutation.target.document)
        return DocumentDetail(document=saved, content=mutation.target.content)

    async def soft_delete(self, identity, *, before_delete=None):
        current = await self.get_metadata(identity)
        if current is None:
            raise DocumentNotFound(identity)
        if before_delete:
            await before_delete(current)
        await self.save_metadata(current, replace(current, deleted=True))
        self.trace.append(
            ["mongo.update", {"_id": current.content_id}, {"$set": {"deleted": True}}]
        )
        self.fail("mongo-update")


def publisher(store, wire):
    class Rabbit:
        async def publish(self, exchange, routing_key, payload):
            wire.append(
                {
                    "exchange": exchange,
                    "routingKey": routing_key,
                    "bodyHex": encode_json(payload).hex(),
                    "options": {"contentType": "application/json", "persistent": True},
                }
            )
            return True

    actual = DocumentPipelinePublisher(Rabbit())

    class Publisher:
        async def after_publish(self, document, content=None):
            store.trace.append(["publisher.index", tag(document), tag(content)])
            store.fail("publisher")
            await actual.after_publish(document, content)

        async def after_unpublish(self, identity):
            store.trace.append(["publisher.delete", identity])
            store.fail("publisher")
            await actual.after_unpublish(identity)

    return Publisher()


def review(store):
    class Review:
        async def submit_for_review(self, identity):
            store.trace.append(["review.submit", identity])
            store.fail("review")
            store.current = replace(store.current, status=3)
            return store.current

    return Review()


def value_result(result):
    if isinstance(result, DocumentDetail | PublishedDocumentDetail):
        return {**tag(result.document), "content": tag(result.content)}
    if isinstance(result, Document):
        return tag(result)
    return {"id": result.document_id, "deleted": result.deleted}


async def invoke(case, store, output):
    recipe, identity = case["recipe"], DocumentId(case["requestId"])
    stamp = next(
        (
            item[1]["publishTime"]["$date"]
            for item in case["trace"]
            if item[0] == "pg.save" and isinstance(item[1].get("publishTime"), dict)
        ),
        None,
    )
    now = datetime.fromisoformat(stamp) if stamp else STAMP
    common = {"store": store, "publisher": output}
    if recipe["operation"] == "remove":
        return await service.delete_document(identity, **common)
    if recipe["operation"] in ["archive", "saveAsDraft"]:
        name = "archive_document" if recipe["operation"] == "archive" else "save_document_as_draft"
        assert hasattr(service, name), "Missing v6 state action " + name
        return await getattr(service, name)(identity, **common)
    if recipe["operation"] == "publish":
        return await service.publish_document(
            identity,
            **common,
            clock=SimpleNamespace(now=lambda: now),
            review=review(store),
            require_approval=recipe["approval"],
        )
    if recipe["operation"] == "update":
        return await service.update_document(
            identity,
            UpdateDocumentCommand(changes=recipe["dto"]),
            **common,
            clock=SimpleNamespace(now=lambda: now),
            require_approval=recipe["approval"],
        )
    original_id = next(
        (item[1]["documentId"] for item in case["trace"] if item[0] == "mongo.create"), identity
    )
    return await service.create_document(
        CreateDocumentCommand(**recipe["dto"]),
        **common,
        ids=SimpleNamespace(next_id=lambda: DocumentId(original_id)),
        clock=SimpleNamespace(now=lambda: now),
        require_approval=recipe["approval"],
    )


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["recipe"]["id"])
async def test_v6_document_original_state_order_wire_and_failures(case, monkeypatch, caplog):
    caplog.set_level("INFO", logger="knowledge_hub.modules.documents")
    uuids = iter(case["uuids"])
    monkeypatch.setattr(
        "knowledge_hub.workers.document_pipeline.publisher.uuid4", lambda: UUID(next(uuids))
    )
    store, wire = ControlledStore(case), []
    try:
        result = {
            "kind": "success",
            "value": value_result(await invoke(case, store, publisher(store, wire))),
        }
    except Exception as error:
        status = (
            400
            if isinstance(
                error,
                DocumentWorkflowRejected | DocumentContentNotFound | DocumentPublishNotAllowed,
            )
            else 404
            if isinstance(error, DocumentNotFound)
            else 500
        )
        result = {"kind": "error", "status": status}
        if status != 500:
            result["message"] = str(error)
    expected = {
        key: item
        for key, item in case["result"].items()
        if key != "name" and not (key == "message" and case["result"].get("status") == 500)
    }
    assert result == expected
    assert store.trace == case["trace"]
    assert wire == case["wire"]
    assert [
        ["warn" if item.levelname == "WARNING" else "log", item.message]
        for item in caplog.records
        if item.name.startswith("knowledge_hub.modules.documents")
    ] == case["logs"]


@pytest.mark.parametrize("name", ["direct", "metadata", "storage", "gates"])
def test_v6_document_original_capture_is_hash_bound(name):
    manifest = json.loads((ROOT / f"{name}-manifest.json").read_bytes())
    assert manifest["sourceCommit"] == "95917a30f695cb8df97e1f7f0060aeba033b50ab"
    assert (
        hashlib.sha256((ROOT / f"{name}.json").read_bytes()).hexdigest()
        == manifest["evidenceSha256"]
    )
    assert (
        hashlib.sha256((ROOT / "source-build-manifest.json").read_bytes()).hexdigest()
        == manifest["buildManifestSha256"]
    )
    for item in manifest["scripts"]:
        assert (
            hashlib.sha256((Path("scripts/legacy_v6") / item["file"]).read_bytes()).hexdigest()
            == item["sha256"]
        )
    assert len(ORIGINAL["observations"]) == 187 and len(CASES) == 181
