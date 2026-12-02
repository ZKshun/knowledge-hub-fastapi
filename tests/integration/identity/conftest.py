import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text

from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.postgres.database import PostgresDatabase

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures/contracts/v7/identity"


@pytest.fixture
async def identity_postgres():
    if os.environ.get("KH_RUN_STORAGE_DB_TESTS") != "1":
        pytest.skip("Requires isolated PostgreSQL and KH_RUN_STORAGE_DB_TESTS=1")
    database = os.environ.get("KH_TEST_IDENTITY_DB", "knowledge_hub_fastapi_test")
    assert database in {"knowledge_hub_fastapi_test", "knowledge_hub_legacy_v7_identity"}
    settings = Settings(
        _env_file=None,
        postgres_host="127.0.0.1",
        postgres_port=55432,
        postgres_user="kh_test",
        postgres_password="local-contract-only",
        postgres_db=database,
    )
    admin = PostgresDatabase(settings)
    schema = "kh_identity_" + uuid4().hex
    postgres = PostgresDatabase(settings, schema=schema)
    try:
        async with admin.engine.begin() as connection:
            assert await connection.scalar(text("SELECT current_database()")) == database
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        initialization = json.loads((FIXTURES / "initialization.json").read_text(encoding="utf-8"))
        async with postgres.engine.begin() as connection:
            # Use archived original DDL, not the new model, for store parity.
            for statement in initialization["statements"][:9]:
                await connection.execute(text(statement))
            # v8 adds this one column; v7's archived DDL/rows remain untouched.
            await connection.execute(
                text("ALTER TABLE kh_user ADD COLUMN email_verified SMALLINT NOT NULL DEFAULT 1")
            )
        yield postgres
    finally:
        await postgres.close()
        async with admin.engine.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        await admin.close()
