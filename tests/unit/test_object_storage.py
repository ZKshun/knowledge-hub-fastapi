import asyncio
import base64
import hashlib
import importlib
import json
import re
import threading
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import boto3
import pytest
from botocore.config import Config
from botocore.stub import Stubber

from knowledge_hub.core.config import Settings

EVIDENCE = Path(__file__).parents[1] / "fixtures/contracts/v2/storage"
UUID = "00000000-0000-4000-8000-000000000001"
UUID_PATTERN = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


@pytest.fixture(autouse=True)
def clean_storage_environment(monkeypatch):
    for name in (
        "RUSTFS_ENABLED",
        "RUSTFS_ENDPOINT",
        "RUSTFS_PUBLIC_URL",
        "RUSTFS_ACCESS_KEY",
        "RUSTFS_SECRET_KEY",
        "RUSTFS_BUCKET",
        "RUSTFS_REGION",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize(
    ("value", "enabled"),
    [
        ("false", False),
        ("FALSE", False),
        ("true", True),
        ("0", True),
        ("", True),
        (" false ", True),
        ("no", True),
    ],
)
def test_only_exact_case_insensitive_false_disables_storage(monkeypatch, value, enabled):
    monkeypatch.setenv("RUSTFS_ENABLED", value)
    assert Settings().model_dump().get("rustfs_enabled") is enabled


def test_default_storage_settings_and_secret_redaction():
    values = Settings().model_dump()
    assert values.get("rustfs_enabled") is True
    assert values.get("rustfs_endpoint") == "http://localhost:9000"
    assert values.get("rustfs_public_url") == ""
    assert values.get("rustfs_bucket") == "knowledge-hub"
    assert values.get("rustfs_region") == "us-east-1"
    settings = Settings(RUSTFS_ACCESS_KEY="sensitive-access", RUSTFS_SECRET_KEY="sensitive-secret")
    assert "sensitive-access" not in repr(settings)
    assert "sensitive-secret" not in settings.model_dump_json()


def test_observed_storage_fixture_integrity():
    manifest = json.loads((EVIDENCE / "manifest.json").read_text())
    assert manifest["source_sha"] == "4e4610079bf9fe43d7ee3bf9e2765996556a91e1"
    assert len(manifest["files"]) == 29
    for entry in manifest["files"]:
        assert (
            hashlib.sha256((EVIDENCE / entry["file"]).read_bytes()).hexdigest() == entry["sha256"]
        )


def storage_module():
    return importlib.import_module("knowledge_hub.integrations.object_storage.client")


def sdk_client():
    return boto3.client(
        "s3",
        endpoint_url="http://127.0.0.1:59000",
        region_name="us-east-1",
        aws_access_key_id="synthetic-access",
        aws_secret_access_key="synthetic-secret",
        config=Config(s3={"addressing_style": "path"}),
    )


def settings(**overrides):
    return Settings(
        RUSTFS_ENDPOINT="http://127.0.0.1:59000",
        RUSTFS_BUCKET="kh-v2-storage-baseline",
        RUSTFS_ACCESS_KEY="synthetic-access",
        RUSTFS_SECRET_KEY="synthetic-secret",
        **overrides,
    )


class FrozenDate(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 1, 23, 59, 58, tzinfo=tz)


def observed_uploads():
    if not EVIDENCE.exists():
        return []
    cases = []
    for filename in sorted(EVIDENCE.glob("direct-*.json")):
        observation = json.loads(filename.read_text())
        for index, upload in enumerate(observation["uploads"]):
            if "authenticated_get" in upload:
                cases.append(pytest.param(observation, upload, id=f"{filename.stem}-{index}"))
    return cases


@pytest.mark.parametrize(("observation", "upload"), observed_uploads())
async def test_upload_matches_real_legacy_keys_urls_bytes_and_metadata(observation, upload):
    module = storage_module()
    options = upload["options"]
    data = base64.b64decode(upload["authenticated_get"]["body_base64"])
    expected_key = re.sub(UUID_PATTERN, UUID, upload["key"])
    expected_url = re.sub(UUID_PATTERN, UUID, upload["url"])
    config = observation["input"]["config"]
    client = sdk_client()
    with Stubber(client) as stub:
        stub.add_response("head_bucket", {}, {"Bucket": "kh-v2-storage-baseline"})
        stub.add_response(
            "put_object",
            {},
            {
                "Bucket": "kh-v2-storage-baseline",
                "Key": expected_key,
                "Body": data,
                "ContentType": options["contentType"],
                "ContentLength": len(data),
            },
        )
        with (
            patch.object(module, "_create_client", return_value=client),
            patch.object(module, "uuid4", return_value=UUID),
            patch.object(module, "datetime", FrozenDate),
        ):
            storage = module.RustfsStorage(settings(**config))
            result = await storage.upload_bytes(
                data,
                file_name=options["fileName"],
                content_type=options["contentType"],
                prefix=options.get("prefix", "documents"),
            )
            assert result == expected_url
            await storage.close()
        stub.assert_no_pending_responses()


async def test_first_upload_creates_missing_bucket_before_put():
    module = storage_module()
    client = sdk_client()
    with Stubber(client) as stub:
        stub.add_client_error("head_bucket", "404", "", http_status_code=404)
        stub.add_response("create_bucket", {}, {"Bucket": "kh-v2-storage-baseline"})
        stub.add_response(
            "put_object",
            {},
            {
                "Bucket": "kh-v2-storage-baseline",
                "Key": f"documents/2026/12/01/n-{UUID}.txt",
                "Body": b"raw",
                "ContentType": "text/plain",
                "ContentLength": 3,
            },
        )
        with (
            patch.object(module, "_create_client", return_value=client),
            patch.object(module, "uuid4", return_value=UUID),
            patch.object(module, "datetime", FrozenDate),
        ):
            storage = module.RustfsStorage(settings())
            assert (
                await storage.upload_bytes(b"raw", file_name="n.txt", content_type="text/plain")
            ).endswith(f"n-{UUID}.txt")
            await storage.close()
        stub.assert_no_pending_responses()


@pytest.mark.parametrize(
    "message", ["BucketAlreadyOwnedByYou", "BucketAlreadyExists", "Bucket already exists"]
)
async def test_concurrent_bucket_creation_is_ignored_by_original_message_pattern(message):
    module = storage_module()
    client = sdk_client()
    with Stubber(client) as stub:
        stub.add_client_error("head_bucket", "404", "", http_status_code=404)
        stub.add_client_error("create_bucket", "Conflict", message, http_status_code=409)
        stub.add_response("put_object", {})
        with patch.object(module, "_create_client", return_value=client):
            storage = module.RustfsStorage(settings())
            assert await storage.upload_bytes(b"raw", file_name="n.txt", content_type="text/plain")
            await storage.close()
        stub.assert_no_pending_responses()


async def test_failed_initialization_does_not_disable_upload_retry_or_log_secret(caplog):
    module = storage_module()
    client = sdk_client()
    with Stubber(client) as stub:
        stub.add_client_error("head_bucket", "Forbidden", "private-error", http_status_code=403)
        stub.add_client_error("create_bucket", "Forbidden", "private-error", http_status_code=403)
        stub.add_response("head_bucket", {})
        stub.add_response("put_object", {})
        with patch.object(module, "_create_client", return_value=client):
            storage = module.RustfsStorage(settings())
            await storage.initialize()
            assert storage.is_enabled()
            assert "object_storage_initialization_failed" in caplog.text
            assert "private-error" not in caplog.text
            assert await storage.upload_bytes(b"raw", file_name="n.txt", content_type="text/plain")
            await storage.close()
        stub.assert_no_pending_responses()


@pytest.mark.parametrize("stage", ["create_bucket", "put_object"])
async def test_sdk_service_message_is_exposed_without_python_exception_wrapper(stage):
    module = storage_module()
    client = sdk_client()
    with Stubber(client) as stub:
        if stage == "create_bucket":
            stub.add_client_error("head_bucket", "Forbidden", "UnknownError", http_status_code=403)
        else:
            stub.add_response("head_bucket", {})
        stub.add_client_error(
            stage,
            "InvalidAccessKeyId",
            "The Access Key Id you provided does not exist in our records.",
            http_status_code=403,
        )
        with patch.object(module, "_create_client", return_value=client):
            storage = module.RustfsStorage(settings())
            with pytest.raises(module.ObjectStorageError) as error:
                await storage.upload_bytes(b"raw", file_name="n.txt", content_type="text/plain")
            assert (
                str(error.value) == "The Access Key Id you provided does not exist in our records."
            )
            await storage.close()
        stub.assert_no_pending_responses()


async def test_disabled_storage_never_creates_sdk_client():
    module = storage_module()
    with patch.object(
        module, "_create_client", side_effect=AssertionError("Disabled storage reached SDK")
    ):
        storage = module.RustfsStorage(settings(RUSTFS_ENABLED="false"))
        await storage.initialize()
        assert not storage.is_enabled()
        with pytest.raises(
            module.ObjectStorageUnavailable, match="RustFS 未启用或未配置，无法上传文件"
        ):
            await storage.upload_bytes(b"a", file_name="a", content_type="text/plain")
        await storage.close()


async def test_sdk_work_does_not_block_loop_and_close_waits_for_cancelled_upload():
    module = storage_module()
    client = sdk_client()
    entered, release, exited = threading.Event(), threading.Event(), threading.Event()
    owner = threading.get_ident()

    def slow_put(**kwargs):
        assert threading.get_ident() != owner
        entered.set()
        assert release.wait(4), "Event loop could not release blocking SDK call"
        exited.set()
        return {}

    with (
        patch.object(module, "_create_client", return_value=client),
        patch.object(client, "head_bucket", return_value={}),
        patch.object(client, "put_object", side_effect=slow_put),
    ):
        storage = module.RustfsStorage(settings())
        upload = asyncio.create_task(
            storage.upload_bytes(b"a", file_name="a", content_type="text/plain")
        )
        assert await asyncio.to_thread(entered.wait, 2)
        upload.cancel()
        with pytest.raises(asyncio.CancelledError):
            await upload
        closing = asyncio.create_task(storage.close())
        await asyncio.sleep(0)
        assert not closing.done()
        release.set()
        await asyncio.wait_for(closing, 2)
        assert exited.is_set()


def test_client_factory_uses_explicit_path_style_and_three_total_attempts():
    module = storage_module()
    client = module._create_client(settings())
    try:
        assert client.meta.endpoint_url == "http://127.0.0.1:59000"
        assert client.meta.config.s3["addressing_style"] == "path"
        assert client.meta.config.retries["total_max_attempts"] == 3
        assert client.meta.config.connect_timeout is None
        assert client.meta.config.read_timeout is None
    finally:
        client.close()


@pytest.mark.parametrize("platform", ["win32", "posix"])
def test_extension_matches_original_node_platform_rules(monkeypatch, platform):
    module = storage_module()
    probe = json.loads((EVIDENCE / "supplement/extname-platforms.json").read_text(encoding="utf-8"))
    assert probe["source_sha"] == "4e4610079bf9fe43d7ee3bf9e2765996556a91e1"
    assert probe["node_version"] == "v22.23.2"
    assert probe["host_platform"] == "win32"
    monkeypatch.setattr(module, "_WINDOWS_PATHS", platform == "win32", raising=False)
    for case in probe["cases"]:
        assert case["host"] == case["win32"]
        assert module._extension(case["file_name"]) == case[platform], case["file_name"]


@pytest.mark.parametrize(
    ("file_name", "expected"),
    [
        ("1:.txt", "1_-.txt"),
        ("0:.pdf", "0_-.pdf"),
        ("_:.png", "__-.png"),
        ("//server/share.txt", "_server_share-.txt"),
        ("C:.txt", "C_-"),
    ],
)
def test_direct_upload_key_keeps_node_drive_and_unc_extension(monkeypatch, file_name, expected):
    module = storage_module()
    monkeypatch.setattr(module, "_WINDOWS_PATHS", True, raising=False)
    with (
        patch.object(module, "uuid4", return_value=""),
        patch.object(module, "datetime", FrozenDate),
    ):
        assert module._object_key(file_name, "text/plain", "documents") == (
            "documents/2026/12/01/" + expected
        )


async def test_cancelled_close_retry_drains_put_and_rejects_new_uploads():
    module = storage_module()
    client = sdk_client()
    entered, release, exited = threading.Event(), threading.Event(), threading.Event()
    close_saw_finished_put = []

    def blocked_put(**kwargs):
        entered.set()
        try:
            assert release.wait(4), "Test did not release the in-flight PUT"
            return {}
        finally:
            exited.set()

    with (
        patch.object(module, "_create_client", return_value=client),
        patch.object(client, "head_bucket", return_value={}) as head,
        patch.object(client, "put_object", side_effect=blocked_put),
        patch.object(
            client, "close", side_effect=lambda: close_saw_finished_put.append(exited.is_set())
        ),
    ):
        storage = module.RustfsStorage(settings())
        upload = asyncio.create_task(
            storage.upload_bytes(b"old", file_name="old.txt", content_type="text/plain")
        )
        closing = retry = None
        try:
            assert await asyncio.to_thread(entered.wait, 2)
            closing = asyncio.create_task(storage.close())
            await asyncio.sleep(0)
            assert not storage.is_enabled()
            with pytest.raises(module.ObjectStorageUnavailable):
                await storage.upload_bytes(b"new", file_name="new.txt", content_type="text/plain")
            closing.cancel()
            with pytest.raises(asyncio.CancelledError):
                await closing
            retry = asyncio.create_task(storage.close())
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(asyncio.shield(retry), 0.1)
            assert close_saw_finished_put == []
            assert not exited.is_set()
            release.set()
            assert (await asyncio.wait_for(upload, 2)).endswith(".txt")
            await asyncio.wait_for(retry, 2)
            assert close_saw_finished_put == [True]
            with pytest.raises(module.ObjectStorageUnavailable):
                await storage.upload_bytes(b"new", file_name="new.txt", content_type="text/plain")
            assert head.call_count == 1
        finally:
            release.set()
            await asyncio.gather(
                *(task for task in (upload, closing, retry) if task is not None),
                return_exceptions=True,
            )
            await asyncio.to_thread(exited.wait, 2)
