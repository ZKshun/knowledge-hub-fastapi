import json
from pathlib import Path

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.pipeline.orchestrator import PipelineOrchestrator
from tests.support.v4_mq import tag, untag

CASES = json.loads(
    Path("tests/fixtures/contracts/v4/orchestrator/original.json").read_text("utf-8")
)["observations"]
WARNINGS = json.loads(
    Path("tests/fixtures/contracts/v4/orchestrator/warnings.json").read_text("utf-8")
)["observations"]


@pytest.mark.parametrize("case", CASES + WARNINGS, ids=lambda case: case["recipe"]["id"])
async def test_v4_original_new_branches_without_document_load(case):
    recipe, trace = untag(case["recipe"]), []

    class Poison:
        async def get_document(self, identity):
            trace.append(["unexpected-read"])
            raise RuntimeError("Unexpected load")

    class Vector:
        async def delete_by_doc_id(self, identity):
            trace.append(["vector-delete", tag(identity)])
            if "failure" in recipe and identity == recipe["failure"]:
                raise RuntimeError("synthetic vector failure")

    class Search:
        async def index_document(self, document):
            trace.append(["search-index", tag(document)])
            if recipe.get("failure") == "index":
                raise RuntimeError("synthetic search index failure")

        async def delete_document(self, identity):
            trace.append(["search-delete", tag(identity)])
            if recipe.get("failure") == "delete":
                raise RuntimeError("synthetic search delete failure")

    service = PipelineOrchestrator(Poison(), Poison(), Poison(), Vector(), Search(), Poison())
    try:
        if recipe["route"] == "rag":
            await service.handle_rag_reindex(recipe["type"], recipe.get("ids", UNDEFINED))
        else:
            await service.handle_search_index(
                recipe["type"],
                recipe.get("documentId", UNDEFINED),
                recipe.get("document", UNDEFINED),
            )
        result = {"kind": "success"}
    except Exception as error:
        result = {
            "kind": "error",
            "name": "Error" if isinstance(error, RuntimeError) else type(error).__name__,
            "message": str(error),
        }
    assert result == case["result"]
    assert trace == case["trace"]
