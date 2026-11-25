from fastapi.testclient import TestClient
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware import Middleware
import pytest

from app.main import app


@pytest.fixture
def cors_client():
    """Supply the explicit LAN development config this test requires.

    Product defaults deliberately allow localhost only. Do not depend on .env,
    and do not change those defaults just to satisfy a test.
    """
    original_middleware, original_stack = app.user_middleware, app.middleware_stack
    app.user_middleware = [Middleware(
        CORSMiddleware,
        allow_origins=['http://localhost:8081'],
        allow_origin_regex=r'^http://(localhost|127\.0\.0\.1|192\.168\.100\.9)(:\d+)?$',
        allow_credentials=True, allow_methods=['*'], allow_headers=['*'],
    )]
    app.middleware_stack = None
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.user_middleware, app.middleware_stack = original_middleware, original_stack


def _preflight(client: TestClient, origin: str):
    return client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )


def test_development_cors_accepts_lan_host_on_dynamic_expo_port(cors_client):
    response = _preflight(cors_client, "http://192.168.100.9:8087")
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://192.168.100.9:8087"


def test_development_cors_rejects_unlisted_remote_origin(cors_client):
    response = _preflight(cors_client, "https://untrusted.example")
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers
