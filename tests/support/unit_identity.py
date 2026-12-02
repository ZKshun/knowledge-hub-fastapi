"""Explicit identity context for resource-boundary unit tests, using the real guards."""

from datetime import UTC, datetime

from knowledge_hub.modules.identity.models import UserRecord

USER_ID = "7001"


class UnitIdentityStore:
    async def find_user_by_id(self, raw_id):
        assert raw_id == USER_ID
        return UserRecord(
            id=USER_ID,
            username="synthetic-lifecycle-user",
            password="unused-by-these-authenticated-resource-tests",
            status=1,
            created_at=datetime(2024, 1, 1, tzinfo=UTC),
            updated_at=datetime(2024, 1, 1, tzinfo=UTC),
        )

    async def role_codes(self, user_id):
        assert user_id == USER_ID
        return ["ROLE_REVIEWER"]


def authorization(app):
    token = app.state.identity_services.tokens.sign(
        {"sub": USER_ID, "type": "access"}, expires_in="2h"
    )
    return {"authorization": "Bearer " + token}
