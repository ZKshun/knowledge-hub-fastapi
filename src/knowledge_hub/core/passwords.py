"""bcryptjs input compatibility around pyca's bcrypt implementation."""

import asyncio
import hmac

import bcrypt

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.security import SecurityError
from knowledge_hub.core.text import content_length

_ALPHABET = "./ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"


def _type(value: object) -> str:
    if value is UNDEFINED:
        return "undefined"
    if isinstance(value, str):
        return "string"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int | float):
        return "number"
    return "object"


def _password_bytes(password: str) -> bytes:
    # bcryptjs has its own UTF-8 writer: unlike Buffer, lone surrogates survive.
    paired = password.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")
    return paired.encode("utf-8", "surrogatepass")[:72]


def _salt(encoded: str) -> bytes | None:
    if not encoded.startswith("$2"):
        raise SecurityError(f"Invalid salt version: {encoded[:2]}")
    offset = 3 if encoded[2] == "$" else 4
    if offset == 4 and (encoded[2] not in "aby" or encoded[3] != "$"):
        raise SecurityError(f"Invalid salt revision: {encoded[2:4]}")
    if encoded[offset + 2] > "$":
        raise SecurityError("Missing salt rounds")
    digits = encoded[offset : offset + 2]
    rounds = int(digits) if digits.isascii() and digits.isdigit() else None
    if rounds is not None and not 4 <= rounds <= 31:
        raise SecurityError(f"Illegal number of rounds (4-31): {rounds}")
    salt = encoded[offset + 3 : offset + 25]
    valid = next((i for i, char in enumerate(salt) if char not in _ALPHABET), len(salt))
    length = valid * 6 // 8
    if length != 16:
        raise SecurityError(f"Illegal salt length: {length} != 16")
    # Original re-encodes salt and cost before string comparison. These forms can
    # never equal the input (NaN cost, old 59-character version, noncanonical salt).
    if rounds is None or offset == 3 or encoded[offset + 2] != "$":
        return None
    if _ALPHABET.index(salt[-1]) & 15:
        return None
    return encoded[:29].encode("ascii")


class BcryptPasswordCodec:
    async def hash(self, password: str, rounds: int) -> str:
        if not isinstance(password, str):
            raise SecurityError(f"Illegal arguments: {_type(password)}, number")
        return await asyncio.to_thread(self._hash, password, rounds)

    @staticmethod
    def _hash(password: str, rounds: int) -> str:
        return bcrypt.hashpw(_password_bytes(password), bcrypt.gensalt(rounds=rounds)).decode(
            "ascii"
        )

    async def compare(self, password: str, encoded: str) -> bool:
        if not isinstance(password, str) or not isinstance(encoded, str):
            raise SecurityError(f"Illegal arguments: {_type(password)}, {_type(encoded)}")
        if content_length(encoded) != 60:
            return False
        salt = _salt(encoded)
        if salt is None:
            return False
        result = await asyncio.to_thread(bcrypt.hashpw, _password_bytes(password), salt)
        return hmac.compare_digest(result, encoded.encode("utf-8", "surrogatepass"))
