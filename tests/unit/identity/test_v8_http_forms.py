"""The six original qs forms must reach (or fail) the same DTO boundary."""

import json
from pathlib import Path
from typing import Any

import pytest

from knowledge_hub.app.body_reader import parse_form
from knowledge_hub.modules.documents.schemas import LegacyValidationError
from knowledge_hub.modules.identity.validation import transform_identity_dto

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures/contracts/v8/http/default/observed.json"
ROWS = [
    row
    for row in json.loads(FIXTURE.read_text(encoding="utf-8"))["observations"]
    if row["case"]["name"].startswith("form-role-array-")
]


@pytest.mark.parametrize("row", ROWS, ids=lambda row: row["case"]["name"])
def test_v8_original_form_array_dto(row: dict[str, Any]) -> None:
    data = parse_form(bytes.fromhex(row["case"]["body_hex"]).decode(), "utf-8")
    if row["response"]["status"] == 404:
        result = transform_identity_dto("AssignRolesDto", data)
        assert isinstance(result, dict)
        assert isinstance(result["roleCodes"], list)
    else:
        with pytest.raises(LegacyValidationError) as error:
            transform_identity_dto("AssignRolesDto", data)
        expected = json.loads(bytes.fromhex(row["response"]["bodyHex"]))
        assert error.value.messages == expected["message"]
