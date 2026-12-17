"""Auth domain v1 sub-application."""

from fastapi import FastAPI

from app.api.app_factory import common_responses, configure_error_format
from app.api.common.docs_pages import register_swagger_ui
from app.api.common.openapi import create_custom_openapi
from app.api.common.routers import auth
from app.api.common.security import create_verify_bearer_token, get_oauth_schema
from app.api.domain_registry import AUTH_V1
from app.config import settings

app_auth_v1 = FastAPI(
    title=AUTH_V1.title,
    description=AUTH_V1.description_with_status,
    version=settings.api_version,
    contact=settings.api_contact,
    root_path=AUTH_V1.root_path,
    redirect_slashes=AUTH_V1.redirect_slashes,
    docs_url=None,
    redoc_url=None,
    responses=common_responses(AUTH_V1),
)

app_auth_v1.openapi = create_custom_openapi(app_auth_v1, AUTH_V1)
configure_error_format(app_auth_v1, AUTH_V1)
register_swagger_ui(app_auth_v1)

app_auth_v1.include_router(auth.router)

oauth2_scheme = get_oauth_schema(auth_version=1)
verify_bearer_token = create_verify_bearer_token(oauth2_scheme)


__all__ = ["app_auth_v1", "verify_bearer_token"]
