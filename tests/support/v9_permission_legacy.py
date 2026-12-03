"""Explicit dependency for historical v7/v8 tests with their frozen pre-v9 shape."""


class HistoricalPermissionReader:
    async def get_user_permission_codes(self, raw_user_id: object) -> list[str]:
        return []


def historical_auth_shape(value):
    """Project only the newly added AuthUser field; never modify original goldens."""
    if isinstance(value, list):
        return [historical_auth_shape(item) for item in value]
    if isinstance(value, dict):
        if "userId" in value and "roles" in value and "username" in value:
            assert value.get("permissions") == []
            return {
                key: historical_auth_shape(item)
                for key, item in value.items()
                if key != "permissions"
            }
        return {key: historical_auth_shape(item) for key, item in value.items()}
    return value
