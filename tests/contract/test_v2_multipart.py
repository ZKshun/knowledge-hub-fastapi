import base64
import hashlib
import json
from pathlib import Path

import httpx
import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from tests.contract.api_support import MemoryStore
from tests.support.v7_contract_identity import ContractIdentityStore, authenticated_headers
from tests.support.v9_identity_ports import HistoricalPermissionStore

FIXTURE = Path(__file__).parents[1] / "fixtures/contracts/v2/multipart-supplement/original.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize(
    "case", json.loads(FIXTURE.with_name("charsets.json").read_text(encoding="utf-8"))["cases"]
)
def test_field_charset_matches_busboy_decoder(case):
    from knowledge_hub.modules.ingestion.multipart_headers import decode_field

    result = decode_field(base64.b64decode(case["input_base64"]), case["charset"])
    expected = case["result"].get("value")
    assert result == expected


@pytest.mark.parametrize(
    "case", json.loads(FIXTURE.with_name("parameters.json").read_text(encoding="utf-8"))["cases"]
)
def test_parameter_parser_matches_original(case):
    from knowledge_hub.modules.ingestion.multipart_headers import parse_header

    result = parse_header(
        case["raw"].encode("latin-1"), content_type=case["kind"] == "content-type"
    )
    expected = case["result"]
    if expected is None:
        assert result is None
    else:
        expected_type = expected["type"] + (
            "/" + expected["subtype"] if "subtype" in expected else ""
        )
        assert result == (expected_type, expected["params"])


@pytest.mark.parametrize("field", ["tags[][x]", "tags[][]", "tags[0][x]"])
def test_invalid_append_paths_remain_literal_properties(field):
    from knowledge_hub.modules.documents.schemas import LegacyValidationError
    from knowledge_hub.modules.ingestion.multipart import _append_field
    from knowledge_hub.modules.ingestion.schemas import UploadParseRequest

    fields = {}
    _append_field(fields, field, "value")
    with pytest.raises(LegacyValidationError) as error:
        UploadParseRequest.model_validate(fields)
    expected = (
        "tags must be a string" if field == "tags[0][x]" else f"property {field} should not exist"
    )
    assert error.value.messages == [expected]


async def test_first_duplicate_boundary_is_used_by_actual_http_route():
    app = create_app(
        Settings(_env_file=None, rustfs_enabled=False),
        document_store=MemoryStore(),
        identity_store=ContractIdentityStore(),
        permission_store=HistoricalPermissionStore(),
    )
    body = b'--good\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\nabc\r\n--good--\r\n'
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers=authenticated_headers(app),
        ) as client,
    ):
        response = await client.post(
            "/documents/upload/parse",
            content=body,
            headers={"content-type": "multipart/form-data; boundary=good; boundary=bad"},
        )
    assert response.status_code == 201
    assert response.json()["contentPreview"] == "abc"


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
@pytest.mark.parametrize("chunk_size", [None, 1, 19])
async def test_multipart_headers_match_original_http(case, chunk_size):
    app = create_app(
        Settings(_env_file=None, rustfs_enabled=False),
        document_store=MemoryStore(),
        identity_store=ContractIdentityStore(),
        permission_store=HistoricalPermissionStore(),
    )
    body = base64.b64decode(case["request"]["body_base64"])
    assert hashlib.sha256(body).hexdigest() == case["request"]["sha256"]

    async def chunks():
        size = chunk_size or len(body)
        for index in range(0, len(body), size):
            yield body[index : index + size]

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
            headers=authenticated_headers(app),
        ) as client:
            response = await client.post(
                "/documents/upload/parse",
                content=chunks(),
                headers={"content-type": case["request"]["content_type"]},
            )
    value = response.json()
    value.pop("documentId", None)
    assert {"status": response.status_code, "body": value} == case["original"]
