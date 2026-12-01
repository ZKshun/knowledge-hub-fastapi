"""Single-chunk knowledge extraction, preserving the fixed original stages."""

import logging
import math
import time

import httpx

from knowledge_hub.core.config import Settings
from knowledge_hub.core.js_values import js_property, js_string
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.text import content_length, javascript_trim, utf16_prefix
from knowledge_hub.integrations.llm.structured_chat import StructuredChat, StructuredChatConfig
from knowledge_hub.integrations.llm.structured_chat_schema import StructuredChatError
from knowledge_hub.modules.pipeline.extraction_schema import (
    ENTITY_TYPES,
    RELATION_TYPES,
    SCHEMA_NAME,
    build_extraction_system_prompt,
    extraction_json_schema,
    validate_extraction,
)
from knowledge_hub.modules.pipeline.models import (
    ExtractedEntity,
    ExtractedRelation,
    ExtractionResult,
)

logger = logging.getLogger(__name__)


def _nullish(value: object, default: object) -> object:
    return default if value is None or value is UNDEFINED else value


def _trim(value: object, expression: str) -> str:
    value = _nullish(value, "")
    if not isinstance(value, str):
        raise TypeError(f"{expression}.trim is not a function")
    return javascript_trim(value)


def _type(value: object, types: tuple[str, ...], fallback: str) -> str:
    upper = _trim(value, '(raw ?? "")').upper()
    return upper if upper in types else fallback


def _slice(value: object, end: float, field: str) -> list[object] | str:
    value = _nullish(value, [])
    if not isinstance(value, list | str):
        raise TypeError(
            f"(parsed.{field} ?? []).slice is not a function or its return value is not iterable"
        )
    if math.isnan(end) or end == -math.inf:
        return []
    if end == math.inf:
        return value
    return value[: math.trunc(end)]


def _entity(value: object) -> ExtractedEntity | None:
    name = _trim(js_property(value, "name"), '(e.name ?? "")')
    if not name:
        return None
    entity_type = _type(js_property(value, "type"), ENTITY_TYPES, "CONCEPT")
    description = _trim(js_property(value, "description"), '(e.description ?? "")')
    aliases = _nullish(js_property(value, "aliases"), [])
    if not isinstance(aliases, list):
        raise TypeError("(e.aliases ?? []).map is not a function")
    return ExtractedEntity(
        name=name,
        type=entity_type,
        description=description,
        aliases=[text for item in aliases if (text := javascript_trim(js_string(item)))],
    )


def normalize_result(parsed: object, max_entities: float, max_relations: float) -> ExtractionResult:
    entities = []
    names = set()
    for raw in _slice(js_property(parsed, "entities"), max_entities, "entities"):
        entity = _entity(raw)
        if entity is not None:
            entities.append(entity)
            names.add(entity.name)
    relations = []
    for raw in _slice(js_property(parsed, "relations"), max_relations, "relations"):
        source = _trim(js_property(raw, "source"), '(r.source ?? "")')
        target = _trim(js_property(raw, "target"), '(r.target ?? "")')
        if not source or not target or source not in names or target not in names:
            continue
        relation = _type(
            _nullish(js_property(raw, "relation"), js_property(raw, "type")),
            RELATION_TYPES,
            "RELATED_TO",
        )
        weight = js_property(raw, "weight")
        relations.append(
            ExtractedRelation(
                source=source,
                target=target,
                relation=relation,
                weight=float(weight)
                if isinstance(weight, int | float) and not isinstance(weight, bool)
                else 0.5,
            )
        )
    return ExtractionResult(entities=entities, relations=relations)


class ExtractionService:
    def __init__(
        self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._max_entities = settings.kg_max_entities
        self._max_relations = settings.kg_max_relations
        self._model: StructuredChat | None = None
        key = next(
            (
                secret.get_secret_value()
                for secret in (
                    settings.openai_api_key,
                    settings.llm_api_key,
                    settings.dashscope_api_key,
                )
                if secret.get_secret_value()
            ),
            "",
        )
        if not key:
            return
        timeout = settings.kg_llm_timeout_ms
        config = StructuredChatConfig(
            api_key=key,
            base_url=settings.openai_base_url
            or settings.llm_base_url
            or "https://dashscope.aliyuncs.com/compatible-mode/v1",
            model=settings.model_name or settings.llm_model or "qwen-plus",
            timeout_ms=timeout if math.isfinite(timeout) and timeout > 0 else 60000,
            organization=settings.openai_organization,
            org_id=settings.openai_org_id,
            project_id=settings.openai_project_id,
            custom_headers=settings.openai_custom_headers.get_secret_value(),
        )
        self._model = StructuredChat(
            config,
            name=SCHEMA_NAME,
            schema=extraction_json_schema(),
            validate=validate_extraction,
            transport=transport,
        )

    async def extract(
        self, content: str, heading: str | None, document_title: str
    ) -> ExtractionResult:
        if content is None or content is UNDEFINED:
            return ExtractionResult(entities=[], relations=[])
        if not isinstance(content, str):
            raise TypeError("content?.trim is not a function")
        if not javascript_trim(content):
            return ExtractionResult(entities=[], relations=[])
        if self._model is None:
            raise StructuredChatError(
                "KG 抽取未配置 API Key（OPENAI_API_KEY / LLM_API_KEY / DASHSCOPE_API_KEY）"
            )
        system = build_extraction_system_prompt(self._max_entities, self._max_relations)
        user = (
            f"文档标题: {js_string(document_title)}\n章节: {js_string(_nullish(heading, '无'))}"
            f"\n\n内容:\n{utf16_prefix(content, 4000)}"
        )
        started = time.time_ns() // 1_000_000
        parsed = await self._model.invoke(system, user)
        raw_entities = js_property(parsed, "entities")
        if isinstance(raw_entities, list):
            length: object = len(raw_entities)
        elif isinstance(raw_entities, str):
            length = content_length(raw_entities)
        elif raw_entities is None or raw_entities is UNDEFINED:
            length = 0
        else:
            length = _nullish(js_property(raw_entities, "length"), 0)
        logger.info(
            "KG 抽取完成：title=%s, elapsed=%sms, chars=%s, entities=%s",
            js_string(document_title),
            time.time_ns() // 1_000_000 - started,
            content_length(content),
            js_string(length),
        )
        return normalize_result(parsed, self._max_entities, self._max_relations)

    async def close(self) -> None:
        if self._model is not None:
            await self._model.close()
