"""Tests for security headers middleware.

Tests XSS protection, output encoding, and OWASP security headers compliance.
"""

import re
from html.parser import HTMLParser

import pytest
from app.api.domain_registry import API_DOMAINS
from app.config import settings
from app.main import app
from app.security.headers import SecurityHeadersMiddleware
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio
class TestSecurityHeadersMiddleware:
    """Test suite for SecurityHeadersMiddleware."""

    async def test_root_endpoint_has_basic_headers(self):
        """Test that root endpoint has basic security headers."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/")

            # Basic security headers should be present on all responses
            assert response.status_code == 200
            assert "X-Frame-Options" in response.headers
            assert "X-Content-Type-Options" in response.headers

    async def test_every_response_carries_the_api_version(self):
        """NLgov `/core/version-header`: the full semantic version on every response,
        including errors and the unversioned paths; the contract major stays in the path."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            for path in ("/", "/api/health", "/api/ping", "/api/str/v1/areas", "/nope"):
                response = await client.get(path)

                assert response.headers["API-Version"] == settings.api_version, path
                assert re.fullmatch(
                    r"\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?", response.headers["API-Version"]
                ), path

    async def test_api_endpoint_has_comprehensive_headers(self):
        """Test that API endpoints have comprehensive security headers."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Use /api/ping - expect 401 but headers should be present
            response = await client.get("/api/ping")

            # CSP - XSS and output encoding protection
            assert "Content-Security-Policy" in response.headers
            csp = response.headers["Content-Security-Policy"]
            assert "default-src 'self'" in csp
            assert "script-src" in csp
            assert "style-src" in csp
            assert "frame-ancestors 'none'" in csp

            # Clickjacking protection
            assert response.headers["X-Frame-Options"] == "DENY"

            # MIME-sniffing protection (XSS prevention)
            assert response.headers["X-Content-Type-Options"] == "nosniff"

            # Information leakage prevention
            assert response.headers["Referrer-Policy"] == "no-referrer"

            # Cross-origin protections
            assert response.headers["Cross-Origin-Opener-Policy"] == "same-origin"
            assert response.headers["Cross-Origin-Resource-Policy"] == "same-origin"
            assert response.headers["Cross-Origin-Embedder-Policy"] == "require-corp"

            # Permissions policy
            assert "Permissions-Policy" in response.headers
            permissions = response.headers["Permissions-Policy"]
            assert "geolocation=()" in permissions
            assert "microphone=()" in permissions
            assert "camera=()" in permissions

    async def test_csp_blocks_unsafe_eval(self):
        """Test that CSP does not allow unsafe-eval (XSS protection)."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/ping")

            csp = response.headers["Content-Security-Policy"]

            # Should NOT contain unsafe-eval (blocks eval-based XSS)
            assert "'unsafe-eval'" not in csp

    async def test_csp_restricts_object_sources(self):
        """Test that CSP blocks object/embed tags (XSS protection)."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/ping")

            csp = response.headers["Content-Security-Policy"]

            # Should block object/embed
            assert "object-src 'none'" in csp

    async def test_csp_prevents_framing(self):
        """Test that CSP prevents framing (clickjacking protection)."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/ping")

            csp = response.headers["Content-Security-Policy"]

            # Should prevent framing
            assert "frame-ancestors 'none'" in csp

    async def test_sensitive_endpoint_auth(self):
        """Test that sensitive auth endpoints get cache control headers."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Auth endpoint is sensitive - should have no-cache
            response = await client.post(
                "/api/auth/v1/token",
                data={"username": "test", "password": "test"},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )

            # Check cache control for sensitive endpoint
            cache_control = response.headers.get("Cache-Control", "")
            assert "no-store" in cache_control or "no-cache" in cache_control

    async def test_sensitive_endpoint_openapi(self):
        """Test that OpenAPI schema endpoint gets cache control headers."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/ca/v1/openapi.json")

            # OpenAPI is marked as sensitive
            cache_control = response.headers.get("Cache-Control", "")
            assert "no-store" in cache_control or "no-cache" in cache_control
            assert response.headers.get("Pragma") == "no-cache"

    async def test_every_domain_is_sensitive(self):
        """Every domain version in API_DOMAINS gets the no-cache headers."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            for domain in API_DOMAINS:
                response = await client.get(domain.openapi_path)

                cache_control = response.headers.get("Cache-Control", "")
                assert "no-store" in cache_control, (
                    f"Missing no-store on {domain.label}"
                )
                assert response.headers.get("Pragma") == "no-cache"

    async def test_hsts_enabled(self):
        """Test that HSTS is enabled as defense-in-depth."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/ping")

            hsts = response.headers.get("Strict-Transport-Security")
            assert hsts is not None
            assert "max-age=" in hsts
            assert "includeSubDomains" in hsts

    async def test_all_api_endpoints_have_headers(self):
        """Test that all API endpoints receive security headers."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            endpoints = [
                "/api/ping",
                "/api/ca/v1/areas",
                "/api/ca/v1/openapi.json",
                "/api/health",
            ]

            for endpoint in endpoints:
                response = await client.get(endpoint)

                # All endpoints should have at minimum these headers
                assert "X-Frame-Options" in response.headers, (
                    f"Missing X-Frame-Options on {endpoint}"
                )
                assert "X-Content-Type-Options" in response.headers, (
                    f"Missing X-Content-Type-Options on {endpoint}"
                )
                assert "Content-Security-Policy" in response.headers, (
                    f"Missing CSP on {endpoint}"
                )

    async def test_csp_form_action_restricted(self):
        """Test that CSP restricts form submission targets."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/ping")

            csp = response.headers["Content-Security-Policy"]

            # Should restrict form actions to same origin
            assert "form-action 'self'" in csp

    async def test_csp_base_uri_restricted(self):
        """Test that CSP restricts base tag URLs."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/ping")

            csp = response.headers["Content-Security-Policy"]

            # Should restrict base URI to same origin
            assert "base-uri 'self'" in csp


@pytest.mark.asyncio
class TestXSSProtection:
    """Specific tests for XSS input/output protection."""

    async def test_xss_output_protection_via_csp(self):
        """Test that CSP provides XSS output protection."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/ping")

            # CSP should restrict script execution
            csp = response.headers["Content-Security-Policy"]
            assert "script-src" in csp
            assert "default-src 'self'" in csp

            # This prevents inline malicious scripts from executing
            # even if they somehow make it into responses

    async def test_mime_sniffing_protection(self):
        """Test MIME-sniffing protection prevents content type confusion attacks."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/ping")

            # nosniff prevents browser from MIME-sniffing responses
            # This prevents XSS via content-type confusion
            assert response.headers["X-Content-Type-Options"] == "nosniff"

    async def test_frame_protection_prevents_clickjacking(self):
        """Test frame protection prevents clickjacking attacks."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/ping")

            # Dual protection against framing
            assert response.headers["X-Frame-Options"] == "DENY"

            csp = response.headers["Content-Security-Policy"]
            assert "frame-ancestors 'none'" in csp


@pytest.mark.asyncio
class TestOWASPSecurityHeaders:
    """Specific tests for OWASP security headers compliance."""

    async def test_all_owasp_recommended_headers_present(self):
        """Test that all OWASP recommended security headers are present."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/ping")

            # OWASP recommended headers
            required_headers = [
                "Content-Security-Policy",
                "X-Frame-Options",
                "X-Content-Type-Options",
                "Referrer-Policy",
                "Permissions-Policy",
                "Cross-Origin-Opener-Policy",
                "Cross-Origin-Resource-Policy",
                "Cross-Origin-Embedder-Policy",
            ]

            for header in required_headers:
                assert header in response.headers, (
                    f"Missing OWASP recommended header: {header}"
                )

    async def test_security_headers_values_are_secure(self):
        """Test that security header values are set to secure defaults."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/ping")

            # Verify secure values
            assert response.headers["X-Frame-Options"] == "DENY"
            assert response.headers["X-Content-Type-Options"] == "nosniff"
            assert response.headers["Referrer-Policy"] == "no-referrer"
            assert response.headers["Cross-Origin-Opener-Policy"] == "same-origin"
            assert response.headers["Cross-Origin-Resource-Policy"] == "same-origin"


DOCS_PATHS = [
    "/api/docs",
    "/api/ping/docs",
    *(domain.docs_path for domain in API_DOMAINS),
]


class _PageParser(HTMLParser):
    """Collect what a page loads, and whether it holds inline code."""

    def __init__(self) -> None:
        super().__init__()
        self.loaded: list[str] = []
        self.inline: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "script" and values.get("src"):
            self.loaded.append(values["src"] or "")
        elif tag == "link":
            self.loaded.append(values.get("href") or "")
        elif tag in {"script", "style"}:
            self.inline.append(tag)
        self.inline += [
            name for name in values if name == "style" or name.startswith("on")
        ]


@pytest.mark.asyncio
class TestStrictCSP:
    """One strict Content-Security-Policy for every path, docs pages included."""

    @pytest.mark.parametrize("path", ["/", "/api/ping", *DOCS_PATHS])
    async def test_csp_allows_only_own_files(self, path):
        """No inline code and no other host, e.g. a CDN."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get(path)

        csp = response.headers["Content-Security-Policy"]
        assert "'unsafe-inline'" not in csp
        assert "script-src 'self';" in csp
        assert "style-src 'self';" in csp
        assert "http" not in csp

    @pytest.mark.parametrize("path", DOCS_PATHS)
    async def test_docs_page_works_under_the_strict_csp(self, path):
        """The page has no inline code, and SDEP itself serves every file it loads."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            page = _PageParser()
            page.feed((await client.get(path)).text)

            assert page.inline == []
            assert page.loaded
            for url in page.loaded:
                assert url.startswith("/api/static/")
                assert (await client.get(url)).status_code == 200, url

    @pytest.mark.parametrize("path", ["/docs", "/redoc"])
    async def test_root_app_has_no_default_docs_page(self, path):
        """The default pages of FastAPI load their files from a CDN."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get(path)).status_code == 404

    async def test_csp_common_directives_on_all_paths(self):
        """All paths share the same base security directives."""
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            paths = ["/", "/api/ping", "/api/docs", "/api/auth/v1/docs"]

            for path in paths:
                response = await client.get(path)
                csp = response.headers["Content-Security-Policy"]

                assert "default-src 'self'" in csp, f"Missing default-src on {path}"
                assert "frame-ancestors 'none'" in csp, (
                    f"Missing frame-ancestors on {path}"
                )
                assert "object-src 'none'" in csp, f"Missing object-src on {path}"
                assert "base-uri 'self'" in csp, f"Missing base-uri on {path}"
                assert "form-action 'self'" in csp, f"Missing form-action on {path}"


@pytest.mark.asyncio
async def test_unexpected_error_keeps_the_security_headers():
    """A 500 from outside the API domains gets the same headers as every response."""
    failing_app = FastAPI()
    failing_app.add_middleware(
        SecurityHeadersMiddleware, enable_csp=True, csp_policy="default-src 'self'"
    )

    @failing_app.get("/fail")
    async def fail():
        raise RuntimeError("secret detail")

    async with AsyncClient(
        transport=ASGITransport(app=failing_app), base_url="http://test"
    ) as client:
        response = await client.get("/fail")

    assert response.status_code == 500
    assert response.headers["Content-Security-Policy"] == "default-src 'self'"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.json()["detail"][0]["type"] == "internal_error"
    assert "secret detail" not in response.text


@pytest.mark.asyncio
async def test_browser_checks_docs_files_on_every_visit():
    """An old start script must not stay in the browser after an update."""
    path = "/api/static/swagger-ui-init.js"
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        first = await client.get(path)
        second = await client.get(
            path, headers={"If-None-Match": first.headers["ETag"]}
        )

    assert first.status_code == 200
    assert first.headers["Cache-Control"] == "no-cache"
    assert second.status_code == 304
