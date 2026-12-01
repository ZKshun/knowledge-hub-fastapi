import json
from dataclasses import asdict
from pathlib import Path

import pytest

from knowledge_hub.modules.pipeline.models import ChunkInput, DocumentChunk, PipelineDocument
from knowledge_hub.modules.pipeline.orchestrator import PipelineOrchestrator

CASES = json.loads(
    Path("tests/fixtures/contracts/v3/pipeline/original.json").read_text(encoding="utf-8")
)["observations"]


def camel(values: dict) -> dict:
    return {
        key.split("_")[0] + "".join(piece.title() for piece in key.split("_")[1:]): value
        for key, value in values.items()
    }


def fail(recipe, stage, identity):
    if recipe.get("failure") == stage and identity == "1":
        raise RuntimeError("synthetic " + stage + " failure")


def current_id(trace):
    return next(item[1] for item in reversed(trace) if item[0] == "delete")


def make_reader(recipe, trace):
    class Reader:
        async def get_document(self, identity):
            trace.append(["pg", identity])
            fail(recipe, "load", identity)
            doc = next((item for item in recipe["docs"] if item["id"] == identity), None)
            if doc is None:
                return None
            trace.append(["mongo", identity])
            fail(recipe, "mongo", identity)
            return PipelineDocument(
                id=identity,
                title=doc["title"],
                content=doc["content"] if doc["content"] is not None else "",
                status=doc["status"],
                category_id=doc["categoryId"],
                author_id=doc["authorId"],
                team_id=doc["teamId"],
                publish_time=doc["publishTime"],
            )

    return Reader()


def make_chunker(recipe, trace):
    class Chunker:
        async def chunk(self, params: ChunkInput):
            trace.append(["chunk", camel(asdict(params))])
            fail(recipe, "chunk", params.document_id)
            if recipe.get("emptyChunks"):
                return []
            return [
                DocumentChunk(
                    chunk_id=f"{params.document_id}:{index}",
                    document_id=params.document_id,
                    document_title=params.document_title,
                    content=f"{params.content}-{index}",
                    chunk_index=index,
                    total_chunks=2,
                    category_id=params.category_id,
                    author_id=params.author_id,
                    team_id=params.team_id,
                    doc_status=params.doc_status,
                    publish_time=params.publish_time,
                )
                for index in range(2)
            ]

    return Chunker()


def make_embedder(recipe, trace):
    class Embedder:
        async def embed_batch(self, texts):
            trace.append(["embed", texts])
            fail(recipe, "embed", current_id(trace))
            return [[1, 2]] if recipe.get("shortEmbeddings") else [[1, 2], [3, 4]]

    return Embedder()


def make_vector(recipe, trace):
    class Vector:
        async def delete_by_doc_id(self, identity):
            trace.append(["delete", identity])
            fail(recipe, "delete", identity)

        async def index_chunks(self, chunks):
            values = [camel(asdict(chunk)) for chunk in chunks]
            for value in values:
                if value["embedding"] is None:
                    value.pop("embedding")
            trace.append(["index", values])
            fail(recipe, "index", current_id(trace))

    return Vector()


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["recipe"]["name"])
async def test_source_orchestrator_side_effect_order_and_failures(case: dict) -> None:
    recipe = case["recipe"]
    trace = []
    service = PipelineOrchestrator(
        make_reader(recipe, trace),
        make_chunker(recipe, trace),
        make_embedder(recipe, trace),
        make_vector(recipe, trace),
        object(),  # The original v3 recipes exercise only the unchanged RAG branch.
        object(),  # KG is required, but these historical RAG cases must never call it.
    )
    try:
        await service.handle_rag_reindex(recipe.get("type", "BY_DOC_IDS"), recipe["ids"])
        result = {"kind": "success"}
    except Exception as error:
        result = {"kind": "error", "name": type(error).__name__, "message": str(error)}
        if isinstance(error, RuntimeError):
            result["name"] = "Error"
    assert result == case["result"]
    assert trace == case["trace"]
