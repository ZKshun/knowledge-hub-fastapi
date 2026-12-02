"""Original v7 auth and actor correspondence, with actual storage and signed tokens."""

import base64
import copy
import hmac
import json
from datetime import UTC, datetime, timedelta

import bcrypt
from sqlalchemy import select

from knowledge_hub.modules.identity.storage_models import RoleRow, UserRoleRow, UserRow
from scripts.legacy_v7.pipeline_launch import SECRET
from tests.support.v6_pipeline import Correspondence as ReviewCorrespondence
from tests.support.v6_pipeline import utc


class Correspondence(ReviewCorrespondence):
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
            if name == "users" and "email_verified" not in expected:
                assert row["email_verified"] == 1
                row = {key: value for key, value in row.items() if key != "email_verified"}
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
                    assert bcrypt.checkpw(b"synthetic-pipeline-password", current.encode())
                    assert bcrypt.checkpw(b"synthetic-pipeline-password", value.encode())
                    if old is not None:
                        assert current == old[key]
                elif key in {"id", "user_id", "role_id"}:
                    assert str(current) == correspondence.ids.get(str(value), str(value))
                else:
                    assert current == value, (name, key, current, value)


async def authenticate(source, client, storage, correspondence):
    before = await identity_snapshot(storage)
    assert_identity(source["identityBefore"], before, correspondence)
    started_all = datetime.now(UTC)
    tokens = {}
    for record in source["authentication"]:
        request = record["request"]
        started = datetime.now(UTC)
        response = await client.request(
            request["method"],
            request["path"],
            headers={
                key: correspondence.replace_ids(value) for key, value in request["headers"].items()
            },
            **(
                {"json": correspondence.values(request["body"])}
                if request["body"] is not None
                else {}
            ),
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
        assert current == correspondence.values(original)
    after = await identity_snapshot(storage)
    assert_identity(
        source["identityAfter"], after, correspondence, before, started_all, datetime.now(UTC)
    )
    return tokens, after
