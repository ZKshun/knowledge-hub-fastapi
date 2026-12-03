"""Exercise v9 signed tokens, the actual fourteen-request recipe and MIME evidence."""

import base64
import copy
import hashlib
import hmac
import json
import quopri
from datetime import UTC, datetime, timedelta
from email import policy
from email.parser import BytesParser
from pathlib import Path

import httpx
import pytest

from tests.support import v9_pipeline_auth as auth
from tests.support.v8_pipeline import Correspondence

SECRET = "synthetic-v9-pipeline-secret-local-only"
NOW = datetime(2027, 1, 2, 3, 4, 5, tzinfo=UTC)
FIXTURE = Path(__file__).parents[1] / "fixtures/contracts/v9/pipeline/default.json"


def token(payload, *, secret=SECRET, header=None):
    def encoded(value):
        raw = json.dumps(value, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    body = encoded(header or {"alg": "HS256", "typ": "JWT"}) + "." + encoded(payload)
    signature = hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()
    return body + "." + base64.urlsafe_b64encode(signature).decode().rstrip("=")


def payload(kind="access"):
    issued = int(NOW.timestamp())
    return {
        "sub": "123456789012345678",
        "username": "synthetic-author",
        "type": kind,
        "iat": issued,
        "exp": issued + (7200 if kind == "access" else 604800),
    }


@pytest.fixture
def source():
    return json.loads(FIXTURE.read_bytes())


@pytest.mark.parametrize(("kind", "lifetime"), [("access", 7200), ("refresh", 604800)])
def test_claims_verify_v9_signature_and_return_only_time_normalized_claims(kind, lifetime):
    assert auth.claims(token(payload(kind)), NOW, NOW + timedelta(seconds=1)) == {
        "sub": "123456789012345678",
        "username": "synthetic-author",
        "type": kind,
        "exp": lifetime,
    }


@pytest.mark.parametrize(
    "mutation",
    [
        "secret",
        "header",
        "sub",
        "username",
        "type",
        "iat-bool",
        "exp-bool",
        "early",
        "late",
        "lifetime",
        "extra",
    ],
)
def test_claims_reject_invalid_signature_shape_kind_and_time(mutation):
    value = payload()
    options = {}
    if mutation == "secret":
        options["secret"] = "synthetic-wrong-version-secret"
    elif mutation == "header":
        options["header"] = {"alg": "HS512", "typ": "JWT"}
    elif mutation in {"sub", "username"}:
        value[mutation] = 12
    elif mutation == "type":
        value.update(type="other", exp=value["iat"] + 604800)
    elif mutation in {"iat-bool", "exp-bool"}:
        value[mutation.split("-")[0]] = True
    elif mutation in {"early", "late"}:
        shift = -1 if mutation == "early" else 2
        value["iat"] += shift
        value["exp"] += shift
    elif mutation == "lifetime":
        value["exp"] += 1
    else:
        value["permissions"] = ["injected"]
    with pytest.raises(AssertionError):
        auth.claims(token(value, **options), NOW, NOW + timedelta(seconds=1))


class Clock:
    step = 0
    last = NOW

    @classmethod
    def now(cls, timezone):
        cls.last = NOW + timedelta(seconds=cls.step)
        cls.step += 1
        return cls.last

    fromisoformat = datetime.fromisoformat


class Redis:
    def __init__(self):
        self.values = {}

    async def get(self, key):
        return self.values.get(key)


class State:
    def __init__(self, source, aliases, events):
        self.source, self.aliases, self.events = source, aliases, events
        self.index = 0
        self.reads = 0

    async def snapshot(self, storage, redis):
        assert storage is self
        self.reads += 1
        return {"index": self.index, "read": self.reads}

    async def compare_before(self, expected, actual):
        assert expected == self.source["authentication"][self.index]["before"]
        assert actual == {"index": self.index, "read": self.index * 2 + 1}
        self.events.append("before:" + self.source["authentication"][self.index]["name"])

    async def compare_after(self, record, before, after, *, started, finished):
        assert record is self.source["authentication"][self.index]
        assert before["read"] + 1 == after["read"] and started < finished
        if record["name"] == "register-author":
            self.aliases.bind(record["response"]["userId"], "900000000000000001")
            self.aliases.bind(self.source["identityRedisReads"][0]["value"], "a" * 64)
        if record["name"] == "send-reset-author":
            self.aliases.bind(self.source["identityRedisReads"][1]["value"], "123456")
        self.events.append("after:" + record["name"])
        self.index += 1


class RecordedClient:
    """Only the HTTP request interface exists; all responses use the full original shape."""

    def __init__(self, source, aliases, redis, events, mutation=None):
        self.source, self.aliases, self.redis, self.events = source, aliases, redis, events
        self.index, self.mutation = 0, mutation
        self.issued = {}

    def expected_request(self, record):
        expected = record["request"]
        headers = {
            key: self.aliases.replace_ids(value) for key, value in expected["headers"].items()
        }
        body = self.aliases.values(expected["body"])
        if record["name"] in {"logout-author", "me-old-token-author"}:
            headers["authorization"] = "Bearer " + self.issued["refresh-author"]["accessToken"]
        if record["name"] == "refresh-old-token-author":
            body = {"refreshToken": self.issued["refresh-author"]["refreshToken"]}
        return headers, ({"json": body} if expected["body"] is not None else {})

    async def request(self, method, path, *, headers, **kwargs):
        record = self.source["authentication"][self.index]
        name, expected = record["name"], record["request"]
        assert method == expected["method"]
        assert path == self.aliases.replace_ids(expected["path"])
        expected_headers, expected_body = self.expected_request(record)
        assert headers == expected_headers
        assert kwargs == expected_body
        assert self.events[-1] == "before:" + name
        self.events.append("http:" + name)
        current = self.aliases.values(copy.deepcopy(record["response"]))
        if name == "register-author":
            current["userId"] = "900000000000000001"
            self.redis.values.update(
                {
                    "email:activation:user:900000000000000001": "a" * 64,
                    "email:activation:token:" + "a" * 64: "900000000000000001",
                }
            )
        elif name == "activate-author":
            self.redis.values.clear()
        elif name == "send-reset-author":
            self.redis.values[self.source["identityRedisReads"][1]["key"]] = "123456"
        elif name == "reset-author":
            self.redis.values.clear()
        if isinstance(current, dict) and "accessToken" in current:
            for field in ("accessToken", "refreshToken"):
                encoded = record["response"][field].split(".")[1]
                claims = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
                claims["sub"] = self.aliases.values(claims["sub"])
                lifetime = claims["exp"] - claims["iat"]
                claims.update(
                    iat=int(Clock.last.timestamp()), exp=int(Clock.last.timestamp()) + lifetime
                )
                current[field] = token(claims)
            self.issued[name] = current.copy()
        if name == "me-author" and self.mutation == "permissions-missing":
            current.pop("permissions")
        if name == "me-author" and self.mutation == "permissions-order":
            current["permissions"].reverse()
        content_type = record["contentType"]
        if name == "me-author" and self.mutation == "content-type":
            content_type = "text/plain"
        self.index += 1
        return httpx.Response(
            record["status"], json=current, headers={"content-type": content_type}
        )


async def replay(source, monkeypatch, mutation=None):
    Clock.step = 0
    monkeypatch.setattr(auth, "datetime", Clock, raising=False)
    aliases, redis, events = Correspondence(), Redis(), []
    state = State(source, aliases, events)
    client = RecordedClient(source, aliases, redis, events, mutation)
    result = await auth.authenticate(source, client, state, aliases, redis, state)
    return result, client, state, aliases, events


async def test_authenticate_replays_all_original_requests_and_retains_refresh_author_bearer(
    source, monkeypatch
):
    result, client, state, aliases, events = await replay(source, monkeypatch)
    assert result == {
        "user": client.issued["refresh-author"]["accessToken"],
        "reviewer": client.issued["login-reviewer"]["accessToken"],
    }
    assert result["user"] != client.issued["login-new-password-author"]["accessToken"]
    assert state.index == client.index == 14 and state.reads == 28
    assert events == [
        phase + ":" + record["name"]
        for record in source["authentication"]
        for phase in ["before", "http", "after"]
    ]
    assert aliases.ids[source["creatorId"]] == "900000000000000001"


async def test_original_token_collision_does_not_replace_retained_old_bearer(source, monkeypatch):
    records = {record["name"]: record for record in source["authentication"]}
    original = records["refresh-author"]
    later = records["login-new-password-author"]
    for field in ("accessToken", "refreshToken"):
        later["response"][field] = original["response"][field]
    later.update(started=original["started"], finished=original["finished"])
    result, client, _, _, _ = await replay(source, monkeypatch)
    assert result["user"] == client.issued["refresh-author"]["accessToken"]
    assert result["user"] != client.issued["login-new-password-author"]["accessToken"]


@pytest.mark.parametrize("mutation", ["permissions-missing", "permissions-order", "content-type"])
async def test_authenticate_rejects_response_drift_and_names_the_request(
    source, monkeypatch, mutation
):
    with pytest.raises(AssertionError, match="me-author"):
        await replay(source, monkeypatch, mutation)


def mail_folder(source, tmp_path, aliases):
    for index, item in enumerate(source["smtpMessages"]):
        message = BytesParser(policy=policy.default).parsebytes(
            base64.b64decode(item["bodyBase64"])
        )
        for part in message.iter_parts():
            text = part.get_payload(decode=True).decode("utf-8")
            set_mail_text(part, aliases.replace_ids(text))
        (tmp_path / f"message-{index:04d}.eml").write_bytes(message.as_bytes(policy=policy.SMTP))


def set_mail_text(part, text):
    encoding = part["Content-Transfer-Encoding"]
    assert encoding in {"base64", "quoted-printable"}
    encode = base64.b64encode if encoding == "base64" else quopri.encodestring
    part.set_payload(encode(text.encode()).decode())


@pytest.mark.parametrize("public_url", [None, "http://127.0.0.1:49999"])
def test_mail_compares_actual_mime_with_explicit_dynamic_values_and_optional_public_url(
    source, tmp_path, public_url
):
    aliases = Correspondence()
    aliases.bind(source["identityRedisReads"][0]["value"], "b" * 64)
    aliases.bind(source["identityRedisReads"][1]["value"], "654321")
    if public_url:
        aliases.bind("http://127.0.0.1:43127", public_url)
    mail_folder(source, tmp_path, aliases)
    auth.assert_mail(source, tmp_path, aliases)


@pytest.mark.parametrize("mutation", ["recipient", "body", "extra"])
def test_mail_rejects_wrong_recipient_content_and_extra_messages(source, tmp_path, mutation):
    aliases = Correspondence()
    mail_folder(source, tmp_path, aliases)
    path = tmp_path / "message-0000.eml"
    message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    if mutation == "recipient":
        message.replace_header("To", "wrong@synthetic.invalid")
    elif mutation == "body":
        set_mail_text(next(message.iter_parts()), "wrong activation")
    else:
        (tmp_path / "message-extra.eml").write_bytes(path.read_bytes())
    path.write_bytes(message.as_bytes(policy=policy.SMTP))
    with pytest.raises(AssertionError):
        auth.assert_mail(source, tmp_path, aliases)
