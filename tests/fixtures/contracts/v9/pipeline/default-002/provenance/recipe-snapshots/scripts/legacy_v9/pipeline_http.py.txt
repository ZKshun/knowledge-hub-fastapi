"""Immediate raw HTTP and before/after evidence for synthetic pipeline requests."""

import base64
import hashlib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import httpx

type Snapshot = Callable[[], Awaitable[dict[str, Any]]]
type Checkpoint = Callable[[], None]


def error_record(error: BaseException) -> dict[str, str]:
    return {"type": type(error).__name__, "message": str(error)}


def final_write(
    write: Callable[[], None],
    primary: BaseException | None,
    secondary: list[dict[str, str]],
    phase: str,
    retain_secondary: Callable[[], None],
) -> BaseException | None:
    """A failed diagnostic write is secondary to the operation it was recording."""
    try:
        write()
    except BaseException as error:
        secondary.append({"phase": phase, **error_record(error)})
        original = primary if primary is not None else error
        if primary is not None:
            original.add_note(f"Secondary {phase}: {type(error).__name__}: {error}")
        try:
            retain_secondary()
        except BaseException as retention_error:
            secondary.append({"phase": phase + "ErrorRetention", **error_record(retention_error)})
            original.add_note(
                f"Secondary error retention: {type(retention_error).__name__}: {retention_error}"
            )
        return original
    return primary


async def request(
    client: httpx.AsyncClient,
    base_url: str,
    records: list[dict[str, Any]],
    name: str,
    method: str,
    path: str,
    body: Any = None,
    *,
    token: str | None = None,
    expected_status: int | None = None,
    snapshot: Snapshot,
    checkpoint: Checkpoint,
    phase: str | None = None,
) -> Any:
    headers = {"authorization": "Bearer " + token} if token else {}
    record: dict[str, Any] = {
        "name": name,
        "started": datetime.now(UTC).isoformat(),
        "stage": "before",
        "request": {"method": method, "path": path, "body": body, "headers": headers},
    }
    records.append(record)
    if phase is not None:
        record["phase"] = phase
    failure: BaseException | None = None
    result: Any = None
    try:
        checkpoint()
        record["before"] = await snapshot()
        record["stage"] = "send"
        checkpoint()
        response = await client.request(
            method, base_url + path, headers=headers, **({"json": body} if body is not None else {})
        )
        record.update(
            status=response.status_code,
            contentType=response.headers.get("content-type"),
            headers=list(response.headers.multi_items()),
            responseBase64=base64.b64encode(response.content).decode(),
            responseSha256=hashlib.sha256(response.content).hexdigest(),
            stage="response",
        )
        checkpoint()
        result = response.json() if response.content else None
        record["response"] = result
        if expected_status is None:
            response.raise_for_status()
        elif response.status_code != expected_status:
            raise AssertionError((name, response.status_code, expected_status))
        record["stage"] = "completed"
    except BaseException as error:
        failure = error
        record["failure"] = error_record(error)
    finally:
        try:
            record["after"] = await snapshot()
        except BaseException as error:
            record["afterFailure"] = error_record(error)
            if failure is None:
                failure = error
        record["finished"] = datetime.now(UTC).isoformat()
        try:
            checkpoint()
        except BaseException as error:
            record["checkpointFailure"] = error_record(error)
            if failure is None:
                failure = error
    if failure is not None:
        raise failure
    return result
