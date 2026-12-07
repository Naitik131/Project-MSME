"""Domain errors for the action & approval layer (mapped to HTTP in api/app.py)."""


class NotFoundError(LookupError):
    """Referenced record does not exist (HTTP 404)."""


class InvalidReferenceError(ValueError):
    """Input or cross-record reference is invalid (HTTP 422)."""


class ConflictError(RuntimeError):
    """Action not allowed in the record's current state (HTTP 409)."""


class PermissionDeniedError(PermissionError):
    """Integration permission/capability missing for the operation (HTTP 403)."""
