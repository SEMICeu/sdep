"""Area upload errors in both contract versions: the same body, v2 names malware itself."""

from typing import Any

import pytest
from app.api.common.security import verify_bearer_token
from app.api.domains.ca.routers import areas as ca_areas
from app.api.domains.ca.v1 import app_ca_v1
from app.api.domains.ca.v2 import app_ca_v2
from app.config import settings
from app.db.config import get_async_db, get_async_db_read_only
from app.security.malware_scan import ScanResult
from fastapi import FastAPI, status
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from tests.api.zip_stub import ZIP, encrypted_zip

APPS = [app_ca_v1, app_ca_v2]


def _token() -> dict[str, Any]:
    return {
        "sub": "test_user",
        "client_id": "0363",
        "client_name": "Gemeente Amsterdam",
        "realm_access": {"roles": ["sdep_ca", "sdep_read", "sdep_write"]},
    }


@pytest.fixture
def overrides(async_session: AsyncSession):
    async def db():
        yield async_session

    for app in APPS:
        app.dependency_overrides[verify_bearer_token] = _token
        app.dependency_overrides[get_async_db] = db
        app.dependency_overrides[get_async_db_read_only] = db
    yield
    for app in APPS:
        app.dependency_overrides.clear()


def _scan(passed: bool):
    async def scan(filedata: bytes) -> ScanResult:
        return ScanResult(passed_malware_scan=passed, message="mocked")

    return scan


async def _upload(app: FastAPI, payload: bytes):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.post(
            "/areas",
            files={"file": ("Area.zip", payload, "application/zip")},
            headers={"Authorization": "Bearer test_token"},
        )


@pytest.mark.asyncio
class TestMalwareFound:
    async def test_v1_keeps_validation_error(self, overrides, monkeypatch):
        monkeypatch.setattr(ca_areas, "scan_file_for_malware", _scan(False))

        response = await _upload(app_ca_v1, ZIP)

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.headers["content-type"] == "application/json"
        assert response.json()["detail"][0]["type"] == "validation_error"

    async def test_v2_names_it_malware_detected(self, overrides, monkeypatch):
        monkeypatch.setattr(ca_areas, "scan_file_for_malware", _scan(False))

        response = await _upload(app_ca_v2, ZIP)

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.headers["content-type"] == "application/json"
        assert response.json() == {
            "detail": [
                {
                    "msg": "The file may contain malicious content.",
                    "type": "malware_detected",
                }
            ]
        }


@pytest.mark.asyncio
class TestEncryptedZip:
    @pytest.mark.parametrize("app", APPS, ids=["v1", "v2"])
    async def test_encrypted_zip_is_refused_before_the_scan(
        self, overrides, monkeypatch, app
    ):
        calls: list[bytes] = []

        async def scan(filedata: bytes) -> ScanResult:
            calls.append(filedata)
            return ScanResult(passed_malware_scan=True, message="mocked")

        monkeypatch.setattr(ca_areas, "scan_file_for_malware", scan)

        response = await _upload(app, encrypted_zip())

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert "encrypted archives are not accepted" in response.text
        assert calls == []


@pytest.mark.asyncio
class TestFieldLocation:
    """An error on a field of POST /areas names that field (no `loc: null`)."""

    async def test_file_check_names_the_file(self, overrides):
        response = await _upload(app_ca_v1, b"not-a-zip")

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json()["detail"][0]["loc"] == ["body", "file"]

    async def test_area_name_check_names_area_name(self, overrides, monkeypatch):
        monkeypatch.setattr(ca_areas, "scan_file_for_malware", _scan(True))
        async with AsyncClient(
            transport=ASGITransport(app=app_ca_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/areas",
                files={"file": ("Area.zip", ZIP, "application/zip")},
                data={"areaName": "x" * 65},
                headers={"Authorization": "Bearer test_token"},
            )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json()["detail"][0]["loc"] == ["body", "areaName"]

    async def test_area_id_that_is_no_uuid_names_area_id(self, overrides, monkeypatch):
        monkeypatch.setattr(ca_areas, "scan_file_for_malware", _scan(True))
        monkeypatch.setattr(settings, "FUNCTIONAL_ID_UUID_REQUIRED", True)
        async with AsyncClient(
            transport=ASGITransport(app=app_ca_v2), base_url="http://test"
        ) as client:
            response = await client.post(
                "/areas",
                files={"file": ("Area.zip", ZIP, "application/zip")},
                data={"areaId": "my-area"},
                headers={"Authorization": "Bearer test_token"},
            )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert response.json()["detail"][0]["loc"] == ["body", "areaId"]
