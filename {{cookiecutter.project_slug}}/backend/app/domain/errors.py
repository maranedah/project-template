"""Domain errors shared by every layer. Adapters translate library exceptions into these,
so no httpx/sqlalchemy/smtplib exception crosses a port. The API maps them to HTTP
status codes in app.infrastructure.api.app."""

from __future__ import annotations


class DomainError(Exception):
    """Base class. `code` is a stable machine-readable id the frontend can switch on."""

    code = "domain_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code


class NotFoundError(DomainError):
    code = "not_found"


class ConflictError(DomainError):
    code = "conflict"


class AuthenticationError(DomainError):
    code = "not_authenticated"


class PermissionDeniedError(DomainError):
    code = "permission_denied"


class ConnectorError(DomainError):
    """An external service failed (network, 5xx, bad payload). Message names the service."""

    code = "connector_error"
