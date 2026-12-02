"""Original Redis argument/TTL observations against a dedicated real loopback instance."""

import json
import math
import os
import time
from pathlib import Path
from uuid import uuid4

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.integrations.redis.client import RedisClient, ReplyError
from knowledge_hub.integrations.redis.models import RedisConfig
from knowledge_hub.modules.identity.email_activation import EmailActivationService
from knowledge_hub.modules.identity.password_reset import PasswordResetService

ROOT = Path(__file__).parents[2] / "fixtures/contracts/v8/infra/real"
ROWS = json.loads((ROOT / "observed.json").read_bytes())["observations"][:23]


@pytest.mark.parametrize("row", ROWS, ids=lambda row: row["name"])
async def test_original_redis_arguments(row: dict[str, object]) -> None:
    if os.environ.get("KH_RUN_REDIS_TESTS") != "1":
        pytest.skip("Requires dedicated Redis and KH_RUN_REDIS_TESTS=1")
    client = RedisClient(
        RedisConfig(
            host="127.0.0.1",
            port=int(os.environ.get("KH_TEST_REDIS_PORT", "56379")),
            password=UNDEFINED,
            database=9,
        )
    )
    key = "kh_v8_c_redis_" + uuid4().hex
    started = time.monotonic()
    try:
        if row["name"].startswith("delete-"):
            if row["name"] == "delete-present":
                await client.set(key, "value", 600)
            assert await client.delete(key) is None
            assert await client.get(key) is None
            assert await client.ttl(key) == -2
            return
        value = row.get("value", "value")
        if value == {"$js": "undefined"}:
            value = UNDEFINED
        ttl = row.get("ttl", UNDEFINED) if "actualTtl" in row else UNDEFINED
        if ttl == {"$js": "undefined"}:
            ttl = UNDEFINED
        expected = row["result"]
        if expected["ok"]:
            assert await client.set(key, value, ttl) is None
        else:
            with pytest.raises(ReplyError) as actual:
                await client.set(key, value, ttl)
            error = expected["error"]
            assert str(actual.value) == error["message"]
            command = actual.value.command.copy()
            args = command["args"].copy()
            assert args[0] == key
            args[0] = error["properties"]["command"]["args"][0]
            command["args"] = args
            assert command == error["properties"]["command"]
        assert await client.get(key) == row["stored"]
        actual_ttl = await client.ttl(key)
        expected_ttl = row.get("actualTtl", row.get("ttl"))
        if expected_ttl > 0:
            elapsed = time.monotonic() - started
            lower = max(0, expected_ttl - math.ceil(elapsed))
            assert lower <= actual_ttl <= expected_ttl
        else:
            assert actual_ttl == expected_ttl
    finally:
        await client.delete(key)
        await client.close()


async def test_original_token_and_reset_real_redis() -> None:
    if os.environ.get("KH_RUN_REDIS_TESTS") != "1":
        pytest.skip("Requires dedicated Redis and KH_RUN_REDIS_TESTS=1")
    client = RedisClient(
        RedisConfig(
            host="127.0.0.1",
            port=int(os.environ.get("KH_TEST_REDIS_PORT", "56379")),
            password=UNDEFINED,
            database=9,
        )
    )
    user = str(uuid4().int % 10**18)
    email = "Synthetic+" + uuid4().hex + "@EXAMPLE.invalid"
    seeds = iter([b"\x01", b"\x02"])
    activation = EmailActivationService(redis=client, entropy=lambda size: next(seeds) * size)
    reset = PasswordResetService(redis=client)
    old = new = ""
    try:
        old = await activation.create_token(user)
        new = await activation.create_token(user)
        assert old == "01" * 32 and new == "02" * 32
        assert await client.get("email:activation:token:" + old) is None
        assert await client.get("email:activation:token:" + new) == user
        assert await client.get("email:activation:user:" + user) == new
        assert 86398 <= await client.ttl("email:activation:token:" + new) <= 86400
        assert 86398 <= await client.ttl("email:activation:user:" + user) <= 86400
        assert await activation.consume_token(new) == user
        assert await client.get("email:activation:token:" + new) is None
        assert await client.get("email:activation:user:" + user) is None
        assert await activation.consume_token(new) is None
        await reset.set(email, "123456")
        assert await reset.get(email.lower()) == "123456"
        assert 598 <= await reset.get_ttl(email) <= 600
        assert await reset.verify(email.lower(), "123456") is True
        assert await reset.verify(email.lower(), 123456) is False
        assert await reset.verify(email.lower(), " 123456 ") is False
        await reset.delete(email.lower())
        assert await reset.get(email) is None
        assert await reset.get_ttl(email) == -2
    finally:
        for token in [old, new]:
            if token:
                await client.delete("email:activation:token:" + token)
        await client.delete("email:activation:user:" + user)
        await reset.delete(email)
        await client.close()
