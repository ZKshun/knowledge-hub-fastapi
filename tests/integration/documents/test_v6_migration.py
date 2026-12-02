import hashlib
import json
from pathlib import Path

import pytest
from sqlalchemy import inspect, text

from scripts.legacy_v6.schema_probe import COLUMNS, CONSTRAINTS, INDEXES
from tests.support.storage import Databases

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "tests/fixtures/contracts/v6"
ORIGINAL = json.loads((FIXTURES / "schema/original.json").read_text(encoding="utf-8"))


def test_original_review_schema_evidence_binding() -> None:
    assert ORIGINAL["sourceCommit"] == "95917a30f695cb8df97e1f7f0060aeba033b50ab"
    assert (
        ORIGINAL["sourceManifestSha256"]
        == hashlib.sha256((FIXTURES / "source-build-manifest.json").read_bytes()).hexdigest()
    )
    assert (
        ORIGINAL["recipeSha256"]
        == hashlib.sha256((ROOT / "scripts/legacy_v6/schema_probe.py").read_bytes()).hexdigest()
    )


async def test_review_migration_matches_original_schema(databases: Databases) -> None:
    await databases.migrate()
    async with databases.postgres.engine.connect() as connection:
        actual = {}
        for name, query in (
            ("columns", COLUMNS),
            ("indexes", INDEXES),
            ("constraints", CONSTRAINTS),
        ):
            # asyncpg exposes PostgreSQL's internal "char" as bytes; project the
            # constraint tag as text, as psycopg did in the original observation.
            query = query.replace("c.contype AS type", "c.contype::text AS type")
            result = await connection.execute(
                text(query.replace("%s", ":schema")), {"schema": databases.schema}
            )
            actual[name] = [dict(row) for row in result.mappings()]
        assert actual == ORIGINAL["observation"]


async def test_v5_upgrade_preserves_documents_and_review_allows_original_partial_states(
    databases: Databases,
) -> None:
    await databases.migrate("0001")
    async with databases.postgres.engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO kh_document(id,title,content_id) VALUES(6001,'synthetic','body-6001')"
            )
        )
    await databases.migrate()
    async with databases.postgres.engine.begin() as connection:
        assert (
            await connection.scalar(text("SELECT title FROM kh_document WHERE id=6001"))
            == "synthetic"
        )
        assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == "0002"
        # Missing document, duplicate pending and raw SMALLINT values are source-legal.
        await connection.execute(
            text(
                "INSERT INTO kh_document_review(id,document_id,before_status) VALUES(6101,99999,0),(6102,99999,1)"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO kh_document_review(id,document_id,before_status,review_result) VALUES(6103,99999,9,9)"
            )
        )
        assert await connection.scalar(text("SELECT count(*) FROM kh_document_review")) == 3
        row = (
            await connection.execute(
                text(
                    "SELECT reviewer_id,reviewer_name,review_comment,review_result,reviewed_at,created_at IS NOT NULL FROM kh_document_review WHERE id=6101"
                )
            )
        ).one()
        assert tuple(row) == (None, None, None, None, None, True)
    await databases.migrate("base")
    async with databases.postgres.engine.connect() as connection:
        assert not await connection.run_sync(
            lambda sync: inspect(sync).has_table("kh_document_review")
        )
    await databases.migrate()
    await databases.migrate()


async def test_unversioned_review_table_is_not_adopted(databases: Databases) -> None:
    async with databases.postgres.engine.begin() as connection:
        await connection.execute(text("CREATE TABLE kh_document_review (id bigint primary key)"))
        await connection.execute(text("INSERT INTO kh_document_review VALUES(6201)"))
    with pytest.raises(RuntimeError, match="unversioned"):
        await databases.migrate()
    async with databases.postgres.engine.connect() as connection:
        assert await connection.scalar(text("SELECT id FROM kh_document_review")) == 6201
        assert not await connection.run_sync(
            lambda sync: inspect(sync).has_table("alembic_version")
        )
