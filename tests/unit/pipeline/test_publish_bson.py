import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from bson import json_util

from knowledge_hub.app.responses import LegacyJSONResponse
from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.models import Document, PublishedDocumentDetail
from knowledge_hub.modules.documents.schemas import published_document_response

CASES = json.loads(
    Path("tests/fixtures/contracts/v3/publish/bson-values.json").read_text(encoding="utf-8")
)["observations"]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_raw_bson_publication_matches_original_http(case):
    now = datetime(2024, 1, 2, tzinfo=UTC)
    document = Document(
        id=DocumentId("1"),
        title="Synthetic",
        content_id="000000000000000000000001",
        created_at=now,
        updated_at=now,
    )
    detail = PublishedDocumentDetail(document=document, content=json_util.loads(case["inputEjson"]))
    response = published_document_response(detail)
    wire = LegacyJSONResponse(response.model_dump(mode="json", by_alias=True))
    assert wire.status_code == case["status"]
    assert json.loads(wire.body)["content"] == case["response"]["content"]
