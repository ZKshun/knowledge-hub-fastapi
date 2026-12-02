"""Explicit seed identity for historical contracts; real JWT and route guards still run."""

from datetime import UTC, datetime

from knowledge_hub.modules.identity.models import UserRecord

ADMIN_ID = "1000000000000000001"


class ContractIdentityStore:
    """Only the DB read port used by already-authenticated in-memory document tests."""

    async def find_user_by_id(self, raw_id):
        assert raw_id == ADMIN_ID
        return UserRecord(
            id=ADMIN_ID,
            username="admin",
            password="unused-by-authenticated-contracts",
            real_name="系统管理员",
            email="admin@company.com",
            status=1,
            created_at=datetime(2024, 1, 1, tzinfo=UTC),
            updated_at=datetime(2024, 1, 1, tzinfo=UTC),
        )

    async def role_codes(self, raw_id):
        assert raw_id == ADMIN_ID
        return ["ROLE_ADMIN", "ROLE_REVIEWER"]


def authenticated_headers(app):
    token = app.state.identity_services.tokens.sign(
        {"sub": ADMIN_ID, "type": "access"}, expires_in="2h"
    )
    return {"authorization": "Bearer " + token}


def creation_actor_fields(original):
    """Two nullish create inputs; updateBy follows createBy in original v7 and HTTP R."""
    current = dict(original)
    for name in ("authorId", "createBy", "updateBy", "author_id", "create_by", "update_by"):
        if name in current and current[name] is None:
            current[name] = ADMIN_ID
    return current
