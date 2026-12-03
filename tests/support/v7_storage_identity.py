"""Explicit real seed/JWT context for historical storage tests; no guard override."""

from contextlib import asynccontextmanager

import httpx
from sqlalchemy import text

from knowledge_hub.app.identity import build_identity_services
from knowledge_hub.core.config import Settings
from knowledge_hub.modules.identity.router import router as identity_router
from tests.support.v8_identity_ports import UnexpectedVerificationIO

REVIEWER_ID = "1000000000000000002"


def configure_storage_identity(app, documents, ids, clock):
    verification = UnexpectedVerificationIO()
    app.state.identity_services = build_identity_services(
        documents=documents,
        store=None,
        permission_store=None,
        config=Settings(_env_file=None),
        ids=ids,
        clock=clock,
        email=verification,
        activation=verification,
        reset_codes=verification,
    )
    app.include_router(identity_router)


async def login_seed_reviewer(client, storage):
    # These rows are original seeds in the explicit 0003 migration, not an
    # invented authenticated user injected into request state or a guard stub.
    async with storage.postgres.engine.connect() as connection:
        rows = (
            (
                await connection.execute(
                    text(
                        "SELECT u.id,u.username,u.status,u.deleted,r.role_code,r.status AS role_status "
                        "FROM kh_user u JOIN kh_user_role ur ON ur.user_id=u.id "
                        "JOIN kh_role r ON r.id=ur.role_id WHERE u.id=1000000000000000002"
                    )
                )
            )
            .mappings()
            .all()
        )
    assert [dict(row) for row in rows] == [
        {
            "id": int(REVIEWER_ID),
            "username": "reviewer",
            "status": 1,
            "deleted": False,
            "role_code": "ROLE_REVIEWER",
            "role_status": 1,
        }
    ]
    response = await client.post("/auth/login", json={"username": "reviewer", "password": "123456"})
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["userInfo"]["userId"] == REVIEWER_ID
    assert body["userInfo"]["roles"] == ["ROLE_REVIEWER"]
    assert isinstance(body["accessToken"], str) and body["accessToken"].count(".") == 2
    client.headers["authorization"] = "Bearer " + body["accessToken"]
    return body


@asynccontextmanager
async def authenticated_storage_client(
    app, storage, *, base_url="http://python.test", raise_app_exceptions=True
):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions),
        base_url=base_url,
        trust_env=False,
    ) as client:
        await login_seed_reviewer(client, storage)
        yield client


def publication_after_identity_prefix(trace):
    """Validate the exact guard SQL prefix before projecting old business trace."""
    assert len(trace) >= 5
    user, roles, direct, via_role, permission_roles = trace[:5]
    assert user[0] == roles[0] == direct[0] == via_role[0] == permission_roles[0] == "sql"
    user_sql, roles_sql = user[1], roles[1]
    assert user_sql.startswith("SELECT kh_user.id, kh_user.username, kh_user.password,")
    assert "LEFT OUTER JOIN kh_user ON kh_user.id = identity_parameter.id_0" in user_sql
    assert "kh_user.deleted IS false" in user_sql
    assert "LIMIT" in user_sql
    assert roles_sql.startswith("SELECT kh_role.role_code, identity_parameter.user_id")
    assert "kh_user_role JOIN kh_role ON kh_role.id = kh_user_role.role_id" in roles_sql
    assert "kh_user_role.user_id = identity_parameter.user_id" in roles_sql
    assert "kh_role.status =" in roles_sql
    assert tuple(user[2]) == (REVIEWER_ID, 1)
    assert tuple(roles[2]) == (REVIEWER_ID, 1)
    direct_sql, via_role_sql, permission_roles_sql = direct[1], via_role[1], permission_roles[1]
    assert direct_sql.startswith("SELECT kh_permission.permission_code, permission_parameter.id")
    assert (
        "kh_user_permission JOIN kh_permission ON kh_permission.id = kh_user_permission.permission_id"
        in direct_sql
    )
    assert "kh_user_permission.user_id = permission_parameter.id" in direct_sql
    assert via_role_sql.startswith(
        "SELECT DISTINCT kh_permission.permission_code, permission_parameter.id"
    )
    assert (
        "kh_user_role JOIN kh_role_permission ON kh_role_permission.role_id = kh_user_role.role_id"
        in via_role_sql
    )
    assert (
        "JOIN kh_permission ON kh_permission.id = kh_role_permission.permission_id" in via_role_sql
    )
    assert "kh_user_role.user_id = permission_parameter.id" in via_role_sql
    assert "JOIN kh_role ON" not in via_role_sql and "kh_role.status" not in via_role_sql
    for permission_sql in (direct_sql, via_role_sql):
        assert "kh_permission.status =" in permission_sql
        assert "kh_permission.deleted IS false" in permission_sql
    assert permission_roles_sql.startswith("SELECT kh_role.role_code, permission_parameter.id")
    assert "kh_user_role JOIN kh_role ON kh_role.id = kh_user_role.role_id" in permission_roles_sql
    assert "kh_user_role.user_id = permission_parameter.id" in permission_roles_sql
    assert "kh_role.status =" in permission_roles_sql
    for permission_read in (direct, via_role, permission_roles):
        assert tuple(permission_read[2]) == (REVIEWER_ID, 1)
        assert "ORDER BY" not in permission_read[1]
    # No general SELECT filter: every remaining statement and event still enters
    # the original complete publication ordering oracle.
    return [
        item[1].split(None, 1)[0].lower() if isinstance(item, tuple) else item for item in trace[5:]
    ]
