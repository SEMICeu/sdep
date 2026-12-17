from __future__ import annotations

import asyncio
import logging

import pytest
from app.api.common.routers import health as health_router
from app.api.common.routers import ping as ping_router
from app.api.domain_registry import API_DOMAINS
from app.main import PROBE_PATHS, lifespan, root
from app.main import app as root_app
from app.security.audit_retention import audit_log_cleanup_loop
from app.security.headers import SecurityHeadersMiddleware
from fastapi import FastAPI, Response
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio
async def test_root_returns_ok():
    assert await root() == "OK"


@pytest.mark.asyncio
async def test_every_domain_serves_its_openapi_document():
    """Each domain publishes its contract, declaring its own mount prefix.

    Without the `servers` entry Swagger UI resolves operations against the page origin and
    calls them without the mount prefix, so it is part of what makes the document usable.
    """
    transport = ASGITransport(app=root_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for domain in API_DOMAINS:
            response = await client.get(domain.openapi_path)
            schema = response.json()

            assert response.status_code == 200, domain.label
            assert "application/json" in response.headers["content-type"]
            assert schema["servers"] == [{"url": domain.root_path}], domain.label
            assert schema["paths"], domain.label


@pytest.mark.asyncio
async def test_lifespan_cancels_cleanup_task_and_disposes_engine(monkeypatch):
    task_cancelled = {"value": False}
    disposed = {"value": False}

    async def fake_cleanup_loop(retention_days: int):
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            task_cancelled["value"] = True
            raise

    async def fake_dispose(self):
        disposed["value"] = True

    monkeypatch.setattr("app.main.audit_log_cleanup_loop", fake_cleanup_loop)
    monkeypatch.setattr(
        "app.main.async_engine", type("Engine", (), {"dispose": fake_dispose})()
    )

    async with lifespan(FastAPI()):
        await asyncio.sleep(0)

    assert task_cancelled["value"] is True
    assert disposed["value"] is True


@pytest.mark.asyncio
async def test_health_database_check_and_endpoint_statuses(monkeypatch):
    class _Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def execute(self, query):
            return 1

    monkeypatch.setattr(health_router, "create_async_session", lambda: _Session())
    assert await health_router.check_database_available() == "OK"

    response = Response()
    assert await health_router.health(response) == {"database_available": "OK"}
    assert response.status_code == 200

    class _BrokenSession(_Session):
        async def execute(self, query):
            raise RuntimeError("db down")

    monkeypatch.setattr(health_router, "create_async_session", lambda: _BrokenSession())
    assert await health_router.check_database_available() == "NOK"

    response = Response()
    assert await health_router.health(response) == {"database_available": "NOK"}
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_ping_endpoint_returns_ok_status():
    result = await ping_router.ping({"sub": "ok"})
    assert result.status == "OK"


@pytest.mark.asyncio
async def test_security_header_middlewares_cover_remaining_branches():
    inner = FastAPI()

    @inner.get("/public")
    async def public():
        return {"ok": True}

    hsts_app = FastAPI()
    hsts_app.add_middleware(
        SecurityHeadersMiddleware,
        enable_hsts=True,
        hsts_max_age=123,
        enable_csp=False,
    )

    @hsts_app.get("/public")
    async def public_hsts():
        return {"ok": True}

    async with AsyncClient(
        transport=ASGITransport(app=hsts_app), base_url="http://test"
    ) as client:
        response = await client.get("/public")
    assert (
        response.headers["Strict-Transport-Security"]
        == "max-age=123; includeSubDomains; preload"
    )


@pytest.mark.asyncio
async def test_audit_log_cleanup_loop_logs_success_and_continues_on_error(monkeypatch):
    sleep_calls = {"count": 0}
    delete_calls = {"count": 0}
    infos: list[str] = []
    exceptions: list[str] = []

    async def fake_sleep(seconds: float):
        sleep_calls["count"] += 1
        if sleep_calls["count"] >= 3:
            raise asyncio.CancelledError

    async def fake_delete(retention_days: int):
        delete_calls["count"] += 1
        if delete_calls["count"] == 1:
            return 2
        raise RuntimeError("cycle failed")

    monkeypatch.setattr("app.security.audit_retention.asyncio.sleep", fake_sleep)
    monkeypatch.setattr(
        "app.security.audit_retention.delete_old_audit_logs", fake_delete
    )
    monkeypatch.setattr(
        "app.security.audit_retention.logger.info",
        lambda message, deleted: infos.append(message % deleted),
    )
    monkeypatch.setattr(
        "app.security.audit_retention.logger.exception",
        lambda message: exceptions.append(message),
    )

    with pytest.raises(asyncio.CancelledError):
        await audit_log_cleanup_loop(retention_days=7, interval_seconds=0)

    assert any("deleted 2 expired rows" in message for message in infos)
    assert exceptions == ["Audit log cleanup cycle failed"]


def _access_record(method: str, path: str, status: int) -> logging.LogRecord:
    """A log record in the shape that uvicorn writes to its access log."""
    return logging.LogRecord(
        name="uvicorn.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=0,
        msg='%s - "%s %s HTTP/%s" %d',
        args=("10.0.0.1:12345", method, path, "1.1", status),
        exc_info=None,
    )


@pytest.mark.parametrize("path", sorted(PROBE_PATHS))
def test_access_log_drops_successful_probe(path):
    """A successful probe leaves no line in the uvicorn access log."""
    assert not logging.getLogger("uvicorn.access").filter(
        _access_record("GET", path, 200)
    )


@pytest.mark.parametrize(
    ("method", "path", "status"),
    [
        ("GET", "/api/health", 503),  # Failed probe stays visible
        ("GET", "/api/ping", 200),  # Other paths stay logged
        ("POST", "/", 405),
    ],
)
def test_access_log_keeps_other_requests(method, path, status):
    # Logger.filter returns the record itself (Python 3.12+) when it is kept
    assert logging.getLogger("uvicorn.access").filter(
        _access_record(method, path, status)
    )
