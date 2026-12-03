"""Exact loopback HTTP and read-only snapshots of owned synthetic v9 stores."""

import hashlib
import http.client
import json
import socket
from typing import Protocol, cast

import psycopg
from bson.json_util import dumps
from pymongo.database import Database

from scripts.legacy_v9.http_cases import HttpCase, SqlAction

type Resp = bytes | int | None | list[Resp]


class RespStream(Protocol):
    def readline(self, size: int = -1, /) -> bytes: ...

    def read(self, size: int = -1, /) -> bytes: ...

    def write(self, value: bytes, /) -> int: ...

    def flush(self) -> None: ...


def substitute(value: str, bindings: dict[str, str]) -> str:
    for key, replacement in bindings.items():
        value = value.replace("{" + key + "}", replacement)
    return value


def _read_resp(stream: RespStream) -> Resp:
    line = stream.readline(1024 * 1024)
    if not line.endswith(b"\r\n"):
        raise ValueError("Incomplete synthetic Redis response")
    prefix, body = line[:1], line[1:-2]
    if prefix == b"-":
        raise ValueError("Synthetic Redis error: " + body.decode("utf-8", "replace"))
    if prefix == b"+":
        return body
    if prefix == b":":
        return int(body)
    if prefix == b"*":
        count = int(body)
        return None if count == -1 else [_read_resp(stream) for _ in range(count)]
    if prefix == b"$":
        size = int(body)
        if size == -1:
            return None
        if size < 0 or size > 16 * 1024 * 1024:
            raise ValueError("Unexpected synthetic Redis bulk size")
        data = stream.read(size)
        if len(data) != size or stream.read(2) != b"\r\n":
            raise ValueError("Incomplete synthetic Redis bulk response")
        return data
    raise ValueError("Unsupported synthetic Redis response")


class RedisReader:
    """No write command; root launcher alone prepares explicit DB ownership."""

    def __init__(self, port: int, database: int, owner: str) -> None:
        if port != 56380 or database not in (1, 2, 3):
            raise ValueError("Only the three dedicated v9 HTTP Redis DBs are allowed")
        self.port, self.database, self.owner = port, database, owner

    @staticmethod
    def _command(stream: RespStream, *parts: str) -> Resp:
        if parts[0] not in {"SELECT", "GET", "SCAN", "TYPE", "PTTL"}:
            raise ValueError("HTTP evidence Redis access is read-only")
        values = [part.encode("utf-8") for part in parts]
        stream.write(
            b"*"
            + str(len(values)).encode()
            + b"\r\n"
            + b"".join(
                b"$" + str(len(value)).encode() + b"\r\n" + value + b"\r\n" for value in values
            )
        )
        stream.flush()
        return _read_resp(stream)

    def command(self, *parts: str) -> Resp:
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as connection:
            with connection.makefile("rwb") as stream:
                self._command(stream, "SELECT", str(self.database))
                marker = self._command(stream, "GET", "_v9_http_owner")
                if marker != self.owner.encode():
                    raise ValueError("Redis owner does not match this exact synthetic HTTP DB")
                return self._command(stream, *parts)

    def get(self, key: str) -> str | None:
        value = self.command("GET", key)
        if value is None:
            return None
        if not isinstance(value, bytes):
            raise ValueError("Expected a synthetic Redis string")
        return value.decode("utf-8")

    def snapshot(self) -> list[dict[str, object]]:
        cursor, keys = "0", set[str]()
        while True:
            page = self.command("SCAN", cursor, "COUNT", "100")
            if not isinstance(page, list) or len(page) != 2:
                raise ValueError("Invalid SCAN result")
            next_cursor, values = page
            if not isinstance(next_cursor, bytes) or not isinstance(values, list):
                raise ValueError("Invalid SCAN cursor/keys")
            for raw_key in values:
                if not isinstance(raw_key, bytes):
                    raise ValueError("Invalid Redis key")
                keys.add(raw_key.decode("utf-8"))
            cursor = next_cursor.decode("ascii")
            if cursor == "0":
                break
        result: list[dict[str, object]] = []
        for key in sorted(keys):
            kind = self.command("TYPE", key)
            if not isinstance(kind, bytes) or kind not in (b"string", b"none"):
                raise ValueError("Unexpected non-string key in owned HTTP Redis DB")
            result.append(
                {
                    "key": key,
                    "type": kind.decode(),
                    "value": self.get(key),
                    "pttl": self.command("PTTL", key),
                }
            )
        return result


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
    connection: psycopg.Connection[tuple[object, ...]],
    mongo: Database[dict[str, object]],
    redis: RedisReader,
) -> dict[str, object]:
    tables = {
        "users": "kh_user",
        "roles": "kh_role",
        "userRoles": "kh_user_role",
        "documents": "kh_document",
        "reviews": "kh_document_review",
        "permissions": "kh_permission",
        "rolePermissions": "kh_role_permission",
        "userPermissions": "kh_user_permission",
        "teams": "kh_team",
        "teamMembers": "kh_team_member",
    }
    result: dict[str, object] = {}
    for name, table in tables.items():
        # Closed table constants, never a request parameter; all identities are synthetic.
        result[name] = [
            row[0]
            for row in connection.execute(
                "SELECT row_to_json(t) FROM (SELECT * FROM " + table + " ORDER BY id) t"
            ).fetchall()
        ]
    result["mongo"] = json.loads(dumps(list(mongo["document_content"].find().sort("_id", 1))))
    result["redis"] = redis.snapshot()
    return result


def send(
    port: int, case: HttpCase, bindings: dict[str, str]
) -> tuple[dict[str, object], dict[str, object]]:
    if port not in (43124, 43125, 43126):
        raise ValueError("Only the dedicated original v9 HTTP ports are allowed")
    path = substitute(case.path, bindings)
    body = bytes.fromhex(case.body_hex)
    for key, value in bindings.items():
        body = body.replace(("{" + key + "}").encode(), value.encode())
    headers = [("Connection", "close")]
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
    return {
        "method": case.method,
        "path": path,
        "headers": headers,
        "bodyHex": body.hex(),
    }, observed


def update_bindings(
    case: HttpCase, response: dict[str, object], bindings: dict[str, str], redis: RedisReader
) -> dict[str, str]:
    updates: dict[str, str] = {}
    if not case.bind and not case.redis_bind:
        return updates
    if not isinstance(response["status"], int) or response["status"] >= 300:
        raise ValueError(f"Original setup binding failed: {case.name}; raw evidence retained")
    parsed = json.loads(bytes.fromhex(cast(str, response["bodyHex"])))
    for name, field in case.bind:
        value = parsed
        for part in field.split("."):
            value = value[part]
        if not isinstance(value, str):
            raise ValueError(f"Unexpected original binding type: {case.name}/{field}")
        updates[name] = value
    for name, key in case.redis_bind:
        value = redis.get(substitute(key, bindings | updates))
        if value is None:
            raise ValueError(f"Expected synthetic Redis binding absent: {case.name}/{key}")
        updates[name] = value
    bindings.update(updates)
    return updates
