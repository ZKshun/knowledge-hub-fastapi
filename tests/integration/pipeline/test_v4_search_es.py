"""Full replacement, immediate refresh and late INDEX use real isolated Elasticsearch."""

import json
import os
from pathlib import Path

import pytest
from elasticsearch import AsyncElasticsearch, NotFoundError

from knowledge_hub.modules.pipeline.search_index import ElasticsearchSearchIndex
from tests.unit.pipeline.test_v4_search_index import FixedClock

ARCHIVE = Path(__file__).resolve().parents[2] / "fixtures/contracts/v4/search"


async def test_real_search_index_matches_original_replacement_and_delete() -> None:
    if os.environ.get("KH_RUN_VECTOR_ES_TESTS") != "1":
        pytest.skip("Requires dedicated ES59201 and KH_RUN_VECTOR_ES_TESTS=1")
    source = json.loads((ARCHIVE / "real-es.json").read_text(encoding="utf-8"))
    document_id = source["id"]
    assert document_id.startswith("v4-search-contract-")
    node = "http://127.0.0.1:59201"
    service = ElasticsearchSearchIndex(enabled=True, node=node, clock=FixedClock())
    admin = AsyncElasticsearch(node, request_timeout=10)
    snapshots: list[dict[str, object]] = []

    async def snapshot(label: str) -> None:
        try:
            result = await admin.get(index="kh_document", id=document_id)
            snapshots.append(
                {"label": label, "found": result["found"], "source": result["_source"]}
            )
        except NotFoundError:
            snapshots.append({"label": label, "found": False})

    try:
        await service.initialize()
        mapping = await admin.indices.get_mapping(index="kh_document")
        # Other independently owned cases may have introduced extra dynamic fields.
        properties = mapping.body["kh_document"]["mappings"]["properties"]
        for key, value in source["mapping"]["kh_document"]["mappings"]["properties"].items():
            assert properties[key] == value
        await snapshot("initial")
        assert snapshots[-1]["found"] is False, "The independently owned ID must be empty"
        await service.index_document(source["first"])
        await snapshot("first")
        await service.index_document(source["second"])
        await snapshot("replaced")
        await service.index_document(source["second"])
        await snapshot("repeat")
        await service.delete_document(document_id)
        await snapshot("deleted")
        await service.delete_document(document_id)
        await snapshot("repeat_delete")
        await service.index_document(source["first"])
        await snapshot("late_index")
        await service.delete_document(document_id)
        await snapshot("cleanup")
        assert snapshots == source["snapshots"]
    finally:
        # Safe even if an assertion fails after the adapter is disabled.
        try:
            await admin.delete(index="kh_document", id=document_id, refresh=True)
        except NotFoundError:
            pass
        await service.close()
        await admin.close()
