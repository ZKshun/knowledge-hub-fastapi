"""Explicit unused verification dependencies for historical pre-email scenarios."""

from collections.abc import Callable
from typing import TypedDict

import pytest

from knowledge_hub.modules.identity.verification_ports import (
    ActivationTokens,
    IdentityEmail,
    ResetCodes,
)


class UnexpectedVerificationIO:
    async def create_token(self, user_id: object) -> str:
        pytest.fail("Historical scenario unexpectedly requested an activation token")

    async def consume_token(self, token: object) -> str | None:
        pytest.fail("Historical scenario unexpectedly consumed an activation token")

    async def delete_by_token(self, token: object) -> None:
        pytest.fail("Historical scenario unexpectedly deleted an activation token")

    async def send_activation_email(self, email: object, username: object, token: object) -> None:
        pytest.fail("Historical scenario unexpectedly sent activation mail")

    async def send_reset_code_email(self, email: object, username: object, code: object) -> None:
        pytest.fail("Historical scenario unexpectedly sent reset mail")

    async def set(self, email: object, code: object) -> None:
        pytest.fail("Historical scenario unexpectedly stored reset code")

    async def get(self, email: object) -> str | None:
        pytest.fail("Historical scenario unexpectedly read reset code")

    async def get_ttl(self, email: object) -> int:
        pytest.fail("Historical scenario unexpectedly read reset TTL")

    async def verify(self, email: object, code: object) -> bool:
        pytest.fail("Historical scenario unexpectedly verified reset code")

    async def delete(self, email: object) -> None:
        pytest.fail("Historical scenario unexpectedly deleted reset code")


class VerificationArguments(TypedDict):
    email: IdentityEmail
    activation: ActivationTokens
    reset_codes: ResetCodes
    require_email_verification: bool
    random: Callable[[], float]


def unused_verification_arguments() -> VerificationArguments:
    ports = UnexpectedVerificationIO()
    return {
        "email": ports,
        "activation": ports,
        "reset_codes": ports,
        "require_email_verification": False,
        "random": lambda: 0.5,
    }
