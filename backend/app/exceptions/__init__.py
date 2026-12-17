"""Custom exceptions for the SDEP application."""

from .auth import AuthenticationError, AuthorizationError, InvalidTokenError
from .base import SDEPError
from .business import (
    ApplicationValidationError,
    DuplicateResourceError,
    FieldValidationError,
    InvalidOperationError,
    MalwareDetectedError,
    ResourceNotFoundError,
)
from .infrastructure import (
    AuthorizationServerOperationalError,
    DatabaseOperationalError,
    MalwareScannerOperationalError,
)

__all__ = [
    "ApplicationValidationError",
    "AuthenticationError",
    "AuthorizationError",
    "AuthorizationServerOperationalError",
    "DatabaseOperationalError",
    "DuplicateResourceError",
    "FieldValidationError",
    "InvalidOperationError",
    "InvalidTokenError",
    "MalwareDetectedError",
    "MalwareScannerOperationalError",
    "ResourceNotFoundError",
    "SDEPError",
]
