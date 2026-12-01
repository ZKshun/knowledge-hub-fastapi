import asyncio
import errno
import json
import logging
import os
import re
import threading
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, cast
from urllib.parse import urlsplit
from uuid import uuid4

from boto3.session import Session
from botocore.config import Config
from botocore.exceptions import ClientError, EndpointConnectionError

from knowledge_hub.core.config import Settings
from knowledge_hub.core.text import utf16_prefix
from knowledge_hub.integrations.object_storage.errors import (
    ObjectStorageError,
    ObjectStorageUnavailable,
)

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

_LOGGER = logging.getLogger("knowledge_hub.object_storage")
_WINDOWS_PATHS = os.name == "nt"
_EXISTING_BUCKET = re.compile("BucketAlreadyOwnedByYou|BucketAlreadyExists|already exists", re.I)
_MIME_EXTENSIONS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}


def _create_client(settings: Settings) -> "S3Client":
    return Session().client(
        "s3",
        endpoint_url=settings.rustfs_endpoint,
        region_name=settings.rustfs_region,
        aws_access_key_id=settings.rustfs_access_key.get_secret_value(),
        aws_secret_access_key=settings.rustfs_secret_key.get_secret_value(),
        config=Config(
            s3={"addressing_style": "path"},
            retries={"mode": "standard", "total_max_attempts": 3},
            # The original Smithy handler leaves both timeouts unset.
            connect_timeout=None,
            read_timeout=None,
        ),
    )


def _extension(file_name: str) -> str:
    # Node path.extname follows the host OS. win32 only skips an ASCII letter
    # drive prefix; unlike ntpath.splitdrive it does not strip an entire UNC root.
    if _WINDOWS_PATHS:
        file_name = re.sub(r"^[A-Za-z]:", "", file_name).replace("\\", "/")
    basename = file_name.rstrip("/").rsplit("/", 1)[-1]
    index = basename.rfind(".")
    return basename[index:] if index > 0 and basename != ".." else ""


def _object_key(file_name: str, content_type: str, prefix: str) -> str:
    extension = _extension(file_name) or _MIME_EXTENSIONS.get(content_type, "")
    basename = re.sub(r"\.[^.]+$", "", file_name) or "file"
    safe_base = utf16_prefix(re.sub(r"[^A-Za-z0-9_\u4e00-\u9fff.-]+", "_", basename), 64)
    # The original uses the server's local calendar date, independent of document clocks.
    date_path = datetime.now().strftime("%Y/%m/%d")
    return f"{prefix.strip('/')}/{date_path}/{safe_base}-{uuid4()}{extension}"


def _connection_refused(error: BaseException) -> bool:
    pending, visited = [error], set()
    while pending:
        current = pending.pop()
        if id(current) in visited:
            continue
        visited.add(id(current))
        if getattr(current, "errno", None) in (errno.ECONNREFUSED, 10061):
            return True
        values: list[object] = [current.__cause__, current.__context__]
        if isinstance(current, EndpointConnectionError):
            values.append(current.kwargs.get("error"))
        pending.extend(value for value in values if isinstance(value, BaseException))
    return False


def _storage_failure(error: Exception, endpoint: str) -> ObjectStorageError:
    if isinstance(error, ObjectStorageError):
        return error
    if isinstance(error, ClientError):
        details = error.response.get("Error", {})
        return ObjectStorageError(details.get("Message") or details.get("Code") or "UnknownError")
    if isinstance(error, EndpointConnectionError) and _connection_refused(error):
        address = urlsplit(endpoint)
        port = address.port or (443 if address.scheme == "https" else 80)
        return ObjectStorageError(f"connect ECONNREFUSED {address.hostname}:{port}")
    return ObjectStorageError(str(error))


class RustfsStorage:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: S3Client | None = None
        self._client_lock = threading.Lock()
        self._pending: set[asyncio.Task[object]] = set()
        self._closed = False
        base = settings.rustfs_public_url or settings.rustfs_endpoint
        self._public_base = base[:-1] if base.endswith("/") else base

    def is_enabled(self) -> bool:
        return self._settings.rustfs_enabled and not self._closed

    async def initialize(self) -> None:
        """Best-effort bucket setup; lifespan can schedule this without blocking startup."""
        if not self.is_enabled():
            return
        try:
            await self._run(self._ensure_bucket)
        except ObjectStorageError as error:
            _LOGGER.warning(
                json.dumps(
                    {
                        "event": "object_storage_initialization_failed",
                        "error_type": type(error).__name__,
                    }
                )
            )

    async def upload_bytes(
        self, data: bytes, *, file_name: str, content_type: str, prefix: str = "documents"
    ) -> str:
        def upload() -> str:
            self._ensure_bucket()
            key = _object_key(file_name, content_type, prefix)
            self._get_client().put_object(
                Bucket=self._settings.rustfs_bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
                ContentLength=len(data),
            )
            return f"{self._public_base}/{self._settings.rustfs_bucket}/{key}"

        return cast(str, await self._run(upload))

    def _get_client(self) -> "S3Client":
        with self._client_lock:
            if self._client is None:
                self._client = _create_client(self._settings)
            return self._client

    def _ensure_bucket(self) -> None:
        client = self._get_client()
        try:
            client.head_bucket(Bucket=self._settings.rustfs_bucket)
            return
        except Exception:
            # Original service attempts CREATE after every HEAD failure, including 403.
            pass
        try:
            client.create_bucket(Bucket=self._settings.rustfs_bucket)
        except Exception as error:
            failure = _storage_failure(error, self._settings.rustfs_endpoint)
            if not _EXISTING_BUCKET.search(str(failure)):
                raise failure from error

    async def _run(self, operation: Callable[[], object]) -> object:
        if not self.is_enabled():
            raise ObjectStorageUnavailable()
        task = asyncio.create_task(asyncio.to_thread(operation))
        self._pending.add(task)
        task.add_done_callback(self._completed)
        try:
            return await asyncio.shield(task)
        except Exception as error:
            raise _storage_failure(error, self._settings.rustfs_endpoint) from error

    def _completed(self, task: asyncio.Task[object]) -> None:
        self._pending.discard(task)
        if not task.cancelled():
            task.exception()

    async def close(self) -> None:
        self._closed = True
        # Cancelling an ASGI request cannot stop a synchronous SDK call already running.
        # Drain those calls before closing the shared client's connection pool.
        while self._pending:
            # A cancelled shutdown must not cancel the tasks tracking those threads.
            await asyncio.shield(asyncio.gather(*tuple(self._pending), return_exceptions=True))
        if self._client is not None:
            await asyncio.to_thread(self._client.close)
