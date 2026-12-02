"""Replay original v7 requests with real credentials, scoped stores and explicit ID bindings."""

import base64
import hashlib
import hmac
import json
from datetime import datetime
from typing import Any

import httpx
from bson import ObjectId
from sqlalchemy import text

from scripts.legacy_v7.http_additional_capture import multipart
from scripts.legacy_v7.http_support import substitute, synthetic_tokens
from scripts.legacy_v7.launch import SECRET
from tests.contract.comparison import assert_equivalent
from tests.support.storage import Databases
from tests.support.v1_state import snapshot as verified_document_snapshot

_DATES = frozenset(
    {
        "created_at",
        "updated_at",
        "last_login_at",
        "publish_time",
        "reviewed_at",
        "createdAt",
        "updatedAt",
        "publishTime",
        "reviewedAt",
        "$date",
    }
)


async def snapshot(storage: Databases) -> dict[str, Any]:
    queries = {
        "users": "SELECT id,username,email,real_name,avatar,status,last_login_at,created_at,updated_at,deleted FROM kh_user ORDER BY id",
        "roles": "SELECT * FROM kh_role ORDER BY id",
        "userRoles": "SELECT * FROM kh_user_role ORDER BY id",
        "documents": "SELECT * FROM kh_document ORDER BY id",
        "reviews": "SELECT * FROM kh_document_review ORDER BY id",
    }
    result: dict[str, Any] = {}
    async with storage.postgres.engine.connect() as connection:
        for name, query in queries.items():
            result[name] = list(
                (
                    await connection.execute(text("SELECT row_to_json(t) FROM (" + query + ") t"))
                ).scalars()
            )
    # The accepted v1 adapter verifies journal ownership and empty compensated
    # creation fences before excluding only their internal bookkeeping fields.
    verified = await verified_document_snapshot(storage)
    result["mongo"] = [
        {
            key: {"$oid": value}
            if key == "_id"
            else {"$date": value}
            if key in {"createdAt", "updatedAt"}
            else value
            for key, value in row.items()
        }
        for row in verified["mongo"]
    ]
    return result


def bind_state(expected: dict[str, Any], actual: dict[str, Any], aliases: dict[str, str]) -> None:
    actual_users = {row["username"]: row for row in actual["users"]}
    for row in expected["users"]:
        if row["username"] in actual_users:
            aliases[str(row["id"])] = str(actual_users[row["username"]]["id"])
    for name in ("documents", "reviews"):
        assert len(expected[name]) == len(actual[name]), name
        for original, current in zip(expected[name], actual[name], strict=True):
            aliases[str(original["id"])] = str(current["id"])
            if name == "documents":
                aliases[original["content_id"]] = current["content_id"]
    links = {(str(row["user_id"]), str(row["role_id"])): row for row in actual["userRoles"]}
    for row in expected["userRoles"]:
        key = (aliases.get(str(row["user_id"]), str(row["user_id"])), str(row["role_id"]))
        if key in links:
            aliases[str(row["id"])] = str(links[key]["id"])


def normalize(value: Any, aliases: dict[str, str], field: str = "") -> Any:
    if isinstance(value, dict):
        return {key: normalize(item, aliases, key) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize(item, aliases) for item in value]
    if value is not None and field in _DATES:
        assert isinstance(value, str)
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return "<valid timestamp>"
    if isinstance(value, str):
        if field == "message" and value.startswith("Document ") and value.endswith(" not found"):
            document_id = value[len("Document ") : -len(" not found")]
            if document_id in aliases:
                return f"Document {aliases[document_id]} not found"
        return aliases.get(value, value)
    if type(value) is int and str(value) in aliases:
        return int(aliases[str(value)])
    return value


def assert_date_transitions(
    expected_before: dict[str, Any],
    expected_after: dict[str, Any],
    actual_before: dict[str, Any],
    actual_after: dict[str, Any],
    aliases: dict[str, str],
) -> None:
    for table in ("users", "documents", "reviews"):
        original_old = {str(row["id"]): row for row in expected_before[table]}
        current_old = {str(row["id"]): row for row in actual_before[table]}
        current_new = {str(row["id"]): row for row in actual_after[table]}
        for row in expected_after[table]:
            key = str(row["id"])
            current_key = aliases.get(key, key)
            if key not in original_old or current_key not in current_old:
                continue
            for field in _DATES.intersection(row):
                changed = original_old[key][field] != row[field]
                actual_changed = current_old[current_key][field] != current_new[current_key][field]
                assert actual_changed == changed, (table, key, field, changed, actual_changed)


async def setup_sql(
    storage: Databases, actions: list[dict[str, Any]], bindings: dict[str, str]
) -> None:
    async with storage.postgres.engine.begin() as connection:
        for action in actions:
            statement = action["statement"]
            parameters = {}
            for index, value in enumerate(action["parameters"]):
                statement = statement.replace("%s", f":p{index}", 1)
                value = substitute(value, bindings) if isinstance(value, str) else value
                parameters[f"p{index}"] = (
                    int(value) if isinstance(value, str) and value.isdecimal() else value
                )
            await connection.execute(text(statement), parameters)


async def assert_compensated_summary(
    storage: Databases,
    before: dict[str, Any],
    after: dict[str, Any],
    source_before: dict[str, Any],
    source_after: dict[str, Any],
    aliases: dict[str, str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    # D011: this precise PG failure restores the whole Mongo before snapshot.
    assert after == before
    changed = [
        (old, new)
        for old, new in zip(source_before["mongo"], source_after["mongo"], strict=True)
        if old != new
    ]
    assert len(changed) == 1
    old, new = changed[0]
    assert {key for key in old if old[key] != new[key]} == {"contentSummary", "updatedAt"}
    document_id = aliases[old["documentId"]]
    async with storage.postgres.engine.connect() as connection:
        records = (
            (
                await connection.execute(
                    text(
                        "SELECT operation_id, operation_type, state, snapshot, last_error FROM kh_document_operation WHERE document_id=:id AND state='compensated'"
                    ),
                    {"id": int(document_id)},
                )
            )
            .mappings()
            .all()
        )
    assert len(records) == 1
    operation = records[0]
    assert operation["operation_type"] == "update" and operation["state"] == "compensated"
    # Successful accepted recovery clears last_error; it records pending failures only.
    assert operation["last_error"] is None
    content_id = aliases[old["_id"]["$oid"]]
    assert operation["snapshot"]["content_id"] == content_id
    raw = await storage.collection.find_one({"_id": ObjectId(content_id)})
    assert raw is not None and raw["operationId"] == "rollback:" + str(operation["operation_id"])
    return old, new


def recovery_projection(
    state: dict[str, Any], restored: tuple[dict[str, Any], dict[str, Any]] | None
) -> dict[str, Any]:
    if restored is None:
        return state
    old, changed = restored
    rows = []
    for row in state["mongo"]:
        if row["_id"] == old["_id"]:
            # No subsequent source write to this content may be silently discarded.
            assert row == changed
            row = row | {"contentSummary": old["contentSummary"], "updatedAt": old["updatedAt"]}
        rows.append(row)
    return state | {"mongo": rows}


def claims(token: str) -> dict[str, Any]:
    header, payload, signature = token.split(".")
    actual_signature = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
    assert hmac.compare_digest(
        actual_signature, hmac.digest(SECRET.encode(), (header + "." + payload).encode(), "sha256")
    )
    assert json.loads(base64.urlsafe_b64decode(header + "=" * (-len(header) % 4))) == {
        "alg": "HS256",
        "typ": "JWT",
    }
    decoded: dict[str, Any] = json.loads(
        base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
    )
    assert list(decoded) == ["sub", "username", "type", "iat", "exp"]
    assert type(decoded["iat"]) is int and type(decoded["exp"]) is int
    decoded["exp"] -= decoded["iat"]
    decoded["iat"] = "<issued seconds>"
    return decoded


def compare_response(
    expected: dict[str, Any],
    response: httpx.Response,
    aliases: dict[str, str],
    bindings: dict[str, str],
    case: dict[str, Any],
) -> None:
    assert response.status_code == expected["status"], (case["name"], response.text)
    headers = {name.lower(): value for name, value in expected["headers"]}
    assert response.headers.get("content-type") == headers.get("content-type"), case["name"]
    raw = bytes.fromhex(expected["bodyHex"])
    if not raw or not headers.get("content-type", "").startswith("application/json"):
        assert response.content == raw, case["name"]
        if not headers.get("content-type", "").startswith("application/json"):
            assert response.headers.get("content-length") == headers.get("content-length"), case[
                "name"
            ]
        return
    original = json.loads(raw)
    current = response.json()
    for name, field in case["bind"]:
        assert isinstance(current[field], str), (case["name"], field)
        bindings[name] = current[field]
        aliases[original[field]] = current[field]
    if isinstance(original, dict) and "accessToken" in original:
        for field in ("accessToken", "refreshToken"):
            assert_equivalent(normalize(claims(original[field]), aliases), claims(current[field]))
            aliases[original[field]] = current[field]
    assert_equivalent(normalize(original, aliases), normalize(current, {}))


async def send_request(
    client: httpx.AsyncClient, row: dict[str, Any], bindings: dict[str, str]
) -> tuple[httpx.Response, list[tuple[str, str]]]:
    case = row["case"]
    body = bytes.fromhex(case["body_hex"])
    if recipe := case.get("body_recipe"):
        body = multipart(recipe["fileSize"], recipe["fields"])
        assert len(body) == row["request"]["bodySize"]
        assert hashlib.sha256(body).hexdigest() == row["request"]["bodySha256"]
    for key, value in bindings.items():
        body = body.replace(("{" + key + "}").encode(), value.encode())
    headers = [("Content-Type", case["content_type"])] if case["content_type"] else []
    if case["authorization"] is not None:
        headers.append(("Authorization", substitute(case["authorization"], bindings)))
    headers.extend((name, substitute(value, bindings)) for name, value in case["headers"])
    if recipe and recipe["headersOnly"]:
        headers.append(("Content-Length", str(len(body))))

        async def unread_body():
            raise AssertionError("Anonymous multipart body was consumed before authentication")
            yield b""  # pragma: no cover

        content = unread_body()
    else:
        content = body
    response = await client.request(
        case["method"], substitute(case["path"], bindings), headers=headers, content=content
    )
    return response, headers


async def replay(client: httpx.AsyncClient, storage: Databases, original: dict[str, Any]) -> None:
    bindings: dict[str, str] = {}
    aliases: dict[str, str] = {}
    restored = None
    source_states = original["snapshots"]
    for row in original["observations"]:
        case = row["case"]
        if "user_id" in bindings:
            tokens, _ = synthetic_tokens(bindings)
            bindings.update(tokens)
        await setup_sql(storage, case["before_sql"], bindings)
        before = await snapshot(storage)
        expected_before = source_states[row["beforeState"]]
        bind_state(expected_before, before, aliases)
        assert_equivalent(
            normalize(recovery_projection(expected_before, restored), aliases),
            normalize(before, {}),
        )
        response, headers = await send_request(client, row, bindings)
        if case["method"] == "HEAD":
            get_response = await client.get(substitute(case["path"], bindings), headers=headers)
            expected_get = next(
                item
                for item in original["observations"]
                if item["case"]["method"] == "GET"
                and item["case"]["path"] == case["path"]
                and item["case"]["authorization"] == case["authorization"]
            )["response"]
            original_headers = {name.lower(): value for name, value in row["response"]["headers"]}
            assert int(original_headers["content-length"]) == len(
                bytes.fromhex(expected_get["bodyHex"])
            )
            assert int(response.headers["content-length"]) == len(get_response.content)
            compare_response(expected_get, get_response, aliases, bindings, case | {"bind": []})
        after = await snapshot(storage)
        expected_after = source_states[row["afterState"]]
        bind_state(expected_after, after, aliases)
        if case["name"] == "additional-patch-empty":
            assert response.status_code == row["response"]["status"] == 500
            restored = await assert_compensated_summary(
                storage, before, after, expected_before, expected_after, aliases
            )
        try:
            compare_response(row["response"], response, aliases, bindings, case)
            assert_equivalent(
                normalize(recovery_projection(expected_after, restored), aliases),
                normalize(after, {}),
            )
            assert_date_transitions(expected_before, expected_after, before, after, aliases)
        except AssertionError as error:
            raise AssertionError(case["name"]) from error
