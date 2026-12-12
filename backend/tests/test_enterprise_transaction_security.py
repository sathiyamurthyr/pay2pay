"""
Controlled Security Tests for Enterprise Transaction Authorization Gateway,
Maker-Checker Dual Control, Emergency Freeze, Payload Binding & Multi-Company Isolation.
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


from app.application.transaction_security_service import TransactionSecurityService
from app.core.database import get_db
from app.core.security import create_access_token, hash_password
from app.infrastructure.db.models import (
    AdminUserModel,
    CompanyModel,
    RetailerModel,
    RoleModel,
    UserRoleModel,
    UserSessionModel,
    UserTypeModel,
)
from app.infrastructure.db.transaction_security_models import (
    CompanySecurityPolicyModel,
    SecurityAuditEventModel,
    SecurityEntityControlModel,
    SecurityIncidentAlertModel,
    TransactionAuthorizationModel,
)
from app.main import app


@pytest.fixture
async def sec_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    tables = [
        CompanyModel.__table__,
        UserTypeModel.__table__,
        RoleModel.__table__,
        UserRoleModel.__table__,
        UserSessionModel.__table__,
        AdminUserModel.__table__,
        RetailerModel.__table__,
        CompanySecurityPolicyModel.__table__,
        TransactionAuthorizationModel.__table__,
        SecurityEntityControlModel.__table__,
        SecurityIncidentAlertModel.__table__,
        SecurityAuditEventModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda sc: [t.create(sc, checkfirst=True) for t in tables])

    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    TransactionSecurityService._tables_ready = True

    tid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    c1_id = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    c2_id = uuid.UUID("b1e02b56-7742-4549-a4ef-31f5378f00a8")
    adm1_a, adm1_b, adm2 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    r1_id, r2_id = uuid.uuid4(), uuid.uuid4()

    async with Session() as s:
        s.add_all([
            UserTypeModel(user_type_ref_id=1, user_type_code="ADMIN", user_type_name="Admin", code="ADMIN", name="Admin"),
            UserTypeModel(user_type_ref_id=2, user_type_code="RETAILER", user_type_name="Retailer", code="RETAILER", name="Retailer"),
            CompanyModel(id=1, public_id=c1_id, company_ref_id=1, tenant_ref_id=1, tenant_id=tid, tenant_code="NEAR4YOU", company_code="NEAR4YOU", company_name="Near4You", legal_name="Sathus", display_name="Near4You", status="ACTIVE"),
            CompanyModel(id=2, public_id=c2_id, company_ref_id=2, tenant_ref_id=1, tenant_id=tid, tenant_code="SMSPAY", company_code="SMSPAY", company_name="SMSPAY", legal_name="Inspel", display_name="SMSPAY", status="ACTIVE"),
            AdminUserModel(id=1, public_id=adm1_a, admin_user_ref_id=1, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, username="adm1a", email="adm1a@near4you.store", full_name="Maker Admin", hashed_password=hash_password("AdmPass1!"), user_type="ADMIN", status="ACTIVE"),
            AdminUserModel(id=2, public_id=adm1_b, admin_user_ref_id=2, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, username="adm1b", email="adm1b@near4you.store", full_name="Checker Admin", hashed_password=hash_password("AdmPass2!"), user_type="ADMIN", status="ACTIVE"),
            AdminUserModel(id=3, public_id=adm2, admin_user_ref_id=3, tenant_ref_id=1, tenant_id=tid, company_id=c2_id, company_ref_id=2, username="adm2", email="adm2@smspay.in", full_name="SMS Admin", hashed_password=hash_password("SmsPass1!"), user_type="ADMIN", status="ACTIVE"),
            RetailerModel(id=101, public_id=r1_id, retailer_ref_id=101, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, retailer_code="N4Y-R101", owner_name="Ramesh", store_name="Ramesh Store", legal_name="Ramesh Store", mpin_hash=hash_password("4826"), status="ACTIVE"),
            RetailerModel(id=201, public_id=r2_id, retailer_ref_id=201, tenant_ref_id=1, tenant_id=tid, company_id=c2_id, company_ref_id=2, retailer_code="SMS-R201", owner_name="Suresh", store_name="Suresh Store", legal_name="Suresh Store", mpin_hash=hash_password("9137"), status="ACTIVE"),
        ])
        await s.commit()

    async def override_get_db():
        async with Session() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    yield Session, {"adm1a": adm1_a, "adm1b": adm1_b, "adm2": adm2, "r1": r1_id, "r2": r2_id}
    app.dependency_overrides.clear()
    await engine.dispose()


def _hdr(uid: uuid.UUID, role: str, cmp_ref: int, user_ref: int = 0, code: str = ""):
    tok = create_access_token(
        subject=str(uid),
        tenant_id="93538c98-0b19-493c-a247-4cdb02a46c68",
        roles=[role],
        company_ref_id=cmp_ref,
        user_type_ref_id=1 if role == "ADMIN" else 2,
        retailer_ref_id=user_ref or None,
        retailer_code=code or None,
    )
    return {"Authorization": f"Bearer {tok}"}


@pytest.mark.asyncio
async def test_transaction_gateway_maker_checker_and_isolation(sec_db):
    Session, ids = sec_db
    adm1a = _hdr(ids["adm1a"], "ADMIN", 1)
    adm1b = _hdr(ids["adm1b"], "ADMIN", 1)
    adm2 = _hdr(ids["adm2"], "ADMIN", 2)
    r1 = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-R101")
    r2 = _hdr(ids["r2"], "RETAILER", 2, 201, "SMS-R201")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Direct unauthenticated payout & beneficiary API requests are blocked (401)
        unauth_pay = await client.post(
            "/api/v1/payout/execution/initiate",
            json={"customer_id": str(uuid.uuid4()), "beneficiary_id": str(uuid.uuid4()), "retailer_id": str(ids["r1"]), "amount": 500, "mpin": "4826"},
        )
        assert unauth_pay.status_code == 401
        unauth_ben = await client.post("/api/v1/beneficiaries/epic014/add-and-verify", json={"customer_id": "9876543210", "account_number": "1234567890", "ifsc_code": "SBIN0000001", "beneficiary_name": "Test"})
        assert unauth_ben.status_code == 401

        # 2. Password-only JWT login CANNOT authorize a transfer without valid TX PIN
        no_pin = await client.post(
            "/api/v1/security/enterprise/authorizations/evaluate",
            headers=r1,
            json={"channel": "DMT", "amount": 1000, "beneficiary_ref": "BEN-1", "device_id": "dev-1"},
        )
        assert no_pin.status_code == 403
        assert no_pin.json()["detail"]["code"] == "TX_PIN_REQUIRED"

        # 3. Valid MPIN authorizes low-risk transfer & idempotency detects payload conflict
        ok_auth = await client.post(
            "/api/v1/security/enterprise/authorizations/evaluate",
            headers=r1,
            json={"channel": "DMT", "amount": 1000, "beneficiary_ref": "BEN-1", "tx_pin": "4826", "idempotency_key": "IDEM-1", "device_id": "dev-1"},
        )
        assert ok_auth.status_code == 200 and ok_auth.json()["status"] == "AUTHORIZED"

        idem_conflict = await client.post(
            "/api/v1/security/enterprise/authorizations/evaluate",
            headers=r1,
            json={"channel": "DMT", "amount": 1500, "beneficiary_ref": "BEN-1", "tx_pin": "4826", "idempotency_key": "IDEM-1", "device_id": "dev-1"},
        )
        assert idem_conflict.status_code == 409

        # 4. High-value transfer (>= 25,000) held for Maker-Checker; creator cannot self-approve
        hc = await client.post(
            "/api/v1/security/enterprise/authorizations/evaluate",
            headers=adm1a,
            json={"channel": "PAYOUT", "amount": 50000, "beneficiary_ref": "BEN-HV", "destination_account": "999000111", "tx_pin": "AdmPass1!", "device_id": "dev-adm"},
        )
        assert hc.status_code == 403
        assert hc.json()["detail"]["code"] == "MAKER_CHECKER_REQUIRED"
        auth_ref = hc.json()["detail"]["auth_reference"]

        self_app = await client.post(
            f"/api/v1/security/enterprise/authorizations/{auth_ref}/approve",
            headers=adm1a,
            json={"tx_pin": "AdmPass1!"},
        )
        assert self_app.status_code == 403

        # Independent second admin approves with fresh credential
        ind_app = await client.post(
            f"/api/v1/security/enterprise/authorizations/{auth_ref}/approve",
            headers=adm1b,
            json={"tx_pin": "AdmPass2!"},
        )
        assert ind_app.status_code == 200 and ind_app.json()["status"] == "AUTHORIZED"

        # 5. Tampering amount after approval invalidates authorization
        async with Session() as s:
            try:
                await TransactionSecurityService.authorize_transaction(
                    s,
                    cmp_ref_id=1,
                    user_ref_id=1,
                    actor_email="adm1a@near4you.store",
                    actor_role="ADMIN",
                    is_admin=True,
                    channel="PAYOUT",
                    amount=55000.0,
                    beneficiary_ref="BEN-HV",
                    destination_account="999000111",
                    tx_auth_ref=auth_ref,
                )
                assert False, "Expected payload tampering rejection"
            except Exception as exc:
                assert "changed after approval" in str(exc).lower()

        # 6. Company 1 emergency freeze halts Company 1 transfers, but Company 2 continues unaffected
        frz = await client.post(
            "/api/v1/security/enterprise/emergency/freeze",
            headers=adm1a,
            json={"freeze_all_transfers": True, "reason": "Suspected compromise"},
        )
        assert frz.status_code == 200 and frz.json()["freeze_all_transfers"] is True

        r1_blocked = await client.post(
            "/api/v1/security/enterprise/authorizations/evaluate",
            headers=r1,
            json={"channel": "DMT", "amount": 500, "beneficiary_ref": "BEN-2", "tx_pin": "4826", "device_id": "dev-1"},
        )
        assert r1_blocked.status_code == 403 and r1_blocked.json()["detail"]["code"] == "TX_CRITICAL_BLOCKED"

        r2_ok = await client.post(
            "/api/v1/security/enterprise/authorizations/evaluate",
            headers=r2,
            json={"channel": "DMT", "amount": 500, "beneficiary_ref": "BEN-2", "tx_pin": "9137", "device_id": "dev-2"},
        )
        assert r2_ok.status_code == 200 and r2_ok.json()["status"] == "AUTHORIZED"

        # 7. Cross-company admin cannot access Company 1's security policy or incidents
        cross = await client.get("/api/v1/security/enterprise/policy?cmp_ref_id=1", headers=adm2)
        assert cross.status_code == 403

        # 8. Audit trail & incidents recorded without plaintext credentials
        aud = (await client.get("/api/v1/security/enterprise/audit-logs", headers=adm1a)).json()["items"]
        assert len(aud) >= 3
        assert "AdmPass1!" not in str(aud) and "4826" not in str(aud)
