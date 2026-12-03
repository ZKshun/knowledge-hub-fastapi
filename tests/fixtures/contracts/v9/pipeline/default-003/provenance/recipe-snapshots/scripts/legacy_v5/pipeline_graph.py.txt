"""Read persisted graph state for original and Python E2E evidence; no graph mutations."""

from typing import Any, cast

from neo4j import AsyncDriver
from neo4j.time import DateTime


def graph_value(value: Any) -> Any:
    if isinstance(value, DateTime):
        return {"$neo4jDateTime": value.iso_format()}
    if isinstance(value, dict):
        return {key: graph_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [graph_value(item) for item in value]
    return value


async def graph_snapshot(driver: AsyncDriver, identity: str) -> dict[str, Any]:
    async with driver.session() as session:
        result = await session.run(
            "MATCH (d:KnowledgeDocument {id:$id}) RETURN properties(d) AS document",
            id=identity,
        )
        documents = await result.data()
        result = await session.run(
            "MATCH (d:KnowledgeDocument {id:$id})-[r:HAS_CHUNK]->(c:DocumentChunk) "
            "RETURN properties(c) AS chunk, properties(r) AS link ORDER BY c.chunkIndex",
            id=identity,
        )
        chunks = await result.data()
        result = await session.run(
            "MATCH (c:DocumentChunk {documentId:$id})-[:MENTIONS]->(e:KnowledgeEntity) "
            "RETURN c.chunkId AS chunkId, properties(e) AS entity ORDER BY c.chunkIndex, e.name",
            id=identity,
        )
        mentions = await result.data()
        names = sorted({row["entity"]["name"] for row in mentions})
        result = await session.run(
            "MATCH (a:KnowledgeEntity)-[r:RELATED_TO]->(b:KnowledgeEntity) "
            "WHERE a.name IN $names AND b.name IN $names "
            "RETURN a.name AS source, b.name AS target, properties(r) AS relation "
            "ORDER BY a.name,b.name",
            names=names,
        )
        relations = await result.data()
    return cast(
        dict[str, Any],
        graph_value(
            {
                "documents": documents,
                "chunks": chunks,
                "mentions": mentions,
                "relations": relations,
            }
        ),
    )
