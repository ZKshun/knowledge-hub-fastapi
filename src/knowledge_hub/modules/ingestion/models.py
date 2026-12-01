from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class UploadedDocument:
    file_name: str
    data: bytes
    content_type: str


class ObjectStorage(Protocol):
    def is_enabled(self) -> bool: ...

    async def upload_bytes(
        self,
        data: bytes,
        *,
        file_name: str,
        content_type: str,
        prefix: str = "documents",
    ) -> str: ...
