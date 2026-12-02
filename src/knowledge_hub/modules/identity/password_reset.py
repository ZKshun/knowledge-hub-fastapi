"""Redis-backed reset codes; verification and deletion remain separate operations."""

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.integrations.redis.models import RedisStore

RESET_CODE_TTL_SECONDS = 10 * 60
RESET_CODE_COOLDOWN_SECONDS = 60
PREFIX = "password:reset:code:"


def _key(email: object) -> str:
    if email is None or email is UNDEFINED:
        kind = "null" if email is None else "undefined"
        raise TypeError(f"Cannot read properties of {kind} (reading 'toLowerCase')")
    if not isinstance(email, str):
        raise TypeError("email.toLowerCase is not a function")
    return PREFIX + email.lower()


class PasswordResetService:
    def __init__(self, *, redis: RedisStore) -> None:
        self.redis = redis

    async def set(self, email: object, code: object) -> None:
        await self.redis.set(_key(email), code, RESET_CODE_TTL_SECONDS)

    async def get(self, email: object) -> str | None:
        return await self.redis.get(_key(email))

    async def get_ttl(self, email: object) -> int:
        return await self.redis.ttl(_key(email))

    async def verify(self, email: object, code: object) -> bool:
        stored = await self.get(email)
        return stored is not None and isinstance(code, str) and stored == code

    async def delete(self, email: object) -> None:
        await self.redis.delete(_key(email))
