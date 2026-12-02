"""Raw original ConfigService values and constructor option transformations."""

import json
import math
from pathlib import Path

import pytest

from knowledge_hub.app.identity_config import build_redis_config, build_smtp_config
from knowledge_hub.core.config import Settings
from knowledge_hub.core.json_values import UNDEFINED

CASES = json.loads(
    (Path(__file__).resolve().parents[2] / "fixtures/contracts/v8/config/observed.json").read_text(
        encoding="utf-8"
    )
)["observations"]


def tag(value):
    if value is UNDEFINED:
        return {"$js": "undefined"}
    if isinstance(value, float) and math.isnan(value):
        return {"$js": "NaN"}
    if isinstance(value, dict):
        return {key: tag(item) for key, item in value.items()}
    return value


@pytest.mark.parametrize("case", CASES, ids=lambda row: row["name"])
def test_original_twelve_config_transformations(case, monkeypatch):
    for name in (
        "REQUIRE_EMAIL_VERIFICATION",
        "APP_PUBLIC_URL",
        "MAIL_HOST",
        "MAIL_PORT",
        "MAIL_SECURE",
        "MAIL_USER",
        "MAIL_PASS",
        "MAIL_FROM",
        "REDIS_HOST",
        "REDIS_PORT",
        "REDIS_PASSWORD",
        "REDIS_DB",
    ):
        monkeypatch.delenv(name, raising=False)
    kwargs = {} if case["input"] == {"$js": "undefined"} else {case["key"]: case["input"]}
    settings = Settings(_env_file=None, **kwargs)
    mail = build_smtp_config(settings)
    redis = build_redis_config(settings)
    assert (
        tag(
            {
                "transport": {
                    "host": mail.host,
                    "port": mail.port,
                    "secure": mail.secure,
                    "auth": {"user": mail.username, "pass": mail.password},
                },
                "defaults": {"from": mail.from_address},
            }
        )
        == case["mail"]
    )
    assert (
        tag(
            {
                "host": redis.host,
                "port": redis.port,
                "password": redis.password,
                "db": redis.database,
                "maxRetriesPerRequest": 3,
            }
        )
        == case["redis"]
    )
    assert (settings.require_email_verification == "true") == case["requireEmailVerification"]
    assert tag(settings.app_public_url) == case["publicUrl"]
