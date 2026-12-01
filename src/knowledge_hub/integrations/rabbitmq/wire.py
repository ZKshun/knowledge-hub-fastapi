"""Keep SDK-only confirm bookkeeping out of the original AMQP properties."""

from aio_pika import Message
from pamqp.commands import Basic


class _OriginalProperties(Basic.Properties):
    def marshal(self) -> bytes:
        # aiormq 6.8.1 assigns message_id for internal confirm/return bookkeeping.
        # It must retain that ID internally, but the original service sends none.
        return Basic.Properties(
            content_type=self.content_type,
            headers=self.headers,
            delivery_mode=self.delivery_mode,
        ).marshal()


class OriginalJsonMessage(Message):
    @property
    def properties(self) -> Basic.Properties:
        # aio-pika's ordinary Message also adds priority=0. Only the original three
        # properties cross this boundary; mandatory=False means returns are unused.
        return _OriginalProperties(
            content_type=self.content_type,
            headers=dict(self.headers),
            delivery_mode=self.delivery_mode,
        )
