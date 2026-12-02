"""Identity ports and original authentication configuration semantics."""

import math
import re
from typing import Protocol

from knowledge_hub.core.js_values import js_string
from knowledge_hub.core.json_values import UNDEFINED


class PasswordCodec(Protocol):
    async def hash(self, password: str, rounds: int) -> str: ...

    async def compare(self, password: str, encoded: str) -> bool: ...


class JwtCodec(Protocol):
    def sign(self, payload: dict[str, object], *, expires_in: object) -> str: ...

    def verify(self, token: object) -> object: ...


class SecurityError(Exception):
    """A fixed SDK diagnostic; application callers decide its HTTP visibility."""

    def __init__(
        self, message: str, *, name: str = "Error", details: dict[str, object] | None = None
    ) -> None:
        super().__init__(message)
        self.name = name
        self.details = details or {}


def js_truthy(value: object) -> bool:
    if value is None or value is UNDEFINED or value is False:
        return False
    if isinstance(value, str):
        return bool(value)
    if isinstance(value, int | float):
        return value != 0 and not math.isnan(value)
    return True


def access_expires_seconds(value: object) -> float:
    match = re.fullmatch(r"([0-9]+)([smhd])", js_string(value))
    if match is None:
        return 7200
    return float(match[1]) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[match[2]]


def validate_strategy_secret(value: object) -> None:
    if not js_truthy(value):
        raise SecurityError("JwtStrategy requires a secret or key", name="TypeError")
