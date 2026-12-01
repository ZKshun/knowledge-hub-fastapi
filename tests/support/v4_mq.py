"""Tagged original values and local HTTP errors for v4 MQ replay."""

from knowledge_hub.core.json_values import UNDEFINED
from tests.support.v4_search_endpoint import SearchEndpoint, error_body


def untag(value):
    if isinstance(value, dict):
        if value == {"$js": "undefined"}:
            return UNDEFINED
        return {key: untag(item) for key, item in value.items()}
    return [untag(item) for item in value] if isinstance(value, list) else value


def tag(value):
    if value is UNDEFINED:
        return {"$js": "undefined"}
    if isinstance(value, list):
        return [tag(item) for item in value]
    return {key: tag(item) for key, item in value.items()} if isinstance(value, dict) else value


class BrokerSearchEndpoint(SearchEndpoint):
    def response(self, method, path):
        if path.startswith("/kh_chunk/"):
            return 500, error_body("synthetic", "vector delete failed")
        return super().response(method, path)
