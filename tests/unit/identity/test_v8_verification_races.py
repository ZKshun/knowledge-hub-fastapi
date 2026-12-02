"""The two captured non-atomic activation interleavings, with barriers at original awaits."""

import asyncio
import json
from pathlib import Path

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.identity.email_activation import EmailActivationService
from tests.unit.identity.test_v8_verification import MemoryRedis

FIXTURE = Path(__file__).parents[2] / "fixtures/contracts/v8/infra/supplement/observed.json"
ROWS = json.loads(FIXTURE.read_bytes())["observations"][5:7]
USER = "9007199254741038"
TOKEN_KEY = "email:activation:token:old-token"


class BarrierRedis(MemoryRedis):
    def __init__(self, mode: str) -> None:
        super().__init__({TOKEN_KEY: USER, "email:activation:user:" + USER: "old-token"})
        self.mode = mode
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.reads = 0

    async def get(self, key: object) -> str | None:
        value = await super().get(key)
        if key == TOKEN_KEY:
            self.reads += 1
            self.started.set()
            if self.mode == "double-consume" and self.reads == 2:
                self.release.set()
            await self.release.wait()
        await asyncio.sleep(0)
        return value

    async def set(self, key: object, value: object, ttl_seconds: object = UNDEFINED) -> None:
        await super().set(key, value, ttl_seconds)
        await asyncio.sleep(0)

    async def delete(self, key: object) -> None:
        await super().delete(key)
        await asyncio.sleep(0)


@pytest.mark.parametrize("row", ROWS, ids=lambda row: row["name"])
async def test_original_activation_interleaving(row: dict[str, object]) -> None:
    redis = BarrierRedis(row["name"])
    service = EmailActivationService(redis=redis, entropy=lambda size: b"\x02" * size)
    async with asyncio.timeout(2):
        first = asyncio.create_task(service.consume_token("old-token"))
        await redis.started.wait()
        if row["name"] == "double-consume":
            result = await asyncio.gather(first, service.consume_token("old-token"))
        else:
            created = await service.create_token(USER)
            redis.release.set()
            result = [created, await first]
    assert {"ok": True, "value": result} == row["result"]
    assert redis.trace == row["trace"]
    assert redis.data == row["after"]
