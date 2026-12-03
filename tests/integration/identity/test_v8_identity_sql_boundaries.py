"""Repository call parity also retains SQL count/order, including lazy COUNT and empty save."""

import re

import pytest
from sqlalchemy import event

from knowledge_hub.modules.identity.role_service import RoleService
from knowledge_hub.modules.identity.store import PostgresIdentityStore
from knowledge_hub.modules.identity.user_service import UserService
from tests.integration.identity.test_v8_identity_storage import invoke
from tests.integration.identity.test_v8_identity_storage import v8_postgres as v8_postgres
from tests.support.v8_identity import OBSERVED, Replay, seed, value, wrap_store
from tests.support.v9_permission_legacy import HistoricalPermissionReader

NAMES = {
    "v8-page-default",
    "v8-page-first",
    "v8-page-past",
    "v8-page-status-null",
    "v8-page-join-page",
    "v8-update-empty",
    "v8-update-null",
    "v8-role-update-empty",
    "v8-role-update-concurrent-description",
    "v8-stats-count-then-change",
    "v8-role-delete-unbound",
    "v8-replace-roles-second-save-failure",
}


def shape(sql):
    sql = sql.replace('"', "").lower()
    if sql.startswith(("start transaction", "commit", "rollback")):
        return None
    operation = re.search(r"\b(insert into|update|delete from)\s+(kh_\w+)", sql)
    if operation:
        return operation.group(1), operation.group(2)
    table = re.search(r"\b(from|join)\s+\(?\s*(kh_\w+)", sql)
    assert table is not None, sql
    projection = "sum" if "sum(" in sql else "count" if "count(" in sql else "rows"
    return "select-" + projection, table.group(2)


@pytest.mark.parametrize(
    "record", [r for r in OBSERVED if r["name"] in NAMES], ids=lambda r: r["name"]
)
async def test_original_sql_boundaries(record, v8_postgres):
    await seed(v8_postgres, record)
    replay = Replay(record)
    recipe = value(record["input"])
    store = PostgresIdentityStore(v8_postgres)
    wrap_store(store, replay, recipe, v8_postgres)
    users = UserService(
        permissions=HistoricalPermissionReader(),
        store=store,
        passwords=replay,
        ids=replay,
        clock=replay,
    )
    roles = RoleService(store=store, ids=replay)
    statements = []

    def capture(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(v8_postgres.engine.sync_engine, "before_cursor_execute", capture)
    try:
        if record["outcome"]["ok"]:
            await invoke(users, roles, None, recipe, record, v8_postgres)
        else:
            with pytest.raises(Exception) as caught:
                await invoke(users, roles, None, recipe, record, v8_postgres)
            assert str(caught.value) == record["outcome"]["error"]["message"]
        await replay.drain()
    finally:
        event.remove(v8_postgres.engine.sync_engine, "before_cursor_execute", capture)
    expected = [shape(t["query"]) for t in record["trace"] if t["kind"] == "sql"]
    assert [shape(s) for s in statements] == [s for s in expected if s is not None]
    if recipe["op"] == "pageUsers" and statements:
        assert "ORDER BY kh_user.created_at DESC" in statements[0]
        assert "ORDER BY kh_user.created_at DESC," not in statements[0]
