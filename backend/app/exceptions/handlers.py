"""Global exception handlers for consistent error responses."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import HTTPException, Request, status
from fastapi.responses import JSONResponse

from app.exceptions.rendering import error_json_response, uses_malware_detected_type
from app.schemas.error import ErrorDetail, ErrorResponse

if TYPE_CHECKING:
    from fastapi.exceptions import RequestValidationError
    from pydantic import ValidationError as PydanticValidationError
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.exc import OperationalError as SQLAlchemyOperationalError

    from app.exceptions.auth import (
        AuthenticationError,
        AuthorizationError,
        InvalidTokenError,
    )
    from app.exceptions.business import (
        ApplicationValidationError,
        FieldValidationError,
        MalwareDetectedError,
        ResourceNotFoundError,
    )
    from app.exceptions.infrastructure import (
        AuthorizationServerOperationalError,
        DatabaseOperationalError,
        MalwareScannerOperationalError,
    )


def _get_logger():
    """Lazy import logger to avoid circular dependencies."""
    import logging

    return logging.getLogger(__name__)


async def validation_exception_handler(
    request: Request, exc: RequestValidationError | PydanticValidationError
) -> JSONResponse:
    """Handle Pydantic validation errors.

    Returns 400 Bad Request for GET requests (query parameter validation),
    Returns 422 Unprocessable Entity for other methods (request body validation).
    """
    logger = _get_logger()
    logger.warning("Validation error on %s: %s", request.url.path, exc)

    # Standard error response
    details = []
    for error in exc.errors():
        if error["type"] == "json_invalid":
            loc = None
            msg = "Request body contains invalid JSON syntax"
        else:
            raw_loc = error.get("loc")
            loc = list(raw_loc) if raw_loc else None
            msg = error["msg"]
        details.append(
            ErrorDetail(
                msg=msg,
                type=error["type"],
                loc=loc,
            )
        )

    # Use 400 for GET requests (query param validation), 422 for others (body validation)
    status_code = (
        status.HTTP_400_BAD_REQUEST
        if request.method == "GET"
        else status.HTTP_422_UNPROCESSABLE_CONTENT
    )

    error_response = ErrorResponse(
        detail=details,
    )

    return error_json_response(request, status_code, error_response)


async def business_logic_exception_handler(
    request: Request, exc: ApplicationValidationError
) -> JSONResponse:
    """Handle business logic errors."""
    logger = _get_logger()
    logger.warning("Business logic error on %s: %s", request.url.path, exc)

    # Import here to avoid circular dependency
    from app.exceptions.business import DuplicateResourceError

    # Use 409 Conflict for duplicate resources, 422 for other business errors
    if isinstance(exc, DuplicateResourceError):
        error_type = "duplicate_error"
        status_code = status.HTTP_409_CONFLICT
    else:
        error_type = "business_logic_error"
        status_code = status.HTTP_422_UNPROCESSABLE_CONTENT

    error_response = ErrorResponse(
        detail=[ErrorDetail(msg=str(exc), type=error_type, loc=exc.loc)],
    )

    return error_json_response(request, status_code, error_response)


async def field_validation_exception_handler(
    request: Request, exc: FieldValidationError
) -> JSONResponse:
    """Handle a field check that runs after parsing, like a Pydantic field error."""
    logger = _get_logger()
    logger.warning("Field validation error on %s: %s", request.url.path, exc)

    error_response = ErrorResponse(
        detail=[ErrorDetail(msg=str(exc), type="validation_error", loc=exc.loc)],
    )
    return error_json_response(request, exc.status_code, error_response)


async def authentication_exception_handler(
    request: Request, exc: AuthenticationError | InvalidTokenError
) -> JSONResponse:
    """Handle authentication errors."""
    logger = _get_logger()
    logger.warning("Authentication error on %s: %s", request.url.path, exc)

    error_response = ErrorResponse(
        detail=[
            ErrorDetail(
                msg="Token is invalid or expired",
                type="authentication_error",
            )
        ],
    )

    return error_json_response(
        request,
        status.HTTP_401_UNAUTHORIZED,
        error_response,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def authorization_exception_handler(
    request: Request, exc: AuthorizationError
) -> JSONResponse:
    """Handle authorization errors."""
    logger = _get_logger()
    logger.warning("Authorization error on %s: %s", request.url.path, exc)

    error_response = ErrorResponse(
        detail=[ErrorDetail(msg=str(exc), type="authorization_error")],
    )

    return error_json_response(request, status.HTTP_403_FORBIDDEN, error_response)


async def resource_not_found_exception_handler(
    request: Request, exc: ResourceNotFoundError
) -> JSONResponse:
    """Handle resource not found errors."""
    logger = _get_logger()
    logger.warning("Resource not found error on %s: %s", request.url.path, exc)

    error_response = ErrorResponse(
        detail=[ErrorDetail(msg=str(exc), type="not_found_error")],
    )

    return error_json_response(request, status.HTTP_404_NOT_FOUND, error_response)


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Handle HTTP exceptions with proper formatting."""
    logger = _get_logger()

    # Determine the error type based on status code
    if exc.status_code == status.HTTP_401_UNAUTHORIZED:
        error_type = "authentication_error"
    elif exc.status_code == status.HTTP_403_FORBIDDEN:
        error_type = "authorization_error"
    elif exc.status_code == status.HTTP_404_NOT_FOUND:
        error_type = "not_found_error"
    elif exc.status_code == status.HTTP_409_CONFLICT:
        error_type = "duplicate_error"
    elif 400 <= exc.status_code < 500:
        error_type = "validation_error"
    else:
        error_type = "server_error"

    logger.warning(
        "HTTP exception on %s: %s (status: %s)",
        request.url.path,
        exc.detail,
        exc.status_code,
    )

    error_response = ErrorResponse(
        detail=[ErrorDetail(msg=str(exc.detail), type=error_type)],
    )

    # Keep the headers of the exception, e.g. Allow on a 405
    headers = dict(getattr(exc, "headers", None) or {})
    # Include WWW-Authenticate header for 401 errors
    if exc.status_code == status.HTTP_401_UNAUTHORIZED:
        headers["WWW-Authenticate"] = "Bearer"

    return error_json_response(
        request, exc.status_code, error_response, headers=headers
    )


async def database_unavailable_exception_handler(
    request: Request, exc: DatabaseOperationalError | SQLAlchemyOperationalError
) -> JSONResponse:
    """Handle database operational errors (DB connection failures) as 503."""
    logger = _get_logger()
    logger.error("Database unavailable on %s: %s", request.url.path, exc)

    error_response = ErrorResponse(
        detail=[
            ErrorDetail(
                msg="Database is temporarily unavailable", type="service_unavailable"
            )
        ],
    )
    return error_json_response(
        request, status.HTTP_503_SERVICE_UNAVAILABLE, error_response
    )


async def authorization_server_unavailable_exception_handler(
    request: Request, exc: AuthorizationServerOperationalError
) -> JSONResponse:
    """Handle authorization server (Keycloak) unavailability as 503."""
    logger = _get_logger()
    logger.error("Authorization server unavailable on %s: %s", request.url.path, exc)

    error_response = ErrorResponse(
        detail=[
            ErrorDetail(
                msg="Authorization server is temporarily unavailable",
                type="service_unavailable",
            )
        ],
    )
    return error_json_response(
        request, status.HTTP_503_SERVICE_UNAVAILABLE, error_response
    )


async def malware_scanner_unavailable_exception_handler(
    request: Request, exc: MalwareScannerOperationalError
) -> JSONResponse:
    """Handle a malware scan that could not complete (ClamAV down) as 503."""
    logger = _get_logger()
    logger.error("Malware scanner unavailable on %s: %s", request.url.path, exc)

    error_response = ErrorResponse(
        detail=[
            ErrorDetail(
                msg="Malware scanner is temporarily unavailable",
                type="service_unavailable",
            )
        ],
    )
    return error_json_response(
        request, status.HTTP_503_SERVICE_UNAVAILABLE, error_response
    )


async def malware_detected_exception_handler(
    request: Request, exc: MalwareDetectedError
) -> JSONResponse:
    """Handle malware found in an upload as 400.

    The v2 contracts name it `malware_detected`, so a client can tell it apart from
    other invalid input. v1 keeps `validation_error`, a new type there would break
    clients that match on it (see "Classes of change" in docs/API_TECH.md).
    """
    logger = _get_logger()
    logger.warning("Malware detected on %s: %s", request.url.path, exc)

    error_type = (
        "malware_detected"
        if uses_malware_detected_type(request)
        else "validation_error"
    )
    error_response = ErrorResponse(
        detail=[ErrorDetail(msg=str(exc), type=error_type)],
    )
    return error_json_response(request, status.HTTP_400_BAD_REQUEST, error_response)


# PostgreSQL SQLSTATE for unique_violation; SQLite has no SQLSTATE, only the message.
_UNIQUE_VIOLATION_SQLSTATE = "23505"


def is_unique_violation(exc: IntegrityError) -> bool:
    """Whether an IntegrityError is a unique violation (PostgreSQL or SQLite)."""
    orig = exc.orig
    return getattr(orig, "sqlstate", None) == _UNIQUE_VIOLATION_SQLSTATE or str(
        orig
    ).startswith("UNIQUE constraint failed")


async def integrity_exception_handler(
    request: Request, exc: IntegrityError
) -> JSONResponse:
    """Handle a unique violation as 409, any other integrity error as 500.

    The application checks for existing rows first, so a unique violation means
    a concurrent request wrote the same current row (or owner) first. A retry
    then sees that row and versions it.
    """
    if not is_unique_violation(exc):
        return await general_exception_handler(request, exc)

    logger = _get_logger()
    logger.warning("Concurrent write on %s: %s", request.url.path, exc.orig)

    error_response = ErrorResponse(
        detail=[
            ErrorDetail(
                msg="A concurrent request wrote the same record, retry the request",
                type="conflict_error",
            )
        ],
    )
    return error_json_response(request, status.HTTP_409_CONFLICT, error_response)


async def general_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Handle general exceptions.

    This is the catch-all handler that prevents stack traces from leaking to clients.
    The full exception details are logged server-side for debugging.
    """
    logger = _get_logger()

    # Log full stack trace server-side for debugging
    logger.error("Unhandled exception on %s: %s", request.url.path, exc, exc_info=True)

    # Return clean error to client (NO stack trace!)
    error_response = ErrorResponse(
        detail=[
            ErrorDetail(
                msg="An internal server error occurred",
                type="internal_error",
            )
        ],
    )

    return error_json_response(
        request, status.HTTP_500_INTERNAL_SERVER_ERROR, error_response
    )
