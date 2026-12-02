"""Preserve the original configuration factory transformations before SDK adaptation."""

from knowledge_hub.core.config import Settings
from knowledge_hub.core.js_values import js_string
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.numbers import javascript_number
from knowledge_hub.core.security import js_truthy
from knowledge_hub.integrations.mail.models import SmtpConfig
from knowledge_hub.integrations.redis.models import RedisConfig


def build_redis_config(config: Settings) -> RedisConfig:
    return RedisConfig(
        host=config.redis_host,
        port=config.redis_port,
        password=config.redis_password if js_truthy(config.redis_password) else UNDEFINED,
        database=config.redis_db,
    )


def build_smtp_config(config: Settings) -> SmtpConfig:
    raw_port = config.mail_port
    if isinstance(raw_port, list | dict):
        raw_port = js_string(raw_port)
    return SmtpConfig(
        host=config.mail_host,
        port=javascript_number(raw_port),
        secure=config.mail_secure == "true",
        username=config.mail_user,
        password=config.mail_pass,
        from_address=config.mail_from,
    )
