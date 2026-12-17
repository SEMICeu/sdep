"""Version-independent API endpoints."""

import json
from copy import deepcopy
from html import escape
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response

from app.api.common.docs_pages import STATIC_PATH, swagger_ui_page
from app.api.common.exception_handlers import register_exception_handlers
from app.api.common.openapi import create_custom_openapi
from app.api.common.routers import health, ping
from app.api.common.security import (
    create_verify_bearer_token,
    get_oauth_schema,
)
from app.api.common.security import (
    verify_bearer_token as _default_verify,
)
from app.api.domain_registry import (
    API_GROUPS,
    API_SCOPES,
    OAS_VERSION,
    served_api_domains,
)
from app.config import settings

# Create version-independent sub-application
app_common = FastAPI(
    title="Short Term Rental (STR) - Single Digital Entry Point (SDEP) - Common",
    description="Version-independent endpoints for health monitoring and basic operations.",
    version=settings.api_version,
    contact=settings.api_contact,
    root_path="/api",
    redirect_slashes=False,
    docs_url=None,
    redoc_url=None,
)

app_common.openapi = create_custom_openapi(app_common)

# Register exception handlers for consistent error responses
register_exception_handlers(app_common)

app_common.include_router(health.router)
app_common.include_router(ping.router)

# Same bearer-token override the versioned domains use, so the docs pages offer Authorize.
_oauth2_scheme = get_oauth_schema(auth_version=1)
app_common.dependency_overrides[_default_verify] = create_verify_bearer_token(
    _oauth2_scheme
)


def _openapi_for(paths: set[str]) -> dict[str, Any]:
    """Return the common contract narrowed to the given paths.

    The version-independent endpoints have no sub-app of their own (mounting one at
    `/api/ping` would redirect the endpoint itself), so each gets a docs page backed by a
    filtered copy of the shared schema instead.
    """
    schema = deepcopy(app_common.openapi())
    schema["paths"] = {
        path: item for path, item in schema["paths"].items() if path in paths
    }

    return schema


def _register_endpoint_docs(name: str, title: str, paths: set[str]) -> None:
    """Register a Swagger UI page plus its OpenAPI document for one endpoint."""
    docs_path = f"/{name}/docs"
    openapi_path = f"/{name}/openapi.json"

    @app_common.get(openapi_path, include_in_schema=False, name=f"{name}_openapi")
    async def endpoint_openapi(request: Request) -> Response:
        schema = _openapi_for(paths)

        # FastAPI injects this into its own /openapi.json at request time. A custom route
        # must do the same, or Swagger UI resolves `/ping` against the page origin and
        # calls it without the `/api` mount prefix.
        root_path = request.scope.get("root_path", "").rstrip("/")
        if root_path:
            schema["servers"] = [{"url": root_path}]

        return Response(
            content=json.dumps(schema, indent=2, ensure_ascii=False),
            media_type="application/json",
        )

    @app_common.get(docs_path, include_in_schema=False, name=f"{name}_docs")
    async def endpoint_docs(request: Request) -> HTMLResponse:
        root_path = request.scope.get("root_path", "").rstrip("/")

        return swagger_ui_page(openapi_url=f"{root_path}{openapi_path}", title=title)


_register_endpoint_docs("ping", f"{app_common.title} - Ping", {"/ping"})


def _render_api_domains() -> str:
    """Render one section per group, then by scope, alphabetical within a scope.

    Order comes from API_GROUPS and API_SCOPES; a group or scope without served domains
    is left out, e.g. the listings group when alpha versions are not served.
    """
    served = served_api_domains()
    blocks: list[str] = []
    for group, group_heading in API_GROUPS:
        if not any(d.group == group for d in served):
            continue
        blocks.append('  <div class="section">')
        blocks.append(f"    <h2>{escape(group_heading)}</h2>")
        for scope, heading, note in API_SCOPES:
            # Sorted here, not in API_DOMAINS, so the mount order never leaks into the page.
            domains = sorted(
                (d for d in served if d.group == group and d.scope == scope),
                key=lambda domain: domain.label,
            )
            if not domains:
                continue
            blocks.append(f"    <h3>{escape(heading)}</h3>")
            blocks.append(f'    <p class="scope-note">{escape(note)}</p>')
            blocks.extend(domain.html for domain in domains)
        blocks.append("  </div>")

    return "\n".join(blocks)


@app_common.get("/docs", response_class=HTMLResponse, include_in_schema=False)
async def docs_landing_page():
    """Landing page linking to versioned API documentation."""
    api_domains_html = _render_api_domains()

    return HTMLResponse(
        content=f"""\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>SDEP - API Documentation</title>
  <link rel="stylesheet" href="{STATIC_PATH}/docs-landing.css">
</head>
<body>
  <h1>SDEP - API Documentation<span class="badge">{settings.api_version}</span><span class="badge">{settings.DTAP}</span><span class="badge badge-oas">OAS {OAS_VERSION}</span></h1>
  <p>
    Single Digital Entry Point (SDEP) is a gateway for the electronic transmission of data
    between online short-term rental platforms (STR) and competent authorities (CA).
  </p>

{api_domains_html}

  <div class="section">
    <h2>Common</h2>
    <div class="version">
      <a href="/api/ping/docs">Ping</a>
      <span class="status status-stable">authenticated</span>
      &nbsp;|&nbsp;
      <a href="/api/ping/openapi.json">OpenAPI JSON</a>
    </div>
    <div class="version">
      <a href="/api/health">Health</a>
      <span class="status status-beta">unauthenticated</span>
      <span class="name">Application + database</span>
    </div>
  </div>

  <div class="section">
    <h2>Contact</h2>
    <p>{settings.API_CONTACT_NAME}, <a href="{settings.API_CONTACT_URL}">{settings.API_CONTACT_URL}</a></p>
    <p><a href="mailto:{settings.API_CONTACT_EMAIL}">{settings.API_CONTACT_EMAIL}</a></p>
  </div>
</body>
</html>"""
    )


__all__ = ["app_common"]
