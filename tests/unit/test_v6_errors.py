import json

import pytest
from fastapi import Request

from knowledge_hub.app.error_handlers import application_error
from knowledge_hub.modules.documents.errors import DocumentWorkflowRejected, InvalidDocumentChange
from knowledge_hub.modules.reviews.errors import ReviewNotAllowed, ReviewNotFound


@pytest.mark.parametrize(
    ("error", "code", "label", "message"),
    [
        (ReviewNotFound("99"), 404, "Not Found", "Review 99 not found"),
        (ReviewNotAllowed("驳回意见不能为空"), 400, "Bad Request", "驳回意见不能为空"),
        (
            DocumentWorkflowRejected("审核中的文档不可编辑"),
            400,
            "Bad Request",
            "审核中的文档不可编辑",
        ),
    ],
)
async def test_new_workflow_errors_keep_original_http_shape(error, code, label, message) -> None:
    response = await application_error(Request({"type": "http"}), error)
    assert response.status_code == code
    assert json.loads(response.body) == {"message": message, "error": label, "statusCode": code}


async def test_legacy_invalid_document_change_keeps_generic_500() -> None:
    response = await application_error(Request({"type": "http"}), InvalidDocumentChange("private"))
    assert response.status_code == 500
    assert json.loads(response.body) == {"statusCode": 500, "message": "Internal server error"}
