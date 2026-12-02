"""Original v8 activated auth and actor correspondence, with actual storage and signed tokens."""

import base64
import copy
import hmac
import json
import re
from datetime import UTC, datetime, timedelta
from email import policy
from email.parser import BytesParser

import bcrypt
from sqlalchemy import select, text

from knowledge_hub.modules.identity.storage_models import RoleRow, UserRoleRow, UserRow
from scripts.legacy_v8.pipeline_launch import SECRET
from tests.support.v6_pipeline import Correspondence as ReviewCorrespondence
from tests.support.v6_pipeline import utc


class Correspondence(ReviewCorrespondence):
    def __init__(self):
        super().__init__()
        self.database_window = None
        self.metadata_step = False

    def date(self, actual, original, key, started, finished):
        label, field = key[:2]
        database_date = isinstance(label, tuple) and (
            (label[1] == "review" and field == "created_at")
            or (label[1] == "document" and field == "updated_at" and self.metadata_step)
        )
        if database_date:
            assert self.database_window is not None
            started, finished = self.database_window
        super().date(actual, original, key, started, finished)

    def row(self, actual, original, label, started, finished):
        projected = dict(original)
        for name in ("author_id", "create_by", "update_by", "reviewer_id"):
            value = projected.get(name)
            if value is not None and str(value) in self.ids:
                projected[name] = int(self.ids[str(value)])
        super().row(actual, projected, label, started, finished)

    def values(self, value):
        if isinstance(value, dict):
            return {key: self.values(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.values(item) for item in value]
        if isinstance(value, str):
            return self.ids.get(value, value)
        return value

    def message_step(self, step):
        projected = copy.deepcopy(step)
        for message in projected["messages"]:
            if "document" in message["body"]:
                snapshot = message["body"]["document"]
                # The original Search snapshot includes authorId, not audit fields.
                snapshot["authorId"] = self.values(snapshot["authorId"])
        return projected

    def index_step(self, step):
        projected = copy.deepcopy(step)
        for hit in projected["indexes"]["chunks"]:
            hit["_source"]["author_id"] = self.values(hit["_source"]["author_id"])
        return projected

    def graph_step(self, step):
        projected = copy.deepcopy(step)
        for row in projected["graph"]["documents"]:
            row["document"]["authorId"] = self.values(row["document"]["authorId"])
        return projected


def claims(token, started, finished):
    header, payload, signature = token.split(".")

    def decode(value):
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))

    assert hmac.compare_digest(
        decode(signature), hmac.digest(SECRET.encode(), (header + "." + payload).encode(), "sha256")
    )
    assert json.loads(decode(header)) == {"alg": "HS256", "typ": "JWT"}
    result = json.loads(decode(payload))
    assert list(result) == ["sub", "username", "type", "iat", "exp"]
    assert type(result["iat"]) is int and type(result["exp"]) is int
    assert int(started.timestamp()) <= result["iat"] <= int(finished.timestamp())
    result["exp"] -= result.pop("iat")
    assert result["exp"] == (7200 if result["type"] == "access" else 604800)
    return result


async def identity_snapshot(storage):
    result = {}
    async with storage.postgres.sessions() as session:
        for name, model in (("users", UserRow), ("roles", RoleRow), ("links", UserRoleRow)):
            result[name] = [
                {column.name: getattr(row, column.name) for column in model.__table__.columns}
                for row in await session.scalars(select(model).order_by(model.id))
            ]
    return result


def identity_date(current, expected, key, correspondence, started, finished):
    assert isinstance(current, datetime)
    datetime.fromisoformat(expected["$date"])
    previous = correspondence.times.get(key)
    if previous and previous[0] == expected["$date"]:
        assert utc(current) == previous[1]
    elif started is not None:
        assert started - timedelta(milliseconds=2) <= utc(current) <= finished
    correspondence.times[key] = expected["$date"], utc(current)


def assert_identity(source, actual, correspondence, before=None, started=None, finished=None):
    for name in ("users", "roles", "links"):
        assert len(actual[name]) == len(source[name])
        for expected, row in zip(source[name], actual[name], strict=True):
            assert set(row) == set(expected)
            if name == "links" and str(expected["user_id"]) in correspondence.ids:
                correspondence.bind(expected["id"], row["id"])
            old = next(
                (item for item in (before or {}).get(name, []) if item["id"] == row["id"]), None
            )
            for key, value in expected.items():
                current = row[key]
                if isinstance(value, dict) and "$date" in value:
                    identity_date(
                        current, value, (name, row["id"], key), correspondence, started, finished
                    )
                elif key == "password" and str(expected["id"]) in correspondence.ids:
                    assert current[:7] == value[:7]
                    assert bcrypt.checkpw(b"synthetic-pipeline-reset", current.encode())
                    assert bcrypt.checkpw(b"synthetic-pipeline-reset", value.encode())
                    if old is not None:
                        assert current == old[key]
                elif key in {"id", "user_id", "role_id"}:
                    assert str(current) == correspondence.ids.get(str(value), str(value))
                else:
                    assert current == value, (name, key, current, value)


async def bind_random_values(source, record, redis, correspondence):
    if record["name"] == "activate-author":
        original = source["identityRedisReads"][0]
        key = correspondence.replace_ids(original["key"])
        token = await redis.get(key)
        assert isinstance(token, str) and re.fullmatch("[a-f0-9]{64}", token)
        assert (
            await redis.get("email:activation:token:" + token)
            == correspondence.ids[source["authentication"][0]["response"]["userId"]]
        )
        correspondence.bind(original["value"], token)
    elif record["name"] == "reset-author":
        original = source["identityRedisReads"][1]
        code = await redis.get(original["key"])
        assert isinstance(code, str) and re.fullmatch("[1-9][0-9]{5}", code)
        correspondence.bind(original["value"], code)


async def authenticate(source, client, storage, correspondence, redis):
    before = await identity_snapshot(storage)
    assert_identity(source["identityBefore"], before, correspondence)
    started_all = datetime.now(UTC)
    tokens = {}
    retained = {}
    for record in source["authentication"]:
        request = record["request"]
        await bind_random_values(source, record, redis, correspondence)
        headers = {
            key: correspondence.replace_ids(value) for key, value in request["headers"].items()
        }
        body = correspondence.values(request["body"])
        if record["name"] in {"logout-author", "me-old-token-author"}:
            headers["authorization"] = "Bearer " + retained["accessToken"]
        if record["name"] == "refresh-old-token-author":
            body = {"refreshToken": retained["refreshToken"]}
        started = datetime.now(UTC)
        response = await client.request(
            request["method"],
            correspondence.replace_ids(request["path"]),
            headers=headers,
            **({"json": body} if request["body"] is not None else {}),
        )
        finished = datetime.now(UTC)
        assert response.status_code == record["status"], (record["name"], response.text)
        assert response.headers.get("content-type") == record["contentType"]
        current, original = response.json(), record["response"]
        if record["name"] == "register-author":
            correspondence.bind(original["userId"], current["userId"])
        if isinstance(original, dict) and "accessToken" in original:
            for field in ("accessToken", "refreshToken"):
                expected_claims = claims(
                    original[field],
                    datetime.fromisoformat(record["started"]),
                    datetime.fromisoformat(record["finished"]),
                )
                assert claims(current[field], started, finished) == correspondence.values(
                    expected_claims
                )
                # Login and refresh can occur in one source second and two replay
                # seconds: claims/validity above prove each fresh issuance first.
                correspondence.ids[original[field]] = current[field]
            actor = "reviewer" if record["name"] == "login-reviewer" else "user"
            tokens[actor] = current["accessToken"]
            if record["name"] == "refresh-author":
                retained = {field: current[field] for field in ("accessToken", "refreshToken")}
        assert current == correspondence.values(original)
    after = await identity_snapshot(storage)
    assert_identity(
        source["identityAfter"], after, correspondence, before, started_all, datetime.now(UTC)
    )
    for key, expected in source["identityRedisAfter"].items():
        assert expected is None
        assert await redis.get(correspondence.replace_ids(key)) is None
    tokens["user"] = retained["accessToken"]
    return tokens, after


def assert_mail(source, folder, correspondence):
    """Compare actual source MIME text/html and recipients after binding random values."""
    actual = sorted(folder.glob("message-*.eml"))
    assert len(actual) == len(source["smtpMessages"]) == 2
    for item, path in zip(source["smtpMessages"], actual, strict=True):
        original = BytesParser(policy=policy.default).parsebytes(
            base64.b64decode(item["bodyBase64"])
        )
        current = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
        for field in ("From", "To", "Subject", "MIME-Version"):
            assert str(current[field]) == str(original[field])
        assert current.get_content_type() == original.get_content_type()
        for part, expected in zip(current.iter_parts(), original.iter_parts(), strict=True):
            for field in ("Content-Type", "Content-Transfer-Encoding"):
                assert part[field] == expected[field]
            text = expected.get_payload(decode=True).decode("utf-8")
            assert part.get_payload(decode=True).decode("utf-8") == correspondence.replace_ids(text)


async def database_time(storage):
    async with storage.postgres.engine.connect() as connection:
        value = await connection.scalar(text("SELECT clock_timestamp()"))
    assert isinstance(value, datetime)
    return utc(value)


def metadata_step(step):
    request = step.get("request", {})
    path = request.get("path", "")
    return request.get("method") in {"POST", "PUT"} and path.endswith(
        ("/publish", "/archive", "/save-draft", "/submit", "/approve", "/reject")
    )
