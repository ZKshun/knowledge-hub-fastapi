"""The original two-key, nontransactional activation token operations."""

from collections.abc import Callable

from knowledge_hub.core.js_values import js_string
from knowledge_hub.core.security import js_truthy
from knowledge_hub.integrations.redis.models import RedisStore

ACTIVATION_TOKEN_TTL_SECONDS = 24 * 3600
TOKEN_PREFIX = "email:activation:token:"
USER_PREFIX = "email:activation:user:"


class EmailActivationService:
    def __init__(self, *, redis: RedisStore, entropy: Callable[[int], bytes]) -> None:
        self.redis = redis
        self.entropy = entropy

    async def create_token(self, user_id: object) -> str:
        user_key = USER_PREFIX + js_string(user_id)
        existing = await self.redis.get(user_key)
        if js_truthy(existing):
            await self.redis.delete(TOKEN_PREFIX + js_string(existing))
        token = self.entropy(32).hex()
        await self.redis.set(TOKEN_PREFIX + token, user_id, ACTIVATION_TOKEN_TTL_SECONDS)
        await self.redis.set(user_key, token, ACTIVATION_TOKEN_TTL_SECONDS)
        return token

    async def consume_token(self, token: object) -> str | None:
        key = TOKEN_PREFIX + js_string(token)
        user_id = await self.redis.get(key)
        if not js_truthy(user_id):
            return None
        await self.redis.delete(key)
        await self.redis.delete(USER_PREFIX + js_string(user_id))
        return user_id

    async def delete_by_token(self, token: object) -> None:
        key = TOKEN_PREFIX + js_string(token)
        user_id = await self.redis.get(key)
        await self.redis.delete(key)
        if js_truthy(user_id):
            await self.redis.delete(USER_PREFIX + js_string(user_id))
