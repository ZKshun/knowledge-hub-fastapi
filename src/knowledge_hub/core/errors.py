class ApplicationError(Exception):
    """Application failures; transport adapters own status codes and response bodies."""


class IdGenerationError(ApplicationError):
    pass


class ClockRegression(IdGenerationError):
    pass


class InvalidClock(IdGenerationError):
    pass


class SequenceExhausted(IdGenerationError):
    pass


class TimestampOutOfRange(IdGenerationError):
    pass
