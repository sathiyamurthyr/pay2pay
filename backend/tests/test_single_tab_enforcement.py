import asyncio
import time
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from unittest.mock import AsyncMock, patch

from app.core.database import get_db
from app.core.security import create_access_token
from app.core.single_tab_lease import (
    SingleTabLeaseManager,
    TabSessionScope,
    resolve_tab_scope,
)
from app.main import app


from types import SimpleNamespace


class DummyDb:
    def get_bind(self):
        return SimpleNamespace(url="sqlite+aiosqlite:///:memory:")

    async def execute(self, *args, **kwargs):
        class _R:
            def scalar_one_or_none(self):
                return None

            def scalar(self):
                return None

            def first(self):
                return None

            def scalars(self):
                return self

            def all(self):
                return []

        return _R()


@pytest.fixture(autouse=True)
def reset_local_leases():
    SingleTabLeaseManager.clear_local_leases()

    async def override_db():
        yield DummyDb()

    app.dependency_overrides[get_db] = override_db
    with patch("app.core.redis_cache.CentralizedCacheManager._get_redis", new=AsyncMock(return_value=None)):
        yield
    app.dependency_overrides.clear()
    SingleTabLeaseManager.clear_local_leases()


def _make_jwt(
    *,
    sub: str,
    company_ref_id: int = 1,
    user_type_ref_id: int = 2,
    user_ref_id: int = 101,
    role: str = "RETAILER",
    jti: str | None = None,
) -> str:
    return create_access_token(
        subject=sub,
        tenant_id="fa480c2d-2725-43bd-a7ba-6fc60a89a1cb",
        roles=[role],
        jti=jti or str(uuid.uuid4()),
        company_ref_id=company_ref_id,
        user_type_ref_id=user_type_ref_id,
        user_ref_id=user_ref_id,
        role=role,
    )


@pytest.mark.asyncio
async def test_single_tab_lifecycle_and_middleware_enforcement():
    tok = _make_jwt(sub="11111111-1111-1111-1111-111111111111", jti="sess-life-01")
    tab1 = "tab_alpha_11111111"
    tab2 = "tab_bravo_22222222"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://login.near4you.store") as client:
        # 1. Tab 1 claims active ownership -> 200
        r1 = await client.post(
            "/api/v1/session/tab/claim",
            json={"tab_id": tab1, "portal": "RETAILER"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r1.status_code == 200
        assert r1.json()["status"] == "ACTIVE"

        # 2. Same Tab 1 re-registers idempotently -> 200
        r1_dup = await client.post(
            "/api/v1/session/tab/claim",
            json={"tab_id": tab1, "portal": "RETAILER"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r1_dup.status_code == 200

        # 3. Tab 2 attempts claim -> 409 DUPLICATE_TAB_BLOCKED
        r2 = await client.post(
            "/api/v1/session/tab/claim",
            json={"tab_id": tab2, "portal": "RETAILER"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r2.status_code == 409
        assert r2.json()["detail"]["code"] == "DUPLICATE_TAB_BLOCKED"

        # 4. Protected API call from Tab 2 is blocked server-side with 409 (before reaching route)
        blocked_api = await client.get(
            "/api/v1/notifications/recent",
            headers={"Authorization": f"Bearer {tok}", "X-Tab-Id": tab2, "X-Portal-Context": "RETAILER"},
        )
        assert blocked_api.status_code == 409
        assert blocked_api.json()["code"] == "DUPLICATE_TAB_BLOCKED"

        # 5. Heartbeat from Tab 2 is rejected -> 409
        r2_hb = await client.post(
            "/api/v1/session/tab/heartbeat",
            json={"tab_id": tab2, "portal": "RETAILER"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r2_hb.status_code == 409

        # 6. Tab 2 cannot release Tab 1's ownership!
        r2_rel = await client.post(
            "/api/v1/session/tab/release",
            json={"tab_id": tab2, "portal": "RETAILER"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r2_rel.status_code == 200
        assert r2_rel.json()["released"] is False

        # 7. Tab 1 heartbeat still succeeds -> original active tab never interrupted
        r1_hb = await client.post(
            "/api/v1/session/tab/heartbeat",
            json={"tab_id": tab1, "portal": "RETAILER"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r1_hb.status_code == 200

        # 8. Original Tab 1 closes and releases -> Tab 2 can now claim
        r1_rel = await client.post(
            "/api/v1/session/tab/release",
            json={"tab_id": tab1, "portal": "RETAILER"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r1_rel.status_code == 200
        assert r1_rel.json()["released"] is True

        r2_claim_after = await client.post(
            "/api/v1/session/tab/claim",
            json={"tab_id": tab2, "portal": "RETAILER"},
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert r2_claim_after.status_code == 200


@pytest.mark.asyncio
async def test_simultaneous_concurrent_tab_registration():
    tok = _make_jwt(sub="22222222-2222-2222-2222-222222222222", jti="sess-race-01")
    tab_a = "tab_race_aaaa1111"
    tab_b = "tab_race_bbbb2222"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://login.near4you.store") as client:
        res_a, res_b = await asyncio.gather(
            client.post(
                "/api/v1/session/tab/claim",
                json={"tab_id": tab_a, "portal": "RETAILER"},
                headers={"Authorization": f"Bearer {tok}"},
            ),
            client.post(
                "/api/v1/session/tab/claim",
                json={"tab_id": tab_b, "portal": "RETAILER"},
                headers={"Authorization": f"Bearer {tok}"},
            ),
        )
        statuses = sorted([res_a.status_code, res_b.status_code])
        assert statuses == [200, 409]


@pytest.mark.asyncio
async def test_crash_lease_expiry_and_tenant_user_portal_isolation():
    # Crash expiry: 1-second TTL expires so new tab can recover after crash
    scope_ret = TabSessionScope(
        company_ref_id=1,
        user_type_ref_id=2,
        user_ref_id="101",
        user_id="user-101",
        portal="RETAILER",
        session_id="sess-crash",
    )
    ok1, _ = await SingleTabLeaseManager.claim(scope_ret, "tab_crashed_1111", ttl_sec=1)
    assert ok1 is True
    ok2, _ = await SingleTabLeaseManager.claim(scope_ret, "tab_new_after_crash", ttl_sec=30)
    assert ok2 is False

    # Simulate short crash lease expiry (wait >1s)
    await asyncio.sleep(1.15)
    ok3, owner3 = await SingleTabLeaseManager.claim(scope_ret, "tab_new_after_crash", ttl_sec=30)
    assert ok3 is True and owner3 == "tab_new_after_crash"

    # Isolation checks:
    # 1. Another user in the same company
    scope_ret_u2 = TabSessionScope(
        company_ref_id=1,
        user_type_ref_id=2,
        user_ref_id="102",
        user_id="user-102",
        portal="RETAILER",
        session_id="sess-u2",
    )
    # 2. Admin portal vs Retailer portal
    scope_admin = TabSessionScope(
        company_ref_id=1,
        user_type_ref_id=1,
        user_ref_id="101",
        user_id="user-101",
        portal="ADMIN",
        session_id="sess-admin",
    )
    # 3. Different company
    scope_cmp2 = TabSessionScope(
        company_ref_id=2,
        user_type_ref_id=2,
        user_ref_id="101",
        user_id="user-101",
        portal="RETAILER",
        session_id="sess-crash",
    )

    for iso_scope, tid in [
        (scope_ret_u2, "tab_u2_11111111"),
        (scope_admin, "tab_adm_11111111"),
        (scope_cmp2, "tab_cmp2_1111111"),
    ]:
        ok_iso, _ = await SingleTabLeaseManager.claim(iso_scope, tid, ttl_sec=30)
        assert ok_iso is True


@pytest.mark.asyncio
async def test_session_expiration_rejected():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://login.near4you.store") as client:
        r = await client.post(
            "/api/v1/session/tab/claim",
            json={"tab_id": "tab_noauth_11111", "portal": "RETAILER"},
        )
        assert r.status_code == 401
