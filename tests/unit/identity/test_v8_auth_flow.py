"""Original AuthService stage traces, including cleanup failures that replace mail errors."""

import json
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

from knowledge_hub.modules.identity.models import RegisterCommand
from knowledge_hub.modules.identity.service import AuthService

SOURCE = (
    Path(__file__).resolve().parents[2] / "fixtures/contracts/v8/auth-flow/controlled/observed.json"
)
# Source controller-only fields are stripped before this domain RegisterCommand boundary.
OPERATIONS = {"register", "verifyEmail", "sendResetCode", "resetPasswordByEmail"}
CASES = [
    row
    for row in json.loads(SOURCE.read_text(encoding="utf-8"))["observations"]
    if row.get("operation") in OPERATIONS
]
USER = "9007199254741038"
TOKEN = "01" * 32


@pytest.mark.parametrize("case", CASES, ids=lambda row: row["name"])
async def test_original_auth_stage_order_and_errors(case):
    trace = []
    failure, operation = case["failure"], case["operation"]

    async def invoke(stage, *args, value=None):
        trace.append([stage, *args])
        if (
            failure == stage
            or (failure == "cleanup-activation" and stage == "mail-activation")
            or (failure == "delete-code" and operation == "sendResetCode" and stage == "mail-reset")
        ):
            raise RuntimeError("synthetic " + stage)
        return value

    async def register(command, *, require_email_verification):
        dto = {
            "username": command.username,
            "email": command.email,
            "password": command.password,
            "requireEmailVerification": require_email_verification,
        }
        return await invoke(
            "user-register",
            dto,
            value=SimpleNamespace(user_id=USER, email_verification_required=True),
        )

    users = SimpleNamespace(
        register=register,
        activate_email=lambda value: invoke("activate-user", value, value="synthetic activated"),
        find_by_email=lambda value: invoke(
            "find-email", value, value=SimpleNamespace(username="synthetic-user")
        ),
        reset_password_by_email=lambda *args: invoke("save-password", *args),
    )
    activation = SimpleNamespace(
        create_token=lambda value: invoke("create-token", value, value=TOKEN),
        consume_token=lambda value: invoke("consume-token", value, value=USER),
        delete_by_token=lambda value: invoke("cleanup-activation", value),
    )
    email = SimpleNamespace(
        send_activation_email=lambda *args: invoke("mail-activation", *args),
        send_reset_code_email=lambda *args: invoke("mail-reset", *args),
    )
    reset = SimpleNamespace(
        get_ttl=lambda value: invoke("ttl", value, value=case["ttl"]),
        set=lambda *args: invoke("set-code", *args),
        verify=lambda *args: invoke("verify-code", *args, value=True),
        delete=lambda value: invoke("delete-code", value),
    )
    service = AuthService(
        users=users,
        tokens=object(),
        access_expires="2h",
        refresh_expires="7d",
        email=email,
        activation=activation,
        reset_codes=reset,
        require_email_verification=True,
        random=lambda: 0,
    )
    arg = case["argument"]
    try:
        result = await call_operation(service, operation, arg)
    except Exception as error:
        assert case["result"]["ok"] is False
        assert str(error) == case["result"]["error"]["message"]
        if case["result"]["error"].get("status") == 400:
            assert type(error).__name__ == "IdentityBadRequest"
    else:
        assert case["result"]["ok"] is True
        actual = asdict(result)
        actual = {
            {"user_id": "userId", "email_verification_required": "emailVerificationRequired"}.get(
                key, key
            ): value
            for key, value in actual.items()
        }
        assert actual == case["result"]["value"]
    expected = json.loads(json.dumps(case["trace"]))
    for entry in expected:
        if entry[0] == "user-register":
            # These extra fields are in the collector's shared direct DTO, but never read by UserService.
            entry[1].pop("code", None)
            entry[1].pop("newPassword", None)
    assert trace == expected


async def call_operation(service, operation, arg):
    if operation == "register":
        return await service.register(
            RegisterCommand(username=arg["username"], password=arg["password"], email=arg["email"])
        )
    if operation == "verifyEmail":
        return await service.verify_email(arg)
    if operation == "sendResetCode":
        return await service.send_reset_code(arg["email"])
    return await service.reset_password_by_email(arg["email"], arg["code"], arg["newPassword"])
