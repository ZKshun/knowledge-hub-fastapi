import hashlib
import json
from pathlib import Path

import pytest

from knowledge_hub.core.config import Settings
from knowledge_hub.modules.documents.models import DocumentStatus

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/contracts/v6"
ORIGINAL = json.loads((FIXTURES / "config/original.json").read_text(encoding="utf-8"))


def test_original_configuration_evidence_is_bound_to_fixed_source_and_recipe() -> None:
    assert ORIGINAL["sourceCommit"] == "95917a30f695cb8df97e1f7f0060aeba033b50ab"
    assert (
        ORIGINAL["sourceManifestSha256"]
        == hashlib.sha256((FIXTURES / "source-build-manifest.json").read_bytes()).hexdigest()
    )
    assert (
        ORIGINAL["recipeSha256"]
        == hashlib.sha256((ROOT / "scripts/legacy_v6/config_probe.cjs").read_bytes()).hexdigest()
    )
    assert ORIGINAL["node"] == "v22.23.2"


@pytest.mark.parametrize("case", ORIGINAL["observations"], ids=lambda case: case["input"]["name"])
def test_approval_configuration_matches_original_literal_rule(
    case: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DOCUMENT_REQUIRE_APPROVAL", raising=False)
    item = case["input"]
    assert isinstance(item, dict)
    values = {} if item.get("missing") else {"DOCUMENT_REQUIRE_APPROVAL": item["value"]}
    settings = Settings.model_validate(values)
    assert settings.document_require_approval is case["output"]
    assert case["calls"] == [{"key": "DOCUMENT_REQUIRE_APPROVAL", "fallback": "true"}]


def test_approval_environment_string_false_disables_without_case_folding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for value in ("false", "False", " false ", "0", ""):
        monkeypatch.setenv("DOCUMENT_REQUIRE_APPROVAL", value)
        assert Settings().document_require_approval is (value != "false")


def test_document_status_numbers_match_fixed_original() -> None:
    expected = ORIGINAL["documentStatus"]
    assert DocumentStatus.DRAFT == expected["Draft"]
    assert DocumentStatus.PUBLISHED == expected["Published"]
    assert DocumentStatus.ARCHIVED == expected["Archived"]
    assert DocumentStatus.PENDING_REVIEW == expected["PendingReview"]
