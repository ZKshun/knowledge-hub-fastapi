"""Fixed v9 HTTP/state replay, retaining verified v8 dynamic bindings."""

import asyncio
import base64
import hmac
import json
import os
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
from redis.asyncio import Redis
from sqlalchemy import text

from knowledge_hub.core.passwords import BcryptPasswordCodec
from scripts.legacy_v8.http_support import substitute
from scripts.legacy_v9.http_launch import SECRET
from tests.contract.comparison import assert_equivalent
from tests.support.storage import Databases
from tests.support.v7_http_replay import assert_date_transitions, setup_sql
from tests.support.v7_http_replay import normalize as prior_normalize
from tests.support.v7_http_replay import snapshot as document_snapshot

OWNER = "_v9_http_owner"


def normalize(value: Any, aliases: dict[str, str], field: str = "") -> Any:
    if isinstance(value, dict):
        return {key: normalize(item, aliases, key) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize(item, aliases) for item in value]
    if (
        field in {"userId", "roleId", "permissionId", "teamId", "parentId", "leaderId"}
        and isinstance(value, str)
        and value.isdecimal()
    ):
        canonical = value.lstrip("0") or "0"
        if canonical in aliases:
            return value[: len(value) - len(canonical)] + aliases[canonical]
    return prior_normalize(value, aliases, "last_login_at" if field == "lastLoginAt" else field)


@asynccontextmanager
async def owned_redis(database: int, owner: str) -> AsyncIterator[Redis]:
    assert database in {10, 11, 12} and owner.startswith("kh_t3_")
    client = Redis(
        host="127.0.0.1",
        port=int(os.environ.get("KH_V9_REDIS_PORT", "56380")),
        db=database,
        decode_responses=True,
    )
    assert await client.dbsize() == 0, "Refusing to overwrite an existing Redis DB"
    assert await client.set(OWNER, owner, nx=True)
    try:
        yield client
    finally:
        assert await client.get(OWNER) == owner
        keys = [key async for key in client.scan_iter() if key != OWNER]
        if keys:
            await client.delete(*keys)
        assert await client.get(OWNER) == owner
        await client.delete(OWNER)
        await client.aclose()


async def snapshot(storage: Databases, redis: Redis, owner: str) -> dict[str, Any]:
    assert await redis.get(OWNER) == owner
    result = await document_snapshot(storage)
    async with storage.postgres.engine.connect() as connection:
        result["users"] = list(
            (
                await connection.execute(
                    text("SELECT row_to_json(t) FROM (SELECT * FROM kh_user ORDER BY id) t")
                )
            ).scalars()
        )
        for name, table in (
            ("permissions", "kh_permission"),
            ("rolePermissions", "kh_role_permission"),
            ("userPermissions", "kh_user_permission"),
            ("teams", "kh_team"),
            ("teamMembers", "kh_team_member"),
        ):
            result[name] = list(
                (
                    await connection.execute(
                        text(
                            "SELECT row_to_json(t) FROM (SELECT * FROM " + table + " ORDER BY id) t"
                        )
                    )
                ).scalars()
            )
    result["redis"] = [
        {
            "key": key,
            "type": await redis.type(key),
            "value": await redis.get(key),
            "pttl": await redis.pttl(key),
        }
        for key in sorted([key async for key in redis.scan_iter()])
    ]
    return result


def bind_state(expected: dict[str, Any], actual: dict[str, Any], aliases: dict[str, str]) -> None:
    for table, unique in (("users", "username"), ("roles", "role_code")):
        rows = {row[unique]: row for row in actual[table]}
        assert len(expected[table]) == len(rows), table
        for row in expected[table]:
            assert row[unique] in rows, (table, row[unique])
            aliases[str(row["id"])] = str(rows[row[unique]]["id"])
    for table in ("documents", "reviews"):
        assert len(expected[table]) == len(actual[table]), table
        for old, new in zip(expected[table], actual[table], strict=True):
            aliases[str(old["id"])] = str(new["id"])
            if table == "documents":
                aliases[old["content_id"]] = new["content_id"]
    links = {(str(row["user_id"]), str(row["role_id"])): row for row in actual["userRoles"]}
    for row in expected["userRoles"]:
        key = (aliases[str(row["user_id"])], aliases[str(row["role_id"])])
        assert key in links, key
        aliases[str(row["id"])] = str(links[key]["id"])
    bind_domain_state(expected, actual, aliases)


def bind_domain_state(
    expected: dict[str, Any], actual: dict[str, Any], aliases: dict[str, str]
) -> None:
    for table in ("permissions", "teams"):
        assert len(expected[table]) == len(actual[table]), table
        for old, new in zip(expected[table], actual[table], strict=True):
            key = str(old["id"])
            assert aliases.get(key, str(new["id"])) == str(new["id"]), (table, key)
            aliases[key] = str(new["id"])
    for table, columns in (
        ("rolePermissions", ("role_id", "permission_id")),
        ("userPermissions", ("user_id", "permission_id")),
        ("teamMembers", ("team_id", "user_id")),
    ):
        assert len(expected[table]) == len(actual[table]), table
        current = {tuple(str(row[column]) for column in columns): row for row in actual[table]}
        assert len(current) == len(actual[table]), table
        for old in expected[table]:
            key = tuple(aliases.get(str(old[column]), str(old[column])) for column in columns)
            assert key in current, (table, key)
            aliases[str(old["id"])] = str(current[key]["id"])


def claims(token: str) -> dict[str, Any]:
    header, payload, signature = token.split(".")
    raw_signature = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
    assert hmac.compare_digest(
        raw_signature, hmac.digest(SECRET.encode(), (header + "." + payload).encode(), "sha256")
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
    headers = {key.lower(): value for key, value in expected["headers"]}
    assert response.headers.get("content-type") == headers.get("content-type"), case["name"]
    raw = bytes.fromhex(expected["bodyHex"])
    if not raw or not headers.get("content-type", "").startswith("application/json"):
        assert response.content == raw
        if case["method"] != "HEAD":
            assert response.headers.get("content-length") == headers.get("content-length")
        return
    original, current = json.loads(raw), response.json()
    for name, field in case["bind"]:
        assert isinstance(current[field], str)
        bindings[name] = current[field]
        aliases[original[field]] = current[field]
    if isinstance(original, dict) and "accessToken" in original:
        for field in ("accessToken", "refreshToken"):
            assert_equivalent(normalize(claims(original[field]), aliases), claims(current[field]))
            aliases[original[field]] = current[field]
    assert_equivalent(normalize(original, aliases), normalize(current, {}))


async def send_request(
    client: httpx.AsyncClient, case: dict[str, Any], bindings: dict[str, str]
) -> tuple[httpx.Response, list[tuple[str, str]]]:
    body = bytes.fromhex(case["body_hex"])
    for key, value in bindings.items():
        body = body.replace(("{" + key + "}").encode(), value.encode())
    headers = [("Content-Type", case["content_type"])] if case["content_type"] else []
    if case["authorization"] is not None:
        headers.append(("Authorization", substitute(case["authorization"], bindings)))
    headers.extend((name, substitute(value, bindings)) for name, value in case["headers"])
    return await client.request(
        case["method"], substitute(case["path"], bindings), headers=headers, content=body
    ), headers


class StateComparison:
    def __init__(self, original: dict[str, Any], owner: str) -> None:
        self.aliases: dict[str, str] = {original["database"]: owner}
        self.passwords: dict[str, str] = {}
        self.redis_expiry: dict[str, tuple[float, int]] = {}
        self.codec = BcryptPasswordCodec()
        states = original["snapshots"]
        for row in original["observations"]:
            before = {
                user["username"]: user["password"] for user in states[row["beforeState"]]["users"]
            }
            try:
                data = json.loads(bytes.fromhex(row["case"]["body_hex"]))
            except (ValueError, UnicodeError):
                data = None
            for user in states[row["afterState"]]["users"]:
                if before.get(user["username"]) != user["password"]:
                    assert isinstance(data, dict), row["case"]["name"]
                    password = data.get("newPassword", data.get("password"))
                    assert isinstance(password, str), row["case"]["name"]
                    self.passwords[user["password"]] = password

    async def bind_passwords(self, expected: dict[str, Any], actual: dict[str, Any]) -> None:
        users = {user["username"]: user for user in actual["users"]}
        for user in expected["users"]:
            encoded = user["password"]
            current = users[user["username"]]["password"]
            if encoded in self.aliases or encoded not in self.passwords:
                assert self.aliases.get(encoded, encoded) == current
                continue
            assert re.fullmatch(r"\$2[aby]\$10\$[./A-Za-z0-9]{53}", current)
            password = self.passwords[encoded]
            assert all(
                await asyncio.gather(
                    self.codec.compare(password, encoded), self.codec.compare(password, current)
                )
            )
            self.aliases[encoded] = current

    def redis_state(self, rows: list[dict[str, Any]], *, actual: bool) -> list[dict[str, Any]]:
        now = time.monotonic()
        result = []
        live = set()
        for row in rows:
            key = row["key"]
            if not actual:
                for old, new in self.aliases.items():
                    key = key.replace(old, new)
            ttl = row["pttl"]
            if key == OWNER:
                assert ttl == -1
            else:
                ceiling = (
                    86_400_000
                    if key.startswith("email:activation:")
                    else 600_000
                    if key.startswith("password:reset:code:")
                    else 60_000
                )
                assert 0 < ttl <= ceiling, (key, ttl, ceiling)
                if actual:
                    if key in self.redis_expiry:
                        prior, remaining = self.redis_expiry[key]
                        assert abs(ttl - (remaining - (now - prior) * 1000)) < 2000, (
                            key,
                            ttl,
                            remaining,
                        )
                    self.redis_expiry[key] = (now, ttl)
                    live.add(key)
                ttl = ceiling
            result.append(
                {
                    "key": key,
                    "type": row["type"],
                    "value": normalize(row["value"], {} if actual else self.aliases),
                    "pttl": ttl,
                }
            )
        if actual:
            self.redis_expiry = {
                key: value for key, value in self.redis_expiry.items() if key in live
            }
        return sorted(result, key=lambda row: row["key"])

    async def compare(self, expected: dict[str, Any], actual: dict[str, Any]) -> None:
        bind_state(expected, actual, self.aliases)
        await self.bind_passwords(expected, actual)
        expected = expected | {"redis": self.redis_state(expected["redis"], actual=False)}
        actual = actual | {"redis": self.redis_state(actual["redis"], actual=True)}
        assert_equivalent(normalize(expected, self.aliases), normalize(actual, {}))


async def replay(
    client: httpx.AsyncClient,
    storage: Databases,
    redis: Redis,
    owner: str,
    original: dict[str, Any],
) -> None:
    bindings: dict[str, str] = {}
    comparison = StateComparison(original, owner)
    aliases = comparison.aliases
    states = original["snapshots"]
    for row in original["observations"]:
        case = row["case"]
        try:
            await setup_sql(storage, case["before_sql"], bindings)
            before = await snapshot(storage, redis, owner)
            expected_before = states[row["beforeState"]]
            await comparison.compare(expected_before, before)
            response, headers = await send_request(client, case, bindings)
            after = await snapshot(storage, redis, owner)
            expected_after = states[row["afterState"]]
            bind_state(expected_after, after, aliases)
            compare_response(row["response"], response, aliases, bindings, case)
            for name, template in case["redis_bind"]:
                current = await redis.get(substitute(template, bindings))
                assert isinstance(current, str)
                assert re.fullmatch(
                    r"[0-9a-f]{64}" if name == "activation_token" else r"[0-9]{6}", current
                )
                bindings[name] = current
                aliases[original["bindings"][name]] = current
            await comparison.compare(expected_after, after)
            assert_date_transitions(expected_before, expected_after, before, after, aliases)
            assert_domain_date_transitions(expected_before, expected_after, before, after, aliases)
            if case["method"] == "HEAD":
                expected_get = next(
                    item["response"]
                    for item in original["observations"]
                    if item["case"]["method"] == "GET"
                    and item["case"]["path"] == case["path"]
                    and item["case"]["authorization"] == case["authorization"]
                )
                get_response = await client.get(substitute(case["path"], bindings), headers=headers)
                source_headers = {name.lower(): value for name, value in row["response"]["headers"]}
                assert int(source_headers["content-length"]) == len(
                    bytes.fromhex(expected_get["bodyHex"])
                )
                assert int(response.headers["content-length"]) == len(get_response.content)
                compare_response(expected_get, get_response, aliases, bindings, case | {"bind": []})
        except AssertionError as error:
            raise AssertionError(case["name"]) from error


def assert_domain_date_transitions(
    expected_before: dict[str, Any],
    expected_after: dict[str, Any],
    actual_before: dict[str, Any],
    actual_after: dict[str, Any],
    aliases: dict[str, str],
) -> None:
    for table in ("permissions", "teams", "rolePermissions", "userPermissions", "teamMembers"):
        old = {str(row["id"]): row for row in expected_before[table]}
        before = {str(row["id"]): row for row in actual_before[table]}
        after = {str(row["id"]): row for row in actual_after[table]}
        for row in expected_after[table]:
            key = str(row["id"])
            target = aliases.get(key, key)
            if key not in old or target not in before:
                continue
            for field in ("created_at", "updated_at"):
                if field in row:
                    assert (old[key][field] != row[field]) == (
                        before[target][field] != after[target][field]
                    ), (table, key, field)
