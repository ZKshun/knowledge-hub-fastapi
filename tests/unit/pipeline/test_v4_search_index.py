"""Original wire catches wrong methods/IDs/spread, retry counts and catch boundaries."""

import asyncio
import hashlib
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.pipeline.search_index import ElasticsearchSearchIndex
from knowledge_hub.modules.pipeline.vector_index import ElasticsearchVectorIndex
from tests.support.v4_search_endpoint import search_endpoint

ARCHIVE = Path(__file__).resolve().parents[2] / "fixtures/contracts/v4/search"
MANIFEST = json.loads((ARCHIVE / "manifest.json").read_text(encoding="utf-8"))


class FixedClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 1, 0, 0, 0, 123000, UTC)


def decode_input(value: dict[str, Any]) -> object:
    return UNDEFINED if value["kind"] == "undefined" else value["value"]


def test_original_search_capture_hashes_are_unchanged() -> None:
    build = json.loads((ARCHIVE.parent / "lifecycle/source-build.json").read_text(encoding="utf-8"))
    assert MANIFEST["sourceCommit"] == build["source_commit"]
    source_hashes = {item["path"]: item["sha256"] for item in build["source_files"]}
    compiled_hashes = {item["path"]: item["sha256"] for item in build["compiled_files"]}
    assert MANIFEST["sourceSha256"] == source_hashes[MANIFEST["sourceFile"]]
    assert MANIFEST["lockSha256"] == source_hashes["pnpm-lock.yaml"]
    assert MANIFEST["compiledSha256"] == compiled_hashes[MANIFEST["compiledFile"]]
    for item in MANIFEST["captures"]:
        assert hashlib.sha256((ARCHIVE / item["file"]).read_bytes()).hexdigest() == item["sha256"]
    recipe = ARCHIVE.parents[4] / "scripts/legacy_v4/search_capture.cjs"
    assert hashlib.sha256(recipe.read_bytes()).hexdigest() == MANIFEST["recipeSha256"]
    for name in ("real", "independence", "error-shape", "transport-edges"):
        manifest = json.loads((ARCHIVE / f"{name}-manifest.json").read_text(encoding="utf-8"))
        assert manifest["sourceCommit"] == build["source_commit"]
        if "compiledSha256" in manifest:
            assert manifest["compiledSha256"] == MANIFEST["compiledSha256"]
        for item in manifest.get("compiled", []):
            assert item["sha256"] == compiled_hashes[item["path"]]
        assert (
            hashlib.sha256((ARCHIVE / manifest["file"]).read_bytes()).hexdigest()
            == manifest["sha256"]
        )
        recipe = ARCHIVE.parents[4] / f"scripts/legacy_v4/search_{name.replace('-', '_')}.cjs"
        assert hashlib.sha256(recipe.read_bytes()).hexdigest() == manifest["recipeSha256"]


def test_search_reexports_share_the_mq_js_value_boundary() -> None:
    from knowledge_hub.core.js_values import js_property, js_string
    from knowledge_hub.integrations.elasticsearch.search_values import property_value, string_value

    assert property_value is js_property
    assert string_value is js_string


@pytest.mark.parametrize("capture", MANIFEST["captures"], ids=lambda item: item["file"])
async def test_fixed_original_search_wire_and_throw_boundaries(
    capture: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    source = json.loads((ARCHIVE / capture["file"]).read_text(encoding="utf-8"))
    caplog.set_level(logging.INFO, logger="knowledge_hub.modules.pipeline.search_index")
    async with search_endpoint(source["scenario"]) as (endpoint, node):
        index = ElasticsearchSearchIndex(
            enabled=not source["scenario"].startswith("disabled"),
            node="not a URL" if "invalid_url" in source["scenario"] else node,
            clock=FixedClock(),
        )
        steps = []
        try:
            for label, call in [
                ("initialize", index.initialize),
                ("index", lambda: index.index_document(decode_input(source["document"]))),
                ("delete", lambda: index.delete_document(decode_input(source["id"]))),
                ("close", index.close),
            ]:
                try:
                    await call()
                    steps.append({"label": label, "error": None})
                except Exception as error:
                    steps.append(
                        {
                            "label": label,
                            "error": {
                                "name": getattr(error, "name", type(error).__name__),
                                "message": str(error),
                            },
                        }
                    )
        finally:
            await index.close()
        assert steps == source["steps"]
        assert endpoint.requests == [
            {key: request[key] for key in ("method", "url", "bodyUtf8")}
            for request in source["requests"]
        ]
        assert endpoint.headers == [
            {
                key: request["headers"][key]
                for key in ("accept", "content-type")
                if key in request["headers"]
            }
            for request in source["requests"]
        ]
        # Source logs contain observable conversion failures even without HTTP.
        actual = [
            {
                "level": "warn" if record.levelno == logging.WARNING else "log",
                "message": record.getMessage().replace(node, "<NODE>"),
            }
            for record in caplog.records
            if record.name == "knowledge_hub.modules.pipeline.search_index"
        ]
        assert actual == source["logs"]


@pytest.mark.parametrize("failed", ["search", "vector"])
async def test_original_search_and_vector_degradation_are_independent(failed: str) -> None:
    source = next(
        item
        for item in json.loads((ARCHIVE / "independence.json").read_text(encoding="utf-8"))
        if item["failed"] == failed
    )
    async with search_endpoint("health_500" if failed == "search" else "existing") as (
        search_endpoint_,
        search_node,
    ):
        async with search_endpoint("health_500" if failed == "vector" else "existing") as (
            vector_endpoint,
            vector_node,
        ):
            search = ElasticsearchSearchIndex(enabled=True, node=search_node, clock=FixedClock())
            vector = ElasticsearchVectorIndex(enabled=True, node=vector_node, embedding_dimension=4)
            try:
                await asyncio.gather(search.initialize(), vector.initialize())
                await search.index_document({"id": "v4-search-independent", "title": "independent"})
                await vector.delete_by_doc_id(DocumentId("v4-search-independent"))
            finally:
                await asyncio.gather(search.close(), vector.close())
            assert search_endpoint_.requests == source["requests"]["search"]
            assert vector_endpoint.requests == source["requests"]["vector"]


@pytest.mark.parametrize(
    "source", json.loads((ARCHIVE / "error-shape.json").read_text(encoding="utf-8"))
)
async def test_original_response_error_message_is_not_eagerly_stringified(
    source: dict[str, Any],
) -> None:
    async with search_endpoint("existing", source["body"]) as (endpoint, node):
        service = ElasticsearchSearchIndex(enabled=True, node=node, clock=FixedClock())
        steps = []
        try:
            await service.initialize()
            for label, call in [
                ("index", lambda: service.index_document({"id": "v4-search-error-shape"})),
                ("delete", lambda: service.delete_document("v4-search-error-shape")),
            ]:
                try:
                    await call()
                    steps.append({"label": label, "error": None})
                except Exception as error:
                    message = getattr(error, "message", UNDEFINED)
                    steps.append(
                        {
                            "label": label,
                            "error": {
                                "name": getattr(error, "name", type(error).__name__),
                                "message": str(error) if message is UNDEFINED else message,
                            },
                        }
                    )
            assert steps == source["steps"]
            assert [
                {key: request[key] for key in ("method", "url")} for request in endpoint.requests
            ] == source["requests"]
        finally:
            await service.close()


@pytest.mark.parametrize(
    "source",
    json.loads((ARCHIVE / "transport-edges.json").read_text(encoding="utf-8")),
    ids=lambda item: item["scenario"],
)
async def test_original_product_check_and_success_status_boundaries(
    source: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="knowledge_hub.modules.pipeline.search_index")
    async with search_endpoint(source["scenario"]) as (endpoint, node):
        service = ElasticsearchSearchIndex(enabled=True, node=node, clock=FixedClock())
        steps = []
        try:
            for label, call in [
                ("initialize", service.initialize),
                ("index", lambda: service.index_document({"id": "v4-search-transport"})),
                ("delete", lambda: service.delete_document("v4-search-transport")),
            ]:
                try:
                    await call()
                    steps.append({"label": label, "error": None})
                except Exception as error:
                    steps.append(
                        {
                            "label": label,
                            "error": {
                                "name": getattr(error, "name", type(error).__name__),
                                "message": str(error),
                            },
                        }
                    )
            assert steps == source["steps"]
            assert [
                {key: request[key] for key in ("method", "url")} for request in endpoint.requests
            ] == source["requests"]
            assert [
                {
                    "level": "warn" if record.levelno == logging.WARNING else "log",
                    "message": record.getMessage().replace(node, "<NODE>"),
                }
                for record in caplog.records
                if record.name == "knowledge_hub.modules.pipeline.search_index"
            ] == source["logs"]
        finally:
            await service.close()
