"""Original KG business schema, exact prompt, and Zod4-compatible validation."""

# Validation diagnostics/shape traversal follow zod 4.4.3 v4/core/{schemas,checks,parse}.js
# and v4/locales/en.js (MIT, Colin McDonnell). See THIRD_PARTY_NOTICES.md.

import json
import math
from typing import cast

from knowledge_hub.core.json_values import UNDEFINED, JsonValue, number_text

ENTITY_TYPES = (
    "PERSON",
    "ORGANIZATION",
    "CONCEPT",
    "DOCUMENT",
    "PROCESS",
    "PRODUCT",
    "LOCATION",
    "TIME",
    "POLICY",
    "RESOURCE",
)
RELATION_TYPES = (
    "HAS_PART",
    "BELONGS_TO",
    "RELATED_TO",
    "DEFINES",
    "REQUIRES",
    "USES",
    "RESPONSIBLE_FOR",
    "PARTICIPATES_IN",
    "LOCATED_IN",
    "OCCURS_AT",
    "CAUSES",
    "CONFLICTS_WITH",
)
SCHEMA_NAME = "extract_knowledge_graph"
SCHEMA_DESCRIPTION = "从文档片段抽取的知识实体与关系"


def _string(description: str) -> dict[str, JsonValue]:
    return {"type": "string", "description": description}


def extraction_json_schema() -> dict[str, JsonValue]:
    entity: dict[str, JsonValue] = {
        "type": "object",
        "properties": {
            "name": _string("文中原文实体名"),
            "type": _string("实体类型"),
            "description": _string("简短描述，可空"),
            "aliases": {"type": "array", "items": {"type": "string"}, "description": "别名"},
        },
        "required": ["name"],
        "additionalProperties": False,
    }
    relation: dict[str, JsonValue] = {
        "type": "object",
        "properties": {
            "source": _string("起点实体 name，必须是已抽取实体"),
            "target": _string("终点实体 name，必须是已抽取实体"),
            "relation": _string("关系类型，字段名必须是 relation"),
            "type": _string("兼容：模型误把关系类型写成 type 时读取"),
            "weight": {"type": "number", "minimum": 0, "maximum": 1, "description": "置信度 0-1"},
        },
        "required": ["source", "target"],
        "additionalProperties": False,
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "entities": {"type": "array", "items": entity, "description": "实体列表"},
            "relations": {"type": "array", "items": relation, "description": "关系列表"},
        },
        "required": ["entities", "relations"],
        "additionalProperties": False,
        "description": SCHEMA_DESCRIPTION,
    }


class ExtractionSchemaError(ValueError):
    name = "$ZodError"

    def __init__(self, issues: list[dict[str, JsonValue]]) -> None:
        self.issues = issues
        super().__init__(json.dumps(issues, ensure_ascii=False, indent=2))


def _type(value: object) -> str:
    if value is UNDEFINED:
        return "undefined"
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, str):
        return "string"
    if isinstance(value, int | float):
        return "number" if math.isfinite(value) else ("NaN" if math.isnan(value) else "Infinity")
    return "array" if isinstance(value, list) else "object"


def validate_extraction(value: object) -> object:
    issues: list[dict[str, JsonValue]] = []
    result = _validate_node(value, extraction_json_schema(), [], issues)
    if issues:
        raise ExtractionSchemaError(issues)
    return result


def _validate_node(
    value: object,
    schema: dict[str, JsonValue],
    path: list[JsonValue],
    issues: list[dict[str, JsonValue]],
) -> object:
    expected = schema["type"]
    received = _type(value)
    if expected != received:
        extra: dict[str, JsonValue] = (
            {"received": received} if received in {"Infinity", "NaN"} else {}
        )
        display = "number" if received == "Infinity" else received
        issues.append(
            {
                "expected": expected,
                "code": "invalid_type",
                **extra,
                "path": path,
                "message": f"Invalid input: expected {expected}, received {display}",
            }
        )
        return value
    if expected == "object":
        return _validate_object(cast(dict[str, object], value), schema, path, issues)
    if expected == "array":
        return [
            _validate_node(item, cast(dict[str, JsonValue], schema["items"]), [*path, i], issues)
            for i, item in enumerate(cast(list[object], value))
        ]
    if expected == "number":
        _validate_number(cast(float, value), path, issues)
    return value


def _validate_object(
    value: dict[str, object],
    schema: dict[str, JsonValue],
    path: list[JsonValue],
    issues: list[dict[str, JsonValue]],
) -> dict[str, object]:
    result = {}
    properties = cast(dict[str, dict[str, JsonValue]], schema["properties"])
    required = cast(list[str], schema["required"])
    for key, child in properties.items():
        if key not in required and key not in value:
            continue
        result[key] = _validate_node(value.get(key, UNDEFINED), child, [*path, key], issues)
    return result


def _validate_number(
    value: float, path: list[JsonValue], issues: list[dict[str, JsonValue]]
) -> None:
    if value < 0 or value > 1:
        small = value < 0
        issues.append(
            {
                "origin": "number",
                "code": "too_small" if small else "too_big",
                "minimum" if small else "maximum": 0 if small else 1,
                "inclusive": True,
                "path": path,
                "message": "Too small: expected number to be >=0"
                if small
                else "Too big: expected number to be <=1",
            }
        )


def build_extraction_system_prompt(max_entities: float, max_relations: float) -> str:
    return SYSTEM_PROMPT.replace("${maxEntities}", number_text(max_entities)).replace(
        "${maxRelations}", number_text(max_relations)
    )


SYSTEM_PROMPT = """你是知识图谱构建专家。请严格从文档片段中抽取知识实体和关系。

## 抽取规则
1. 只抽取文中明确提到的、有实际意义的实体，不要臆测
2. 不要抽取过于泛化的词（如「系统」「功能」「数据」「问题」）
3. 实体名使用文中原文；别名放入 aliases
4. 关系必须有文中依据（同句或相邻句），且 source/target 必须是已抽取实体的 name
5. 每个片段最多 ${maxEntities} 个实体、${maxRelations} 个关系
6. 无法归类时用实体类型 CONCEPT、关系类型 RELATED_TO

## 实体类型
- PERSON: 人物、角色（如 张三、审核员）
- ORGANIZATION: 组织、部门（如 研发中心、财务部）
- CONCEPT: 术语、概念（如 分布式事务、试用期）
- DOCUMENT: 文档、规范（如 《员工手册》）
- PROCESS: 流程、活动（如 入职流程、发布流程）
- PRODUCT: 产品、系统（如 知识库、CRM、Redis）
- LOCATION: 地点（如 北京、会议室 A）
- TIME: 时间、周期（如 2026-Q1、每周一）
- POLICY: 政策、制度条款
- RESOURCE: 文件、工具、设备（如 Docker、培训课件）

## 关系类型
- HAS_PART: 组成、包含
- BELONGS_TO: 归属
- RELATED_TO: 泛关联（兜底）
- DEFINES: 定义、解释
- REQUIRES: 前置条件、依赖
- USES: 使用
- RESPONSIBLE_FOR: 负责
- PARTICIPATES_IN: 参与
- LOCATED_IN: 位于
- OCCURS_AT: 发生于（时间）
- CAUSES: 导致、因果
- CONFLICTS_WITH: 冲突、例外

只返回 JSON，不要 markdown 或其它说明。关系对象的字段名是 relation（不要写成 type）。示例：
{"entities":[{"name":"财务部","type":"ORGANIZATION","description":"","aliases":[]}],"relations":[{"source":"财务部","target":"差旅报销","relation":"RESPONSIBLE_FOR","weight":0.8}]}"""
