"""Bearer header check, enforced before the request body is read."""

from collections.abc import Iterable

from fastapi import status
from fastapi.security.utils import get_authorization_scheme_param
from starlette.types import ASGIApp, Receive, Scope, Send

from app.schemas.error import ErrorDetail, ErrorResponse

# Public paths inside a protected root: the Swagger UI pages of each domain app.
PUBLIC_SUFFIXES = ("/docs", "/openapi.json")


class BearerRequiredMiddleware:
    """Reject a request to a protected path without a bearer header with 401.

    FastAPI parses the body before it resolves the auth dependencies, so without this an
    anonymous client gets its body parsed (and a 422 for invalid JSON). This checks only
    that the header is there; the token itself is verified by RequireRoles.
    """

    def __init__(
        self,
        app: ASGIApp,
        protected_roots: Iterable[str],
        protected_paths: Iterable[str] = (),
    ) -> None:
        self.app = app
        self.protected_roots = tuple(protected_roots)
        self.protected_paths = frozenset(protected_paths)

    def is_protected(self, path: str) -> bool:
        if path in self.protected_paths:
            return True
        for root in self.protected_roots:
            if path == root or path.startswith(f"{root}/"):
                # A trailing slash stays public, so the frozen v1 docs keep their redirect
                return path[len(root) :].rstrip("/") not in PUBLIC_SUFFIXES
        return False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or not self.is_protected(scope["path"])
            or _has_bearer(scope)
        ):
            await self.app(scope, receive, send)
            return

        await _reject(send)


def _has_bearer(scope: Scope) -> bool:
    """Same rule as OAuth2ClientCredentials: scheme "Bearer" (any case) and a token."""
    for name, value in scope["headers"]:
        if name == b"authorization":
            scheme, token = get_authorization_scheme_param(value.decode("latin-1"))
            return scheme.lower() == "bearer" and bool(token)
    return False


async def _reject(send: Send) -> None:
    # Same body and header as the 401 of OAuth2ClientCredentials plus the HTTPException handler.
    body = (
        ErrorResponse(
            detail=[ErrorDetail(msg="Not authenticated", type="authentication_error")]
        )
        .model_dump_json(exclude_none=True)
        .encode()
    )
    await send(
        {
            "type": "http.response.start",
            "status": status.HTTP_401_UNAUTHORIZED,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"www-authenticate", b"Bearer"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
