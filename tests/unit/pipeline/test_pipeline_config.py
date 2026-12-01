import math

import pytest

from knowledge_hub.core.config import Settings


@pytest.mark.parametrize("name", ["rabbitmq_enabled", "elasticsearch_enabled"])
@pytest.mark.parametrize("value", ["FALSE", "False", "", "0", " false", "true"])
def test_pipeline_switch_only_disables_exact_false(name: str, value: str) -> None:
    settings = Settings(**{name: value})
    assert getattr(settings, name) is True
    assert getattr(Settings(**{name: "false"}), name) is False


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", 0),
        (" \ufeff", 0),
        ("0x10", 16),
        ("0b11", 3),
        ("0o12", 10),
        ("-1.25", -1.25),
        ("2e3", 2000),
        ("Infinity", math.inf),
        ("-Infinity", -math.inf),
    ],
)
@pytest.mark.parametrize(
    "field",
    [
        "embedding_dimension",
        "embedding_batch_size",
        "rag_chunk_size",
        "rag_chunk_overlap",
        "rabbitmq_connect_timeout_ms",
    ],
)
def test_numeric_environment_preserves_javascript_number(
    field: str, raw: str, expected: float
) -> None:
    assert getattr(Settings(**{field: raw}), field) == expected


@pytest.mark.parametrize("raw", ["nan", "1_000", "inf", "+0x10", "junk"])
def test_bad_original_numeric_config_becomes_nan(raw: str) -> None:
    assert math.isnan(Settings(embedding_dimension=raw).embedding_dimension)


def test_new_configuration_is_lazy_and_secrets_stay_redacted() -> None:
    settings = Settings(
        embedding_api_key="synthetic-private", rabbitmq_url="amqp://u:synthetic-private@localhost"
    )
    assert settings.embedding_api_key.get_secret_value() == "synthetic-private"
    assert "synthetic-private" not in repr(settings)
    assert "synthetic-private" not in settings.model_dump_json()


def test_pipeline_defaults_match_original_constructors() -> None:
    settings = Settings()
    assert settings.rabbitmq_enabled and settings.elasticsearch_enabled
    assert settings.rabbitmq_connect_timeout_ms == 15000
    assert settings.elasticsearch_node == "http://localhost:9200"
    assert settings.embedding_dimension == 1024
    assert settings.embedding_batch_size == 10
    assert settings.rag_chunk_size == 512
    assert settings.rag_chunk_overlap == 64
    assert settings.embedding_model == "text-embedding-v3"
