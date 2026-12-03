"""Replay the v9 original identity evidence without changing older JWT comparators."""

import base64
import hmac
import json
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser

from tests.support.v8_pipeline import bind_random_values

# The controlled v9 pipeline/CLI configuration, independent of every older helper's secret.
SECRET = "synthetic-v9-pipeline-secret-local-only"


def claims(token, started, finished) -> dict[str, object]:
    header, payload, signature = token.split(".")

    def decode(value):
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))

    assert hmac.compare_digest(
        decode(signature), hmac.digest(SECRET.encode(), (header + "." + payload).encode(), "sha256")
    )
    assert json.loads(decode(header)) == {"alg": "HS256", "typ": "JWT"}
    result = json.loads(decode(payload))
    assert list(result) == ["sub", "username", "type", "iat", "exp"]
    assert isinstance(result["sub"], str) and isinstance(result["username"], str)
    assert result["type"] in {"access", "refresh"}
    assert type(result["iat"]) is int and type(result["exp"]) is int
    assert int(started.timestamp()) <= result["iat"] <= int(finished.timestamp())
    result["exp"] -= result.pop("iat")
    assert result["exp"] == (7200 if result["type"] == "access" else 604800)
    return result


def compare_response(record, current, correspondence, started, finished):
    original = record["response"]
    if isinstance(original, dict) and "accessToken" in original:
        for field in ("accessToken", "refreshToken"):
            expected = claims(
                original[field],
                datetime.fromisoformat(record["started"]),
                datetime.fromisoformat(record["finished"]),
            )
            assert claims(current[field], started, finished) == correspondence.values(expected)
            # Original issuances can share one second while replay issuances do not.
            # Each new signature/claim is checked before replacing this wire-token mapping.
            correspondence.ids[original[field]] = current[field]
    assert current == correspondence.values(original)


async def request(source, record, client, storage, correspondence, redis, state, retained):
    before = await state.snapshot(storage, redis)
    await state.compare_before(record["before"], before)
    await bind_random_values(source, record, redis, correspondence)
    original = record["request"]
    headers = {key: correspondence.replace_ids(value) for key, value in original["headers"].items()}
    body = correspondence.values(original["body"])
    if record["name"] in {"logout-author", "me-old-token-author"}:
        headers["authorization"] = "Bearer " + retained["accessToken"]
    if record["name"] == "refresh-old-token-author":
        body = {"refreshToken": retained["refreshToken"]}
    started = datetime.now(UTC)
    response = await client.request(
        original["method"],
        correspondence.replace_ids(original["path"]),
        headers=headers,
        **({"json": body} if original["body"] is not None else {}),
    )
    finished = datetime.now(UTC)
    after = await state.snapshot(storage, redis)
    await state.compare_after(record, before, after, started=started, finished=finished)
    assert response.status_code == record["status"]
    assert response.headers.get("content-type") == record["contentType"]
    current = response.json()
    compare_response(record, current, correspondence, started, finished)
    return current


async def authenticate(source, client, storage, correspondence, redis, state) -> dict[str, str]:
    retained, tokens = {}, {}
    for record in source["authentication"]:
        try:
            current = await request(
                source, record, client, storage, correspondence, redis, state, retained
            )
            if record["name"] == "refresh-author":
                retained = {key: current[key] for key in ("accessToken", "refreshToken")}
            if record["name"] == "login-reviewer":
                tokens["reviewer"] = current["accessToken"]
        except Exception as error:
            error.add_note("v9 authentication step: " + record["name"])
            raise
    for key, expected in source["identityRedisAfter"].items():
        assert expected is None
        assert await redis.get(correspondence.replace_ids(key)) is None, "identityRedisAfter"
    tokens["user"] = retained["accessToken"]
    return tokens


def assert_mail(source, folder, correspondence) -> None:
    """Use original MIME and explicit aliases, never the HTTP client's listening port."""
    actual = sorted(folder.glob("message-*.eml"))
    assert len(actual) == len(source["smtpMessages"]) == 2
    for item, path in zip(source["smtpMessages"], actual, strict=True):
        original = BytesParser(policy=policy.default).parsebytes(
            base64.b64decode(item["bodyBase64"])
        )
        current = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
        for field in ("From", "To", "Subject", "MIME-Version"):
            assert str(current[field]) == correspondence.replace_ids(str(original[field]))
        assert current.get_content_type() == original.get_content_type()
        for part, expected in zip(current.iter_parts(), original.iter_parts(), strict=True):
            for field in ("Content-Type", "Content-Transfer-Encoding"):
                assert part[field] == expected[field]
            text = expected.get_payload(decode=True).decode("utf-8")
            assert part.get_payload(decode=True).decode("utf-8") == correspondence.replace_ids(text)
