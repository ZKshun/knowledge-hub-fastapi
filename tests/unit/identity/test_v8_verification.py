"""Fixed original token/reset/mail observations, excluding controlled AuthService rows."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.integrations.mail.models import MailMessage
from knowledge_hub.modules.identity.email import EmailService
from knowledge_hub.modules.identity.email_activation import EmailActivationService
from knowledge_hub.modules.identity.password_reset import PasswordResetService

FIXTURE = Path(__file__).parents[2] / "fixtures/contracts/v8/auth-flow/controlled/observed.json"
ROWS = json.loads(FIXTURE.read_bytes())["observations"][:148]
TOKEN = "01" * 32
USER = "9007199254741038"


def decode(value: object) -> Any:
    if value == {"$js": "undefined"}:
        return UNDEFINED
    if isinstance(value, dict):
        return {key: decode(item) for key, item in value.items()}
    if isinstance(value, list):
        return [decode(item) for item in value]
    return value


def tag(value: object) -> object:
    if value is UNDEFINED:
        return {"$js": "undefined"}
    if isinstance(value, dict):
        return {key: tag(item) for key, item in value.items()}
    if isinstance(value, list):
        return [tag(item) for item in value]
    return value


async def outcome(call: Callable[[], Awaitable[object]], *, void: bool = False) -> object:
    try:
        result = await call()
        return {"ok": True, "value": tag(UNDEFINED if void and result is None else result)}
    except Exception as error:
        return {
            "ok": False,
            "error": {
                "name": "Error" if isinstance(error, RuntimeError) else type(error).__name__,
                "message": str(error),
                "properties": {},
                "status": {"$js": "undefined"},
            },
        }


class MemoryRedis:
    def __init__(self, initial: dict[str, object], fail_at: int = 0) -> None:
        self.data = initial.copy()
        self.fail_at = fail_at
        self.trace: list[list[object]] = []

    def before(self, method: str, *args: object) -> None:
        self.trace.append([method, *args])
        if len(self.trace) == self.fail_at:
            raise RuntimeError(f"synthetic redis command {self.fail_at}")

    async def get(self, key: object) -> str | None:
        self.before("get", key)
        return cast(str | None, self.data.get(cast(str, key)))

    async def set(self, key: object, value: object, ttl_seconds: object = UNDEFINED) -> None:
        self.before("set", key, value, ttl_seconds)
        self.data[cast(str, key)] = value

    async def delete(self, key: object) -> None:
        self.before("del", key)
        self.data.pop(cast(str, key), None)

    async def ttl(self, key: object) -> int:
        self.before("ttl", key)
        return 600 if key in self.data else -2

    async def close(self) -> None:
        raise AssertionError("Business service must not close a shared Redis resource")


@pytest.mark.parametrize("row", ROWS, ids=lambda row: row["name"])
async def test_fixed_original_verification(row: dict[str, Any]) -> None:
    row = decode(row)
    operation = row.get("operation", "verify")
    redis = MemoryRedis(row.get("before", {}), row.get("failAt", 0))
    if operation in {"createToken", "consumeToken", "deleteByToken"} or row["name"].startswith(
        "consume-wide-"
    ):
        service = EmailActivationService(redis=redis, entropy=lambda size: b"\x01" * size)
        methods = {
            "createToken": service.create_token,
            "consumeToken": service.consume_token,
            "deleteByToken": service.delete_by_token,
        }
        method = methods.get(operation, service.consume_token)
        value = row.get("value", USER if operation == "createToken" else TOKEN)
        actual = await outcome(lambda: method(value), void=operation == "deleteByToken")
    elif operation in {"sendActivationEmail", "sendResetCodeEmail"}:
        messages = []

        class Mailer:
            async def send(self, message: MailMessage) -> None:
                messages.append(asdict(message))

        public_url = row["publicUrl"]
        service = EmailService(
            mailer=Mailer(),
            public_url="http://localhost:3000" if public_url is UNDEFINED else public_url,
        )
        send = (
            service.send_activation_email
            if operation == "sendActivationEmail"
            else service.send_reset_code_email
        )
        actual = await outcome(
            lambda: send("recipient@synthetic.invalid", '<>&"用户名', "a&b?c"), void=True
        )
        assert messages == row["messages"]
        assert actual == tag(row["result"])
        return
    else:
        if "stored" in row and row["stored"] is not None:
            redis.data["password:reset:code:a@invalid"] = row["stored"]
        reset = PasswordResetService(redis=redis)
        email = row.get("email", "A@invalid")
        if operation == "set":
            call = lambda: reset.set(email, "123456")  # noqa: E731
        elif operation == "get":
            call = lambda: reset.get(email)  # noqa: E731
        elif operation == "getTtl":
            call = lambda: reset.get_ttl(email)  # noqa: E731
        elif operation == "delete":
            call = lambda: reset.delete(email)  # noqa: E731
        else:
            call = lambda: reset.verify(email, row.get("code", "123456"))  # noqa: E731
        actual = await outcome(call, void=operation in {"set", "delete"})
    assert actual == tag(row["result"])
    assert tag(redis.trace) == tag(row["trace"])
    if "after" in row:
        assert tag(redis.data) == tag(row["after"])
