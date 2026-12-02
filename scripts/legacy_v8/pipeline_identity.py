"""Real original registration/login/refresh setup for the complete pipeline capture."""

import base64
import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from redis.asyncio import Redis


@dataclass
class Authentication:
    tokens: dict[str, str]
    records: list[dict[str, Any]]
    creator_id: str | None
    username: str
    redis_database: int
    redis_reads: list[dict[str, Any]] = field(default_factory=list)
    redis_after: dict[str, Any] = field(default_factory=dict)


async def authenticate(client: httpx.AsyncClient, base_url: str, state: Authentication) -> None:
    async def request(
        name: str,
        method: str,
        path: str,
        body: Any = None,
        token: str | None = None,
        expected_status: int | None = None,
    ) -> Any:
        headers = {"authorization": "Bearer " + token} if token else {}
        started = datetime.now(UTC).isoformat()
        record: dict[str, Any] = {
            "name": name,
            "request": {"method": method, "path": path, "body": body, "headers": headers},
            "started": started,
        }
        state.records.append(record)
        try:
            response = await client.request(
                method,
                base_url + path,
                headers=headers,
                **({"json": body} if body is not None else {}),
            )
        except httpx.HTTPError as error:
            record.update(
                transportError={"type": type(error).__name__, "message": str(error)},
                finished=datetime.now(UTC).isoformat(),
            )
            raise
        record.update(
            {
                "status": response.status_code,
                "contentType": response.headers.get("content-type"),
                "headers": list(response.headers.multi_items()),
                "responseBase64": base64.b64encode(response.content).decode(),
                "responseSha256": hashlib.sha256(response.content).hexdigest(),
                "finished": datetime.now(UTC).isoformat(),
            }
        )
        try:
            record["response"] = response.json()
        except ValueError as error:
            record["responseParseError"] = {"type": type(error).__name__, "message": str(error)}
            response.raise_for_status()
            raise
        if expected_status is None:
            response.raise_for_status()
        else:
            assert response.status_code == expected_status, record
        return record["response"]

    async def redis_value(key: str) -> str:
        owners = {
            13: "knowledge_hub_legacy_v8_pipeline",
            14: "knowledge_hub_legacy_v8_pipeline_no_review",
        }
        assert state.redis_database in owners
        async with Redis(
            host="127.0.0.1", port=56379, db=state.redis_database, decode_responses=True
        ) as redis:
            assert await redis.get("_v8_pipeline_owner") == owners[state.redis_database]
            value = await redis.get(key)
            assert isinstance(value, str)
            state.redis_reads.append({"key": key, "value": value})
            return value

    username = state.username
    email = username + "@synthetic.invalid"
    registered = await request(
        "register-author",
        "POST",
        "/auth/register",
        {
            "username": username,
            "password": "synthetic-pipeline-password",
            "realName": "Synthetic pipeline author",
            "email": email,
        },
    )
    state.creator_id = registered["userId"]
    assert registered["emailVerificationRequired"] is True
    activation_token = await redis_value("email:activation:user:" + registered["userId"])
    await request("activate-author", "GET", "/auth/verify-email?token=" + activation_token)
    logged_in = await request(
        "login-author",
        "POST",
        "/auth/login",
        {"username": username, "password": "synthetic-pipeline-password"},
    )
    assert logged_in["userInfo"]["userId"] == registered["userId"]
    assert logged_in["userInfo"]["roles"] == ["ROLE_USER"]
    me = await request("me-author", "GET", "/auth/me", token=logged_in["accessToken"])
    assert me == logged_in["userInfo"]
    refreshed = await request(
        "refresh-author", "POST", "/auth/refresh", {"refreshToken": logged_in["refreshToken"]}
    )
    assert refreshed["userInfo"] == me
    await request("send-reset-author", "POST", "/auth/password/reset/send-code", {"email": email})
    reset_code = await redis_value("password:reset:code:" + email.lower())
    await request(
        "reset-author",
        "POST",
        "/auth/password/reset",
        {"email": email, "code": reset_code, "newPassword": "synthetic-pipeline-reset"},
    )
    await request(
        "login-old-password-author",
        "POST",
        "/auth/login",
        {"username": username, "password": "synthetic-pipeline-password"},
        expected_status=401,
    )
    await request(
        "login-new-password-author",
        "POST",
        "/auth/login",
        {"username": username, "password": "synthetic-pipeline-reset"},
    )
    await request("logout-author", "POST", "/auth/logout", token=refreshed["accessToken"])
    await request("me-old-token-author", "GET", "/auth/me", token=refreshed["accessToken"])
    await request(
        "refresh-old-token-author",
        "POST",
        "/auth/refresh",
        {"refreshToken": refreshed["refreshToken"]},
    )
    reviewer = await request(
        "login-reviewer", "POST", "/auth/login", {"username": "reviewer", "password": "123456"}
    )
    assert reviewer["userInfo"]["roles"] == ["ROLE_REVIEWER"]
    reviewer_ids = await request(
        "reviewer-ids", "GET", "/auth/reviewer-ids", token=reviewer["accessToken"]
    )
    assert reviewer["userInfo"]["userId"] in reviewer_ids
    state.tokens.update(user=refreshed["accessToken"], reviewer=reviewer["accessToken"])
    async with Redis(
        host="127.0.0.1", port=56379, db=state.redis_database, decode_responses=True
    ) as redis:
        keys = [
            "email:activation:user:" + registered["userId"],
            "email:activation:token:" + activation_token,
            "password:reset:code:" + email.lower(),
        ]
        state.redis_after = {key: await redis.get(key) for key in keys}
        assert all(value is None for value in state.redis_after.values())
