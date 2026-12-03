"""Real original registration/login/refresh setup for the complete pipeline capture."""

from dataclasses import dataclass, field
from typing import Any

import httpx
from redis.asyncio import Redis

from scripts.legacy_v9.pipeline_http import Checkpoint, Snapshot
from scripts.legacy_v9.pipeline_http import request as capture_request


@dataclass
class Authentication:
    tokens: dict[str, str]
    records: list[dict[str, Any]]
    creator_id: str | None
    username: str
    redis_database: int
    redis_reads: list[dict[str, Any]] = field(default_factory=list)
    redis_after: dict[str, Any] = field(default_factory=dict)


async def authenticate(
    client: httpx.AsyncClient,
    base_url: str,
    state: Authentication,
    *,
    snapshot: Snapshot,
    checkpoint: Checkpoint,
) -> None:
    async def request(
        name: str,
        method: str,
        path: str,
        body: Any = None,
        token: str | None = None,
        expected_status: int | None = None,
    ) -> Any:
        return await capture_request(
            client,
            base_url,
            state.records,
            name,
            method,
            path,
            body,
            token=token,
            expected_status=expected_status,
            snapshot=snapshot,
            checkpoint=checkpoint,
            phase="authentication",
        )

    async def redis_value(key: str) -> str:
        owners = {
            5: "knowledge_hub_legacy_v9_pipeline_r003",
            6: "knowledge_hub_legacy_v9_pipeline_no_review_r002",
        }
        assert state.redis_database in owners
        async with Redis(
            host="127.0.0.1", port=56380, db=state.redis_database, decode_responses=True
        ) as redis:
            assert await redis.get("_v9_pipeline_owner") == owners[state.redis_database]
            value = await redis.get(key)
            assert isinstance(value, str)
            state.redis_reads.append({"key": key, "value": value})
            checkpoint()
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
    checkpoint()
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
    assert isinstance(logged_in["userInfo"]["permissions"], list)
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
        host="127.0.0.1", port=56380, db=state.redis_database, decode_responses=True
    ) as redis:
        keys = [
            "email:activation:user:" + registered["userId"],
            "email:activation:token:" + activation_token,
            "password:reset:code:" + email.lower(),
        ]
        state.redis_after = {key: await redis.get(key) for key in keys}
        assert all(value is None for value in state.redis_after.values())
