"""Real SMTP conversations against the same loopback sink as the original SDK."""

import asyncio
import json
from email import policy
from email.parser import BytesParser
from pathlib import Path

import pytest

from knowledge_hub.integrations.mail.client import SmtpMailer
from knowledge_hub.integrations.mail.models import SmtpConfig
from knowledge_hub.modules.identity.email import EmailService
from scripts.legacy_v8.smtp_sink import Session, Sink

FIXTURE = Path(__file__).parents[2] / "fixtures/contracts/v8/infra/smtp"
ROWS = [
    (path.parent.name, row)
    for path in sorted(FIXTURE.glob("*/observed.json"))
    for row in json.loads(path.read_bytes())["observations"][:2]
]


@pytest.mark.parametrize("mode,row", ROWS, ids=[row["name"] for _, row in ROWS])
async def test_original_smtp_result(mode: str, row: dict[str, object], tmp_path: Path) -> None:
    sink = Sink(tmp_path, "accept" if mode == "bad-auth" else mode)
    server = await asyncio.start_server(sink.handle, "127.0.0.1", 0)
    mailer = SmtpMailer(
        SmtpConfig(
            host="127.0.0.1",
            port=float(server.sockets[0].getsockname()[1]),
            secure=False,
            username="kh-v8-synthetic",
            password="synthetic-wrong" if mode == "bad-auth" else "local-mail-contract-only",
            from_address="Knowledge Hub <noreply@synthetic.invalid>",
        )
    )
    service = EmailService(mailer=mailer, public_url="http://localhost:3000")
    method = (
        service.send_activation_email
        if row["method"] == "sendActivationEmail"
        else service.send_reset_code_email
    )
    try:
        expected = row["result"]
        if expected["ok"]:
            await method("recipient@synthetic.invalid", "Synthetic mail", "123456")
        else:
            with pytest.raises(Exception) as error:
                await method("recipient@synthetic.invalid", "Synthetic mail", "123456")
            assert error.value.name == expected["error"]["name"]
            assert str(error.value) == expected["error"]["message"]
            assert error.value.details == expected["error"]["properties"]
        # Each original send closes the non-pooled socket directly, without QUIT or RSET.
        await mailer.close()
        await asyncio.sleep(0)
        events = [json.loads(line) for line in (tmp_path / "events.jsonl").read_text().splitlines()]
        assert not any(event.get("verb") in {"QUIT", "RSET"} for event in events)
        if mode == "accept":
            actual = BytesParser(policy=policy.default).parsebytes(
                (tmp_path / "message-0001.eml").read_bytes()
            )
            original_path = (
                FIXTURE
                / "accept-endpoint"
                / (
                    "message-0001.eml"
                    if row["method"] == "sendActivationEmail"
                    else "message-0002.eml"
                )
            )
            original = BytesParser(policy=policy.default).parsebytes(original_path.read_bytes())
            for field in ["From", "To", "Subject", "MIME-Version"]:
                assert str(actual[field]) == str(original[field])
            assert actual.get_content_type() == original.get_content_type()
            for part, old in zip(actual.iter_parts(), original.iter_parts(), strict=True):
                assert part.get_content_type() == old.get_content_type()
                assert part.get_content_charset() == old.get_content_charset()
                assert part["Content-Transfer-Encoding"] == old["Content-Transfer-Encoding"]
                assert part.get_payload(decode=True) == old.get_payload(decode=True)
    finally:
        await mailer.close()
        server.close()
        await server.wait_closed()


async def test_smtp_cancellation_releases_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    received, disconnected = asyncio.Event(), asyncio.Event()

    async def held_data(session: Session) -> bool:
        await session.reply("354 end with dot")
        while line := await session.line():
            if line == b".\r\n":
                received.set()
                await session.reader.read()
                disconnected.set()
                break
        return False

    monkeypatch.setattr(Session, "data", held_data)
    sink = Sink(tmp_path, "accept")
    server = await asyncio.start_server(sink.handle, "127.0.0.1", 0)
    mailer = SmtpMailer(
        SmtpConfig(
            host="127.0.0.1",
            port=float(server.sockets[0].getsockname()[1]),
            secure=False,
            username="kh-v8-synthetic",
            password="local-mail-contract-only",
            from_address="Knowledge Hub <noreply@synthetic.invalid>",
        )
    )
    service = EmailService(mailer=mailer, public_url="http://localhost:3000")
    sending = asyncio.create_task(
        service.send_reset_code_email("recipient@synthetic.invalid", "Synthetic", "123456")
    )
    try:
        async with asyncio.timeout(5):
            await received.wait()
            sending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await sending
            await disconnected.wait()
        await mailer.close()
    finally:
        sending.cancel()
        await asyncio.gather(sending, return_exceptions=True)
        server.close()
        await server.wait_closed()
