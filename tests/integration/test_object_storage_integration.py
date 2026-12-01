import asyncio
import base64
import hashlib
import json
import os
import re
from pathlib import Path
from uuid import uuid4

import boto3
import httpx
import pytest
from botocore.config import Config

from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.object_storage.client import RustfsStorage
from knowledge_hub.integrations.object_storage.errors import ObjectStorageError

EVIDENCE = Path(__file__).parents[1] / "fixtures/contracts/v2/storage"
ENDPOINT = "http://127.0.0.1:59000"
UUID_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


@pytest.fixture(autouse=True)
def require_isolated_rustfs():
    if os.environ.get("KH_RUN_OBJECT_STORAGE_TESTS") != "1":
        pytest.skip("Requires isolated RustFS 59000 and KH_RUN_OBJECT_STORAGE_TESTS=1")


def settings(bucket, **changes):
    values = {
        "RUSTFS_ENABLED": "true",
        "RUSTFS_ENDPOINT": ENDPOINT,
        "RUSTFS_PUBLIC_URL": "",
        "RUSTFS_ACCESS_KEY": "khstorageadmin",
        "RUSTFS_SECRET_KEY": "local-storage-contract-only",
        "RUSTFS_BUCKET": bucket,
        "RUSTFS_REGION": "us-east-1",
    }
    values.update(changes)
    return Settings(**values)


def inspector():
    return boto3.client(
        "s3",
        endpoint_url=ENDPOINT,
        region_name="us-east-1",
        aws_access_key_id="khstorageadmin",
        aws_secret_access_key="local-storage-contract-only",
        config=Config(s3={"addressing_style": "path"}),
    )


def normalized_key(key):
    return re.sub(r"[0-9]{4}/[0-9]{2}/[0-9]{2}", "<date>", re.sub(UUID_PATTERN, "<uuid>", key))


def read_object(client, bucket, key):
    result = client.get_object(Bucket=bucket, Key=key)
    try:
        data = result["Body"].read()
    finally:
        result["Body"].close()
    return data, result["ContentType"], result["ContentLength"]


async def test_real_uploads_match_21_original_storage_observations():
    bucket = "kh-v2-python-" + uuid4().hex
    client = inspector()
    observed = 0
    try:
        for path in sorted(EVIDENCE.glob("direct-*.json")):
            case = json.loads(path.read_text())
            options = case["input"]["config"]
            for upload in case["uploads"]:
                if "authenticated_get" not in upload:
                    continue
                storage = RustfsStorage(settings(bucket, **options))
                try:
                    request = upload["options"]
                    data = base64.b64decode(upload["authenticated_get"]["body_base64"])
                    url = await storage.upload_bytes(
                        data,
                        file_name=request["fileName"],
                        content_type=request["contentType"],
                        prefix=request.get("prefix", "documents"),
                    )
                    key = url.split("/" + bucket + "/", 1)[1]
                    assert normalized_key(key) == normalized_key(upload["key"]), path.name
                    got, mime, size = await asyncio.to_thread(read_object, client, bucket, key)
                    assert hashlib.sha256(got).hexdigest() == upload["input_sha256"], path.name
                    assert mime == request["contentType"] and size == len(data), path.name
                    observed += 1
                finally:
                    await storage.close()
        assert observed == 21
        listed = await asyncio.to_thread(client.list_objects_v2, Bucket=bucket)
        assert listed["KeyCount"] == 21
        # The original only returns URLs: it does not make the bucket public.
        first_key = listed["Contents"][0]["Key"]
        async with httpx.AsyncClient(trust_env=False) as http:
            response = await http.get(f"{ENDPOINT}/{bucket}/{first_key}")
        assert response.status_code == 403
    finally:
        await asyncio.to_thread(client.close)


@pytest.mark.parametrize(
    "case_name", ["20-invalid-bucket", "21-invalid-credential", "22-unreachable-endpoint"]
)
async def test_real_failures_keep_original_service_message(case_name):
    case = json.loads((EVIDENCE / f"direct-{case_name}.json").read_text())
    storage = RustfsStorage(settings("kh-v2-python-" + uuid4().hex, **case["input"]["config"]))
    try:
        await storage.initialize()
        assert storage.is_enabled()
        with pytest.raises(ObjectStorageError) as error:
            await storage.upload_bytes(b"raw", file_name="synthetic.txt", content_type="text/plain")
        assert str(error.value) == case["uploads"][0]["error"]["message"]
    finally:
        await storage.close()


async def test_real_concurrent_first_uploads_and_failed_put_preserve_objects():
    bucket = "kh-v2-python-" + uuid4().hex
    storage = RustfsStorage(settings(bucket))
    client = inspector()
    try:
        urls = await asyncio.gather(
            *(
                storage.upload_bytes(data, file_name="same.txt", content_type="text/plain")
                for data in (b"first", b"second")
            )
        )
        assert urls[0] != urls[1]
        for url, data in zip(urls, (b"first", b"second"), strict=True):
            key = url.split("/" + bucket + "/", 1)[1]
            assert (await asyncio.to_thread(read_object, client, bucket, key))[0] == data
        with pytest.raises(ObjectStorageError, match="Invalid object key"):
            await storage.upload_bytes(
                b"third", file_name="same.txt", content_type="text/plain", prefix="nested//folder"
            )
        await storage.initialize()
        listed = await asyncio.to_thread(client.list_objects_v2, Bucket=bucket)
        assert listed["KeyCount"] == 2
    finally:
        await storage.close()
        await asyncio.to_thread(client.close)
