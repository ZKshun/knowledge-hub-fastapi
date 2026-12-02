"""Audit decisions from original real-storage observations; no Python goldens."""

import hashlib
import json
from dataclasses import fields, replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.documents import service
from knowledge_hub.modules.documents.models import (
    CreateDocumentCommand,
    Document,
    DocumentDetail,
    UpdateDocumentCommand,
)
from knowledge_hub.modules.reviews.models import ReviewRecord
from knowledge_hub.modules.reviews.service import ReviewService

FIXTURES = Path("tests/fixtures/contracts/v7/actor")
SOURCE = json.loads((FIXTURES / "observed.json").read_bytes())
STAMP = datetime(2025, 1, 2, tzinfo=UTC)
ID = DocumentId("9007199254741037")
CASES = [case for case in SOURCE["observations"] if case["result"]["kind"] == "success"]


def snake(name):
    return "".join("_" + char.lower() if char.isupper() else char for char in name)


def untag(value):
    if value == {"$js": "undefined"}:
        return UNDEFINED
    if isinstance(value, dict):
        return {snake(key): untag(item) for key, item in value.items()}
    return value


def actor_for(recipe):
    actor = untag(recipe.get("actor"))
    return SimpleNamespace(user_id=actor.get("user_id")) if isinstance(actor, dict) else None


class Boundary:
    def __init__(self, case):
        self.case = case
        self.document = Document(
            id=ID,
            title="Synthetic actor document",
            content_id="6b0f93a25b30433c7dcd7a92",
            created_at=STAMP,
            updated_at=STAMP,
            status=case["recipe"].get("status", 0),
            author_id="9007199254741399",
            create_by="9007199254741399",
            update_by="9007199254741399",
        )
        self.body = "Stored actor body"
        self.review = ReviewRecord(
            id="9007199254742037",
            document_id=ID,
            before_status=0,
            created_at=STAMP,
            reviewer_id=None if case["recipe"].get("nullPrior") else "9007199254741399",
            reviewer_name=None if case["recipe"].get("nullPrior") else "Prior reviewer",
        )

    def now(self):
        return STAMP

    def next_id(self):
        return ID

    async def create(self, detail):
        self.document, self.body = detail.document, detail.content
        return detail

    async def mutate(self, identity, transform, *, metadata_check, provided_fields):
        metadata_check(self.document)
        target = transform(DocumentDetail(document=self.document, content=self.body)).target
        self.document, self.body = target.document, target.content
        return target

    async def load_publication_content(self, identity):
        return self.body

    async def get_metadata(self, identity):
        return self.document

    async def save_metadata(self, current, target):
        self.document = target
        return target

    async def find_review(self, identity):
        return self.review

    async def save_review(self, current, target, *, provided_fields=None):
        if self.case["recipe"].get("concurrentReviewer"):
            self.review = replace(
                self.review, reviewer_id="9007199254741371", reviewer_name="Concurrent reviewer"
            )
        names = provided_fields if provided_fields is not None else {f.name for f in fields(target)}
        self.review = replace(self.review, **{name: getattr(target, name) for name in names})
        return target

    async def after_publish(self, document, content=None):
        pass

    async def after_unpublish(self, identity):
        pass


def test_actor_original_provenance():
    manifest = json.loads((FIXTURES / "manifest.json").read_bytes())
    assert manifest["sourceCommit"] == "84bc6b1054354b3b5bdff9a24e11f82fdbf07160"
    assert manifest["counts"] == {"controller": 8, "storage": 69}
    for name, key in [
        ("observed.json", "observedSha256"),
        ("capture.jsonl", "captureLinesSha256"),
        ("source-build.json", "sourceBuildSha256"),
    ]:
        assert hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest() == manifest[key]
    for name, digest in manifest["recipes"].items():
        assert hashlib.sha256((Path("scripts/legacy_v7") / name).read_bytes()).hexdigest() == digest


def test_actor_number_supplement_provenance():
    folder = FIXTURES / "number"
    manifest = json.loads((folder / "manifest.json").read_bytes())
    assert manifest["sourceCommit"] == "84bc6b1054354b3b5bdff9a24e11f82fdbf07160"
    assert manifest["counts"] == {"controller": 0, "storage": 2}
    for name, key in (
        ("observed.json", "observedSha256"),
        ("capture.jsonl", "captureLinesSha256"),
        ("source-build.json", "sourceBuildSha256"),
    ):
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == manifest[key]
    assert (folder / "source-build.json").read_bytes() == (
        FIXTURES / "source-build.json"
    ).read_bytes()
    for name, digest in manifest["recipes"].items():
        assert hashlib.sha256((Path("scripts/legacy_v7") / name).read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["recipe"]["name"])
async def test_original_actor_audit_decisions(case):
    recipe, boundary = case["recipe"], Boundary(case)
    operation = recipe["operation"]
    dto = {
        key: value for key, value in untag(recipe.get("dto", {})).items() if value is not UNDEFINED
    }
    common = dict(
        store=boundary, clock=boundary, publisher=boundary, require_approval=recipe["approval"]
    )
    if operation == "create":
        await service.create_document(
            CreateDocumentCommand(
                title="Created actor document", content="Created actor body", **dto
            ),
            **common,
            ids=boundary,
            actor=actor_for(recipe),
        )
    elif operation == "update":
        await service.update_document(
            ID, UpdateDocumentCommand(changes=dto), **common, actor=actor_for(recipe)
        )
    elif operation == "upload":
        from knowledge_hub.modules.documents.router import DocumentServices
        from knowledge_hub.modules.ingestion.models import UploadedDocument
        from knowledge_hub.modules.ingestion.schemas import UploadParseRequest
        from knowledge_hub.modules.ingestion.service import upload_and_create_document

        class Parser:
            async def parse(self, file):
                return "Parsed actor body"

        class Storage:
            def is_enabled(self):
                return True

            async def upload_bytes(self, *args, **kwargs):
                return "http://synthetic.invalid/actor.txt"

        await upload_and_create_document(
            UploadedDocument("actor.txt", b"Synthetic file input", "text/plain"),
            UploadParseRequest(**recipe.get("dto", {})),
            parser=Parser(),
            storage=Storage(),
            documents=DocumentServices(
                store=boundary,
                ids=boundary,
                clock=boundary,
                publisher=boundary,
                review=boundary,
                require_approval=recipe["approval"],
            ),
            actor=actor_for(recipe),
        )
    else:
        review = ReviewService(
            store=boundary, documents=boundary, publisher=boundary, ids=boundary, clock=boundary
        )
        args = [untag(value) for value in recipe["args"]]
        if operation == "approve":
            await review.approve(
                boundary.review.id, *args, **({"review_comment": " Comment "} if args else {})
            )
        else:
            await review.reject(boundary.review.id, recipe.get("comment", " Comment "), *args)
        expected = case["after"]["reviews"][0]
        assert (
            str(boundary.review.reviewer_id) if boundary.review.reviewer_id is not None else None
        ) == expected["reviewer_id"]
        assert boundary.review.reviewer_name == expected["reviewer_name"]
        assert boundary.review.review_comment == expected["review_comment"]
        return
    expected = case["after"]["postgres"][0]
    for name in ("author_id", "create_by", "update_by"):
        value = getattr(boundary.document, name)
        assert (str(value) if value is not None else None) == expected[name], name
