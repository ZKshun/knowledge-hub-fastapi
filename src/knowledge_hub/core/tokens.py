"""jsonwebtoken/JWS wire semantics using PyJWT's public cryptographic algorithms."""

import base64
import hmac
import math
import re
from datetime import UTC, datetime
from typing import cast

from jwt import get_algorithm_by_name

from knowledge_hub.core.clock import Clock
from knowledge_hub.core.js_values import js_property
from knowledge_hub.core.json_errors import NodeJSONError, parse_json
from knowledge_hub.core.json_values import UNDEFINED, JsonValue, decode_json, encode_json
from knowledge_hub.core.security import SecurityError, js_truthy
from knowledge_hub.core.text import content_length
from knowledge_hub.core.token_keys import signing_secret, verification_key

_JWS = re.compile(r"[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]*")
_SPAN = re.compile(
    r"(-?(?:[0-9]+)?\.?[0-9]+) *(milliseconds?|msecs?|ms|seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h|days?|d|weeks?|w|years?|yrs?|y)?",
    re.IGNORECASE | re.ASCII,
)
_EXPIRY_ERROR = '"expiresIn" should be a number of seconds or string representing a timespan'
_SPAN_UNITS = {
    **dict.fromkeys(("milliseconds", "millisecond", "msecs", "msec", "ms"), 1),
    **dict.fromkeys(("seconds", "second", "secs", "sec", "s"), 1000),
    **dict.fromkeys(("minutes", "minute", "mins", "min", "m"), 60000),
    **dict.fromkeys(("hours", "hour", "hrs", "hr", "h"), 3600000),
    **dict.fromkeys(("days", "day", "d"), 86400000),
    **dict.fromkeys(("weeks", "week", "w"), 604800000),
    **dict.fromkeys(("years", "year", "yrs", "yr", "y"), 31557600000),
}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    # Buffer.from tolerates a final incomplete sextet. The JWS alphabet check is
    # performed first; HMAC additionally compares the original signature string.
    if len(value) % 4 == 1:
        value = value[:-1]
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _json(data: bytes) -> object:
    try:
        return decode_json(data)
    except ValueError:
        try:
            parse_json(data.decode("utf-8", "replace"))
        except NodeJSONError as error:
            raise SecurityError(str(error), name="SyntaxError") from None
        raise


def _decode(token: str) -> tuple[object, object]:
    if _JWS.fullmatch(token) is None:
        raise SecurityError("invalid token", name="JsonWebTokenError")
    header_part, payload_part, _ = token.split(".")
    try:
        header = _json(_unb64(header_part).decode("latin1").encode("utf-8"))
    except SecurityError:
        header = None
    if not js_truthy(header):
        raise SecurityError("invalid token", name="JsonWebTokenError")
    raw = _unb64(payload_part)
    payload: object = (
        _json(raw) if js_property(header, "typ") == "JWT" else raw.decode("utf-8", "replace")
    )
    if isinstance(payload, str):
        try:
            parsed = _json(payload.encode("utf-8", "surrogatepass"))
            if isinstance(parsed, dict | list):
                payload = parsed
        except SecurityError:
            pass
    return header, payload


def _number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _expiry(value: object, timestamp: float) -> float:
    if _number(value):
        seconds = float(cast(int | float, value))
        if math.isfinite(seconds) and seconds.is_integer():
            return timestamp + seconds
    if not isinstance(value, str) or not value:
        raise SecurityError(_EXPIRY_ERROR)
    match = _SPAN.fullmatch(value) if content_length(value) <= 100 else None
    if match is None:
        raise SecurityError(_EXPIRY_ERROR + ' eg: "1d", "20h", 60')
    duration = float(match[1]) * _SPAN_UNITS[(match[2] or "ms").lower()]
    return float(math.floor(timestamp + duration / 1000))


def _sign_payload(
    payload: dict[str, object], expires_in: object, now: float
) -> dict[str, JsonValue]:
    for claim in ("iat", "nbf", "exp"):
        if claim in payload and not _number(payload[claim]):
            raise SecurityError(f'"{claim}" should be a number of seconds')
    if "exp" in payload and expires_in is not UNDEFINED:
        raise SecurityError(
            'Bad "options.expiresIn" option the payload already has an "exp" property.'
        )
    copy = {key: cast(JsonValue, value) for key, value in payload.items() if value is not UNDEFINED}
    timestamp = payload.get("iat", now)
    timestamp = float(cast(int | float, timestamp)) if js_truthy(timestamp) else now
    copy["iat"] = timestamp
    if expires_in is not UNDEFINED:
        copy["exp"] = _expiry(expires_in, timestamp)
    return copy


def _claims(payload: object, now: float) -> None:
    for claim in ("nbf", "exp"):
        value = js_property(payload, claim)
        if value is UNDEFINED:
            continue
        if not _number(value):
            raise SecurityError(f"invalid {claim} value", name="JsonWebTokenError")
        seconds = float(cast(int | float, value))
        if claim == "nbf" and seconds > now:
            raise SecurityError(
                "jwt not active",
                name="NotBeforeError",
                details={"date": datetime.fromtimestamp(seconds, UTC)},
            )
        if claim == "exp" and now >= seconds:
            raise SecurityError(
                "jwt expired",
                name="TokenExpiredError",
                details={"expiredAt": datetime.fromtimestamp(seconds, UTC)},
            )


def _signature_bytes(signature: str, algorithm: str) -> bytes:
    raw = _unb64(signature)
    sizes = {"ES256": 64, "ES384": 96, "ES512": 132}
    expected = sizes.get(algorithm)
    if expected is not None and len(raw) != expected:
        raise SecurityError(
            f'"{algorithm}" signatures must be "{expected}" bytes, saw "{len(raw)}"',
            name="TypeError",
        )
    return raw


class JsonWebTokenCodec:
    def __init__(self, *, secret: object, clock: Clock) -> None:
        self.secret = secret
        self.clock = clock

    def sign(self, payload: dict[str, object], *, expires_in: object) -> str:
        if not js_truthy(self.secret):
            raise SecurityError("secretOrPrivateKey must have a value")
        key = signing_secret(self.secret)
        value = _sign_payload(payload, expires_in, math.floor(self.clock.now().timestamp()))
        secured = _b64(encode_json({"alg": "HS256", "typ": "JWT"})) + "." + _b64(encode_json(value))
        signature = get_algorithm_by_name("HS256").sign(secured.encode("ascii"), key)
        return secured + "." + _b64(signature)

    def verify(self, token: object) -> object:
        if not js_truthy(token):
            raise SecurityError("jwt must be provided", name="JsonWebTokenError")
        if not isinstance(token, str):
            raise SecurityError("jwt must be a string", name="JsonWebTokenError")
        if len(token.split(".")) != 3:
            raise SecurityError("jwt malformed", name="JsonWebTokenError")
        header, payload = _decode(token)
        self._verify_signature(token, header)
        _claims(payload, math.floor(self.clock.now().timestamp()))
        return payload

    def _verify_signature(self, token: str, header: object) -> None:
        secured, signature = token.rsplit(".", 1)
        if not signature:
            message = (
                "jwt signature is required"
                if js_truthy(self.secret)
                else 'please specify "none" in "algorithms" to verify unsigned tokens'
            )
            raise SecurityError(message, name="JsonWebTokenError")
        if not js_truthy(self.secret):
            raise SecurityError("secret or public key must be provided", name="JsonWebTokenError")
        key = verification_key(self.secret)
        name = key.validate(js_property(header, "alg"))
        algorithm = get_algorithm_by_name(name)
        if name.startswith("HS"):
            expected = _b64(algorithm.sign(secured.encode("ascii"), key.value))
            valid = hmac.compare_digest(expected, signature)
        else:
            valid = algorithm.verify(
                secured.encode("ascii"), key.value, _signature_bytes(signature, name)
            )
        if not valid:
            raise SecurityError("invalid signature", name="JsonWebTokenError")
