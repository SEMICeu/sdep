"""Swagger UI pages and their static files, all served by this application.

No CDN and no inline script or style, so every page works under the strict CSP
(see main.py). To update Swagger UI, see docs/SECURITY.md "Swagger UI".
"""

from html import escape
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

STATIC_DIR = Path(__file__).resolve().parents[2] / "static"
STATIC_PATH = "/api/static"
# The version is part of the URL, so a browser never mixes files of two versions
SWAGGER_UI_PATH = f"{STATIC_PATH}/swagger-ui-5.36.0"


class DocsStaticFiles(StaticFiles):
    """Static files that the browser checks on every visit, so an update shows at once.

    The browser still keeps its copy: an unchanged file costs a short 304 answer.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def swagger_ui_page(openapi_url: str, title: str) -> HTMLResponse:
    """Render the Swagger UI page of one OpenAPI document."""
    return HTMLResponse(
        content=f"""\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)}</title>
  <link rel="stylesheet" href="{SWAGGER_UI_PATH}/swagger-ui.css">
  <link rel="icon" type="image/png" href="{SWAGGER_UI_PATH}/favicon-32x32.png">
</head>
<body>
  <div id="swagger-ui" data-openapi-url="{escape(openapi_url)}"></div>
  <script src="{SWAGGER_UI_PATH}/swagger-ui-bundle.js"></script>
  <script src="{STATIC_PATH}/swagger-ui-init.js"></script>
</body>
</html>"""
    )


def register_swagger_ui(app: FastAPI) -> None:
    """Serve Swagger UI at /docs, in place of the FastAPI page (CDN, inline script)."""

    @app.get("/docs", include_in_schema=False)
    async def swagger_ui(request: Request) -> HTMLResponse:
        root_path = request.scope.get("root_path", "").rstrip("/")
        return swagger_ui_page(
            openapi_url=f"{root_path}{app.openapi_url}",
            title=f"{app.title} - Swagger UI",
        )
