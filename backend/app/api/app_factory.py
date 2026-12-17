"""Factory for building per-domain FastAPI sub-applications.

Every API domain (CA, STR, STA, ...) builds its sub-application the same way: metadata
from the domain registry, the shared custom OpenAPI generator and exception handlers, the
routers the domain exposes, and the OAuth 2.0 bearer-token security override. This single
factory captures that shared shape so each domain only supplies its registry entry and the
list of routers to mount.

FastAPI serves `/openapi.json` itself, injecting the mount prefix into `servers` at request
time, so no domain declares a route for it.
"""

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, FastAPI

from app.api.common.docs_pages import register_swagger_ui
from app.api.common.exception_handlers import register_exception_handlers
from app.api.common.openapi import create_custom_openapi
from app.api.common.security import (
    create_verify_bearer_token,
    get_oauth_schema,
)
from app.api.common.security import (
    verify_bearer_token as _default_verify,
)
from app.api.domain_registry import ApiDomain
from app.config import settings
from app.schemas.error import ErrorResponse

_UNAVAILABLE = "Service Unavailable - a dependency (database, authorization server, ...) is temporarily unavailable"


def common_responses(domain: ApiDomain) -> dict[int | str, dict[str, Any]]:
    """The 500 and 503 of every operation.

    Only a contract that declares `Retry-After` names it, see ApiDomain.declare_headers.
    """
    retry = ", retry after the `Retry-After` seconds" if domain.declare_headers else ""
    return {
        500: {
            "model": ErrorResponse,
            "description": "Internal Server Error - an unexpected issue occurred that prevented the request from being completed",
        },
        503: {"model": ErrorResponse, "description": _UNAVAILABLE + retry},
    }


def configure_error_format(app: FastAPI, domain: ApiDomain) -> None:
    """Register the error handlers, with the malware error type of the contract version."""
    app.state.malware_detected_type = domain.malware_detected_type
    register_exception_handlers(app)


def create_domain_app(
    domain: ApiDomain, routers: list[APIRouter]
) -> tuple[FastAPI, Callable[..., Any]]:
    app = FastAPI(
        title=domain.title,
        description=domain.description_with_status,
        version=settings.api_version,
        contact=settings.api_contact,
        root_path=domain.root_path,
        redirect_slashes=domain.redirect_slashes,
        docs_url=None,
        redoc_url=None,
        responses=common_responses(domain),
    )

    app.openapi = create_custom_openapi(app, domain)
    configure_error_format(app, domain)
    register_swagger_ui(app)

    for router in routers:
        app.include_router(router)

    oauth2_scheme = get_oauth_schema(auth_version=1)
    verify_bearer_token = create_verify_bearer_token(oauth2_scheme)
    app.dependency_overrides[_default_verify] = verify_bearer_token

    return app, verify_bearer_token
