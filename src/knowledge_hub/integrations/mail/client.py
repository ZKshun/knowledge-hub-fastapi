"""Nodemailer-compatible non-pooled SMTP boundary using aiosmtplib's protocol."""

import asyncio
import base64
import quopri
import secrets
import socket
from datetime import UTC, datetime
from email.utils import format_datetime, formataddr, getaddresses

from aiosmtplib import SMTP
from aiosmtplib.errors import (
    SMTPAuthenticationError,
    SMTPConnectError,
    SMTPDataError,
    SMTPReadTimeoutError,
    SMTPRecipientRefused,
    SMTPResponseException,
    SMTPSenderRefused,
    SMTPServerDisconnected,
)
from aiosmtplib.protocol import SMTPProtocol
from aiosmtplib.response import SMTPResponse

from knowledge_hub.core.js_values import js_string
from knowledge_hub.core.security import js_truthy
from knowledge_hub.core.text import node_utf8_string
from knowledge_hub.integrations.mail.models import MailMessage, SmtpConfig


class MailError(Exception):
    def __init__(self, message: str, **details: object) -> None:
        super().__init__(message)
        self.name = "Error"
        self.details = details


class _SourceSMTP(SMTP):
    async def _create_connection(self, timeout: float | None) -> SMTPResponse:  # noqa: ASYNC109
        # aiosmtplib normally shares one timeout between connect and greeting. Source uses 120/30s.
        if self.loop is None:
            raise RuntimeError("No event loop set")
        assert self.hostname is not None and self.port is not None
        protocol = SMTPProtocol(loop=self.loop, connection_lost_callback=self._on_connection_lost)
        context = await self._get_tls_context() if self.use_tls else None
        connect = self.loop.create_connection(
            lambda: protocol,
            host=self.hostname,
            port=self.port,
            ssl=context,
            server_hostname=self.hostname if context else None,
            ssl_handshake_timeout=120 if context else None,
        )
        try:
            transport, _ = await asyncio.wait_for(connect, timeout=120)
        except TimeoutError as error:
            raise MailError("Connection timeout", code="ETIMEDOUT", command="CONN") from error
        except OSError as error:
            raise SMTPConnectError(str(error)) from error
        self.protocol, self.transport = protocol, transport
        try:
            response = await protocol.read_response(timeout=30)
        except SMTPReadTimeoutError as error:
            raise MailError("Greeting never received", code="ETIMEDOUT", command="CONN") from error
        if response.code != 220:
            raise SMTPResponseException(response.code, response.message)
        self._reset_server_state()
        return response


def _addresses(value: object) -> tuple[str, list[str]]:
    values = value if isinstance(value, list) else [value]
    text = ", ".join(js_string(item) for item in values if js_truthy(item))
    parsed = [(name, _mailbox(address)) for name, address in getaddresses([text]) if address]
    header = ", ".join(
        f"{formataddr((name, '')).removesuffix(' <>')} <{address}>" if name else address
        for name, address in parsed
    )
    return header, [address for _, address in parsed]


def _mailbox(address: str) -> str:
    user, separator, domain = address.rpartition("@")
    if not separator:
        return address
    # Fixed mime-node._normalizeAddress preserves UTF8 local parts; ASCII locals use IDN ASCII.
    normalized = domain.lower().translate(str.maketrans("\u3002\uff0e\uff61", "..."))
    try:
        if user.isascii():
            normalized = ".".join(
                label if label.isascii() else "xn--" + label.encode("punycode").decode("ascii")
                for label in normalized.split(".")
            )
        else:
            normalized = ".".join(
                label[4:].encode("ascii").decode("punycode") if label.startswith("xn--") else label
                for label in normalized.split(".")
            )
    except UnicodeError:
        normalized = domain
    return f"{user}@{normalized}"


def _encoded_header(value: str) -> str:
    if value.isascii():
        return value.replace("\r", " ").replace("\n", " ")
    encoded = base64.b64encode(node_utf8_string(value).encode()).decode("ascii")
    return f"=?UTF-8?B?{encoded}?="


def _part(kind: str, value: str) -> bytes:
    data = node_utf8_string(value).replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    latin = sum("A" <= char <= "Z" or "a" <= char <= "z" for char in value)
    non_latin = sum(
        (2 if ord(char) > 0xFFFF else 1)
        for char in value
        if ord(char) >= 0x80 or ord(char) <= 8 or 11 <= ord(char) <= 12 or 14 <= ord(char) <= 31
    )
    if non_latin < latin:
        encoding = "quoted-printable"
        encoded = quopri.encodestring(data, quotetabs=False).replace(b"\n", b"\r\n")
    else:
        encoding = "base64"
        content = base64.b64encode(data.replace(b"\n", b"\r\n"))
        encoded = b"\r\n".join(content[index : index + 76] for index in range(0, len(content), 76))
    return (
        f"Content-Type: text/{kind}; charset=utf-8\r\nContent-Transfer-Encoding: {encoding}\r\n\r\n"
    ).encode("ascii") + encoded


def _message(message: MailMessage, from_text: str, to_text: str, domain: str) -> bytes:
    boundary = f"--_NmP-{secrets.token_hex(8)}-Part_1"
    random_id = secrets.token_hex(16)
    identifier = "-".join(
        [random_id[:8], random_id[8:12], random_id[12:16], random_id[16:20], random_id[20:]]
    )
    headers = (
        f"From: {from_text}\r\n"
        f"To: {to_text}\r\n"
        f"Subject: {_encoded_header(message.subject)}\r\n"
        f"Message-ID: <{identifier}@{domain}>\r\n"
        f"Date: {format_datetime(datetime.now(UTC))}\r\n"
        "MIME-Version: 1.0\r\n"
        f'Content-Type: multipart/alternative;\r\n boundary="{boundary}"\r\n\r\n'
    ).encode()
    delimiter = b"--" + boundary.encode("ascii")
    return (
        headers
        + delimiter
        + b"\r\n"
        + _part("plain", message.text)
        + b"\r\n"
        + delimiter
        + b"\r\n"
        + _part("html", message.html)
        + b"\r\n"
        + delimiter
        + b"--\r\n"
    )


def _response_error(
    error: SMTPResponseException, prefix: str, code: str, command: str
) -> MailError:
    response = f"{error.code} {error.message}"
    return MailError(
        f"{prefix}: {response}",
        code=code,
        response=response,
        responseCode=error.code,
        command=command,
    )


class SmtpMailer:
    def __init__(self, config: SmtpConfig) -> None:
        self.config = config

    async def _authenticate(self, smtp: SMTP) -> None:
        if not js_truthy(self.config.username):
            return
        username, password = js_string(self.config.username), js_string(self.config.password)
        try:
            # Nodemailer chooses one supported method; aiosmtplib.login would retry other methods.
            if "plain" in smtp.supported_auth_methods:
                await smtp.auth_plain(username, password)
            else:
                await smtp.auth_login(username, password)
        except SMTPAuthenticationError as error:
            command = "AUTH PLAIN" if "plain" in smtp.supported_auth_methods else "AUTH LOGIN"
            raise _response_error(error, "Invalid login", "EAUTH", command) from error

    async def _envelope(self, smtp: SMTP, sender: str, recipients: list[str], raw: bytes) -> None:
        options = (
            ["SMTPUTF8"]
            if any(not address.isascii() for address in [sender, *recipients])
            and smtp.supports_extension("smtputf8")
            else []
        )
        try:
            await smtp.mail(sender, options=options, encoding="utf-8")
        except SMTPSenderRefused as error:
            raise _response_error(error, "Mail command failed", "EENVELOPE", "MAIL FROM") from error
        rejected = []
        for address in recipients:
            try:
                await smtp.rcpt(address, encoding="utf-8")
            except SMTPRecipientRefused as error:
                rejected.append((address, error))
        if rejected and len(rejected) == len(recipients):
            last_error = rejected[-1][1]
            failure = _response_error(
                last_error, "Can't send mail - all recipients were rejected", "EENVELOPE", "RCPT TO"
            )
            failure.details.update(
                rejected=[address for address, _ in rejected],
                rejectedErrors=[
                    {
                        "code": "EENVELOPE",
                        "response": f"{item.code} {item.message}",
                        "responseCode": item.code,
                        "command": "RCPT TO",
                        "recipient": address,
                    }
                    for address, item in rejected
                ],
            )
            raise failure
        try:
            await smtp.data(raw)
        except SMTPDataError as error:
            raise _response_error(error, "Message failed", "EMESSAGE", "DATA") from error

    async def send(self, message: MailMessage) -> None:
        host = js_string(self.config.host) if js_truthy(self.config.host) else "localhost"
        port = (
            int(self.config.port)
            if js_truthy(self.config.port)
            else (465 if self.config.secure else 587)
        )
        hostname = socket.gethostname()
        smtp = _SourceSMTP(
            hostname=host,
            port=port,
            use_tls=self.config.secure,
            timeout=600,
            local_hostname=hostname if "." in hostname else "[127.0.0.1]",
        )
        from_text, senders = _addresses(self.config.from_address)
        to_text, recipients = _addresses(message.to)
        sender = senders[0] if senders else ""
        raw = _message(message, from_text, to_text, sender.partition("@")[2] or "localhost")
        try:
            await smtp.connect()
            await smtp._ehlo_or_helo_if_needed()
            await self._authenticate(smtp)
            await self._envelope(smtp, sender, recipients, raw)
        except SMTPServerDisconnected as error:
            raise MailError(
                "Connection closed unexpectedly", code="ECONNECTION", command="CONN"
            ) from error
        except SMTPReadTimeoutError as error:
            raise MailError("Timeout", code="ETIMEDOUT", command="CONN") from error
        finally:
            # Source non-pooled transport closes after sending; no QUIT or automatic RSET on failure.
            smtp.close()

    async def close(self) -> None:
        # Original non-pooled SMTPTransport.close emits close; no pooled socket/OAuth resource here.
        return
