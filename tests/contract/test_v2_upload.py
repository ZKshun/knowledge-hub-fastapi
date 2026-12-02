from copy import deepcopy

import httpx
import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from tests.support.v1_state import snapshot
from tests.support.v2_evidence import build_request_body, content_facts, load_http_cases
from tests.support.v7_contract_identity import authenticated_headers, creation_actor_fields

CASES = load_http_cases()
_DYNAMIC_DETAIL = {"id", "contentId", "createdAt", "updatedAt"}
_DYNAMIC_POSTGRES = {"id", "content_id", "created_at", "updated_at"}
_DYNAMIC_MONGO = {"_id", "documentId", "createdAt", "updatedAt"}
_BIGINT = {"id", "category_id", "team_id", "author_id", "create_by", "update_by"}


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
async def test_upload_matches_original_http_and_both_stores(storage, case) -> None:
    store = PostgresMongoDocumentStore(storage.postgres, storage.collection)
    app = create_app(Settings(_env_file=None, rustfs_enabled=False), document_store=store)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
            headers=authenticated_headers(app),
        ) as client:
            request = case["request"]
            response = await client.request(
                request["method"],
                request["path"],
                headers=request["headers"],
                content=build_request_body(case),
            )
            assert response.status_code == case["response"]["status"]
            assert response.headers["content-type"] == "application/json; charset=utf-8"
            actual = response.json()
            expected = deepcopy(case["response"]["json"])
            state = await snapshot(storage)
            assert {key: len(rows) for key, rows in state.items()} == case["count_delta"]
            if response.status_code != 201:
                assert actual == expected
                return
            identifier = actual.pop("documentId")
            assert isinstance(identifier, str) and identifier.isdecimal()
            expected.pop("documentId")
            assert actual == expected
            detail_response = await client.get(f"/documents/{identifier}")
            assert detail_response.status_code == 200
            detail = detail_response.json()
            assert detail["id"] == identifier
            assert content_facts(detail.pop("content")) == case["detail_response"]["content_facts"]
            assert {key: value for key, value in detail.items() if key not in _DYNAMIC_DETAIL} == {
                key: value
                for key, value in creation_actor_fields(case["detail_response"]["json"]).items()
                if key not in _DYNAMIC_DETAIL
            }
            postgres, mongo = state["postgres"][0], state["mongo"][0]
            assert postgres["id"] == mongo["documentId"] == identifier
            assert postgres["content_id"] == mongo["_id"] == detail["contentId"]
            assert {
                key: value for key, value in postgres.items() if key not in _DYNAMIC_POSTGRES
            } == {
                key: str(value) if key in _BIGINT and value is not None else value
                for key, value in creation_actor_fields(case["postgres_row"]).items()
                if key not in _DYNAMIC_POSTGRES
            }
            assert content_facts(mongo.pop("content")) == case["mongo_content_facts"]
            assert {key: value for key, value in mongo.items() if key not in _DYNAMIC_MONGO} == {
                key: value for key, value in case["mongo_row"].items() if key not in _DYNAMIC_MONGO
            }
            assert "fileUrl" not in detail and "file_url" not in postgres and "fileUrl" not in mongo
