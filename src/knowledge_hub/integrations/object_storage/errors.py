from knowledge_hub.core.errors import ApplicationError


class ObjectStorageError(ApplicationError):
    """Storage failure with the original service message for the upload adapter."""


class ObjectStorageUnavailable(ObjectStorageError):
    def __init__(self) -> None:
        super().__init__("RustFS 未启用或未配置，无法上传文件")
