import asyncio
import base64
import hashlib
import json
import os
import re
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import boto3
import pytest
from botocore.config import Config

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.core.text import content_length, utf16_prefix
from knowledge_hub.integrations.object_storage.client import RustfsStorage
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from tests.support.v1_state import snapshot
from tests.support.v7_storage_identity import REVIEWER_ID, authenticated_storage_client

ROOT = Path(__file__).parents[1] / "fixtures/contracts/v2"
CASES = [
    json.loads(p.read_text(encoding="utf-8"))
    for p in sorted((ROOT / "storage").glob("http-*.json"))
]
ENDPOINT = "http://127.0.0.1:59000"
UUID_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


@pytest.fixture
async def objects():
    if os.environ.get("KH_RUN_OBJECT_STORAGE_TESTS") != "1":
        pytest.skip("Requires isolated RustFS 59000 and KH_RUN_OBJECT_STORAGE_TESTS=1")
    # Preserve URL length as well as syntax for original UTF-16 preview assertions.
    bucket = "kh-v2-" + uuid4().hex[: len("kh-v2-http-storage") - 6]
    config = Settings(
        _env_file=None,
        rustfs_enabled=True,
        rustfs_endpoint=ENDPOINT,
        rustfs_public_url="",
        rustfs_access_key="khstorageadmin",
        rustfs_secret_key="local-storage-contract-only",
        rustfs_bucket=bucket,
    )
    storage = RustfsStorage(config)
    client = boto3.client(
        "s3",
        endpoint_url=ENDPOINT,
        region_name="us-east-1",
        aws_access_key_id="khstorageadmin",
        aws_secret_access_key="local-storage-contract-only",
        config=Config(s3={"addressing_style": "path"}),
    )
    await storage.initialize()
    try:
        yield storage, client, bucket
    finally:
        await storage.close()
        await asyncio.to_thread(client.close)


def key_shape(key):
    return re.sub(r"\d{4}/\d{2}/\d{2}", "<date>", re.sub(UUID_PATTERN, "<uuid>", key))


def object_bytes(client, bucket, key):
    response = client.get_object(Bucket=bucket, Key=key)
    try:
        return response["Body"].read(), response["ContentType"]
    finally:
        response["Body"].close()


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
async def test_upload_matches_original_http_postgres_mongo_and_rustfs(storage, objects, case):
    object_store, inspector, bucket = objects
    store = PostgresMongoDocumentStore(storage.postgres, storage.collection)
    app = create_app(
        Settings(_env_file=None, rustfs_enabled=False),
        document_store=store,
        object_storage=object_store,
    )
    recipe = case["request"]["body_recipe"]
    data = base64.b64decode(recipe["file_base64"])
    assert hashlib.sha256(data).hexdigest() == case["request"]["file_sha256"]
    async with (
        app.router.lifespan_context(app),
        authenticated_storage_client(
            app, storage, base_url="http://test", raise_app_exceptions=False
        ) as client,
    ):
        response = await client.post(
            "/documents/upload/parse",
            files={"file": (recipe["filename_utf8"], data, recipe["mime"])},
            data=dict(recipe["fields"]),
        )
        assert response.status_code == case["response"]["status"]
        assert response.headers["content-type"] == "application/json; charset=utf-8"
        state = await snapshot(storage)
        assert {key: len(value) for key, value in state.items()} == case["count_delta"]
        listed = await asyncio.to_thread(inspector.list_objects_v2, Bucket=bucket)
        assert listed["KeyCount"] == len(case["new_objects"])
        original_objects = {key_shape(item["key"]): item for item in case["new_objects"]}
        replacements = {}
        for item in listed.get("Contents", []):
            original = original_objects[key_shape(item["Key"])]
            got, mime = await asyncio.to_thread(object_bytes, inspector, bucket, item["Key"])
            assert got == base64.b64decode(original["body_base64"])
            assert hashlib.sha256(got).hexdigest() == original["body_sha256"]
            assert mime == original["content_type"]
            replacements[f"{ENDPOINT}/kh-v2-http-storage/{original['key']}"] = (
                f"{ENDPOINT}/{bucket}/{item['Key']}"
            )
        if response.status_code != 201:
            assert response.json() == case["response"]["json"]
            assert await store.journal.list_pending() == []
            return
        actual = response.json()
        identifier = actual["documentId"]
        expected = deepcopy(case["response"]["json"])
        expected["documentId"] = identifier
        expected["fileUrl"] = replacements[expected["fileUrl"]]
        detail = (await client.get(f"/documents/{identifier}")).json()
        content = case["detail_response"]["json"]["content"]
        for before, after in replacements.items():
            content = content.replace(before, after)
        assert content_length(content) == expected["contentLength"]
        expected["contentPreview"] = utf16_prefix(content, 200)
        assert actual == expected
        assert detail["content"] == content
        dynamic = {"id", "contentId", "createdAt", "updatedAt", "content"}
        expected_detail = deepcopy(case["detail_response"]["json"])
        for name in ("authorId", "createBy", "updateBy"):
            if expected_detail[name] is None:
                expected_detail[name] = REVIEWER_ID
        assert {k: v for k, v in detail.items() if k not in dynamic} == {
            k: v for k, v in expected_detail.items() if k not in dynamic
        }
        pg, mongo = state["postgres"][0], state["mongo"][0]
        assert pg["id"] == mongo["documentId"] == identifier
        assert pg["content_id"] == mongo["_id"] == detail["contentId"]
        assert mongo["content"] == content and mongo["contentLength"] == content_length(content)
        assert "fileUrl" not in detail and "file_url" not in pg and "fileUrl" not in mongo
        listing = (await client.get("/documents")).json()
        assert any(row["id"] == identifier for row in listing["items"])
        deleted = await client.delete(f"/documents/{identifier}")
        assert deleted.status_code == 200
        assert (await client.get(f"/documents/{identifier}")).status_code == 404
        after_delete = await asyncio.to_thread(inspector.list_objects_v2, Bucket=bucket)
        assert after_delete["KeyCount"] == len(case["new_objects"])
        assert await store.journal.list_pending() == []


@pytest.mark.parametrize("fixture", ["docx-format", "xlsx-format", "pptx-format"])
async def test_office_http_upload_keeps_original_bytes_and_parsed_content(
    storage, objects, fixture
):
    object_store, inspector, bucket = objects
    source = next((ROOT / "parser/fixtures").glob(fixture + ".*"))
    expected = json.loads(
        (ROOT / f"parser/observations/{fixture}-service.json").read_text(encoding="utf-8")
    )
    data = source.read_bytes()
    store = PostgresMongoDocumentStore(storage.postgres, storage.collection)
    app = create_app(
        Settings(_env_file=None, rustfs_enabled=False),
        document_store=store,
        object_storage=object_store,
    )
    async with (
        app.router.lifespan_context(app),
        authenticated_storage_client(
            app, storage, base_url="http://test", raise_app_exceptions=False
        ) as client,
    ):
        response = await client.post(
            "/documents/upload/parse",
            files={"file": (source.name, data, "application/octet-stream")},
        )
        assert response.status_code == 201
        body = response.json()
        detail = (await client.get(f"/documents/{body['documentId']}")).json()
        assert detail["content"] == expected["content"]
        assert body["contentLength"] == expected["utf16Length"]
        key = body["fileUrl"].split("/" + bucket + "/", 1)[1]
        assert (await asyncio.to_thread(object_bytes, inspector, bucket, key)) == (
            data,
            "application/octet-stream",
        )
        listed = await asyncio.to_thread(inspector.list_objects_v2, Bucket=bucket)
        assert listed["KeyCount"] == 1
        state = await snapshot(storage)
        assert state["mongo"][0]["content"] == expected["content"]
        assert state["postgres"][0]["id"] == state["mongo"][0]["documentId"] == body["documentId"]


async def test_d039_shared_cross_page_pdf_completes_http_and_keeps_each_image(storage, objects):
    object_store, inspector, bucket = objects
    data = (ROOT / "parser/fixtures/pdf-images-two-pages.pdf").read_bytes()
    store = PostgresMongoDocumentStore(storage.postgres, storage.collection)
    app = create_app(
        Settings(_env_file=None, rustfs_enabled=False),
        document_store=store,
        object_storage=object_store,
    )
    async with (
        app.router.lifespan_context(app),
        authenticated_storage_client(
            app, storage, base_url="http://test", raise_app_exceptions=False
        ) as client,
    ):
        response = await asyncio.wait_for(
            client.post(
                "/documents/upload/parse",
                files={"file": ("shared-image.pdf", data, "application/pdf")},
            ),
            10,
        )
        assert response.status_code == 201
        identifier = response.json()["documentId"]
        content = (await client.get(f"/documents/{identifier}")).json()["content"]
        assert "Page one" in content and "Page two" in content
        assert content.count("![](") == 2
        listed = await asyncio.to_thread(inspector.list_objects_v2, Bucket=bucket)
        assert listed["KeyCount"] == 3
        assert (
            len([item for item in listed["Contents"] if item["Key"].startswith("pdf-images/")]) == 2
        )
        state = await snapshot(storage)
        assert len(state["postgres"]) == len(state["mongo"]) == 1
        assert state["mongo"][0]["content"] == content


@pytest.mark.parametrize(
    "case_name", ["20-invalid-bucket", "21-invalid-credential", "22-unreachable-endpoint"]
)
async def test_original_file_upload_failure_preserves_error_and_creates_no_document(
    storage, objects, case_name
):
    _, _, bucket = objects
    case = json.loads((ROOT / f"storage/direct-{case_name}.json").read_text(encoding="utf-8"))
    options = {
        "RUSTFS_ENABLED": "true",
        "RUSTFS_ENDPOINT": ENDPOINT,
        "RUSTFS_PUBLIC_URL": "",
        "RUSTFS_ACCESS_KEY": "khstorageadmin",
        "RUSTFS_SECRET_KEY": "local-storage-contract-only",
        "RUSTFS_BUCKET": bucket,
    }
    options.update(case["input"]["config"])
    object_store = RustfsStorage(Settings(**options))
    store = PostgresMongoDocumentStore(storage.postgres, storage.collection)
    app = create_app(
        Settings(_env_file=None, rustfs_enabled=False),
        document_store=store,
        object_storage=object_store,
    )
    try:
        async with (
            app.router.lifespan_context(app),
            authenticated_storage_client(
                app, storage, base_url="http://test", raise_app_exceptions=False
            ) as client,
        ):
            response = await client.post(
                "/documents/upload/parse",
                files={"file": ("failure.txt", b"synthetic body", "text/plain")},
            )
        assert response.status_code == 400
        assert response.json() == {
            "message": "原文件上传失败: " + case["uploads"][0]["error"]["message"],
            "error": "Bad Request",
            "statusCode": 400,
        }
        assert await snapshot(storage) == {"postgres": [], "mongo": []}
        assert await store.journal.list_pending() == []
    finally:
        await object_store.close()
