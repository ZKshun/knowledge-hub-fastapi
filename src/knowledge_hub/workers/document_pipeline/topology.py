from knowledge_hub.integrations.rabbitmq.models import RabbitTopology

RAG_REINDEX_EXCHANGE = "rag.reindex.exchange"
RAG_REINDEX_QUEUE = "kh.rag.reindex.queue"
RAG_RK_BY_IDS = "rag.reindex.by_ids"
RAG_RK_DELETE = "rag.reindex.delete"
SEARCH_INDEX_EXCHANGE = "search.index.exchange"
SEARCH_INDEX_QUEUE = "kh.search.index.queue"
SEARCH_RK_INDEX = "search.index.document"
SEARCH_RK_DELETE = "search.index.delete"
KG_GRAPH_EXCHANGE = "kg.graph.exchange"
KG_GRAPH_QUEUE = "kh.kg.graph.queue"
KG_RK_BUILD_BY_IDS = "kg.graph.build.by_ids"
KG_RK_DELETE = "kg.graph.delete"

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
    RabbitTopology(
        exchange=KG_GRAPH_EXCHANGE,
        queue=KG_GRAPH_QUEUE,
        routing_keys=(KG_RK_BUILD_BY_IDS, KG_RK_DELETE),
    ),
)
