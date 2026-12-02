"""Source-effective Redis configuration and the business-facing command port."""

from dataclasses import dataclass
from typing import Protocol

from knowledge_hub.core.json_values import UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class RedisConfig:
    host: object
    port: object
    password: object
    database: object


class RedisStore(Protocol):
    async def get(self, key: object) -> str | None: ...

    async def set(self, key: object, value: object, ttl_seconds: object = UNDEFINED) -> None: ...

    async def delete(self, key: object) -> None: ...

    async def ttl(self, key: object) -> int: ...

    async def close(self) -> None: ...
