from knowledge_hub.integrations.rabbitmq.models import RabbitTopology

RAG_REINDEX_EXCHANGE = "rag.reindex.exchange"
RAG_REINDEX_QUEUE = "kh.rag.reindex.queue"
RAG_RK_BY_IDS = "rag.reindex.by_ids"
RAG_RK_DELETE = "rag.reindex.delete"
SEARCH_INDEX_EXCHANGE = "search.index.exchange"
SEARCH_INDEX_QUEUE = "kh.search.index.queue"
SEARCH_RK_INDEX = "search.index.document"
SEARCH_RK_DELETE = "search.index.delete"

DOCUMENT_PIPELINE_TOPOLOGY = (
    RabbitTopology(
        exchange=RAG_REINDEX_EXCHANGE,
        queue=RAG_REINDEX_QUEUE,
        routing_keys=(RAG_RK_BY_IDS, RAG_RK_DELETE),
    ),
    RabbitTopology(
        exchange=SEARCH_INDEX_EXCHANGE,
        queue=SEARCH_INDEX_QUEUE,
        routing_keys=(SEARCH_RK_INDEX, SEARCH_RK_DELETE),
    ),
)
