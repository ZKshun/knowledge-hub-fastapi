import pytest

from tests.support.storage import databases, storage

__all__ = ["databases", "storage"]


@pytest.fixture(autouse=True)
def isolate_prior_version_pipeline(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V1/v2 contracts explicitly disable new external resources, keeping production defaults."""
    path = request.node.path.as_posix()
    if "/pipeline/" in path or request.node.path.name.startswith(
        ("test_v3", "test_v4", "test_pipeline")
    ):
        return
    monkeypatch.setenv("RABBITMQ_ENABLED", "false")
    monkeypatch.setenv("ELASTICSEARCH_ENABLED", "false")
    monkeypatch.setenv("EMBEDDING_API_KEY", "synthetic-prior-version-isolation")
