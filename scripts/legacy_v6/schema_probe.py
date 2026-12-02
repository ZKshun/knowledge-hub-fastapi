"""Read the isolated fixed-v6 PostgreSQL schema without touching business rows."""

import hashlib
import json
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
COLUMNS = """
SELECT ordinal_position, column_name, data_type, is_nullable, column_default
FROM information_schema.columns
WHERE table_schema = %s AND table_name = 'kh_document_review'
ORDER BY ordinal_position
"""
INDEXES = """
SELECT c.relname AS name, i.indisunique AS unique, pg_get_expr(i.indpred, i.indrelid) AS predicate,
       ARRAY(SELECT a.attname FROM unnest(i.indkey) WITH ORDINALITY AS k(num, position)
             JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = k.num
             ORDER BY k.position) AS columns
FROM pg_index i JOIN pg_class t ON t.oid = i.indrelid
JOIN pg_namespace n ON n.oid = t.relnamespace JOIN pg_class c ON c.oid = i.indexrelid
WHERE n.nspname = %s AND t.relname = 'kh_document_review' ORDER BY c.relname
"""
CONSTRAINTS = """
SELECT c.contype AS type, pg_get_constraintdef(c.oid) AS definition
FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid
JOIN pg_namespace n ON n.oid = t.relnamespace
WHERE n.nspname = %s AND t.relname = 'kh_document_review' ORDER BY c.contype, definition
"""


def main() -> None:
    manifest = ROOT / ".local/v6-source-build-manifest.json"
    recipe = Path(__file__)
    with psycopg.connect(
        host="127.0.0.1",
        port=55432,
        user="kh_test",
        password="local-contract-only",
        dbname="knowledge_hub_legacy_v6",
        row_factory=dict_row,
    ) as connection:
        observation = {
            name: connection.execute(query, ("public",)).fetchall()
            for name, query in (
                ("columns", COLUMNS),
                ("indexes", INDEXES),
                ("constraints", CONSTRAINTS),
            )
        }
    if len(observation["columns"]) != 9:
        raise ValueError("Unexpected source review schema")
    result = {
        "sourceCommit": json.loads(manifest.read_text(encoding="utf-8"))["source_commit"],
        "sourceManifestSha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "recipeSha256": hashlib.sha256(recipe.read_bytes()).hexdigest(),
        "observation": observation,
    }
    target = ROOT / "tests/fixtures/contracts/v6/schema/original.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Read {len(observation['columns'])} columns and {len(observation['indexes'])} indexes")


if __name__ == "__main__":
    main()
