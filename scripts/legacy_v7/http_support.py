"""Wire and synthetic-state recording for the original v7 HTTP collector."""

import base64
import hashlib
import hmac
import http.client
import json
from typing import cast

import psycopg
from bson.json_util import dumps
from pymongo.database import Database

from scripts.legacy_v7.http_cases import MISSING, HttpCase, SqlAction
from scripts.legacy_v7.launch import SECRET


def substitute(value: str, bindings: dict[str, str]) -> str:
    for key, replacement in bindings.items():
        value = value.replace("{" + key + "}", replacement)
    return value


def mint(payload: object, *, secret: str = SECRET) -> str:
    def encode(value: object) -> bytes:
        raw = json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=")

    signing = encode({"alg": "HS256", "typ": "JWT"}) + b"." + encode(payload)
    signature = base64.urlsafe_b64encode(hmac.digest(secret.encode(), signing, "sha256")).rstrip(
        b"="
    )
    return (signing + b"." + signature).decode()


def synthetic_tokens(bindings: dict[str, str]) -> tuple[dict[str, str], dict[str, object]]:
    access: dict[str, object] = {"sub": bindings["user_id"], "type": "access", "iat": 1}
    payloads: dict[str, object] = {
        "expired": access | {"exp": 1},
        "no_type": {"sub": bindings["user_id"]},
        "null_sub": {"sub": None, "type": "access"},
        "missing_sub": {"type": "access"},
        "number_sub": access | {"sub": 1000000000000000003},
        "object_sub": access | {"sub": {}},
        "array_sub": access | {"sub": []},
        "false_sub": access | {"sub": False},
        "missing_user": access | {"sub": MISSING},
        "string_payload": "synthetic",
        "wrong_claimed_roles": access | {"username": "fake", "roles": ["ROLE_ADMIN"]},
    }
    result = {name: mint(payload) for name, payload in payloads.items()}
    result["wrong_signature"] = mint(access, secret="synthetic-v7-deliberately-wrong-secret")
    return result, payloads


def run_sql(
    connection: psycopg.Connection[tuple[object, ...]],
    actions: tuple[SqlAction, ...],
    bindings: dict[str, str],
) -> list[dict[str, object]]:
    result = []
    for action in actions:
        values = tuple(
            substitute(value, bindings) if isinstance(value, str) else value
            for value in action.parameters
        )
        cursor = connection.execute(action.statement, values)
        result.append(
            {"statement": action.statement, "parameters": values, "rowcount": cursor.rowcount}
        )
    return result


def snapshot(
    connection: psycopg.Connection[tuple[object, ...]], mongo: Database[dict[str, object]]
) -> dict[str, object]:
    tables = {
        "users": "SELECT id,username,email,real_name,avatar,status,last_login_at,created_at,updated_at,deleted FROM kh_user ORDER BY id",
        "roles": "SELECT * FROM kh_role ORDER BY id",
        "userRoles": "SELECT * FROM kh_user_role ORDER BY id",
        "documents": "SELECT * FROM kh_document ORDER BY id",
        "reviews": "SELECT * FROM kh_document_review ORDER BY id",
    }
    result: dict[str, object] = {}
    for name, query in tables.items():
        result[name] = [
            row[0]
            for row in connection.execute("SELECT row_to_json(t) FROM (" + query + ") t").fetchall()
        ]
    result["mongo"] = json.loads(dumps(list(mongo["document_content"].find().sort("_id", 1))))
    return result


def send(
    port: int, case: HttpCase, bindings: dict[str, str]
) -> tuple[dict[str, object], dict[str, object]]:
    path = substitute(case.path, bindings)
    body = bytes.fromhex(case.body_hex)
    for key, value in bindings.items():
        body = body.replace(("{" + key + "}").encode(), value.encode())
    headers: list[tuple[str, str]] = [("Connection", "close")]
    if case.content_type:
        headers.append(("Content-Type", case.content_type))
    if case.authorization is not None:
        headers.append(("Authorization", substitute(case.authorization, bindings)))
    headers.extend((name, substitute(value, bindings)) for name, value in case.headers)
    headers.append(("Content-Length", str(len(body))))
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        connection.putrequest(case.method, path, skip_accept_encoding=True)
        for name, value in headers:
            connection.putheader(name, value)
        connection.endheaders(body)
        response = connection.getresponse()
        raw = response.read()
        observed: dict[str, object] = {
            "status": response.status,
            "headers": response.getheaders(),
            "bodyHex": raw.hex(),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    finally:
        connection.close()
    actual: dict[str, object] = {
        "method": case.method,
        "path": path,
        "headers": headers,
        "bodyHex": body.hex(),
    }
    return actual, observed


def update_bindings(case: HttpCase, response: dict[str, object], bindings: dict[str, str]) -> None:
    if not case.bind:
        return
    if not isinstance(response["status"], int) or response["status"] >= 300:
        raise ValueError(
            f"Original setup binding failed in {case.name}; raw observation is retained"
        )
    parsed = json.loads(bytes.fromhex(cast(str, response["bodyHex"])))
    for name, field in case.bind:
        value = parsed
        for part in field.split("."):
            value = value[part]
        if not isinstance(value, str):
            raise ValueError(f"Unexpected original binding type: {case.name}/{field}")
        bindings[name] = value
