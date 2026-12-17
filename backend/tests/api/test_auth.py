import base64

import httpx
import jwt
import pytest
from app.api.common.routers import auth as auth_router
from app.api.domains.auth.v1 import app_auth_v1
from app.api.domains.auth.v2 import app_auth_v2
from fastapi import status
from httpx import ASGITransport, AsyncClient


class _MockResponse:
    def __init__(
        self, status_code: int, payload=None, json_error: Exception | None = None
    ):
        self.status_code = status_code
        self._payload = payload or {}
        self._json_error = json_error

    def json(self):
        if self._json_error is not None:
            raise self._json_error
        return self._payload


class _MockAsyncClient:
    def __init__(
        self, response: _MockResponse | None = None, error: Exception | None = None
    ):
        self.response = response
        self.error = error
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url, data=None, headers=None):
        self.calls.append({"url": url, "data": data, "headers": headers})
        if self.error is not None:
            raise self.error
        return self.response


def _enable_client_credentials_flow(monkeypatch):
    monkeypatch.setattr(auth_router.settings, "CLIENT_SECRET_AUTH_ENABLED", True)


@pytest.mark.asyncio
class TestAuthRouter:
    async def test_token_uses_basic_auth_credentials(self, monkeypatch):
        fake_client = _MockAsyncClient(
            response=_MockResponse(
                200,
                {
                    "access_token": "abc123",
                    "token_type": "Bearer",
                    "expires_in": 120,
                },
            )
        )
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")
        _enable_client_credentials_flow(monkeypatch)
        monkeypatch.setattr(auth_router.httpx, "AsyncClient", lambda **_: fake_client)

        credentials = base64.b64encode(b"client-a:secret-a").decode()
        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                headers={"Authorization": f"Basic {credentials}"},
            )

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == {
            "access_token": "abc123",
            "token_type": "Bearer",
            "expires_in": 120,
        }
        assert fake_client.calls[0]["data"] == {
            "grant_type": "client_credentials",
            "client_id": "client-a",
            "client_secret": "secret-a",
        }
        assert (
            fake_client.calls[0]["url"]
            == "https://kc.example/realms/sdep/protocol/openid-connect/token"
        )

    async def test_token_prefers_form_credentials_over_basic_auth(self, monkeypatch):
        fake_client = _MockAsyncClient(
            response=_MockResponse(200, {"access_token": "abc"})
        )
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example/")
        _enable_client_credentials_flow(monkeypatch)
        monkeypatch.setattr(auth_router.httpx, "AsyncClient", lambda **_: fake_client)

        credentials = base64.b64encode(b"basic-client:basic-secret").decode()
        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={"client_id": "form-client", "client_secret": "form-secret"},
                headers={"Authorization": f"Basic {credentials}"},
            )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["token_type"] == "bearer"
        assert response.json()["expires_in"] == 300
        assert fake_client.calls[0]["data"]["client_id"] == "form-client"
        assert fake_client.calls[0]["data"]["client_secret"] == "form-secret"

    async def test_token_accepts_client_signed_jwt_credentials(self, monkeypatch):
        fake_client = _MockAsyncClient(
            response=_MockResponse(200, {"access_token": "assertion-token"})
        )
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example/")
        monkeypatch.setattr(auth_router.httpx, "AsyncClient", lambda **_: fake_client)

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={
                    "client_id": "client-a",
                    "client_signed_jwt": "signed.jwt.assertion",
                },
            )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["access_token"] == "assertion-token"
        assert fake_client.calls[0]["data"] == {
            "grant_type": "client_credentials",
            "client_id": "client-a",
            "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            "client_assertion": "signed.jwt.assertion",
        }

    async def test_token_rejects_form_secret_credentials_when_disabled(
        self, monkeypatch
    ):
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")
        monkeypatch.setattr(auth_router.settings, "CLIENT_SECRET_AUTH_ENABLED", False)

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={"client_id": "client-a", "client_secret": "secret-a"},
            )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert (
            "use client-signed JWT authentication"
            in response.json()["detail"][0]["msg"]
        )

    async def test_token_rejects_basic_secret_credentials_when_disabled(
        self, monkeypatch
    ):
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")
        monkeypatch.setattr(auth_router.settings, "CLIENT_SECRET_AUTH_ENABLED", False)

        credentials = base64.b64encode(b"client-a:secret-a").decode()
        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                headers={"Authorization": f"Basic {credentials}"},
            )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert (
            "use client-signed JWT authentication"
            in response.json()["detail"][0]["msg"]
        )

    async def test_token_accepts_client_signed_jwt_when_secret_auth_disabled(
        self, monkeypatch
    ):
        fake_client = _MockAsyncClient(
            response=_MockResponse(200, {"access_token": "assertion-token"})
        )
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example/")
        monkeypatch.setattr(auth_router.settings, "CLIENT_SECRET_AUTH_ENABLED", False)
        monkeypatch.setattr(auth_router.httpx, "AsyncClient", lambda **_: fake_client)

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={
                    "client_id": "client-a",
                    "client_signed_jwt": "signed.jwt.assertion",
                },
            )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["access_token"] == "assertion-token"
        assert fake_client.calls[0]["data"] == {
            "grant_type": "client_credentials",
            "client_id": "client-a",
            "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            "client_assertion": "signed.jwt.assertion",
        }

    async def test_token_rejects_mixed_secret_and_client_signed_jwt_credentials(
        self, monkeypatch
    ):
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={
                    "client_id": "client-a",
                    "client_secret": "secret-a",
                    "client_signed_jwt": "signed.jwt.assertion",
                },
            )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert (
            "Use either client secret credentials"
            in response.json()["detail"][0]["msg"]
        )
        assert "client-signed JWT credentials" in response.json()["detail"][0]["msg"]

    async def test_token_rejects_client_signed_jwt_without_client_id(self, monkeypatch):
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={
                    "client_signed_jwt": "signed.jwt.assertion",
                },
            )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "client_id is required" in response.json()["detail"][0]["msg"]
        assert "client-signed JWT authentication" in response.json()["detail"][0]["msg"]

    async def test_token_rejects_partial_secret_credentials(self, monkeypatch):
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={"client_id": "client-a"},
            )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert (
            "Client credentials must be provided via HTTP Basic Auth or form parameters"
            in response.json()["detail"][0]["msg"]
        )

    async def test_token_rejects_missing_credentials_after_bad_basic_auth(
        self, monkeypatch
    ):
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                headers={"Authorization": "Basic ###not-base64###"},
            )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert (
            "Client credentials must be provided" in response.json()["detail"][0]["msg"]
        )

    async def test_token_rejects_missing_keycloak_configuration(self, monkeypatch):
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "")
        _enable_client_credentials_flow(monkeypatch)

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={"client_id": "client-a", "client_secret": "secret-a"},
            )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert (
            "Authorization server is temporarily unavailable"
            in response.json()["detail"][0]["msg"]
        )

    async def test_token_returns_keycloak_json_error_description(self, monkeypatch):
        fake_client = _MockAsyncClient(
            response=_MockResponse(401, {"error_description": "bad credentials"})
        )
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")
        _enable_client_credentials_flow(monkeypatch)
        monkeypatch.setattr(auth_router.httpx, "AsyncClient", lambda **_: fake_client)

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={"client_id": "client-a", "client_secret": "secret-a"},
            )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert response.json()["detail"][0]["msg"] == "bad credentials"

    async def test_token_returns_generic_error_when_keycloak_body_is_not_json(
        self, monkeypatch
    ):
        fake_client = _MockAsyncClient(
            response=_MockResponse(401, json_error=ValueError("not json"))
        )
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")
        _enable_client_credentials_flow(monkeypatch)
        monkeypatch.setattr(auth_router.httpx, "AsyncClient", lambda **_: fake_client)

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={"client_id": "client-a", "client_secret": "secret-a"},
            )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert response.json()["detail"][0]["msg"] == "Authentication failed"

    async def test_token_treats_keycloak_5xx_as_service_unavailable(self, monkeypatch):
        fake_client = _MockAsyncClient(response=_MockResponse(502))
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")
        _enable_client_credentials_flow(monkeypatch)
        monkeypatch.setattr(auth_router.httpx, "AsyncClient", lambda **_: fake_client)

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={"client_id": "client-a", "client_secret": "secret-a"},
            )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

    async def test_token_wraps_request_errors_as_service_unavailable(self, monkeypatch):
        request = httpx.Request("POST", "https://kc.example/token")
        fake_client = _MockAsyncClient(
            error=httpx.RequestError("network down", request=request)
        )
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")
        _enable_client_credentials_flow(monkeypatch)
        monkeypatch.setattr(auth_router.httpx, "AsyncClient", lambda **_: fake_client)

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={"client_id": "client-a", "client_secret": "secret-a"},
            )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert (
            "Authorization server is temporarily unavailable"
            in response.json()["detail"][0]["msg"]
        )

    async def test_token_treats_non_json_200_body_as_service_unavailable(
        self, monkeypatch
    ):
        fake_client = _MockAsyncClient(
            response=_MockResponse(200, json_error=ValueError("not json"))
        )
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")
        _enable_client_credentials_flow(monkeypatch)
        monkeypatch.setattr(auth_router.httpx, "AsyncClient", lambda **_: fake_client)

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={"client_id": "client-a", "client_secret": "secret-a"},
            )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert (
            "Authorization server is temporarily unavailable"
            in response.json()["detail"][0]["msg"]
        )

    async def test_token_treats_non_object_200_body_as_service_unavailable(
        self, monkeypatch
    ):
        fake_client = _MockAsyncClient(
            response=_MockResponse(200, ["not", "an", "object"])
        )
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")
        _enable_client_credentials_flow(monkeypatch)
        monkeypatch.setattr(auth_router.httpx, "AsyncClient", lambda **_: fake_client)

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={"client_id": "client-a", "client_secret": "secret-a"},
            )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert (
            "Authorization server is temporarily unavailable"
            in response.json()["detail"][0]["msg"]
        )

    async def test_token_treats_missing_access_token_as_service_unavailable(
        self, monkeypatch
    ):
        fake_client = _MockAsyncClient(
            response=_MockResponse(200, {"token_type": "bearer", "expires_in": 300})
        )
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")
        _enable_client_credentials_flow(monkeypatch)
        monkeypatch.setattr(auth_router.httpx, "AsyncClient", lambda **_: fake_client)

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={"client_id": "client-a", "client_secret": "secret-a"},
            )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert (
            "Authorization server is temporarily unavailable"
            in response.json()["detail"][0]["msg"]
        )

    async def test_token_treats_empty_access_token_as_service_unavailable(
        self, monkeypatch
    ):
        fake_client = _MockAsyncClient(
            response=_MockResponse(200, {"access_token": ""})
        )
        monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")
        _enable_client_credentials_flow(monkeypatch)
        monkeypatch.setattr(auth_router.httpx, "AsyncClient", lambda **_: fake_client)

        async with AsyncClient(
            transport=ASGITransport(app=app_auth_v1), base_url="http://test"
        ) as client:
            response = await client.post(
                "/token",
                data={"client_id": "client-a", "client_secret": "secret-a"},
            )

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert (
            "Authorization server is temporarily unavailable"
            in response.json()["detail"][0]["msg"]
        )


def _signed_jwt(headers: dict | None = None) -> str:
    """A decodable JWT: only its header matters, Keycloak (mocked) checks the signature."""
    return jwt.encode(
        {"iss": "client-a", "sub": "client-a"},
        "test-key-not-a-secret-32-bytes-long",
        algorithm="HS256",
        headers=headers,
    )


def _token_client(monkeypatch, status_code: int = 200) -> _MockAsyncClient:
    payload = (
        {"access_token": "assertion-token", "token_type": "Bearer", "expires_in": 300}
        if status_code == 200
        else {"error": "invalid_client", "error_description": "Invalid client"}
    )
    fake_client = _MockAsyncClient(response=_MockResponse(status_code, payload))
    monkeypatch.setattr(auth_router.settings, "KC_BASE_URL", "https://kc.example")
    monkeypatch.setattr(auth_router.httpx, "AsyncClient", lambda **_: fake_client)
    return fake_client


# Auth v2 requires grant_type, v1 ignores it
V2_GRANT = {"grant_type": "client_credentials"}


async def _post_token(app, data: dict, headers: dict | None = None):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.post("/token", data=data, headers=headers)


@pytest.mark.asyncio
class TestAuthV2RequiresKid:
    """Auth v2 rejects a client-signed JWT without kid, Auth v1 keeps accepting it."""

    @pytest.mark.parametrize(
        "headers",
        [None, {"kid": ""}, {"kid": "   "}],
        ids=["no-kid", "empty-kid", "blank-kid"],
    )
    async def test_v2_rejects_jwt_without_kid(self, monkeypatch, headers):
        fake_client = _token_client(monkeypatch)

        response = await _post_token(
            app_auth_v2,
            {
                **V2_GRANT,
                "client_id": "client-a",
                "client_signed_jwt": _signed_jwt(headers),
            },
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "kid (key ID) is required" in response.json()["detail"][0]["msg"]
        assert fake_client.calls == []

    async def test_v2_rejects_jwt_with_non_string_kid(self, monkeypatch):
        fake_client = _token_client(monkeypatch)
        # Built by hand, PyJWT refuses to encode a non-string kid
        header = base64.urlsafe_b64encode(b'{"alg":"HS256","kid":123}').rstrip(b"=")
        assertion = f"{header.decode()}.e30.c2ln"

        response = await _post_token(
            app_auth_v2,
            {**V2_GRANT, "client_id": "client-a", "client_signed_jwt": assertion},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "kid (key ID) is required" in response.json()["detail"][0]["msg"]
        assert fake_client.calls == []

    async def test_v2_forwards_jwt_with_kid(self, monkeypatch):
        fake_client = _token_client(monkeypatch)
        assertion = _signed_jwt({"kid": "client-a-key-1"})

        response = await _post_token(
            app_auth_v2,
            {**V2_GRANT, "client_id": "client-a", "client_signed_jwt": assertion},
        )

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["access_token"] == "assertion-token"
        assert fake_client.calls[0]["data"]["client_assertion"] == assertion

    async def test_v2_leaves_unknown_kid_to_keycloak(self, monkeypatch):
        """SDEP checks presence only, Keycloak rejects a kid that matches no key."""
        fake_client = _token_client(monkeypatch, status_code=400)

        response = await _post_token(
            app_auth_v2,
            {
                **V2_GRANT,
                "client_id": "client-a",
                "client_signed_jwt": _signed_jwt({"kid": "unknown"}),
            },
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert len(fake_client.calls) == 1

    async def test_v2_leaves_undecodable_jwt_to_keycloak(self, monkeypatch):
        fake_client = _token_client(monkeypatch, status_code=400)

        response = await _post_token(
            app_auth_v2,
            {
                **V2_GRANT,
                "client_id": "client-a",
                "client_signed_jwt": "signed.jwt.assertion",
            },
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert (
            fake_client.calls[0]["data"]["client_assertion"] == "signed.jwt.assertion"
        )

    async def test_v2_secret_credentials_need_no_kid(self, monkeypatch):
        fake_client = _token_client(monkeypatch)
        _enable_client_credentials_flow(monkeypatch)

        response = await _post_token(
            app_auth_v2,
            {**V2_GRANT, "client_id": "client-a", "client_secret": "secret-a"},
        )

        assert response.status_code == status.HTTP_200_OK
        assert fake_client.calls[0]["data"]["client_secret"] == "secret-a"

    @pytest.mark.parametrize(
        "grant",
        [{}, {"grant_type": "password"}],
        ids=["missing", "other-grant"],
    )
    async def test_v2_requires_client_credentials_grant_type(self, monkeypatch, grant):
        fake_client = _token_client(monkeypatch)

        response = await _post_token(
            app_auth_v2,
            {
                **grant,
                "client_id": "client-a",
                "client_signed_jwt": _signed_jwt({"kid": "k1"}),
            },
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.json()["detail"] == [
            {
                "msg": "grant_type must be client_credentials",
                "type": "validation_error",
                "loc": ["body", "grant_type"],
            }
        ]
        assert fake_client.calls == []

    async def test_v1_ignores_grant_type(self, monkeypatch):
        """v1 accepts a missing or other grant_type, and asks Keycloak for client_credentials."""
        fake_client = _token_client(monkeypatch)

        response = await _post_token(
            app_auth_v1,
            {
                "grant_type": "password",
                "client_id": "client-a",
                "client_signed_jwt": _signed_jwt(),
            },
        )

        assert response.status_code == status.HTTP_200_OK
        assert fake_client.calls[0]["data"]["grant_type"] == "client_credentials"

    async def test_v1_still_accepts_jwt_without_kid(self, monkeypatch):
        fake_client = _token_client(monkeypatch)
        assertion = _signed_jwt()

        response = await _post_token(
            app_auth_v1, {"client_id": "client-a", "client_signed_jwt": assertion}
        )

        assert response.status_code == status.HTTP_200_OK
        assert fake_client.calls[0]["data"]["client_assertion"] == assertion
