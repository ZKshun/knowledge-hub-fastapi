"""Real isolated ES8.17 replay; never deletes the shared kh_chunk index."""

import json
import os
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from elasticsearch import AsyncElasticsearch

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.pipeline.models import DocumentChunk
from knowledge_hub.modules.pipeline.vector_index import ElasticsearchVectorIndex

ARCHIVE = Path(__file__).resolve().parents[2] / "fixtures/contracts/v3/vector"


class SourceClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 1, 0, 0, 0, 123000, UTC)


async def test_real_es_matches_original_mapping_partial_write_and_delete() -> None:
    if os.environ.get("KH_RUN_VECTOR_ES_TESTS") != "1":
        pytest.skip("Requires isolated ES59201 and KH_RUN_VECTOR_ES_TESTS=1")
    source = json.loads((ARCHIVE / "real-es.json").read_text(encoding="utf-8"))
    document_id = source["documentId"]
    assert document_id.startswith("v3-vector-probe-")
    node = "http://127.0.0.1:59201"
    index = ElasticsearchVectorIndex(
        enabled=True, node=node, embedding_dimension=4, clock=SourceClock()
    )
    admin = AsyncElasticsearch(node, request_timeout=10)
    chunks = [
        DocumentChunk(
            chunk_id=item["chunkId"],
            document_id=DocumentId(item["documentId"]),
            document_title=item["documentTitle"],
            content=item["content"],
            chunk_index=item["chunkIndex"],
            total_chunks=item["totalChunks"],
            heading=item["heading"],
            doc_status=item["docStatus"],
            embedding=item["embedding"],
        )
        for item in source["inputChunks"]
    ]

    async def snapshot() -> list[dict[str, object]]:
        response = await admin.search(
            index="kh_chunk", query={"term": {"document_id": document_id}}, size=100
        )
        return sorted(
            [
                {"_id": hit["_id"], "_source": hit["_source"]}
                for hit in response.body["hits"]["hits"]
            ],
            key=lambda hit: str(hit["_id"]),
        )

    try:
        await index.initialize()
        assert await snapshot() == source["snapshots"][0]["hits"] == []
        mapping = await admin.indices.get_mapping(index="kh_chunk")
        assert mapping.body == source["mapping"]
        settings = await admin.indices.get_settings(index="kh_chunk")
        for field in ("number_of_shards", "number_of_replicas", "refresh_interval"):
            assert (
                settings.body["kh_chunk"]["settings"]["index"][field]
                == source["settings"]["kh_chunk"]["settings"]["index"][field]
            )
        await index.index_chunks(chunks)
        assert await snapshot() == source["snapshots"][1]["hits"]
        changed = [replace(chunk, content=chunk.content + " changed") for chunk in chunks]
        changed[1] = replace(changed[1], embedding=[1, 2])
        with pytest.raises(RuntimeError, match="ES 批量索引部分失败：1 条"):
            await index.index_chunks(changed)
        assert await snapshot() == source["snapshots"][2]["hits"]
        await index.delete_by_doc_id(DocumentId(document_id))
        assert await snapshot() == source["snapshots"][3]["hits"] == []
        await index.index_chunks([])
        assert await snapshot() == source["snapshots"][4]["hits"] == []
        # Existing mapping is authoritative, even when configured dims differ.
        other = ElasticsearchVectorIndex(enabled=True, node=node, embedding_dimension=1024)
        try:
            await other.initialize()
            after = await admin.indices.get_mapping(index="kh_chunk")
            assert after.body == source["mapping"]
        finally:
            await other.close()
    finally:
        await index.delete_by_doc_id(DocumentId(document_id))
        await index.close()
        await admin.close()
