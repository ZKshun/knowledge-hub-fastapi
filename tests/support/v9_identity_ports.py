"""Explicit permission reads for historical document/resource tests with fake identities.

These tests exercise their original document or resource behavior. Real v9
permission ordering, implicit ADMIN codes and failures use the v9 domain/HTTP R.
"""


class HistoricalPermissionStore:
    async def direct_permission_codes(self, raw_user_id):
        return []

    async def role_permission_codes(self, raw_user_id):
        return []

    async def enabled_role_codes(self, raw_user_id):
        return []
