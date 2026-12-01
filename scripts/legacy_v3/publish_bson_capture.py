"""Observe original publication JSON for synthetic BSON values in a lean document."""

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
from bson import (
    Binary,
    Code,
    DBRef,
    Decimal128,
    Int64,
    MaxKey,
    MinKey,
    ObjectId,
    Regex,
    Timestamp,
    json_util,
)
from pymongo import MongoClient

from scripts.legacy_v3.launch import SOURCE_COMMIT, verify_source


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    verify_source(Path(".local/legacy-v3"), Path(".local/v3-source-build-manifest.json"))
    if args.output.exists():
        raise ValueError("Use a fresh append-only evidence destination")
    cases = [
        ("nan", float("nan")),
        ("infinity", float("inf")),
        ("nested-nan", {"value": float("nan")}),
        ("date", datetime(2024, 1, 2, 3, 4, 5, 678000, UTC)),
        ("object-id", ObjectId("000000000000000000000001")),
        ("decimal", Decimal128("1.25")),
        ("binary", Binary(b"abc")),
        ("long", Int64(9007199254740993)),
        ("long-edge", Int64(9007199254740992)),
        ("negative-long", Int64(-9007199254740993)),
        ("regex", Regex("synthetic", "im")),
        ("timestamp", Timestamp(123, 7)),
        ("min-key", MinKey()),
        ("max-key", MaxKey()),
        ("code", Code("synthetic")),
        ("code-scope", Code("synthetic", {"x": 1})),
        ("dbref", DBRef("synthetic", ObjectId("000000000000000000000002"), "example")),
    ]
    observed = []
    with (
        MongoClient[dict[str, object]](
            "mongodb://127.0.0.1:57017/knowledge_hub_legacy_v3"
        ) as mongo,
        httpx.Client(base_url="http://127.0.0.1:3104", timeout=20) as http,
    ):
        created = http.post(
            "/documents", json={"title": "Synthetic BSON publication probe", "content": "initial"}
        ).json()
        for name, value in cases:
            mongo.knowledge_hub_legacy_v3.document_content.update_one(
                {"_id": ObjectId(created["contentId"])}, {"$set": {"content": value}}
            )
            response = http.put("/documents/" + created["id"] + "/publish")
            observed.append(
                {
                    "name": name,
                    "inputEjson": json_util.dumps(
                        value, json_options=json_util.CANONICAL_JSON_OPTIONS
                    ),
                    "status": response.status_code,
                    "response": response.json(),
                    "responseSha256": hashlib.sha256(response.content).hexdigest(),
                }
            )
    record = {
        "sourceCommit": SOURCE_COMMIT,
        "kind": "real-original-publication-bson-http",
        "observations": observed,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(record, ensure_ascii=True, indent=2) + "\n")
    print(
        json.dumps(
            [
                {
                    "name": case["name"],
                    "status": case["status"],
                    "content": case["response"].get("content"),
                }
                for case in observed
            ]
        )
    )


if __name__ == "__main__":
    main()
