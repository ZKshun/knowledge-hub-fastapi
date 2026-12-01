"""The pure helper move preserves v1 exports and its original algorithm AST."""

import ast
import hashlib
from pathlib import Path

from knowledge_hub.app import json_errors as legacy
from knowledge_hub.core import json_errors as shared


def test_original_json_helper_ast_is_unchanged_and_exports_keep_identity() -> None:
    tree = ast.parse(Path(shared.__file__).read_text(encoding="utf-8"))
    old_nodes = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "NodeJSONError":
            break
        old_nodes.append(node)
    original = ast.Module(body=old_nodes, type_ignores=[])
    assert hashlib.sha256(ast.dump(original, include_attributes=False).encode()).hexdigest() == (
        "51ed7ee4fd41069c5f8ab4da25202acfdbf847e1b075bbb759587e1ab5e3b4e3"
    )
    for name in (
        "NonFiniteJSON",
        "lexical_error",
        "position_error",
        "syntax_error",
        "unexpected_token",
        "validate_json",
    ):
        assert getattr(legacy, name) is getattr(shared, name)
    assert shared.parse_json('"scalar"') == "scalar"
    assert legacy.validate_json('"scalar"') is not None
