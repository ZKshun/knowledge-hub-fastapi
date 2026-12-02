"""Real original registration/login/refresh setup for the complete pipeline capture."""

import base64
import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx


@dataclass
class Authentication:
    tokens: dict[str, str]
    records: list[dict[str, Any]]
    creator_id: str | None
    username: str


async def authenticate(client: httpx.AsyncClient, base_url: str, state: Authentication) -> None:
    async def request(
        name: str, method: str, path: str, body: Any = None, token: str | None = None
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
        response.raise_for_status()
        return record["response"]

    username = state.username
    registered = await request(
        "register-author",
        "POST",
        "/auth/register",
        {
            "username": username,
            "password": "synthetic-pipeline-password",
            "realName": "Synthetic pipeline author",
        },
    )
    state.creator_id = registered["userId"]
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
    reviewer = await request(
        "login-reviewer", "POST", "/auth/login", {"username": "reviewer", "password": "123456"}
    )
    assert reviewer["userInfo"]["roles"] == ["ROLE_REVIEWER"]
    reviewer_ids = await request(
        "reviewer-ids", "GET", "/auth/reviewer-ids", token=reviewer["accessToken"]
    )
    assert reviewer["userInfo"]["userId"] in reviewer_ids
    state.tokens.update(user=refreshed["accessToken"], reviewer=reviewer["accessToken"])
