"""Effective SMTP options and the original business message fields."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True, kw_only=True)
class SmtpConfig:
    host: object
    port: float
    secure: bool
    username: object
    password: object
    from_address: object


@dataclass(frozen=True, slots=True, kw_only=True)
class MailMessage:
    to: object
    subject: str
    text: str
    html: str


class Mailer(Protocol):
    async def send(self, message: MailMessage) -> None: ...
