import base64

import httpx
import pytest

from scripts.legacy_v7.pipeline_identity import Authentication, authenticate


@pytest.mark.parametrize("body", (b'{"message":"synthetic failure"}', b"synthetic non-JSON error"))
async def test_authentication_capture_keeps_success_and_later_failure_bytes(body):
    def respond(request):
        if request.url.path == "/auth/register":
            return httpx.Response(201, json={"userId": "7001", "message": "registered"})
        return httpx.Response(500, content=body, headers={"content-type": "text/plain"})

    state = Authentication(
        tokens={}, records=[], creator_id=None, username="synthetic-capture-test"
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(httpx.HTTPStatusError):
            await authenticate(client, "http://127.0.0.1:43116", state)
    assert state.creator_id == "7001"
    assert len(state.records) == 2
    assert state.records[0]["status"] == 201
    assert state.records[1]["status"] == 500
    assert base64.b64decode(state.records[1]["responseBase64"]) == body
    assert state.records[1]["request"]["path"] == "/auth/login"


async def test_authentication_capture_keeps_attempt_when_transport_fails():
    def respond(request):
        raise httpx.ConnectError("synthetic connection failure", request=request)

    state = Authentication(
        tokens={}, records=[], creator_id=None, username="synthetic-capture-test"
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(httpx.ConnectError):
            await authenticate(client, "http://127.0.0.1:43116", state)
    assert len(state.records) == 1
    assert state.records[0]["request"]["path"] == "/auth/register"
    assert state.records[0]["transportError"]["type"] == "ConnectError"
