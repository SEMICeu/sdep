"""Render an error as the response body, the same for every contract version.

Every version answers with ``ErrorResponse`` (``application/json``). RFC 9457 problem
details are a deliberate deviation, see docs/API_TECH.md "Error response body".
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import status
from fastapi.responses import JSONResponse

if TYPE_CHECKING:
    from fastapi import Request

    from app.schemas.error import ErrorResponse

# Seconds a client should wait before it retries a 503 (RFC 9110, section 10.2.3).
# Fixed, as SDEP cannot know when a dependency is back.
RETRY_AFTER_SECONDS = 30


def uses_malware_detected_type(request: Request) -> bool:
    """Whether the sub-application that serves this request names malware `malware_detected`."""
    # A request outside a sub-application (e.g. the root app) has no such setting
    app = request.scope.get("app")
    return bool(getattr(getattr(app, "state", None), "malware_detected_type", False))


def error_json_response(
    request: Request,
    status_code: int,
    error: ErrorResponse,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """The error response, with `Retry-After` on a 503."""
    headers = dict(headers or {})
    if status_code == status.HTTP_503_SERVICE_UNAVAILABLE:
        headers["Retry-After"] = str(RETRY_AFTER_SECONDS)
    return JSONResponse(
        status_code=status_code,
        content=error.model_dump(mode="json", exclude_none=True),
        headers=headers or None,
    )
