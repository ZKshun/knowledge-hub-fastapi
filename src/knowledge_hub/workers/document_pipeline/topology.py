from knowledge_hub.integrations.rabbitmq.models import RabbitTopology

RAG_REINDEX_EXCHANGE = "rag.reindex.exchange"
RAG_REINDEX_QUEUE = "kh.rag.reindex.queue"
RAG_RK_BY_IDS = "rag.reindex.by_ids"

DOCUMENT_PIPELINE_TOPOLOGY = RabbitTopology(
    exchange=RAG_REINDEX_EXCHANGE, queue=RAG_REINDEX_QUEUE, routing_key=RAG_RK_BY_IDS
)
