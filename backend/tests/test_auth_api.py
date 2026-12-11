"""HTTP 契约：登录、刷新、登出之后谁能访问、谁被挡回去。"""

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app

from .conftest import clear_login_codes


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


def _code_for(client: TestClient, email: str) -> str:
    response = client.post("/api/auth/code", json={"email": email})
    assert response.status_code == 200, response.text
    code = response.json()["debug_code"]
    assert code and len(code) == 6
    return code


def _login(client: TestClient, email: str) -> dict:
    code = _code_for(client, email)
    response = client.post("/api/auth/verify", json={"email": email, "code": code})
    assert response.status_code == 200, response.text
    return response.json()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_requesting_a_code_returns_how_long_it_lives(client: TestClient) -> None:
    response = client.post("/api/auth/code", json={"email": "api-code@example.com"})

    assert response.status_code == 200
    body = response.json()
    assert body["sent"] is True
    assert body["expires_in_seconds"] == settings.login_code_ttl_minutes * 60
    assert body["resend_after_seconds"] == settings.login_code_resend_seconds


def test_resending_within_a_minute_is_rejected(client: TestClient) -> None:
    client.post("/api/auth/code", json={"email": "api-spam@example.com"})

    response = client.post("/api/auth/code", json={"email": "api-spam@example.com"})

    assert response.status_code == 429
    assert response.json()["code"] == "code_throttled"
    assert response.json()["retry_after_seconds"] > 0
    assert response.headers["Retry-After"]


def test_verify_returns_a_token_pair_and_me_works(client: TestClient) -> None:
    pair = _login(client, "api-login@example.com")

    assert pair["token_type"] == "bearer"
    assert pair["expires_in"] == settings.access_token_minutes * 60
    assert pair["user"]["email"] == "api-login@example.com"

    response = client.get("/api/auth/me", headers=_auth(pair["access_token"]))
    assert response.status_code == 200
    assert response.json()["email"] == "api-login@example.com"


def test_malformed_email_gets_the_same_error_envelope(client: TestClient) -> None:
    response = client.post("/api/auth/code", json={"email": "not-an-email"})

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"
    assert isinstance(response.json()["message"], str)


def test_wrong_code_is_401_invalid_code(client: TestClient) -> None:
    client.post("/api/auth/code", json={"email": "api-wrong@example.com"})

    response = client.post(
        "/api/auth/verify", json={"email": "api-wrong@example.com", "code": "000000"}
    )

    assert response.status_code == 401
    assert response.json()["code"] == "invalid_code"


def test_me_without_a_token_is_401(client: TestClient) -> None:
    response = client.get("/api/auth/me")

    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_refresh_rotates_and_reuse_kills_the_chain(client: TestClient) -> None:
    pair = _login(client, "api-rotate@example.com")

    rotated = client.post("/api/auth/refresh", json={"refresh_token": pair["refresh_token"]})
    assert rotated.status_code == 200
    assert rotated.json()["refresh_token"] != pair["refresh_token"]

    reused = client.post("/api/auth/refresh", json={"refresh_token": pair["refresh_token"]})
    assert reused.status_code == 401
    assert reused.json()["code"] == "refresh_token_reused"

    after = client.post(
        "/api/auth/refresh", json={"refresh_token": rotated.json()["refresh_token"]}
    )
    assert after.status_code == 401


def test_logout_kills_the_current_device_immediately(client: TestClient) -> None:
    phone = _login(client, "api-logout@example.com")
    clear_login_codes("api-logout@example.com")
    laptop = _login(client, "api-logout@example.com")

    response = client.post("/api/auth/logout", json={"refresh_token": phone["refresh_token"]})
    assert response.status_code == 204

    assert client.get("/api/auth/me", headers=_auth(phone["access_token"])).status_code == 401
    assert client.get("/api/auth/me", headers=_auth(laptop["access_token"])).status_code == 200


def test_email_is_normalized_before_account_lookup(client: TestClient) -> None:
    first = _login(client, "API-Case@Example.com")
    clear_login_codes("api-case@example.com")
    second = _login(client, "api-case@example.com")

    assert first["user"]["id"] == second["user"]["id"]
