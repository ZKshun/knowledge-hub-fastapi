from knowledge_hub.core.errors import ApplicationError


class UploadError(ApplicationError):
    def __init__(self, message: str, status_code: int = 400) -> None:
        self.status_code = status_code
        super().__init__(message)
