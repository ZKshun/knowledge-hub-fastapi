"""Fixed ioredis lazy initialization; these cases do not open a socket."""

import json
import math
from pathlib import Path

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.integrations.redis import client
from knowledge_hub.integrations.redis.models import RedisConfig

FIXTURE = Path(__file__).parents[2] / "fixtures/contracts/v8/infra/supplement/observed.json"
ROWS = json.loads(FIXTURE.read_bytes())["observations"][7:]


@pytest.mark.parametrize("row", ROWS, ids=lambda row: row["name"])
def test_original_ioredis_initialization_options(row: dict[str, object]) -> None:
    value = row["input"]
    if value == {"$js": "undefined"}:
        value = UNDEFINED
    config = RedisConfig(
        host="127.0.0.1",
        port=value if row["field"] == "port" else UNDEFINED,
        password=UNDEFINED,
        database=value if row["field"] == "db" else UNDEFINED,
    )
    effective = client._effective_config(config)
    for field, original in [("port", "port"), ("database", "db"), ("password", "password")]:
        actual = getattr(effective, field)
        if isinstance(actual, float) and math.isnan(actual):
            actual = {"$js": "NaN"}
        assert type(actual) is type(row["options"][original])
        assert actual == row["options"][original]
