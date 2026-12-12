"""
Scalability, Readiness Probe, Company-Scoped Redis Cache, Rate Limit & Concurrency Tests.
"""

from __future__ import annotations

import asyncio
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import BigInteger
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from app.core.database import get_db
from app.core.redis_cache import CentralizedCacheManager
from app.core.security import create_access_token
from app.infrastructure.db.models import AdminUserModel, UserSessionModel
from app.main import app


@pytest.mark.asyncio
async def test_health_probes_and_observability_metrics():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(lambda sc: [t.create(sc, checkfirst=True) for t in (AdminUserModel.__table__, UserSessionModel.__table__)])
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with Session() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    adm_tok = create_access_token(
        subject=str(uuid.uuid4()),
        tenant_id=str(uuid.uuid4()),
        roles=["ADMIN"],
        company_ref_id=1,
        user_type_ref_id=1,
    )
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            live = await client.get("/health/live")
            assert live.status_code == 200 and live.json()["status"] == "ALIVE"

            ready = await client.get("/health/ready")
            assert ready.status_code == 200 and ready.json()["status"] == "READY"

            # Graceful shutdown sets 503 on readiness so LB stops routing new traffic
            app.state.is_shutting_down = True
            draining = await client.get("/health/ready")
            assert draining.status_code == 503
            app.state.is_shutting_down = False

            # Metrics require admin auth
            unauth_m = await client.get("/api/v1/observability/metrics")
            assert unauth_m.status_code == 401

            auth_m = await client.get("/api/v1/observability/metrics", headers={"Authorization": f"Bearer {adm_tok}"})
            assert auth_m.status_code == 200
            body = auth_m.json()
            assert "metrics" in body and "db_pool" in body and "redis" in body
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_company_scoped_cache_and_replay_protection():
    await CentralizedCacheManager.set_json(1, "dashboard", "summary", {"total": 100}, ttl_sec=60)
    await CentralizedCacheManager.set_json(2, "dashboard", "summary", {"total": 999}, ttl_sec=60)

    c1 = await CentralizedCacheManager.get_json(1, "dashboard", "summary")
    c2 = await CentralizedCacheManager.get_json(2, "dashboard", "summary")
    assert c1["total"] == 100 and c2["total"] == 999

    nonce = f"n-{uuid.uuid4().hex}"
    assert await CentralizedCacheManager.check_and_record_nonce(1, nonce, ttl_sec=60) is True
    assert await CentralizedCacheManager.check_and_record_nonce(1, nonce, ttl_sec=60) is False
    # Same nonce in Company 2 is isolated by company prefix
    assert await CentralizedCacheManager.check_and_record_nonce(2, nonce, ttl_sec=60) is True
