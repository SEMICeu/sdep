"""Bearer header check: 401 before the body of a protected path is read."""

import pytest
from app.api.common.exception_handlers import register_exception_handlers
from app.api.domain_registry import served_api_domains
from app.main import app as main_app
from app.security.bearer_required import BearerRequiredMiddleware
from fastapi import FastAPI, status
from httpx import ASGITransport, AsyncClient
from starlette.types import Receive, Scope, Send


def _app() -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app)
    app.add_middleware(
        BearerRequiredMiddleware,
        protected_roots=["/api/x/v1"],
        protected_paths=["/api/ping"],
    )

    @app.post("/api/x/v1/items")
    async def items(body: dict):
        return body

    @app.get("/api/ping")
    async def ping():
        return "pong"

    @app.get("/api/x/v1/docs")
    async def docs():
        return "docs"

    @app.get("/api/x/v1/openapi.json")
    async def openapi():
        return {}

    @app.post("/api/token")
    async def token():
        return "token"

    return app


async def _send(app, method: str, path: str, **kwargs):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        return await c.request(method, path, **kwargs)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "authorization",
    [None, "Basic dXNlcjpwYXNz", "Bearer", "Bearer ", "Token abc"],
)
async def test_missing_or_other_scheme_gives_401(authorization):
    headers = {"Authorization": authorization} if authorization is not None else {}
    response = await _send(
        _app(), "POST", "/api/x/v1/items", content=b"{not json", headers=headers
    )

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {
        "detail": [{"msg": "Not authenticated", "type": "authentication_error"}]
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("scheme", ["Bearer", "bearer", "BEARER"])
async def test_bearer_passes_to_the_endpoint(scheme):
    response = await _send(
        _app(),
        "POST",
        "/api/x/v1/items",
        json={"a": 1},
        headers={"Authorization": f"{scheme} t"},
    )

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {"a": 1}


@pytest.mark.asyncio
async def test_exact_protected_path_gives_401():
    response = await _send(_app(), "GET", "/api/ping")

    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/x/v1/docs"),
        ("GET", "/api/x/v1/openapi.json"),
        ("POST", "/api/token"),
    ],
)
async def test_public_paths_pass_without_a_header(method, path):
    response = await _send(_app(), method, path)

    assert response.status_code == status.HTTP_200_OK


@pytest.mark.asyncio
async def test_public_path_with_trailing_slash_passes_to_the_app():
    response = await _send(_app(), "GET", "/api/x/v1/openapi.json/")

    assert response.status_code != status.HTTP_401_UNAUTHORIZED


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path", ["/api/x/v1", "/api/x/v1/", "/api/x/v1//items", "/api/x/v1/docs/other"]
)
async def test_path_variants_inside_a_root_are_protected(path):
    response = await _send(_app(), "POST", path)

    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_a_root_prefix_of_another_path_is_not_protected():
    middleware = BearerRequiredMiddleware(_app(), protected_roots=["/api/x/v1"])

    assert not middleware.is_protected("/api/x/v10/items")
    assert not middleware.is_protected("/api/x/v1-other")


@pytest.mark.asyncio
async def test_the_body_is_not_read():
    received: list[str] = []

    async def receive_spy_app(scope: Scope, receive: Receive, send: Send) -> None:
        raise AssertionError("the inner app must not run")

    middleware = BearerRequiredMiddleware(
        receive_spy_app, protected_roots=["/api/x/v1"]
    )
    sent: list[dict] = []

    async def receive():
        received.append("read")
        return {"type": "http.request", "body": b"x" * 1024, "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/x/v1/items",
        "headers": [(b"content-length", b"1024")],
    }
    await middleware(scope, receive, send)

    assert received == []
    assert sent[0]["status"] == status.HTTP_401_UNAUTHORIZED


# Through the real app: the wiring in app/main.py.


@pytest.mark.asyncio
async def test_anonymous_invalid_json_on_a_bulk_endpoint_gives_401_not_422():
    response = await _send(
        main_app,
        "POST",
        "/api/str/v1/activities/bulk",
        content=b"{not json",
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    # Still wrapped by the security headers middleware
    assert "content-security-policy" in response.headers


@pytest.mark.asyncio
async def test_anonymous_oversize_upload_gives_401_not_413():
    response = await _send(
        main_app,
        "POST",
        "/api/ca/v1/areas",
        files={"file": ("a.zip", b"x" * (2 * 1024 * 1024))},
    )

    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.asyncio
async def test_every_served_domain_is_protected_except_auth():
    for domain in served_api_domains():
        response = await _send(main_app, "POST", f"{domain.root_path}/anything")
        if domain.acronym == "Auth":
            assert response.status_code != status.HTTP_401_UNAUTHORIZED
        else:
            assert response.status_code == status.HTTP_401_UNAUTHORIZED, domain.label


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path",
    [
        "/api/docs",
        "/api/ping/docs",
        "/api/ping/openapi.json",
        "/api/str/v1/docs",
        "/api/str/v1/openapi.json",
        "/api/ca/v1/docs",
        "/api/static/swagger-ui-init.js",
    ],
)
async def test_docs_stay_public(path):
    response = await _send(main_app, "GET", path)

    assert response.status_code == status.HTTP_200_OK


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api/auth/v1/token", "/api/auth/v2/token"])
async def test_token_endpoint_stays_public(path):
    response = await _send(main_app, "POST", path)

    assert response.status_code != status.HTTP_401_UNAUTHORIZED
