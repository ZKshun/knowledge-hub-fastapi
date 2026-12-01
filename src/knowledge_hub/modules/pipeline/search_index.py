"""Fixed v4 SearchIndexService: independent kh_document client, snapshot write/delete."""

import logging
from datetime import UTC

from elasticsearch import AsyncElasticsearch

from knowledge_hub.core.clock import Clock, SystemClock
from knowledge_hub.core.json_values import encode_json
from knowledge_hub.integrations.elasticsearch.client import create_client
from knowledge_hub.integrations.elasticsearch.search_request import (
    SearchHttpNode,
    SearchResponseError,
    search_request,
)
from knowledge_hub.integrations.elasticsearch.search_values import (
    encoded_id,
    method_string,
    property_value,
    spread_document,
    string_value,
)

logger = logging.getLogger(__name__)
DOCUMENT_INDEX = "kh_document"
_MAPPING = encode_json(
    {
        "mappings": {
            "properties": {
                "id": {"type": "keyword"},
                "title": {"type": "text"},
                "summary": {"type": "text"},
                "content": {"type": "text"},
                "tags": {"type": "keyword"},
                "status": {"type": "integer"},
                "categoryId": {"type": "keyword"},
                "authorId": {"type": "keyword"},
                "publishTime": {"type": "date"},
            }
        }
    }
)


def _message(error: Exception) -> object:
    return error.message if isinstance(error, SearchResponseError) else str(error)


class ElasticsearchSearchIndex:
    def __init__(self, *, enabled: bool, node: str, clock: Clock | None = None) -> None:
        self._enabled = enabled
        self._node = node
        self._clock = clock if clock is not None else SystemClock()
        self._client: AsyncElasticsearch | None = None

    async def initialize(self) -> None:
        if not self._enabled:
            logger.warning("Elasticsearch 已禁用，搜索索引将跳过写入")
            return
        try:
            self._client = create_client(self._node, node_class=SearchHttpNode)
        except ValueError:
            # The source Client constructor is outside its degradation catch.
            raise TypeError("Invalid URL") from None
        try:
            health = await search_request(self._client, "GET", "/_cluster/health")
            status = string_value(property_value(health, "status"))
            logger.info("SearchIndex ES 已连接：%s, status=%s", self._node, status)
            exists = await search_request(self._client, "HEAD", f"/{DOCUMENT_INDEX}")
            if not exists:
                await search_request(self._client, "PUT", f"/{DOCUMENT_INDEX}", _MAPPING)
                logger.info("已创建 ES 索引：%s", DOCUMENT_INDEX)
        except Exception as error:
            logger.warning(
                "Elasticsearch 不可用，搜索索引将跳过写入：%s", string_value(_message(error))
            )
            client, self._client = self._client, None
            try:
                await client.close()
            except Exception:
                logger.exception("关闭不可用的 Elasticsearch 搜索客户端失败")

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()

    async def index_document(self, document: object) -> None:
        document_id = string_value(property_value(document, "id"))
        if self._client is None:
            logger.warning("跳过搜索索引写入（ES 不可用）：documentId=%s", document_id)
            return
        indexed_at = (
            self._clock.now()
            .astimezone(UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        )
        body = spread_document(document, indexed_at)
        await search_request(
            self._client,
            "PUT",
            f"/{DOCUMENT_INDEX}/_doc/{encoded_id(document_id)}?refresh=true",
            body,
        )
        logger.info("搜索索引已写入 ES：documentId=%s", document_id)

    async def delete_document(self, document_id: object) -> None:
        if self._client is None:
            logger.warning(
                "跳过搜索索引删除（ES 不可用）：documentId=%s", string_value(document_id)
            )
            return
        try:
            path = f"/{DOCUMENT_INDEX}/_doc/{encoded_id(method_string(document_id))}?refresh=true"
            await search_request(self._client, "DELETE", path)
        except Exception as error:
            message = _message(error)
            if not isinstance(message, str):
                raise TypeError("message.includes is not a function") from error
            if "404" not in message:
                logger.warning("ES 删除失败：documentId=%s, %s", string_value(document_id), message)
        logger.info("搜索索引已删除：documentId=%s", string_value(document_id))
