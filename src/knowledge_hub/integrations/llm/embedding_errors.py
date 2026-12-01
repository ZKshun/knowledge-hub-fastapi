"""Fixed LangChain/OpenAI error wrapping and retry classification."""

import json
import math
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

from knowledge_hub.core.json_errors import NodeJSONError, parse_json
from knowledge_hub.core.numbers import javascript_number
from knowledge_hub.core.text import javascript_trim

NO_RETRY = {400, 401, 402, 403, 404, 405, 406, 407, 409}
QUOTA = re.compile(
    r"insufficient[_ -]?quota|exceeded (?:your|the current|the available).+quota|"
    r"usage quota|quota (?:has been )?exhausted|billing|credit balance|out of credits|will reset at",
    re.IGNORECASE,
)
WAIT_MESSAGE = re.compile(
    r"(?:try again in|retry after)\s+(\d+(?:\.\d+)?)\s*"
    r"(milliseconds?|ms|seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h)\b",
    re.IGNORECASE,
)
NETWORK_TYPE_ERRORS = {
    "network error",
    "Failed to fetch",
    "NetworkError when attempting to fetch resource.",
    "The Internet connection appears to be offline.",
    "Network request failed",
    "fetch failed",
    "terminated",
    " A network error occurred.",
    "Network connection lost",
}


class EmbeddingError(Exception):
    def __init__(
        self,
        message: str,
        *,
        name: str = "Error",
        status: int | None = None,
        code: str | None = None,
        retry_after: str | None = None,
    ) -> None:
        super().__init__(message)
        self.name, self.status, self.code, self.retry_after = name, status, code, retry_after


def truthy(value: object) -> bool:
    if isinstance(value, (dict, list)):
        return True
    return False if isinstance(value, float) and math.isnan(value) else bool(value)


def error_response(response: httpx.Response) -> EmbeddingError:
    text = response.content.decode("utf-8-sig", errors="replace")
    try:
        value = parse_json(text)
    except NodeJSONError:
        value = None
    error = value.get("error") if isinstance(value, dict) else None
    message_value = error.get("message") if isinstance(error, dict) else None
    if truthy(message_value):
        message = (
            message_value
            if isinstance(message_value, str)
            else json.dumps(message_value, ensure_ascii=False, separators=(",", ":"))
        )
    elif truthy(error):
        message = json.dumps(error, ensure_ascii=False, separators=(",", ":"))
    else:
        message = text if not truthy(value) else ""
    message = (
        f"{response.status_code} {message}"
        if message
        else f"{response.status_code} status code (no body)"
    )
    code = error.get("code") if isinstance(error, dict) else None
    original = EmbeddingError(
        message,
        status=response.status_code,
        code=code if isinstance(code, str) else None,
        retry_after=response.headers.get("retry-after"),
    )
    if any(
        marker in message
        for marker in (
            "context_length_exceeded",
            "Input tokens exceed the configured limit",
            "exceeds the context window",
            "maximum context length",
        )
    ):
        wrapped = EmbeddingError(message, name="ContextOverflowError")
        wrapped.__cause__ = original
        return wrapped
    codes = {401: "MODEL_AUTHENTICATION", 404: "MODEL_NOT_FOUND", 429: "MODEL_RATE_LIMIT"}
    extra = (
        "INVALID_TOOL_RESULTS"
        if response.status_code == 400 and "tool_calls" in message
        else codes.get(response.status_code)
    )
    if extra:
        original.args = (
            message
            + "\n\nTroubleshooting URL: https://docs.langchain.com/oss/javascript/langchain/errors/"
            + extra
            + "/\n",
        )
    return original


def retry_after_ms(error: EmbeddingError) -> float | None:
    header = javascript_trim(error.retry_after or "")
    if header:
        number = javascript_number(header)
        if not math.isnan(number) and number >= 0:
            return number * 1000
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T.*)?", header):
                parsed = datetime.fromisoformat(header.replace("Z", "+00:00"))
            else:
                parsed = parsedate_to_datetime(header)
            if parsed.tzinfo is None:
                parsed = parsed.astimezone()
            parsed = parsed.replace(microsecond=parsed.microsecond // 1000 * 1000)
            return max(0.0, (parsed - datetime.now(UTC)).total_seconds() * 1000)
        except (TypeError, ValueError, OverflowError):
            pass
    match = WAIT_MESSAGE.search(str(error))
    if match:
        unit = match[2].lower()
        multiplier = 1000
        if unit == "ms" or unit.startswith("millisecond"):
            multiplier = 1
        elif unit == "m" or unit.startswith("min"):
            multiplier = 60000
        elif unit == "h" or unit.startswith(("hr", "hour")):
            multiplier = 3600000
        return float(match[1]) * multiplier
    return None


def retry_delay(error: EmbeddingError) -> float | None:
    if (
        error.status in NO_RETRY
        or error.name == "AbortError"
        or (
            error.name == "TypeError"
            and str(error) not in NETWORK_TYPE_ERRORS
            and not str(error).startswith("error sending request for url")
        )
        or str(error).startswith(("Cancel", "AbortError"))
        or error.code == "ECONNABORTED"
    ):
        raise error
    if error.code == "insufficient_quota":
        error.name = "InsufficientQuotaError"
        raise error
    if error.status != 429:
        return None
    if QUOTA.search(str(error)):
        error.name = "RateLimitQuotaExhaustedError"
        raise error
    delay = retry_after_ms(error)
    if delay is None or delay > 60000:
        error.name = "RateLimitCapacityError"
        raise error
    return delay
