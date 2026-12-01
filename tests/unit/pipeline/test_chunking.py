"""Differential expectations are captured from unmodified fixed Node v3 code."""

import hashlib
import json
from pathlib import Path

import pytest

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.pipeline.chunking import ChunkingService
from knowledge_hub.modules.pipeline.models import ChunkInput

ROOT = Path(__file__).parents[2] / "fixtures/contracts/v3/chunking"
INPUTS = json.loads((ROOT / "inputs.json").read_text(encoding="utf-8"))


def _number(value):
    # Fixtures also exercise ConfigService/Number in Node. The service constructor
    # receives the resulting numeric value; production Settings owns this conversion.
    if value is None or value == "":
        return 0.0
    if isinstance(value, str) and value.lower().startswith("0x"):
        return float(int(value, 16))
    return float(value)


def _input(params):
    return ChunkInput(
        content=params["content"],
        document_id=DocumentId(params["documentId"]),
        document_title=params["documentTitle"],
        category_id=params["categoryId"],
        author_id=params["authorId"],
        team_id=params["teamId"],
        doc_status=params["docStatus"],
        publish_time=params["publishTime"],
    )


def _output(chunk):
    return {
        "chunkId": chunk.chunk_id,
        "documentId": chunk.document_id,
        "documentTitle": chunk.document_title,
        "content": chunk.content,
        "heading": chunk.heading,
        "chunkIndex": chunk.chunk_index,
        "totalChunks": chunk.total_chunks,
        "categoryId": chunk.category_id,
        "authorId": chunk.author_id,
        "teamId": chunk.team_id,
        "docStatus": chunk.doc_status,
        "publishTime": chunk.publish_time,
    }


@pytest.mark.parametrize("case", INPUTS, ids=[case["id"] for case in INPUTS])
async def test_original_chunking_observation(case):
    expected = json.loads((ROOT / "observations" / f"{case['id']}.json").read_text("utf-8"))
    config = case["config"]
    arguments = {
        "chunk_size_tokens": _number(config.get("RAG_CHUNK_SIZE", 512)),
        "chunk_overlap_tokens": _number(config.get("RAG_CHUNK_OVERLAP", 64)),
    }
    if not expected["ok"]:
        error = expected["error"]
        error_type = TypeError if error["name"] == "TypeError" else ValueError
        if error["stage"] == "constructor":
            with pytest.raises(error_type) as observed:
                ChunkingService(**arguments)
        else:
            service = ChunkingService(**arguments)
            with pytest.raises(error_type) as observed:
                await service.chunk(_input(case["params"]))
        assert str(observed.value) == error["message"]
        return
    actual = await ChunkingService(**arguments).chunk(_input(case["params"]))
    assert [_output(chunk) for chunk in actual] == expected["chunks"]
    assert all(chunk.embedding is None for chunk in actual)


def test_chunking_evidence_integrity():
    manifest = json.loads((ROOT / "manifest.json").read_text("utf-8"))
    assert manifest["sourceSha"] == "96707be645ed649dbf306b2c8585016dbb4f7ebc"
    records = [manifest["inputs"], *manifest["observations"]]
    for record in records:
        assert hashlib.sha256((ROOT / record["file"]).read_bytes()).hexdigest() == record["sha256"]
    assert {record["id"] for record in manifest["observations"]} == {case["id"] for case in INPUTS}
    scripts = Path(__file__).parents[3] / "scripts/legacy_v3"
    for record in manifest["scripts"]:
        assert (
            hashlib.sha256((scripts / record["file"]).read_bytes()).hexdigest() == record["sha256"]
        )
