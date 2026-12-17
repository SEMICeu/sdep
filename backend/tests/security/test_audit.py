"""Tests for audit log middleware."""

import ast
import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import jwt
import pytest
from app.api.domain_registry import API_DOMAINS
from app.main import app
from app.security.audit import (
    REQUEST_ID_HEADER,
    SKIP_PATHS,
    AuditLogMiddleware,
    _resolve_action,
)
from fastapi import FastAPI, HTTPException, Response, status
from httpx import ASGITransport, AsyncClient


def _make_jwt(claims: dict) -> str:
    """Create an unsigned JWT for testing."""
    return jwt.encode(
        claims,
        key="test-secret-that-is-at-least-32-bytes",
        algorithm="HS256",
    )


def _make_audit_test_app(status_code: int, jwt_payload: dict | None = None) -> FastAPI:
    """Create a minimal app to exercise audit middleware status branches.

    When ``jwt_payload`` is provided, an inner middleware stashes it on
    ``request.state.jwt_payload`` — mirroring what the real auth dependency
    does after JWT signature verification, so the audit middleware has
    something to read.
    """
    test_app = FastAPI()

    if jwt_payload is not None:

        @test_app.middleware("http")
        async def _stash_jwt(request, call_next):
            request.state.jwt_payload = jwt_payload
            return await call_next(request)

    @test_app.get("/api/ping")
    @test_app.get("/api/ca/v1/ping")
    @test_app.get("/api/ca/v2/ping")
    async def ping():
        return Response(status_code=status_code)

    # Added last → outermost, so audit's `dispatch` reads request.state after
    # the inner stash middleware has populated it inside `call_next`.
    test_app.add_middleware(AuditLogMiddleware)

    return test_app


@pytest.mark.asyncio
class TestActionMapping:
    """Test action resolution from HTTP method + path."""

    @pytest.mark.parametrize(
        "method, path, expected_action, expected_type",
        [
            ("POST", "/api/ca/v1/areas", "create", "area"),
            ("GET", "/api/ca/v1/areas", "list", "area"),
            ("GET", "/api/ca/v1/areas/count", "count", "area"),
            ("GET", "/api/ca/v1/areas/abc-123", "read", "area"),
            ("DELETE", "/api/ca/v1/areas/abc-123", "delete", "area"),
            ("POST", "/api/str/v1/activities/bulk", "create_bulk", "activity"),
            ("GET", "/api/str/v1/areas", "list", "area"),
            ("GET", "/api/str/v1/areas/count", "count", "area"),
            ("GET", "/api/str/v1/areas/xyz-456", "read", "area"),
            ("GET", "/api/ca/v1/activities", "list", "activity"),
            ("GET", "/api/ca/v1/activities/count", "count", "activity"),
            ("GET", "/api/sta/v1/activities", "list", "activity"),
            ("GET", "/api/sta/v1/activities/count", "count", "activity"),
            ("GET", "/api/ama/v1/activities", "list", "activity"),
            ("GET", "/api/ama/v1/activities/count", "count", "activity"),
            ("POST", "/api/str/v2/listings/bulk", "create_bulk", "listing"),
            ("POST", "/api/lsa/v2/listing-screenings/bulk", "screen_bulk", "listing"),
            (
                "POST",
                "/api/str/v2/listing-acknowledgements/bulk",
                "acknowledge_bulk",
                "listing",
            ),
            ("GET", "/api/str/v2/listings", "list", "listing"),
            ("GET", "/api/str/v2/listings/count", "count", "listing"),
            ("GET", "/api/lsa/v2/listings", "list", "listing"),
            ("GET", "/api/ca/v2/listings/count", "count", "listing"),
            ("GET", "/api/lma/v2/listings", "list", "listing"),
            ("GET", "/api/sta/v2/listings/count", "count", "listing"),
            ("POST", "/api/auth/v1/token", "token", "auth"),
            ("GET", "/api/ping", "ping", "system"),
        ],
    )
    async def test_action_mapping(self, method, path, expected_action, expected_type):
        """Test that all endpoint→action mappings produce correct results."""
        action, resource_type = _resolve_action(method, path)
        assert action == expected_action
        assert resource_type == expected_type

    async def test_unknown_path_fallback(self):
        """Test that unmatched paths fall back to 'unknown'."""
        action, resource_type = _resolve_action("GET", "/api/unknown/v1/test")
        assert action == "unknown"
        assert resource_type is None

    async def test_version_agnostic(self):
        """Test that action mapping works for any API version."""
        action, resource_type = _resolve_action("POST", "/api/ca/v1/areas")
        assert action == "create"
        assert resource_type == "area"


@pytest.mark.asyncio
class TestAuditMiddleware:
    """Test audit log middleware integration."""

    async def test_audit_record_created_for_business_endpoint(self):
        """Test that audit record is created for business endpoints."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with patch(
                "app.security.audit._write_audit_record", new_callable=AsyncMock
            ) as mock_write:
                response = await client.get("/api/ping")
                # Allow background task to execute
                await asyncio.sleep(0.1)

                mock_write.assert_called_once()
                record = mock_write.call_args[0][0]
                assert record.action == "ping"
                assert record.http_method == "GET"
                assert record.path == "/api/ping"
                assert record.http_status_code == response.status_code
                assert record.request_id is not None
                assert record.duration_ms is not None

    async def test_audit_skipped_for_health_endpoint(self):
        """Test that audit is skipped for health/docs endpoints."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with patch(
                "app.security.audit._write_audit_record", new_callable=AsyncMock
            ) as mock_write:
                await client.get("/api/health")
                await asyncio.sleep(0.1)
                mock_write.assert_not_called()

    async def test_audit_skipped_for_root(self):
        """Test that audit is skipped for root endpoint."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with patch(
                "app.security.audit._write_audit_record", new_callable=AsyncMock
            ) as mock_write:
                await client.get("/")
                await asyncio.sleep(0.1)
                mock_write.assert_not_called()

    async def test_audit_skipped_for_openapi(self):
        """Test that audit is skipped for OpenAPI docs endpoint."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with patch(
                "app.security.audit._write_audit_record", new_callable=AsyncMock
            ) as mock_write:
                await client.get("/api/ca/v1/openapi.json")
                await asyncio.sleep(0.1)
                mock_write.assert_not_called()

    @pytest.mark.parametrize(
        "path", ["/api/ca/v1/ping", "/api/ca/v2/ping", "/api/ping"]
    )
    @pytest.mark.parametrize("status_code", [200, 404, 500])
    async def test_response_carries_the_audit_request_id(self, status_code, path):
        """Every audited response returns the request ID of its audit record."""
        transport = ASGITransport(app=_make_audit_test_app(status_code))
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with patch(
                "app.security.audit._write_audit_record", new_callable=AsyncMock
            ) as mock_write:
                response = await client.get(path)
                await asyncio.sleep(0.1)

        assert response.status_code == status_code
        record = mock_write.call_args[0][0]
        assert response.headers[REQUEST_ID_HEADER] == record.request_id

    @pytest.mark.parametrize("version", ["v1", "v2"])
    async def test_rejected_request_carries_a_request_id(self, version):
        """A 401 from the real app, before any handler, still gets the header."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with patch(
                "app.security.audit._write_audit_record", new_callable=AsyncMock
            ):
                response = await client.get(f"/api/ca/{version}/areas")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.headers[REQUEST_ID_HEADER]

    async def test_failure_status_logged_with_nok(self):
        """Test that failure status codes are logged with status_code='NOK'."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with patch(
                "app.security.audit._write_audit_record", new_callable=AsyncMock
            ) as mock_write:
                # Hit a protected endpoint without auth → expect 401
                await client.get("/api/ca/v1/areas")
                await asyncio.sleep(0.1)

                record = mock_write.call_args[0][0]
                assert record.http_status_code >= 400
                assert record.status_code == "NOK"

    async def test_success_status_logs_jwt_roles(self):
        """Successful requests log roles read from request.state.jwt_payload."""
        transport = ASGITransport(
            app=_make_audit_test_app(
                status.HTTP_200_OK,
                jwt_payload={"realm_access": {"roles": ["role-a", "role-b"]}},
            )
        )
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with patch(
                "app.security.audit._write_audit_record", new_callable=AsyncMock
            ) as mock_write:
                await client.get("/api/ping")
                await asyncio.sleep(0.1)

                record = mock_write.call_args[0][0]
                assert record.http_status_code < 400
                assert record.roles == "role-a,role-b"

    async def test_forged_token_roles_are_not_written_to_audit_outputs(self):
        """Test that attacker-controlled roles from forged tokens are not audited."""
        token = _make_jwt({"realm_access": {"roles": ["sdep_admin", "sdep_write"]}})
        transport = ASGITransport(app=_make_audit_test_app(status.HTTP_200_OK))
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with (
                patch(
                    "app.security.audit._write_audit_record", new_callable=AsyncMock
                ) as mock_write,
                patch("app.security.audit.audit_logger") as mock_logger,
            ):
                await client.get(
                    "/api/ping", headers={"Authorization": f"Bearer {token}"}
                )
                await asyncio.sleep(0.1)

                record = mock_write.call_args[0][0]
                assert record.roles is None

                raw = mock_logger.info.call_args[0][0]
                stdout_record = json.loads(raw)
                assert stdout_record["roles"] is None

    async def test_success_status_verifies_jwt_signature_before_logging_roles(
        self, monkeypatch
    ):
        """Test that audit roles are taken only from signature-verified JWTs."""

        def reject_unverified_token(token: str) -> dict:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)

        monkeypatch.setattr(
            "app.security.audit.validate_jwt_token",
            reject_unverified_token,
            raising=False,
        )

        token = _make_jwt({"realm_access": {"roles": ["sdep_admin", "sdep_write"]}})
        transport = ASGITransport(app=_make_audit_test_app(status.HTTP_200_OK))
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with patch(
                "app.security.audit._write_audit_record", new_callable=AsyncMock
            ) as mock_write:
                await client.get(
                    "/api/ping", headers={"Authorization": f"Bearer {token}"}
                )
                await asyncio.sleep(0.1)

                record = mock_write.call_args[0][0]
                assert record.roles is None

    async def test_forbidden_status_logs_verified_roles(self):
        """403 audit rows carry the verified role set (not a sentinel).

        For a 403, ``verify_bearer_token`` has already verified the JWT and
        stashed the payload on ``request.state``; ``RequireRoles`` then raises
        because the role set is insufficient. The audit row should reflect the
        actual verified roles — that's the forensically useful signal — rather
        than the literal string ``"UNAUTHORIZED"`` that the old code wrote.
        """
        transport = ASGITransport(
            app=_make_audit_test_app(
                status.HTTP_403_FORBIDDEN,
                jwt_payload={"realm_access": {"roles": ["sdep_read"]}},
            )
        )
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with patch(
                "app.security.audit._write_audit_record", new_callable=AsyncMock
            ) as mock_write:
                await client.get("/api/ping")
                await asyncio.sleep(0.1)

                record = mock_write.call_args[0][0]
                assert record.http_status_code == 403
                assert record.roles == "sdep_read"

    async def test_audit_write_failure_does_not_break_request(self):
        """Test that audit write failure doesn't break the request."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with patch(
                "app.security.audit._write_audit_record",
                side_effect=Exception("DB connection failed"),
            ):
                # Request should still succeed despite audit failure
                response = await client.get("/api/ping")
                assert response.status_code in (200, 401)

    async def test_audit_record_logged_to_stdout(self):
        """Test that audit record is emitted as structured JSON to stdout."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with (
                patch("app.security.audit._write_audit_record", new_callable=AsyncMock),
                patch("app.security.audit.audit_logger") as mock_logger,
            ):
                await client.get("/api/ping")
                await asyncio.sleep(0.1)

                mock_logger.info.assert_called_once()
                raw = mock_logger.info.call_args[0][0]
                record = json.loads(raw)
                assert record["action"] == "ping"
                assert record["httpMethod"] == "GET"
                assert record["path"] == "/api/ping"
                assert "timestamp" in record
                assert "requestId" in record
                assert "httpStatusCode" in record
                assert "statusCode" in record
                assert "durationMs" in record

    async def test_audit_skipped_for_every_domain_docs_and_openapi(self):
        """Every domain version in API_DOMAINS has its docs and OpenAPI unaudited."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with patch(
                "app.security.audit._write_audit_record", new_callable=AsyncMock
            ) as mock_write:
                for domain in API_DOMAINS:
                    await client.get(domain.docs_path)
                    await client.get(domain.openapi_path)
                await asyncio.sleep(0.1)
                mock_write.assert_not_called()

    async def test_skip_docs_static_files(self):
        """The files that a docs page loads create no audit record."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            with patch(
                "app.security.audit._write_audit_record", new_callable=AsyncMock
            ) as mock_write:
                response = await client.get("/api/static/docs-landing.css")
                await asyncio.sleep(0.1)

        assert response.status_code == 200
        mock_write.assert_not_called()

    async def test_skip_paths_keep_the_fixed_pages(self):
        """The fixed pages stay skipped next to the derived domain paths."""
        fixed = {
            "/",
            "/favicon.ico",
            "/api/docs",
            "/api/health",
            "/api/openapi.json",
            "/api/ping/openapi.json",
            "/api/ping/docs",
        }
        assert fixed <= SKIP_PATHS

    async def test_skip_paths_are_complete(self):
        """The smoke test calls the docs pages of every version, and knows which are alpha.

        Read as text, as the smoke test is a script of its own, outside the backend.
        """
        script = Path(__file__).resolve().parents[3] / "tests" / "test_smoketest.py"
        constants = {
            node.targets[0].id: ast.literal_eval(node.value)
            for node in ast.parse(script.read_text(encoding="utf-8")).body
            if isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in ("ENDPOINTS", "ALPHA_PREFIXES")
        }
        pages = {d.docs_path for d in API_DOMAINS} | {
            d.openapi_path for d in API_DOMAINS
        }
        alpha = {f"{d.root_path}/" for d in API_DOMAINS if d.status == "alpha"}

        assert pages <= set(constants["ENDPOINTS"])
        assert set(constants["ALPHA_PREFIXES"]) == alpha
