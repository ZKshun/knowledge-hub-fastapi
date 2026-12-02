from knowledge_hub.core.errors import ApplicationError


class IdentityNotFound(ApplicationError):
    pass


class IdentityUnauthorized(ApplicationError):
    pass


class IdentityForbidden(ApplicationError):
    pass


class IdentityConflict(ApplicationError):
    pass


class IdentityBadRequest(ApplicationError):
    pass
