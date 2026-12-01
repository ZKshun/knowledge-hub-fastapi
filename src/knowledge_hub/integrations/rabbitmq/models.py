from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from knowledge_hub.modules.documents.models import JsonValue

type MessageHandler = Callable[[bytes], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class RabbitTopology:
    exchange: str
    queue: str
    routing_keys: tuple[str, ...]


class MessagePublisher(Protocol):
    async def publish(self, exchange: str, routing_key: str, payload: JsonValue) -> bool: ...


class HandlerRegistrar(Protocol):
    def register_handler(self, queue: str, handler: MessageHandler) -> None: ...
