"""
Multi-company branding & theme isolation tests for /api/v1/companies/branding.
"""

from __future__ import annotations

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
from app.core.security import create_access_token
from app.main import app


@pytest.mark.asyncio
async def test_branding_endpoint_rejects_spoofed_company_ref_id_param():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with Session() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    try:
        tok_cmp1 = create_access_token(
            subject=str(uuid.uuid4()),
            tenant_id=str(uuid.uuid4()),
            roles=["ADMIN"],
            company_ref_id=1,
            user_type_ref_id=1,
        )
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Unauthenticated caller cannot pass company_ref_id_param
            r_unauth = await client.get("/api/v1/companies/branding?company_ref_id_param=2")
            assert r_unauth.status_code == 401

            # Authenticated Company 1 admin cannot access Company 2 branding via company_ref_id_param
            r_cross = await client.get(
                "/api/v1/companies/branding?company_ref_id_param=2",
                headers={"Authorization": f"Bearer {tok_cmp1}"},
            )
            assert r_cross.status_code == 403
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
