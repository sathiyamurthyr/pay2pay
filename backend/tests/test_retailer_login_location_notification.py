import os
import sys
import uuid
import smtplib
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"

from app.main import app
from app.core.database import Base, get_db
from app.core.security import hash_password, create_access_token
from app.application.enterprise_auth_service import EnterpriseAuthService
from app.application.kyc_document_reader_service import KycDocumentReaderService
from app.infrastructure.adapters.email_service import EmailService
from app.infrastructure.adapters.global_notification_platform_client import (
    global_notification_platform_client,
)
from app.infrastructure.db.models import RetailerModel, RetailerContactModel, CompanyModel
from app.infrastructure.db.auth_models import (
    AuthUserModel,
    LoginHistoryModel,
    LocationHistoryModel,
    DeviceRegistryModel,
    BrowserRegistryModel,
    OtpTransactionModel,
)


@pytest.fixture
async def isolated_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with session_maker() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield session_maker
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


async def _seed_retailer(
    session_maker,
    *,
    mobile: str,
    email: str,
    password: str,
    tenant_id: uuid.UUID,
    company_id: uuid.UUID,
    company_ref_id: int,
    retailer_ref_id: int,
    retailer_code: str,
    owner_name: str,
) -> tuple[uuid.UUID, str]:
    ret_uuid = uuid.uuid4()
    async with session_maker() as db:
        comp = (
            await db.execute(select(CompanyModel).where(CompanyModel.public_id == company_id))
        ).scalars().first()
        if not comp:
            db.add(
                CompanyModel(
                    public_id=company_id,
                    tenant_id=tenant_id,
                    tenant_code=f"TENANT{company_ref_id}",
                    company_ref_id=company_ref_id,
                    company_code=f"COMP{company_ref_id}",
                    company_name=f"Test Company {company_ref_id}",
                    legal_name=f"Test Company {company_ref_id} Pvt Ltd",
                    status="ACTIVE",
                )
            )

        db.add(
            RetailerModel(
                public_id=ret_uuid,
                tenant_id=tenant_id,
                company_id=company_id,
                tenant_ref_id=1,
                company_ref_id=company_ref_id,
                retailer_ref_id=retailer_ref_id,
                retailer_code=retailer_code,
                store_name=f"{owner_name} Store",
                legal_name=f"{owner_name} Store",
                owner_name=owner_name,
                status="ACTIVE",
                is_active=True,
                is_deleted=False,
            )
        )
        db.add(
            RetailerContactModel(
                public_id=uuid.uuid4(),
                tenant_id=tenant_id,
                company_id=company_id,
                retailer_id=ret_uuid,
                primary_contact=owner_name,
                mobile=mobile,
                email=email,
                is_deleted=False,
            )
        )
        db.add(
            AuthUserModel(
                public_id=uuid.uuid4(),
                tenant_id=tenant_id,
                company_id=company_id,
                tenant_ref_id=1,
                company_ref_id=company_ref_id,
                user_id=ret_uuid,
                mobile_number=mobile,
                full_name=owner_name,
                email=email,
                password_hash=hash_password(password),
                role="RETAILER",
                account_status="ACTIVE",
            )
        )
        await db.commit()
    return ret_uuid, mobile


@pytest.mark.asyncio
async def test_1_to_4_geolocation_granted_denied_unavailable_timeout(isolated_db):
    tenant_id = uuid.uuid4()
    company_id = uuid.uuid4()
    ret_uuid, mobile = await _seed_retailer(
        isolated_db,
        mobile="9811110001",
        email="retailer1@near4you.store",
        password="StrongPassword!99",
        tenant_id=tenant_id,
        company_id=company_id,
        company_ref_id=1,
        retailer_ref_id=101,
        retailer_code="N4U-RET101",
        owner_name="Arun Kumar",
    )

    sent_emails = []

    async def fake_send_email(**kwargs):
        sent_emails.append(kwargs)
        return {"status": "SUCCESS", "delivered": True, "notification_id": f"notif-{len(sent_emails)}"}

    fake_geo = {
        "success": True,
        "country": "India",
        "state": "Tamil Nadu",
        "city": "Chennai",
        "district": "Chennai",
        "postal_code": "600001",
        "formatted_address": "Anna Salai, Chennai, Tamil Nadu, 600001, India",
    }

    with (
        patch.object(
            KycDocumentReaderService,
            "reverse_geocode_coordinates",
            new=AsyncMock(return_value=fake_geo),
        ),
        patch.object(
            global_notification_platform_client,
            "send_retailer_login_notification_email",
            new=AsyncMock(side_effect=fake_send_email),
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            # 1. Permission GRANTED
            login_res = await ac.post(
                "/api/v1/auth/enterprise/login-password",
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
                    "X-Forwarded-For": "49.205.120.11",
                },
                json={
                    "mobile_number": mobile,
                    "password": "StrongPassword!99",
                    "portal_role": "RETAILER",
                    "telemetry": {"defer_notification": True, "location": {"timezone": "Asia/Kolkata"}},
                },
            )
            assert login_res.status_code == 200
            assert "geolocation=(self)" in login_res.headers.get("permissions-policy", "")
            d1 = login_res.json()["data"]
            tok1 = d1["access_token"]
            sess1 = d1["session_id"]

            tele1 = await ac.post(
                "/api/v1/auth/enterprise/telemetry",
                headers={
                    "Authorization": f"Bearer {tok1}",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
                    "X-Forwarded-For": "49.205.120.11",
                },
                json={
                    "session_id": sess1,
                    "login_event_id": d1["login_event_id"],
                    "location": {
                        "latitude": 13.0827,
                        "longitude": 80.2707,
                        "accuracy_meters": 14.5,
                        "captured_at": "2026-12-14T13:15:00Z",
                        "permission_status": "GRANTED",
                        "timezone": "Asia/Kolkata",
                    },
                },
            )
            assert tele1.status_code == 200
            t1_data = tele1.json()
            assert t1_data["permission_status"] == "GRANTED"
            assert t1_data["capture_source"] == "BROWSER_GPS"
            assert t1_data["location"]["city"] == "Chennai"
            assert t1_data["location"]["postal_code"] == "600001"
            assert len(sent_emails) == 1
            assert sent_emails[0]["latitude"] == 13.0827
            assert sent_emails[0]["ip_address"] == "49.205.120.11"

            # 2, 3, 4: Permission DENIED, UNAVAILABLE, TIMEOUT (must succeed without fake coords)
            for status_case in ("DENIED", "UNAVAILABLE", "TIMEOUT"):
                r_login = await ac.post(
                    "/api/v1/auth/enterprise/login-password",
                    headers={"X-Forwarded-For": "103.21.58.4"},
                    json={
                        "mobile_number": mobile,
                        "password": "StrongPassword!99",
                        "portal_role": "RETAILER",
                        "telemetry": {"defer_notification": True},
                    },
                )
                assert r_login.status_code == 200
                ld = r_login.json()["data"]
                r_tele = await ac.post(
                    "/api/v1/auth/enterprise/telemetry",
                    headers={"Authorization": f"Bearer {ld['access_token']}", "X-Forwarded-For": "103.21.58.4"},
                    json={
                        "session_id": ld["session_id"],
                        "location": {
                            "latitude": None,
                            "longitude": None,
                            "permission_status": status_case,
                            "timezone": "Asia/Kolkata",
                        },
                    },
                )
                assert r_tele.status_code == 200
                rj = r_tele.json()
                assert rj["permission_status"] == status_case
                assert rj["capture_source"] == "NONE"
                assert rj["location"]["latitude"] is None
                assert rj["location"]["longitude"] is None

    async with isolated_db() as db:
        locs = (await db.execute(select(LocationHistoryModel).where(LocationHistoryModel.user_id == ret_uuid))).scalars().all()
        assert len(locs) == 4
        assert locs[0].latitude == 13.0827
        for denied_loc in locs[1:]:
            assert denied_loc.latitude is None
            assert denied_loc.longitude is None
            assert denied_loc.capture_source == "NONE"


@pytest.mark.asyncio
async def test_5_to_8_device_and_browser_detection_matrix():
    # 5. Android Mobile Chrome
    android_ua = (
        "Mozilla/5.0 (Linux; Android 14; SM-S918B Build/UP1A.231005.007) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.6778.135 Mobile Safari/537.36"
    )
    a = EnterpriseAuthService.parse_user_agent(android_ua)
    assert a["device_type"] == "Mobile"
    assert a["os_name"] == "Android"
    assert a["os_version"] == "14"
    assert a["browser_name"] == "Chrome"
    assert a["browser_version"] == "131.0.6778.135"
    assert a["device_model"] == "SM-S918B"

    # 6. iPhone Safari
    iphone_ua = (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4_1 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Mobile/15E148 Safari/604.1"
    )
    i = EnterpriseAuthService.parse_user_agent(iphone_ua)
    assert i["device_type"] == "Mobile"
    assert i["os_name"] == "iOS"
    assert i["os_version"] == "17.4.1"
    assert i["browser_name"] == "Safari"
    assert i["browser_version"] == "17.4.1"
    assert i["device_model"] == "iPhone"

    # 7. Windows Chrome
    win_ua = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )
    w = EnterpriseAuthService.parse_user_agent(win_ua)
    assert w["device_type"] == "Desktop"
    assert w["os_name"] == "Windows"
    assert w["os_version"] == "10/11"
    assert w["browser_name"] == "Chrome"
    assert w["browser_version"] == "131.0.0.0"
    assert w["device_model"] == "Unknown"

    # 8. Tablet (iPad and Android Tablet)
    ipad_ua = (
        "Mozilla/5.0 (iPad; CPU OS 17_4 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"
    )
    t1 = EnterpriseAuthService.parse_user_agent(ipad_ua)
    assert t1["device_type"] == "Tablet"
    assert t1["os_name"] == "iPadOS"
    assert t1["device_model"] == "iPad"

    android_tab_ua = (
        "Mozilla/5.0 (Linux; Android 13; SM-X710) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
    )
    t2 = EnterpriseAuthService.parse_user_agent(android_tab_ua)
    assert t2["device_type"] == "Tablet"
    assert t2["os_name"] == "Android"
    assert t2["device_model"] == "SM-X710"


@pytest.mark.asyncio
async def test_9_to_11_email_success_failure_retry_and_deduplication(isolated_db):
    tenant_id = uuid.uuid4()
    company_id = uuid.uuid4()
    _, mobile = await _seed_retailer(
        isolated_db,
        mobile="9822220002",
        email="owner@smspay.store",
        password="RetailerLogin!2026",
        tenant_id=tenant_id,
        company_id=company_id,
        company_ref_id=2,
        retailer_ref_id=202,
        retailer_code="SMSP-202",
        owner_name="Priya Nair",
    )

    # Test 9: Email content + no secrets + exact subject + unavailable message
    c_granted = global_notification_platform_client.build_retailer_login_notification_email_content(
        retailer_name="Priya Nair",
        retailer_id="SMSP-202",
        login_timestamp=datetime(2026, 12, 14, 13, 30, 0, tzinfo=timezone.utc),
        timezone_name="Asia/Kolkata",
        device_type="Mobile",
        os_name="Android",
        os_version="14",
        browser_name="Chrome",
        browser_version="131.0.6778.135",
        ip_address="49.205.120.11",
        permission_status="GRANTED",
        capture_source="BROWSER_GPS",
        latitude=13.0827,
        longitude=80.2707,
        accuracy_meters=12.0,
        location_address="MG Road, Chennai",
        city="Chennai",
        state="Tamil Nadu",
        country="India",
        postal_code="600001",
        company_context=2,
    )
    assert c_granted["subject"] == "New Login Detected – Retailer Account"
    assert "Priya Nair" in c_granted["html_body"]
    assert "SMSP-202" in c_granted["html_body"]
    assert "13.082700, 80.270700" in c_granted["html_body"]
    assert "±12.0 m" in c_granted["html_body"]
    assert "49.205.120.11" in c_granted["html_body"]
    assert "IST" in c_granted["html_body"]
    assert "password" in c_granted["html_body"].lower()  # security reminder only, no secret value
    assert "RetailerLogin!2026" not in c_granted["html_body"]

    c_denied = global_notification_platform_client.build_retailer_login_notification_email_content(
        retailer_name="Priya Nair",
        retailer_id="SMSP-202",
        permission_status="DENIED",
        capture_source="NONE",
        company_context=2,
    )
    assert "Current device location was not shared or could not be determined." in c_denied["html_body"]
    assert "Current device location was not shared or could not be determined." in c_denied["plain_text"]

    # Test 10: Email provider failure must NOT block login & retries are executed
    smtp_service = EmailService(
        smtp_server="smtp.invalid.local",
        smtp_port=587,
        smtp_username="alerts@smspay.store",
        smtp_password="app-password",
        from_email="alerts@smspay.store",
        from_name="SMSPAY",
    )
    with (
        patch.object(smtplib, "SMTP", side_effect=OSError("SMTP 587 down")),
        patch.object(smtplib, "SMTP_SSL", side_effect=OSError("SMTP 465 down")),
        patch.object(
            global_notification_platform_client,
            "send_retailer_login_notification_email",
            wraps=global_notification_platform_client.send_retailer_login_notification_email,
        ),
    ):
        fail_res = smtp_service.send_login_notification_email_sync(
            recipient_email="owner@smspay.store",
            subject=c_granted["subject"],
            html_body=c_granted["html_body"],
            plain_text=c_granted["plain_text"],
            max_attempts=2,
        )
        assert fail_res["status"] == "FAILED"
        assert fail_res["delivered"] is False

    # Test 11: Duplicate callbacks & duplicate email prevention
    email_calls = []

    async def count_email(**kwargs):
        email_calls.append(kwargs)
        return {"status": "SUCCESS", "delivered": True, "notification_id": "n-once"}

    with (
        patch.object(
            KycDocumentReaderService,
            "reverse_geocode_coordinates",
            new=AsyncMock(return_value={"success": True, "city": "Chennai", "state": "Tamil Nadu", "country": "India", "postal_code": "600001", "formatted_address": "Chennai, TN"}),
        ),
        patch.object(
            global_notification_platform_client,
            "send_retailer_login_notification_email",
            new=AsyncMock(side_effect=count_email),
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            r_login = await ac.post(
                "/api/v1/auth/enterprise/login-password",
                json={
                    "mobile_number": mobile,
                    "password": "RetailerLogin!2026",
                    "portal_role": "RETAILER",
                    "telemetry": {"defer_notification": True},
                },
            )
            assert r_login.status_code == 200
            ld = r_login.json()["data"]

            # Repeated callback (simulates React StrictMode double-render / duplicate retry)
            for _ in range(3):
                r_dup = await ac.post(
                    "/api/v1/auth/enterprise/telemetry",
                    headers={"Authorization": f"Bearer {ld['access_token']}"},
                    json={
                        "session_id": ld["session_id"],
                        "location": {
                            "latitude": 13.0827,
                            "longitude": 80.2707,
                            "accuracy_meters": 10.0,
                            "permission_status": "GRANTED",
                        },
                    },
                )
                assert r_dup.status_code == 200

            assert len(email_calls) == 1

    async with isolated_db() as db:
        loc_count = (
            await db.execute(
                select(func.count(LocationHistoryModel.id)).where(
                    LocationHistoryModel.session_id == ld["session_id"]
                )
            )
        ).scalar_one()
        assert loc_count == 1


@pytest.mark.asyncio
async def test_12_and_13_multi_tenant_isolation_and_session_expiry(isolated_db):
    t1 = uuid.uuid4()
    c1 = uuid.uuid4()
    t2 = uuid.uuid4()
    c2 = uuid.uuid4()

    ret1_id, mob1 = await _seed_retailer(
        isolated_db,
        mobile="9833330001",
        email="r1@near4you.store",
        password="PassTenantOne!1",
        tenant_id=t1,
        company_id=c1,
        company_ref_id=1,
        retailer_ref_id=301,
        retailer_code="RET-T1",
        owner_name="Tenant One Retailer",
    )
    ret2_id, mob2 = await _seed_retailer(
        isolated_db,
        mobile="9833330002",
        email="r2@smspay.store",
        password="PassTenantTwo!2",
        tenant_id=t2,
        company_id=c2,
        company_ref_id=2,
        retailer_ref_id=302,
        retailer_code="RET-T2",
        owner_name="Tenant Two Retailer",
    )

    with (
        patch.object(
            KycDocumentReaderService,
            "reverse_geocode_coordinates",
            new=AsyncMock(return_value={"success": True, "city": "Mumbai", "state": "Maharashtra", "country": "India", "postal_code": "400001", "formatted_address": "Mumbai, MH"}),
        ),
        patch.object(
            global_notification_platform_client,
            "send_retailer_login_notification_email",
            new=AsyncMock(return_value={"status": "SUCCESS", "delivered": True, "notification_id": "ok"}),
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            r1 = await ac.post(
                "/api/v1/auth/enterprise/login-password",
                json={"mobile_number": mob1, "password": "PassTenantOne!1", "portal_role": "RETAILER", "telemetry": {"defer_notification": True}},
            )
            r2 = await ac.post(
                "/api/v1/auth/enterprise/login-password",
                json={"mobile_number": mob2, "password": "PassTenantTwo!2", "portal_role": "RETAILER", "telemetry": {"defer_notification": True}},
            )
            assert r1.status_code == 200 and r2.status_code == 200
            d1, d2 = r1.json()["data"], r2.json()["data"]

            # Unauthenticated session binding must fail 401 (use fresh client without cookies)
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anon_ac:
                unauth = await anon_ac.post(
                    "/api/v1/auth/enterprise/telemetry",
                    json={"session_id": d1["session_id"], "location": {"latitude": 19.076, "longitude": 72.877, "permission_status": "GRANTED"}},
                )
                assert unauth.status_code == 401

            # Cross-tenant / cross-user session binding must fail 403
            cross = await ac.post(
                "/api/v1/auth/enterprise/telemetry",
                headers={"Authorization": f"Bearer {d2['access_token']}"},
                json={"session_id": d1["session_id"], "location": {"latitude": 19.076, "longitude": 72.877, "permission_status": "GRANTED"}},
            )
            assert cross.status_code == 403

            # Each user saves their own location
            ok1 = await ac.post(
                "/api/v1/auth/enterprise/telemetry",
                headers={"Authorization": f"Bearer {d1['access_token']}"},
                json={"session_id": d1["session_id"], "location": {"latitude": 19.076, "longitude": 72.877, "permission_status": "GRANTED"}},
            )
            assert ok1.status_code == 200

            # Login history endpoint enforces strict tenant/user isolation
            hist1 = await ac.get(
                "/api/v1/auth/enterprise/login-history",
                headers={"Authorization": f"Bearer {d1['access_token']}"},
            )
            hist2 = await ac.get(
                "/api/v1/auth/enterprise/login-history",
                headers={"Authorization": f"Bearer {d2['access_token']}"},
            )
            assert hist1.status_code == 200 and hist2.status_code == 200
            sids1 = {x["session_id"] for x in hist1.json()["items"]}
            sids2 = {x["session_id"] for x in hist2.json()["items"]}
            assert d1["session_id"] in sids1 and d2["session_id"] not in sids1
            assert d2["session_id"] in sids2 and d1["session_id"] not in sids2

            # Test 13: Expired JWT cannot bind location; re-login issues new session
            expired_tok = create_access_token(
                subject=str(ret1_id),
                tenant_id=str(t1),
                company_id=str(c1),
                roles=["RETAILER"],
                expires_delta=timedelta(seconds=-10),
            )
            exp_res = await ac.post(
                "/api/v1/auth/enterprise/telemetry",
                headers={"Authorization": f"Bearer {expired_tok}"},
                json={"session_id": d1["session_id"], "location": {"permission_status": "DENIED"}},
            )
            assert exp_res.status_code == 401

            relogin = await ac.post(
                "/api/v1/auth/enterprise/login-password",
                json={"mobile_number": mob1, "password": "PassTenantOne!1", "portal_role": "RETAILER"},
            )
            assert relogin.status_code == 200
            assert relogin.json()["data"]["session_id"] != d1["session_id"]


@pytest.mark.asyncio
async def test_otp_and_biometric_login_location_and_email(isolated_db):
    tenant_id = uuid.uuid4()
    company_id = uuid.uuid4()
    ret_uuid, mobile = await _seed_retailer(
        isolated_db,
        mobile="9844440004",
        email="otp_bio@pay2pay.in",
        password="OtpBioPassword!1",
        tenant_id=tenant_id,
        company_id=company_id,
        company_ref_id=47,
        retailer_ref_id=404,
        retailer_code="P2P-404",
        owner_name="Kavitha Rao",
    )

    async with isolated_db() as db:
        db.add(
            OtpTransactionModel(
                public_id=uuid.uuid4(),
                tenant_id=tenant_id,
                company_id=company_id,
                otp_id=f"OTP-{uuid.uuid4().hex[:8]}",
                mobile_number=mobile,
                otp_code_hash="654321",
                channel="WHATSAPP",
                purpose="LOGIN",
                is_verified=False,
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
            )
        )
        await db.commit()

    sent_emails = []

    async def capture_email(**kwargs):
        sent_emails.append(kwargs)
        return {"status": "SUCCESS", "delivered": True, "notification_id": f"n-{len(sent_emails)}"}

    with (
        patch.object(
            KycDocumentReaderService,
            "reverse_geocode_coordinates",
            new=AsyncMock(return_value={"success": True, "city": "Bengaluru", "state": "Karnataka", "country": "India", "postal_code": "560001", "formatted_address": "MG Road, Bengaluru"}),
        ),
        patch.object(
            global_notification_platform_client,
            "send_retailer_login_notification_email",
            new=AsyncMock(side_effect=capture_email),
        ),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            otp_res = await ac.post(
                "/api/v1/auth/enterprise/login-otp/verify",
                headers={
                    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4_1 like Mac OS X) AppleWebKit/605.1.15 Version/17.4.1 Mobile/15E148 Safari/604.1",
                    "X-Forwarded-For": "106.51.12.9",
                },
                json={
                    "mobile_number": mobile,
                    "otp_code": "654321",
                    "portal_role": "RETAILER",
                    "telemetry": {
                        "location": {
                            "latitude": 12.9716,
                            "longitude": 77.5946,
                            "accuracy_meters": 18.0,
                            "permission_status": "GRANTED",
                            "timezone": "Asia/Kolkata",
                        }
                    },
                },
            )
            assert otp_res.status_code == 200
            otp_data = otp_res.json()["data"]
            assert otp_data["login_event_id"] is not None

            bio_res = await ac.post(
                "/api/v1/auth/enterprise/biometric/verify",
                headers={
                    "User-Agent": "Mozilla/5.0 (Linux; Android 14; SM-S918B Build/UP1A.231005.007) AppleWebKit/537.36 Chrome/131.0.6778.135 Mobile Safari/537.36",
                    "X-Forwarded-For": "106.51.12.10",
                },
                json={
                    "mobile_number": mobile,
                    "portal_role": "RETAILER",
                    "telemetry": {
                        "location": {
                            "permission_status": "DENIED",
                            "timezone": "Asia/Kolkata",
                        }
                    },
                },
            )
            assert bio_res.status_code == 200
            bio_data = bio_res.json()["data"]
            assert bio_data["login_event_id"] is not None

            assert len(sent_emails) == 2
            assert sent_emails[0]["os_name"] == "iOS"
            assert sent_emails[0]["browser_name"] == "Safari"
            assert sent_emails[0]["latitude"] == 12.9716
            assert sent_emails[1]["os_name"] == "Android"
            assert sent_emails[1]["device_type"] == "Mobile"
            assert sent_emails[1]["permission_status"] == "DENIED"
            assert sent_emails[1]["latitude"] is None


@pytest.mark.asyncio
async def test_whatsapp_otp_external_api_stopped_keeps_db_record(isolated_db):
    from app.infrastructure.adapters.whatsapp_service import whatsapp_service

    with (
        patch("app.infrastructure.adapters.whatsapp_service.httpx") as mock_wa_httpx,
        patch.object(
            global_notification_platform_client,
            "send_auth_otp_whatsapp",
            new=AsyncMock(),
        ) as mock_plat_wa,
    ):
        wa_direct = await whatsapp_service.send_otp("9855550005", "123456", company_context="NEAR4YOU")
        assert wa_direct["status"] == "DISABLED"
        assert wa_direct["delivered"] is False
        assert wa_direct["disabled"] is True
        mock_wa_httpx.AsyncClient.assert_not_called()
        mock_plat_wa.assert_not_awaited()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            res = await ac.post(
                "/api/v1/auth/enterprise/login-otp/send",
                json={"mobile_number": "9855550005", "channel": "WHATSAPP"},
            )
            assert res.status_code == 200
            body = res.json()
            assert body["status"] == "SUCCESS"
            assert body["data"]["whatsapp_delivery_status"] == "DISABLED"
            mock_wa_httpx.AsyncClient.assert_not_called()
            mock_plat_wa.assert_not_awaited()

        async with isolated_db() as db:
            otp_row = (
                await db.execute(
                    select(OtpTransactionModel).where(OtpTransactionModel.mobile_number == "9855550005")
                )
            ).scalars().first()
            assert otp_row is not None
            assert otp_row.is_verified is False


@pytest.mark.asyncio
async def test_smspay_common_portal_login_password_roles_and_isolation(isolated_db):
    """
    Reproduces POST https://login.smspay.store/api/v1/auth/enterprise/login-password
    with portal_role="COMMON":
    1. SMSPay Retailer (company_ref_id=2) succeeds with 200.
    2. SMSPay Company Admin (company_ref_id=2) succeeds on login.smspay.store with 200
       instead of being misclassified as is_retailer_portal=True (401).
    3. Cross-company account (company_ref_id=1) is still rejected with 401 on login.smspay.store.
    """
    from app.infrastructure.db.models import AdminUserModel

    tenant_smspay = uuid.uuid4()
    comp_smspay = uuid.uuid4()
    tenant_n4y = uuid.uuid4()
    comp_n4y = uuid.uuid4()

    await _seed_retailer(
        isolated_db,
        mobile="9025232475",
        email="ret.smspay@smspay.store",
        password="sa",
        tenant_id=tenant_smspay,
        company_id=comp_smspay,
        company_ref_id=2,
        retailer_ref_id=9201,
        retailer_code="SMS-RET-01",
        owner_name="SMSPay Retailer",
    )
    await _seed_retailer(
        isolated_db,
        mobile="9025232476",
        email="ret.n4y@near4you.store",
        password="sa",
        tenant_id=tenant_n4y,
        company_id=comp_n4y,
        company_ref_id=1,
        retailer_ref_id=9202,
        retailer_code="N4Y-RET-01",
        owner_name="N4Y Retailer",
    )
    async with isolated_db() as db:
        db.add(
            AdminUserModel(
                public_id=uuid.uuid4(),
                tenant_id=tenant_smspay,
                company_id=comp_smspay,
                tenant_ref_id=1,
                company_ref_id=2,
                email="admin9025@smspay.store",
                username="admin9025",
                phone="9025232477",
                hashed_password=hash_password("sa"),
                full_name="SMSPay Admin",
                user_type="ADMIN",
                status="ACTIVE",
                is_deleted=False,
            )
        )
        await db.commit()

    headers = {
        "Host": "login.smspay.store",
        "Origin": "https://login.smspay.store",
        "Referer": "https://login.smspay.store/login",
    }

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. SMSPay Retailer on login.smspay.store (COMMON)
        ret_res = await ac.post(
            "/api/v1/auth/enterprise/login-password",
            headers=headers,
            json={
                "mobile_number": "9025232475",
                "password": "sa",
                "portal_role": "COMMON",
                "captcha_code": "",
                "remember_me": True,
                "trust_device": True,
                "trust_days": 30,
            },
        )
        assert ret_res.status_code == 200
        assert ret_res.json()["data"]["user"]["company_ref_id"] == 2
        assert ret_res.json()["data"]["redirect_url"] == "/retailer/dashboard"

        # 2. SMSPay Admin on login.smspay.store (COMMON) -> previously failed with 401
        adm_res = await ac.post(
            "/api/v1/auth/enterprise/login-password",
            headers=headers,
            json={
                "mobile_number": "9025232477",
                "password": "sa",
                "portal_role": "COMMON",
                "captcha_code": "",
                "remember_me": True,
                "trust_device": True,
                "trust_days": 30,
            },
        )
        assert adm_res.status_code == 200
        assert adm_res.json()["data"]["user"]["company_ref_id"] == 2
        assert adm_res.json()["data"]["redirect_url"] == "/admin/dashboard"

        # 3. Cross-company Near4You account rejected on login.smspay.store
        cross_res = await ac.post(
            "/api/v1/auth/enterprise/login-password",
            headers=headers,
            json={
                "mobile_number": "9025232476",
                "password": "sa",
                "portal_role": "COMMON",
            },
        )
        assert cross_res.status_code == 401


@pytest.mark.asyncio
async def test_workstation_lock_verify_pin_no_403_and_audit_exempt(isolated_db):
    session_maker = isolated_db
    ten_id = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    cmp_id = uuid.UUID("c1111111-1111-1111-1111-111111111111")

    ret_id, _ = await _seed_retailer(
        session_maker,
        mobile="9876543210",
        email="verifypin@near4you.store",
        password="sa",
        tenant_id=ten_id,
        company_id=cmp_id,
        company_ref_id=1,
        retailer_ref_id=101,
        retailer_code="RET-T1-A",
        owner_name="Pin Tester",
    )

    async with session_maker() as db:
        ret = (
            await db.execute(
                select(RetailerModel).where(RetailerModel.public_id == ret_id)
            )
        ).scalars().first()
        ret.mpin_hash = hash_password("1234")
        ret.mpin_locked = True
        ret.mpin_failed_attempts = 5
        await db.commit()

    ret_tok = create_access_token(
        subject=str(ret_id),
        tenant_id=str(ten_id),
        company_id=str(cmp_id),
        roles=["RETAILER"],
        company_ref_id=1,
        tenant_ref_id=1,
        user_type="RETAILER",
        user_type_ref_id=2,
        user_ref_id=101,
        retailer_ref_id=101,
        retailer_code="RET-T1-A",
        mobile="9876543210",
    )
    audit_tok = create_access_token(
        subject=str(uuid.uuid4()),
        tenant_id=str(ten_id),
        company_id=str(cmp_id),
        roles=["AUDIT_USER"],
        company_ref_id=1,
        tenant_ref_id=1,
        user_type="AUDIT_USER",
        user_type_ref_id=5,
        audit_portal_only=True,
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 0. Verify PIN directly while mpin_locked=True and mpin_failed_attempts=5 must NOT return 403
        direct_res = await ac.post(
            "/api/v1/auth/verify-pin",
            headers={"Authorization": f"Bearer {ret_tok}", "Host": "login.near4you.store"},
            json={"pin": "1234"},
        )
        assert direct_res.status_code == 200, direct_res.text
        assert direct_res.json()["status"] == "UNLOCKED"

        # 1. Repeated wrong PIN attempts on workstation unlock must return 400 (never 403 or trip mpin_locked)
        for _ in range(6):
            bad_res = await ac.post(
                "/api/v1/auth/verify-pin",
                headers={"Authorization": f"Bearer {ret_tok}", "Host": "login.near4you.store"},
                json={"pin": "9999"},
            )
            assert bad_res.status_code == 400, bad_res.text

        # 2. Fresh password login clears stale mpin_locked/mpin_failed_attempts
        login_res = await ac.post(
            "/api/v1/auth/enterprise/login-password",
            headers={"Host": "login.near4you.store"},
            json={
                "mobile_number": "9876543210",
                "password": "sa",
                "portal_role": "COMMON",
            },
        )
        assert login_res.status_code == 200, login_res.text

        # 2. Verify PIN succeeds (no 403) even if stale p2p_audit_token cookie is present
        v_res = await ac.post(
            "/api/v1/auth/verify-pin",
            headers={
                "Authorization": f"Bearer {ret_tok}",
                "Host": "login.near4you.store",
                "Cookie": f"p2p_audit_token={audit_tok}",
            },
            json={"pin": "1234"},
        )
        assert v_res.status_code == 200, v_res.text
        assert v_res.json()["status"] == "UNLOCKED"

        # 3. Routine workstation lock must not lock Transaction MPIN flag
        l_res = await ac.post(
            "/api/v1/session/lock",
            headers={"Authorization": f"Bearer {ret_tok}"},
            json={"reason": "Idle lock"},
        )
        assert l_res.status_code == 200
        async with session_maker() as db:
            refreshed = (
                await db.execute(select(RetailerModel).where(RetailerModel.public_id == ret_id))
            ).scalars().first()
            assert refreshed.mpin_locked is False

        # 4. AUDIT_USER must not hit 403 on verify-pin
        a_res = await ac.post(
            "/api/v1/auth/verify-pin",
            headers={"Authorization": f"Bearer {audit_tok}"},
            json={"pin": "1234"},
        )
        assert a_res.status_code == 200, a_res.text

        # 5. pin/setup must reject silent overwrite when an existing PIN is configured
        overwrite_denied = await ac.post(
            "/api/v1/auth/security/pin/setup",
            headers={"Authorization": f"Bearer {ret_tok}"},
            json={"pin": "1212", "confirm_pin": "1212"},
        )
        assert overwrite_denied.status_code == 400, overwrite_denied.text

        # 6. pin/setup with valid current_pin updates both tables and verifies 1212
        overwrite_ok = await ac.post(
            "/api/v1/auth/security/pin/setup",
            headers={"Authorization": f"Bearer {ret_tok}"},
            json={"pin": "1212", "confirm_pin": "1212", "current_pin": "1234"},
        )
        assert overwrite_ok.status_code == 200, overwrite_ok.text

        v1212 = await ac.post(
            "/api/v1/auth/verify-pin",
            headers={"Authorization": f"Bearer {ret_tok}", "Host": "login.near4you.store"},
            json={"pin": "1212"},
        )
        assert v1212.status_code == 200, v1212.text
        assert v1212.json()["status"] == "UNLOCKED"

        # 7. Verify PIN still succeeds if user_security_settings matches even when retailer.mpin_hash was NULL
        async with session_maker() as db:
            r_row = (
                await db.execute(select(RetailerModel).where(RetailerModel.public_id == ret_id))
            ).scalars().first()
            r_row.mpin_hash = None
            await db.commit()

        v_fallback = await ac.post(
            "/api/v1/auth/verify-pin",
            headers={"Authorization": f"Bearer {ret_tok}"},
            json={"pin": "1212"},
        )
        assert v_fallback.status_code == 200, v_fallback.text
        assert v_fallback.json()["status"] == "UNLOCKED"


@pytest.mark.asyncio
async def test_15_email_location_card_google_maps_url_and_ip_distinction():
    # 1. GPS-Verified email card renders City, District/State, Country, Lat, Lng & exact Google Maps link
    c_gps = global_notification_platform_client.build_retailer_login_notification_email_content(
        retailer_name="Karthik R",
        retailer_id="N4U-501",
        login_timestamp=datetime(2026, 12, 18, 10, 45, 0, tzinfo=timezone.utc),
        timezone_name="Asia/Kolkata",
        device_type="Desktop",
        os_name="Windows",
        os_version="10/11",
        browser_name="Chrome",
        browser_version="131.0.0.0",
        ip_address="49.205.120.11",
        permission_status="GRANTED",
        capture_source="BROWSER_GPS",
        location_source="GPS_VERIFIED",
        latitude=13.082712,
        longitude=80.270745,
        accuracy_meters=8.5,
        location_address="Anna Salai, Chennai, Tamil Nadu, India",
        city="Chennai",
        district="Chennai",
        state="Tamil Nadu",
        country="India",
        postal_code="600001",
        company_context=1,
    )
    expected_maps_url = "https://www.google.com/maps?q=13.082712,80.270745"
    assert "Verified Login Location" in c_gps["html_body"]
    assert "GPS-Verified" in c_gps["html_body"]
    assert "Chennai, Tamil Nadu, India" in c_gps["html_body"]
    assert "<strong>Latitude:</strong> 13.082712" in c_gps["html_body"]
    assert "<strong>Longitude:</strong> 80.270745" in c_gps["html_body"]
    assert f"href='{expected_maps_url}'" in c_gps["html_body"]
    assert "View Location on Google Maps" in c_gps["html_body"]
    assert "#A20A3A" in c_gps["html_body"]
    assert "#FF9933" in c_gps["html_body"]
    assert expected_maps_url in c_gps["plain_text"]

    # 2. Approximate IP-based location is clearly distinguished and never invents GPS coords or maps link
    c_ip = global_notification_platform_client.build_retailer_login_notification_email_content(
        retailer_name="Karthik R",
        retailer_id="N4U-501",
        permission_status="DENIED",
        capture_source="NONE",
        location_source="IP_APPROXIMATE",
        city="Coimbatore",
        district="Coimbatore",
        state="Tamil Nadu",
        country="India",
        company_context=1,
    )
    assert "Approximate Login Location" in c_ip["html_body"]
    assert "IP-Based" in c_ip["html_body"]
    assert "Coimbatore, Tamil Nadu, India" in c_ip["html_body"]
    assert "https://www.google.com/maps?q=" not in c_ip["html_body"]
    assert "View Location on Google Maps" not in c_ip["html_body"]

    # 3. Missing location renders Location unavailable cleanly
    c_none = global_notification_platform_client.build_retailer_login_notification_email_content(
        retailer_name="Karthik R",
        retailer_id="N4U-501",
        permission_status="DENIED",
        capture_source="NONE",
        location_source="UNAVAILABLE",
        company_context=1,
    )
    assert "Location unavailable" in c_none["html_body"]
    assert "https://www.google.com/maps?q=" not in c_none["html_body"]

    # 4. Server IP / private IP must never be treated as a public client IP for location lookup
    assert EnterpriseAuthService.is_public_client_ip("157.20.172.186") is False
    assert EnterpriseAuthService.is_public_client_ip("127.0.0.1") is False
    assert EnterpriseAuthService.is_public_client_ip("10.0.0.5") is False
    assert EnterpriseAuthService.is_public_client_ip("192.168.1.10") is False
    assert EnterpriseAuthService.is_public_client_ip("49.205.120.11") is True




