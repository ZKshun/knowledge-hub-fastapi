"""Loopback broker fixtures confined to newly named v4 probe vhosts."""

import os
from urllib.parse import quote
from uuid import uuid4

import httpx

from scripts.legacy_v3.mq_probe import AmqpProbeProxy as AmqpProbeProxy
from scripts.legacy_v3.mq_probe import wait_until as wait_until


async def prepare_vhost() -> str:
    name = "mq-probe-v4-python-" + uuid4().hex
    user = os.environ["KH_MQ_MANAGEMENT_USER"]
    password = os.environ["KH_MQ_MANAGEMENT_PASSWORD"]
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:55673", auth=(user, password)
    ) as client:
        response = await client.put(f"/api/vhosts/{name}", json={})
        response.raise_for_status()
        response = await client.put(
            f"/api/permissions/{name}/{quote(user, safe='')}",
            json={"configure": ".*", "write": ".*", "read": ".*"},
        )
        response.raise_for_status()
    return f"amqp://{quote(user, safe='')}:{quote(password, safe='')}@127.0.0.1:55672/{name}"
