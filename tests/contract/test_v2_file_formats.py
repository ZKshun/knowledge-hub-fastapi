import hashlib
import json
from pathlib import Path

import httpx
import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.core.text import utf16_prefix
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from tests.support.v1_state import snapshot
from tests.support.v7_contract_identity import authenticated_headers

ROOT = Path(__file__).parents[1] / "fixtures/contracts/v2/parser"
CASES = [
    json.loads(path.read_text(encoding="utf-8"))
    for path in sorted((ROOT / "observations").glob("*-service.json"))
]


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["fixtureId"])
async def test_each_format_through_http_preserves_parser_result_and_store_boundary(storage, case):
    source = next((ROOT / "fixtures").glob(case["fixtureId"] + ".*"))
    data = source.read_bytes()
    assert hashlib.sha256(data).hexdigest() == case["inputSha256"]
    store = PostgresMongoDocumentStore(storage.postgres, storage.collection)
    app = create_app(Settings(_env_file=None, rustfs_enabled=False), document_store=store)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
            headers=authenticated_headers(app),
        ) as client,
    ):
        response = await client.post(
            "/documents/upload/parse",
            files={"file": (source.name, data, "application/octet-stream")},
        )
        state = await snapshot(storage)
        if case["ok"]:
            assert response.status_code == 201
            actual = response.json()
            identifier = actual.pop("documentId")
            assert actual == {
                "title": source.stem,
                "fileUrl": None,
                "fileSize": len(data),
                "fileExtension": source.suffix[1:],
                "contentLength": case["utf16Length"],
                "contentPreview": utf16_prefix(case["content"], 200),
                "status": 0,
            }
            assert len(state["postgres"]) == len(state["mongo"]) == 1
            assert state["postgres"][0]["id"] == state["mongo"][0]["documentId"] == identifier
            assert state["mongo"][0]["content"] == case["content"]
            detail = (await client.get(f"/documents/{identifier}")).json()
            assert detail["content"] == case["content"] and detail["status"] == 0
            assert detail["wordCount"] == state["postgres"][0]["word_count"]
        else:
            message = case["error"]["message"]
            if not data:
                message = "文件不能为空"
            elif case["error"]["name"] != "BadRequestException":
                message = "文件解析失败: " + message
            assert response.status_code == 400
            assert response.json() == {
                "message": message,
                "error": "Bad Request",
                "statusCode": 400,
            }
            assert state == {"postgres": [], "mongo": []}
        assert await store.journal.list_pending() == []
