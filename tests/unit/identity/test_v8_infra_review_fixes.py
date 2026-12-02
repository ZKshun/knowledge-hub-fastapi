"""The three formally recaptured source observations closing two independent-review findings."""

import asyncio
import json
from email import policy
from email.parser import BytesParser
from pathlib import Path

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.integrations.mail.client import SmtpMailer
from knowledge_hub.integrations.mail.models import SmtpConfig
from knowledge_hub.integrations.redis.client import RedisClient
from knowledge_hub.integrations.redis.models import RedisConfig
from knowledge_hub.modules.identity.email import EmailService
from scripts.legacy_v8.infra_review_capture import ReadyEndpoint
from scripts.legacy_v8.smtp_sink import Sink

FIXTURE = Path(__file__).parents[2] / "fixtures/contracts/v8/infra/review-fixes"
ROWS = json.loads((FIXTURE / "capture/observed.json").read_bytes())["observations"]


@pytest.mark.parametrize("index,row", list(enumerate(ROWS[:2])), ids=[r["name"] for r in ROWS[:2]])
async def test_original_valid_unicode_recipient(
    index: int, row: dict[str, object], tmp_path: Path
) -> None:
    assert row["dtoValid"] is True and row["result"]["ok"] is True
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
    email = EmailService(mailer=mailer, public_url="http://localhost:3000")
    try:
        assert await email.send_activation_email(row["recipient"], "Synthetic", "123456") is None
        actual_events = [
            json.loads(line) for line in (tmp_path / "events.jsonl").read_bytes().splitlines()
        ]
        source_events = [
            json.loads(line) for line in (FIXTURE / "smtp/events.jsonl").read_bytes().splitlines()
        ]
        actual_commands = [
            (event["verb"], event["argument"])
            for event in actual_events
            if event["kind"] == "command"
        ]
        source_commands = [
            (event["verb"], event["argument"])
            for event in source_events
            if event["kind"] == "command" and event["connection"] == index + 1
        ]
        assert actual_commands == source_commands
        actual = BytesParser(policy=policy.default).parsebytes(
            (tmp_path / "message-0001.eml").read_bytes()
        )
        original = BytesParser(policy=policy.default).parsebytes(
            (FIXTURE / "smtp" / f"message-{index + 1:04d}.eml").read_bytes()
        )
        for field in ["From", "To", "Subject", "MIME-Version"]:
            assert str(actual[field]) == str(original[field])
        for part, source in zip(actual.iter_parts(), original.iter_parts(), strict=True):
            assert part.get_content_type() == source.get_content_type()
            assert part.get_content_charset() == source.get_content_charset()
            assert part["Content-Transfer-Encoding"] == source["Content-Transfer-Encoding"]
            assert part.get_payload(decode=True) == source.get_payload(decode=True)
    finally:
        await mailer.close()
        server.close()
        await server.wait_closed()


async def test_original_info_noperm_skips_ready_check(caplog: pytest.LogCaptureFixture) -> None:
    endpoint = ReadyEndpoint()
    server = await asyncio.start_server(endpoint.handle, "127.0.0.1", 0)
    client = RedisClient(
        RedisConfig(
            host="127.0.0.1",
            port=server.sockets[0].getsockname()[1],
            password=UNDEFINED,
            database=5,
        )
    )
    try:
        async with asyncio.timeout(3):
            assert await client.get("synthetic-key") == ROWS[2]["result"]["value"]
            await client.close()
        expected = json.loads((FIXTURE / "redis-endpoint.json").read_bytes())
        assert {"trace": endpoint.trace, "connections": endpoint.connections} == expected
        warning = (FIXTURE / "original.stderr").read_text(encoding="utf-8").strip()
        assert any(record.getMessage() == warning for record in caplog.records)
    finally:
        await client.close()
        server.close()
        await server.wait_closed()
