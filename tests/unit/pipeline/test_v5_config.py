"""Source v5 accepts JS number limits and only an exact Neo4j false string."""

import math

import pytest

from knowledge_hub.core.config import Settings


@pytest.mark.parametrize("value", ["False", "FALSE", "0", "", " false "])
def test_neo4j_only_exact_false_disables(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NEO4J_ENABLED", value)
    assert Settings().neo4j_enabled is True
    monkeypatch.setenv("NEO4J_ENABLED", "false")
    assert Settings().neo4j_enabled is False


@pytest.mark.parametrize(
    ("key", "field"),
    [
        ("KG_MAX_ENTITIES", "kg_max_entities"),
        ("KG_MAX_RELATIONS", "kg_max_relations"),
        ("KG_LLM_TIMEOUT_MS", "kg_llm_timeout_ms"),
    ],
)
@pytest.mark.parametrize(("value", "expected"), [("", 0), ("-1.5", -1.5), ("0x10", 16)])
def test_js_number_conversion_is_not_clamped_in_settings(
    key: str, field: str, value: str, expected: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(key, value)
    assert getattr(Settings(), field) == expected


@pytest.mark.parametrize("key", ["KG_MAX_ENTITIES", "KG_MAX_RELATIONS", "KG_LLM_TIMEOUT_MS"])
def test_nonfinite_values_reach_source_service_rules(
    key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(key, "not-a-number")
    assert math.isnan(getattr(Settings(), key.lower()))
    monkeypatch.setenv(key, "Infinity")
    assert getattr(Settings(), key.lower()) == math.inf


def test_new_provider_credentials_remain_redacted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "synthetic-llm-private-value")
    monkeypatch.setenv("NEO4J_PASSWORD", "synthetic-graph-private-value")
    settings = Settings()
    assert settings.llm_api_key.get_secret_value() == "synthetic-llm-private-value"
    assert settings.neo4j_password.get_secret_value() == "synthetic-graph-private-value"
    assert "synthetic-" not in repr(settings)
    assert "synthetic-" not in settings.model_dump_json()
