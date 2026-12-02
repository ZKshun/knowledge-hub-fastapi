"""Failed original authentication still retains its raw response/transport evidence."""

import base64
import hashlib
import json

import httpx
import pytest

from scripts.legacy_v8.pipeline_identity import Authentication, authenticate


@pytest.mark.parametrize("kind", ["json-error", "non-json-error", "transport-error"])
async def test_failed_first_auth_request_keeps_raw_evidence(kind):
    def handler(request):
        if kind == "transport-error":
            raise httpx.ConnectError("synthetic disconnected", request=request)
        if kind == "json-error":
            return httpx.Response(500, json={"message": "synthetic failure"})
        return httpx.Response(
            502, content=b"synthetic gateway body", headers={"content-type": "text/plain"}
        )

    state = Authentication({}, [], None, "synthetic_capture", 13)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(httpx.HTTPError):
            await authenticate(client, "http://127.0.0.1:43122", state)
    assert len(state.records) == 1
    row = state.records[0]
    assert row["request"]["path"] == "/auth/register"
    assert row["request"]["body"]["email"] == "synthetic_capture@synthetic.invalid"
    assert "finished" in row
    if kind == "transport-error":
        assert row["transportError"]["type"] == "ConnectError"
    else:
        raw = base64.b64decode(row["responseBase64"])
        assert hashlib.sha256(raw).hexdigest() == row["responseSha256"]
        assert row["status"] in (500, 502)
        if kind == "non-json-error":
            assert raw == b"synthetic gateway body"
            assert "responseParseError" in row
    assert state.redis_reads == [] and state.creator_id is None


@pytest.mark.parametrize("kind", ["http-error", "json-error", "message-error"])
async def test_document_attempt_survives_http_decode_and_pipeline_errors(
    kind, tmp_path, monkeypatch
):
    from scripts.legacy_v8 import pipeline_capture as module

    def handler(request):
        if kind == "http-error":
            return httpx.Response(500, json={"message": "synthetic failure"})
        if kind == "json-error":
            return httpx.Response(201, content=b"not JSON")
        return httpx.Response(201, json={"id": "8800000000000000001"})

    async def fail_messages(*args):
        raise RuntimeError("synthetic message capture failure")

    monkeypatch.setattr(module, "own_messages", fail_messages)
    log = tmp_path / "source.log"
    log.write_bytes(b"")
    capture = object.__new__(module.ReviewCapture)
    capture.original = "http://127.0.0.1:43122"
    capture.original_log = log
    capture.authentication = Authentication(
        {"user": "synthetic-token"}, [], None, "synthetic_capture", 13
    )
    capture.steps = []
    capture.attempts = []
    capture.identities = []
    capture.probe = object()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        capture.client = client
        expected_error = {
            "http-error": httpx.HTTPStatusError,
            "json-error": json.JSONDecodeError,
            "message-error": RuntimeError,
        }[kind]
        with pytest.raises(expected_error):
            await capture.request(
                "create-fails-later", "POST", "/documents", {"title": "synthetic"}
            )
    assert len(capture.attempts) == 1
    row = capture.attempts[0]
    assert row["request"]["path"] == "/documents"
    raw = base64.b64decode(row["responseBase64"])
    assert hashlib.sha256(raw).hexdigest() == row["responseSha256"]
    assert row["failure"]["type"] in {"HTTPStatusError", "JSONDecodeError", "RuntimeError"}
    assert row["finished"]
    assert capture.steps == []
    if kind == "message-error":
        assert row["documentId"] == "8800000000000000001"
        assert capture.identities == ["8800000000000000001"]


@pytest.mark.parametrize("defect", [None, "other-recipient", "wrong-code"])
def test_mail_evidence_is_bound_to_author_and_redis_values(defect):
    from email.message import EmailMessage

    from scripts.legacy_v8.pipeline_capture import validate_smtp_messages

    state = Authentication({}, [], None, "synthetic_capture", 13)
    state.redis_reads = [
        {"key": "activation", "value": "a" * 64},
        {"key": "reset", "value": "123456"},
    ]
    messages = []
    for index, subject in enumerate(("激活您的知识库账户", "密码重置验证码")):
        mail = EmailMessage()
        mail["To"] = (
            "other@synthetic.invalid"
            if defect == "other-recipient"
            else "synthetic_capture@synthetic.invalid"
        )
        mail["Subject"] = subject
        body = (
            "http://127.0.0.1:43122/auth/verify-email?token=" + "a" * 64
            if index == 0
            else "wrong"
            if defect == "wrong-code"
            else "123456"
        )
        mail.set_content(body)
        mail.add_alternative("<p>" + body + "</p>", subtype="html")
        messages.append(
            {"name": str(index), "bodyBase64": base64.b64encode(mail.as_bytes()).decode()}
        )
    result = validate_smtp_messages(messages, state, "http://127.0.0.1:43122")
    assert result["ok"] is (defect is None)
    if defect == "other-recipient":
        assert result["matched"] == [] and result["unrelated"] == ["0", "1"]
