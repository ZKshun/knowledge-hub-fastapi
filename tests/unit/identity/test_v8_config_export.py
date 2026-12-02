import json

from knowledge_hub.app.identity_config import build_redis_config, build_smtp_config
from knowledge_hub.core.config import Settings
from knowledge_hub.core.json_values import UNDEFINED


def test_missing_config_values_are_omitted_without_changing_raw_inputs(monkeypatch):
    for name in (
        "MAIL_HOST",
        "MAIL_PORT",
        "MAIL_SECURE",
        "MAIL_USER",
        "MAIL_PASS",
        "MAIL_FROM",
        "REDIS_PASSWORD",
    ):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None)
    dumped = json.loads(settings.model_dump_json())
    for field in (
        "mail_host",
        "mail_port",
        "mail_secure",
        "mail_user",
        "mail_pass",
        "mail_from",
        "redis_password",
    ):
        assert getattr(settings, field) is UNDEFINED
        assert field not in dumped
    assert build_smtp_config(settings).host is UNDEFINED
    assert build_redis_config(settings).password is UNDEFINED


def test_explicit_null_stays_null_but_raw_passwords_are_never_exported():
    settings = Settings(
        _env_file=None,
        mail_host=None,
        mail_port=None,
        mail_pass="synthetic-mail-secret",
        redis_password="synthetic-redis-secret",
    )
    dumped = json.loads(settings.model_dump_json())
    assert dumped["mail_host"] is None and dumped["mail_port"] is None
    for marker in ("synthetic-mail-secret", "synthetic-redis-secret"):
        assert marker not in repr(settings) and marker not in settings.model_dump_json()
    assert build_smtp_config(settings).password == "synthetic-mail-secret"
    assert build_redis_config(settings).password == "synthetic-redis-secret"
