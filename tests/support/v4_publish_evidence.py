"""Read untouched original v4 publisher records and reconstruct their declared inputs."""

import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from bson import json_util
from bson.codec_options import DatetimeConversion
from bson.datetime_ms import DatetimeMS

from knowledge_hub.core.json_values import UNDEFINED

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "tests/fixtures/contracts/v4/publish"
DIRECT = json.loads((ARCHIVE / "direct.json").read_bytes())
ALIASES = {
    "categoryId": "category_id",
    "teamId": "team_id",
    "authorId": "author_id",
    "isPublic": "is_public",
    "viewCount": "view_count",
    "likeCount": "like_count",
    "commentCount": "comment_count",
    "favouriteCount": "favourite_count",
    "wordCount": "word_count",
    "publishTime": "publish_time",
    "createdAt": "created_at",
    "updatedAt": "updated_at",
}


def direct_input(case: dict[str, Any]) -> tuple[SimpleNamespace, object]:
    source = case["input"]
    content: object
    document: dict[str, Any]
    if source["kind"] == "metadata":
        document = dict(source["changes"])
        content = "body"
    else:
        document = dict(case["document"])
        if source["kind"] == "undefined":
            content = UNDEFINED
        elif source["kind"] == "invalid-date":
            content = DatetimeMS(8640000000000001)
        else:
            content = json_util.loads(
                source["value"],
                json_options=json_util.JSONOptions(
                    tz_aware=True, datetime_conversion=DatetimeConversion.DATETIME_AUTO
                ),
            )
    for name in ("publishTime", "createdAt", "updatedAt"):
        value = document.get(name)
        if isinstance(value, str) and value.endswith("Z"):
            document[name] = datetime.fromisoformat(value)
    if case["name"] == "invalid-date-metadata":
        document["publishTime"] = DatetimeMS(8640000000000001)
    return SimpleNamespace(
        **{ALIASES.get(key, key): value for key, value in document.items()}
    ), content
