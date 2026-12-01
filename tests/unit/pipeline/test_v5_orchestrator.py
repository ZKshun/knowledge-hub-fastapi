import json
from dataclasses import asdict
from pathlib import Path

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.pipeline.models import PipelineDocument
from knowledge_hub.modules.pipeline.orchestrator import PipelineOrchestrator
from tests.support.v4_mq import tag, untag

CASES = json.loads(Path("tests/fixtures/contracts/v5/orchestrator/original.json").read_bytes())[
    "observations"
]


def camel(values):
    return {
        key.split("_")[0] + "".join(part.title() for part in key.split("_")[1:]): value
        for key, value in values.items()
    }


def make_reader(case, recipe, trace):
    def mapped(row):
        trace.append(["mongo", {"_id": row["contentId"], "deleted": False}])
        if recipe.get("failure") == "mongo":
            raise RuntimeError("synthetic Mongo failure")
        return PipelineDocument(
            id=row["id"],
            title=row["title"],
            content=row["content"] if row["content"] is not None else "",
            status=row["status"],
            is_public=False,
            view_count=0,
            like_count=0,
            comment_count=0,
        )

    class Reader:
        async def get_document(self, identity):
            trace.append(["pg-id", {"id": tag(identity), "deleted": False}])
            if recipe.get("failure") == "pg":
                raise RuntimeError("synthetic PG failure")
            row = next(
                (item for item in case["docs"] if item["id"] == identity and not item["deleted"]),
                None,
            )
            return mapped(row) if row else None

        async def list_published_documents(self):
            trace.append(["pg-all", {"where": {"deleted": False, "status": 1}}])
            if recipe.get("failure") == "pg":
                raise RuntimeError("synthetic PG failure")
            return [
                mapped(row) for row in case["docs"] if row["status"] == 1 and not row["deleted"]
            ]

    return Reader()


def make_graph(recipe, trace):
    class Graph:
        async def delete_for_document(self, identity):
            trace.append(["delete", tag(identity)])
            if recipe.get("failure") == "delete" and identity == "2":
                raise RuntimeError("synthetic delete failure")

        async def build_batch(self, documents):
            trace.append(["batch", [camel(asdict(item)) for item in documents]])
            if recipe.get("failure") == "batch":
                raise RuntimeError("synthetic batch failure")

    return Graph()


@pytest.mark.parametrize("case", CASES, ids=lambda item: item["recipe"]["id"])
async def test_original_v5_kg_dispatch_load_all_before_batch_and_errors(case, caplog):
    caplog.set_level("INFO", logger="knowledge_hub.modules.pipeline.orchestrator")
    recipe, trace = untag(case["recipe"]), []

    service = PipelineOrchestrator(
        make_reader(case, recipe, trace),
        object(),
        object(),
        object(),
        object(),
        make_graph(recipe, trace),
    )
    try:
        await service.handle_kg_build(recipe["type"], recipe.get("ids", UNDEFINED))
        result = {"kind": "success"}
    except Exception as error:
        result = {
            "kind": "error",
            "name": "Error" if isinstance(error, RuntimeError) else type(error).__name__,
            "message": str(error),
        }
    assert result == case["result"]
    assert trace == case["trace"]
    assert [
        ["warn" if record.levelname == "WARNING" else "log", record.message]
        for record in caplog.records
        if record.name == "knowledge_hub.modules.pipeline.orchestrator"
    ] == case["logs"]
