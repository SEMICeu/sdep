"""What the v1 and v2 contracts promise about errors, headers and roles, end to end."""

import pytest
from app.api.common.security import verify_bearer_token
from app.api.domains.ca.v1 import app_ca_v1
from app.api.domains.ca.v2 import app_ca_v2
from app.exceptions.handlers import database_unavailable_exception_handler
from app.exceptions.infrastructure import DatabaseOperationalError
from app.exceptions.rendering import RETRY_AFTER_SECONDS
from app.main import app
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request

from tests.api.test_openapi_schema_frozen import DOMAIN_APPS


def _operations(document):
    for path, item in document["paths"].items():
        for method, operation in item.items():
            yield path, method, operation


@pytest.mark.parametrize("name", list(DOMAIN_APPS))
def test_every_error_response_has_a_body(name: str) -> None:
    document = DOMAIN_APPS[name].openapi()

    for path, method, operation in _operations(document):
        for code, response in operation["responses"].items():
            if int(code) >= 400:
                assert response.get("content"), (path, method, code)


@pytest.mark.parametrize("name", list(DOMAIN_APPS))
def test_every_response_declares_the_sdep_headers(name: str) -> None:
    """Only the v2 contracts declare the headers, every version sends them."""
    document = DOMAIN_APPS[name].openapi()
    v2 = name.endswith("_v2")

    for path, method, operation in _operations(document):
        for code, response in operation["responses"].items():
            headers = response.get("headers", {}).keys()
            assert ("API-Version" in headers) is v2, (path, method, code)
            assert ("X-Request-ID" in headers) is v2, (path, method, code)
            if code == "503":
                assert ("Retry-After" in headers) is v2, (path, method, code)


def test_roles_in_the_spec_are_the_roles_that_the_code_checks() -> None:
    """The declared roles are enough, and each one is needed (runtime, not only docs)."""
    security = app_ca_v2.openapi()["paths"]["/areas/count"]["get"]["security"]
    roles = next(req["BearerAuth"] for req in security if "BearerAuth" in req)
    assert roles == ["sdep_ca", "sdep_read"]

    v1_security = app_ca_v1.openapi()["paths"]["/areas/count"]["get"]["security"]
    assert all("BearerAuth" not in req for req in v1_security)


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["sdep_ca", "sdep_read"])
async def test_each_declared_role_is_required(missing: str) -> None:
    roles = [role for role in ("sdep_ca", "sdep_read") if role != missing]
    app_ca_v2.dependency_overrides[verify_bearer_token] = lambda: {
        "sub": "t",
        "client_id": "0363",
        "client_name": "CA",
        "realm_access": {"roles": roles},
    }
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app_ca_v2), base_url="http://test"
        ) as client:
            response = await client.get(
                "/areas/count", headers={"Authorization": "Bearer t"}
            )
    finally:
        app_ca_v2.dependency_overrides.clear()

    assert response.status_code == 403
    assert response.headers["content-type"] == "application/json"
    assert missing in response.json()["detail"][0]["msg"]


@pytest.mark.asyncio
@pytest.mark.parametrize("version", ["v1", "v2"])
async def test_early_rejections_have_the_error_body(version: str) -> None:
    """401 without bearer and 413 too large are sent before the sub-app runs."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        unauthenticated = await client.get(f"/api/ca/{version}/areas")
        too_large = await client.post(
            f"/api/ca/{version}/areas",
            headers={
                "Authorization": "Bearer t",
                "Content-Length": str(10 * 1024 * 1024),
            },
            content=b"",
        )

    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["detail"][0]["type"] == "authentication_error"
    assert too_large.status_code == 413
    assert too_large.json()["detail"][0]["type"] == "validation_error"


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api/ca/v1/areas", "/api/ca/v2/areas"])
async def test_503_tells_the_client_when_to_retry(path: str) -> None:
    request = Request({"type": "http", "method": "GET", "path": path, "headers": []})

    response = await database_unavailable_exception_handler(
        request, DatabaseOperationalError("down")
    )

    assert response.status_code == 503
    assert response.headers["Retry-After"] == str(RETRY_AFTER_SECONDS)
