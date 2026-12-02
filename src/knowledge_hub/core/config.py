from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.numbers import javascript_number


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=None,
        case_sensitive=True,
        populate_by_name=True,
        frozen=True,
        hide_input_in_errors=True,
    )

    port: int = Field(default=8000, ge=1, le=65535, validation_alias="PORT")
    postgres_host: str = Field(default="localhost", min_length=1, validation_alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, ge=1, le=65535, validation_alias="POSTGRES_PORT")
    postgres_user: str = Field(default="user", min_length=1, validation_alias="POSTGRES_USER")
    postgres_password: SecretStr = Field(
        default=SecretStr("123456"), min_length=1, validation_alias="POSTGRES_PASSWORD"
    )
    postgres_db: str = Field(default="knowledge_hub", min_length=1, validation_alias="POSTGRES_DB")
    mongo_uri: SecretStr = Field(
        default=SecretStr(
            "mongodb://mongo_user:mongo_pass123@localhost:27017/knowledge_hub?authSource=admin"
        ),
        validation_alias="MONGO_URI",
    )
    snowflake_worker_id: int = Field(
        default=1, ge=0, le=1023, validation_alias="SNOWFLAKE_WORKER_ID"
    )
    snowflake_offset: int = Field(default=1704067200000, ge=0, validation_alias="SNOWFLAKE_OFFSET")

    jwt_secret: SecretStr = Field(
        default=SecretStr("dev-secret-change-me"), validation_alias="JWT_SECRET"
    )
    jwt_access_expires: object = Field(default="2h", validation_alias="JWT_ACCESS_EXPIRES")
    jwt_refresh_expires: object = Field(default="7d", validation_alias="JWT_REFRESH_EXPIRES")

    require_email_verification: object = Field(
        default="false", validation_alias="REQUIRE_EMAIL_VERIFICATION"
    )
    app_public_url: object = Field(
        default="http://localhost:3000", validation_alias="APP_PUBLIC_URL"
    )
    mail_host: object = Field(
        default_factory=lambda: UNDEFINED,
        validation_alias="MAIL_HOST",
        exclude_if=lambda value: value is UNDEFINED,
    )
    mail_port: object = Field(
        default_factory=lambda: UNDEFINED,
        validation_alias="MAIL_PORT",
        exclude_if=lambda value: value is UNDEFINED,
    )
    mail_secure: object = Field(
        default_factory=lambda: UNDEFINED,
        validation_alias="MAIL_SECURE",
        exclude_if=lambda value: value is UNDEFINED,
    )
    mail_user: object = Field(
        default_factory=lambda: UNDEFINED,
        validation_alias="MAIL_USER",
        exclude_if=lambda value: value is UNDEFINED,
    )
    mail_pass: object = Field(
        default_factory=lambda: UNDEFINED, validation_alias="MAIL_PASS", repr=False, exclude=True
    )
    mail_from: object = Field(
        default_factory=lambda: UNDEFINED,
        validation_alias="MAIL_FROM",
        exclude_if=lambda value: value is UNDEFINED,
    )
    redis_host: object = Field(default="localhost", validation_alias="REDIS_HOST")
    redis_port: object = Field(default=6379, validation_alias="REDIS_PORT")
    redis_password: object = Field(
        default_factory=lambda: UNDEFINED,
        validation_alias="REDIS_PASSWORD",
        repr=False,
        exclude=True,
    )
    redis_db: object = Field(default=0, validation_alias="REDIS_DB")

    document_require_approval: bool = Field(
        default=True, validation_alias="DOCUMENT_REQUIRE_APPROVAL"
    )

    @field_validator("document_require_approval", mode="before")
    @classmethod
    def legacy_document_approval(cls, value: object) -> bool:
        # The original compares strictly to the string, including direct DI values.
        return value != "false"

    rustfs_enabled: bool = Field(default=True, validation_alias="RUSTFS_ENABLED")
    rustfs_endpoint: str = Field(
        default="http://localhost:9000", validation_alias="RUSTFS_ENDPOINT"
    )
    rustfs_public_url: str = Field(default="", validation_alias="RUSTFS_PUBLIC_URL")
    rustfs_access_key: SecretStr = Field(
        default=SecretStr("rustfsadmin"), validation_alias="RUSTFS_ACCESS_KEY"
    )
    rustfs_secret_key: SecretStr = Field(
        default=SecretStr("rustfsadmin"), validation_alias="RUSTFS_SECRET_KEY"
    )
    rustfs_bucket: str = Field(default="knowledge-hub", validation_alias="RUSTFS_BUCKET")
    rustfs_region: str = Field(default="us-east-1", validation_alias="RUSTFS_REGION")

    rabbitmq_enabled: bool = Field(default=True, validation_alias="RABBITMQ_ENABLED")
    rabbitmq_url: SecretStr = Field(
        default=SecretStr("amqp://guest:guest@localhost:5672"), validation_alias="RABBITMQ_URL"
    )
    rabbitmq_connect_timeout_ms: float = Field(
        default=15000, validation_alias="RABBITMQ_CONNECT_TIMEOUT_MS"
    )
    elasticsearch_enabled: bool = Field(default=True, validation_alias="ELASTICSEARCH_ENABLED")
    elasticsearch_node: str = Field(
        default="http://localhost:9200", validation_alias="ELASTICSEARCH_NODE"
    )
    embedding_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="EMBEDDING_API_KEY"
    )
    dashscope_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="DASHSCOPE_API_KEY"
    )
    openai_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="OPENAI_API_KEY")
    openai_organization: str | None = Field(default=None, validation_alias="OPENAI_ORGANIZATION")
    openai_org_id: str = Field(default="", validation_alias="OPENAI_ORG_ID")
    openai_project_id: str = Field(default="", validation_alias="OPENAI_PROJECT_ID")
    openai_base_url: str = Field(default="", validation_alias="OPENAI_BASE_URL")
    openai_custom_headers: SecretStr = Field(
        default=SecretStr(""), validation_alias="OPENAI_CUSTOM_HEADERS"
    )
    embedding_base_url: str = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1",
        validation_alias="EMBEDDING_BASE_URL",
    )
    embedding_model: str = Field(default="text-embedding-v3", validation_alias="EMBEDDING_MODEL")
    embedding_dimension: float = Field(default=1024, validation_alias="EMBEDDING_DIMENSION")
    embedding_batch_size: float = Field(default=10, validation_alias="EMBEDDING_BATCH_SIZE")
    rag_chunk_size: float = Field(default=512, validation_alias="RAG_CHUNK_SIZE")
    rag_chunk_overlap: float = Field(default=64, validation_alias="RAG_CHUNK_OVERLAP")

    llm_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="LLM_API_KEY")
    llm_base_url: str = Field(default="", validation_alias="LLM_BASE_URL")
    model_name: str = Field(default="", validation_alias="MODEL_NAME")
    llm_model: str = Field(default="", validation_alias="LLM_MODEL")
    kg_llm_timeout_ms: float = Field(default=60000, validation_alias="KG_LLM_TIMEOUT_MS")
    kg_max_entities: float = Field(default=12, validation_alias="KG_MAX_ENTITIES")
    kg_max_relations: float = Field(default=15, validation_alias="KG_MAX_RELATIONS")
    neo4j_enabled: bool = Field(default=True, validation_alias="NEO4J_ENABLED")
    neo4j_uri: str = Field(default="bolt://localhost:7687", validation_alias="NEO4J_URI")
    neo4j_user: str = Field(default="neo4j", validation_alias="NEO4J_USER")
    neo4j_password: SecretStr = Field(
        default=SecretStr("password"), validation_alias="NEO4J_PASSWORD"
    )

    @field_validator("rabbitmq_enabled", "elasticsearch_enabled", "neo4j_enabled", mode="before")
    @classmethod
    def legacy_pipeline_enabled(cls, value: object) -> object:
        return value != "false" if isinstance(value, str) else value

    @field_validator(
        "rabbitmq_connect_timeout_ms",
        "embedding_dimension",
        "embedding_batch_size",
        "rag_chunk_size",
        "rag_chunk_overlap",
        "kg_llm_timeout_ms",
        "kg_max_entities",
        "kg_max_relations",
        mode="before",
    )
    @classmethod
    def legacy_pipeline_number(cls, value: object) -> float:
        return javascript_number(value)

    @field_validator("rustfs_enabled", mode="before")
    @classmethod
    def legacy_storage_enabled(cls, value: object) -> object:
        return value.lower() != "false" if isinstance(value, str) else value

    @field_validator("mongo_uri")
    @classmethod
    def validate_mongo_scheme(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith(("mongodb://", "mongodb+srv://")):
            raise ValueError("MONGO_URI must use mongodb:// or mongodb+srv://")
        return value
