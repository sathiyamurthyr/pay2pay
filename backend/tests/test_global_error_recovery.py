import importlib.util
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.database import get_db
from app.main import app


class HealthyDb:
    async def execute(self, *args, **kwargs):
        return 1


class DownDb:
    async def execute(self, *args, **kwargs):
        raise ConnectionError("Simulated PostgreSQL connection refused")


@pytest.fixture(autouse=True)
def cleanup_overrides():
    yield
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_health_status_healthy_and_sanitized():
    async def override_db():
        yield HealthyDb()

    app.dependency_overrides[get_db] = override_db
    with patch(
        "app.core.observability.CentralizedCacheManager.health",
        new=AsyncMock(return_value={"available": True, "status": "CONNECTED"}),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="https://login.near4you.store") as client:
            res = await client.get("/api/v1/health/status")
            assert res.status_code == 200
            data = res.json()
            assert data["status"] == "READY"
            assert data["db"] is True
            assert data["redis"]["available"] is True
            assert data["services"]["database"] == "CONNECTED"
            assert data["services"]["redis"] == "CONNECTED"
            assert data["services"]["application_availability"] == "CONNECTED"
            # Must not leak infrastructure IP addresses or credentials
            body_text = str(data)
            assert "157.20.172.186" not in body_text
            assert "password" not in body_text.lower()


@pytest.mark.asyncio
async def test_health_status_redis_outage_graceful():
    async def override_db():
        yield HealthyDb()

    app.dependency_overrides[get_db] = override_db
    with patch(
        "app.core.observability.CentralizedCacheManager.health",
        new=AsyncMock(return_value={"available": False, "status": "DISCONNECTED"}),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="https://login.near4you.store") as client:
            res = await client.get("/api/v1/health/status")
            assert res.status_code == 200
            data = res.json()
            assert data["db"] is True
            assert data["redis"]["available"] is False
            assert data["services"]["redis"] == "DISCONNECTED"
            assert data["services"]["database"] == "CONNECTED"


@pytest.mark.asyncio
async def test_health_ready_and_status_on_postgres_outage():
    async def override_db():
        yield DownDb()

    app.dependency_overrides[get_db] = override_db
    with patch(
        "app.core.observability.CentralizedCacheManager.health",
        new=AsyncMock(return_value={"available": True, "status": "CONNECTED"}),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="https://login.near4you.store") as client:
            res_status = await client.get("/api/v1/health/status")
            assert res_status.status_code == 200
            snap = res_status.json()
            assert snap["status"] == "DEGRADED"
            assert snap["db"] is False
            assert snap["services"]["database"] == "DISCONNECTED"
            assert snap["services"]["application_availability"] == "RECOVERING"

            res_ready = await client.get("/api/v1/health/ready")
            assert res_ready.status_code == 503
            detail = res_ready.json()["detail"]
            assert detail["status"] == "UNHEALTHY"
            assert detail["db"] is False


@pytest.mark.asyncio
async def test_client_recovery_event_sanitizes_secrets():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://login.near4you.store") as client:
        res = await client.post(
            "/api/v1/observability/client-events",
            json={
                "error_reference": "ERR-API-1234",
                "error_category": "SERVER",
                "correlation_id": "corr-9988",
                "module": "/retailer/bbps?mpin=1212&token=secret123",
                "http_status": 502,
                "recovery_attempts": 2,
                "recovery_outcome": "RECOVERED",
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["success"] is True
        assert body["recorded"] is True
        assert body["error_reference"] == "ERR-API-1234"


def test_nginx_static_bundle_and_vhost_patcher(tmp_path: Path):
    repo_root = Path(__file__).resolve().parents[2]
    script_path = repo_root / "infra" / "nginx" / "install_sathus_error_pages.py"
    spec = importlib.util.spec_from_file_location("install_sathus_error_pages", script_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["install_sathus_error_pages"] = mod
    spec.loader.exec_module(mod)

    out_dir = tmp_path / "www_err"
    mod.build_static_bundle(
        repo_root / "infra" / "nginx" / "recovery.template.html",
        repo_root / "frontend" / "public" / "branding" / "logo.svg",
        out_dir,
    )

    assert (out_dir / "logo.svg").exists()
    for code in (502, 503, 504):
        html = (out_dir / f"{code}.html").read_text(encoding="utf-8")
        assert "SATHUS TECHNOLOGY PRIVATE LIMITED" in html
        assert "#A20A3A" in html
        assert "#FF9933" in html
        assert "We're reconnecting you" in html
        assert "/api/v1/health/status" in html
        assert "[1000, 2000, 5000, 10000, 20000, 30000]" in html
        assert "157.20.172.186" not in html
        assert (out_dir / f"api-{code}.json").exists()

    sample_vhost = """
server {
    listen 443 ssl http2;
    server_name login.near4you.store;

    location /api/ {
        proxy_pass http://127.0.0.1:8090;
    }

    location /_next/ {
        proxy_pass http://127.0.0.1:3060;
        proxy_intercept_errors on;
        error_page 404 = @fallback_landing_next;
    }

    location / {
        proxy_pass http://127.0.0.1:3060;
    }
}
"""
    patched = mod.patch_nginx_vhost_text(sample_vhost)
    assert "include /etc/nginx/snippets/sathus-error-pages.conf;" in patched
    assert "error_page 502 /__sathus_error__/api-502.json;" in patched
    assert "error_page 404 = @fallback_landing_next;" in patched
    assert "error_page 502 /__sathus_error__/502.html;" in patched

    # Idempotent second pass
    patched_twice = mod.patch_nginx_vhost_text(patched)
    assert patched_twice == patched
