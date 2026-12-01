"""Node 6.2 auto-commit completion and PackStream JS-number compatibility."""

from typing import cast

from neo4j import AsyncDriver, AsyncGraphDatabase, AsyncSession
from neo4j.exceptions import ServiceUnavailable

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.integrations.neo4j.uri import driver_uri


def bolt_value(value: object) -> object:
    # Node encodes every JS number as FLOAT, even integer-valued ones.
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, list):
        return [None if item is UNDEFINED else bolt_value(item) for item in value]
    if isinstance(value, dict):
        return {key: bolt_value(item) for key, item in value.items() if item is not UNDEFINED}
    return value


class GraphSession:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def run(self, query: str, parameters: dict[str, object] | None = None) -> None:
        encoded = cast(dict[str, object], bolt_value(parameters or {}))
        try:
            result = await self._session.run(query, encoded)
            # Node await Result includes records and summary; Python run stops at RUN.
            await result.consume()
        except ServiceUnavailable as error:
            cause = error.__cause__
            # Fixed Python6.2 recv(0) -> OSError('No data') -> read-defunct error.
            # Node6.2's socket 'end' event has the shorter source-visible message.
            if (
                type(error) is ServiceUnavailable
                and type(cause) is OSError
                and cause.args == ("No data",)
                and error.message.startswith("Failed to read from defunct connection ")
            ):
                raise ServiceUnavailable("Connection was closed by server") from error
            raise

    async def close(self) -> None:
        await self._session.close()


class GraphDriver:
    def __init__(self, driver: AsyncDriver) -> None:
        self._driver = driver

    async def verify_connectivity(self) -> None:
        await self._driver.verify_connectivity()

    def session(self) -> GraphSession:
        return GraphSession(self._driver.session())

    async def close(self) -> None:
        await self._driver.close()


def create_driver(uri: str, user: str, password: str) -> GraphDriver:
    # Both 6.2 defaults: WRITE/home DB/no shared bookmarks; one idempotent RUN retry.
    return GraphDriver(AsyncGraphDatabase.driver(driver_uri(uri), auth=(user, password)))
