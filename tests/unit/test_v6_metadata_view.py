from datetime import UTC, datetime

import pytest

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.models import Document
from knowledge_hub.modules.documents.storage_models import to_document, to_row


def test_raw_metadata_view_preserves_unknown_status_for_workflow_checks() -> None:
    now = datetime(2026, 12, 1, tzinfo=UTC)
    row = to_row(
        Document(
            id=DocumentId("601"),
            title="synthetic",
            content_id="000000000000000000000601",
            created_at=now,
            updated_at=now,
        )
    )
    row.status = 9
    with pytest.raises(ValueError):
        to_document(row)
    assert to_document(row, raw_status=True).status == 9


def test_raw_metadata_view_does_not_change_other_document_fields() -> None:
    now = datetime(2026, 12, 1, tzinfo=UTC)
    row = to_row(
        Document(
            id=DocumentId("602"),
            title="synthetic",
            content_id="000000000000000000000602",
            created_at=now,
            updated_at=now,
        )
    )
    assert to_document(row, raw_status=True) == to_document(row)
