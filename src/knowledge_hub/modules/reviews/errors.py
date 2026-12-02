from knowledge_hub.core.errors import ApplicationError


class ReviewNotFound(ApplicationError):
    def __init__(self, review_id: str) -> None:
        super().__init__(f"Review {review_id} not found")


class ReviewNotAllowed(ApplicationError):
    pass
