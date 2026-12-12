import uuid

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import BigInteger, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from app.application.commercial_charges_service import CommercialChargesService
from app.application.earthlypath_recharge_client import EarthlyPathRechargeClient
from app.application.mobile_recharge_provider import (
    LiveMobileRechargeProvider,
    MockMobileRechargeProvider,
    MobileRechargeProviderResolver,
    resolve_recharge_environment,
    validate_recharge_startup_config,
)
from app.application.mobile_recharge_service import MobileRechargeService
from app.application.wallet_balance_service import (
    WalletAdjustmentResult,
    WalletBalanceAdjustmentService,
)
from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.infrastructure.db.bbps_models import (
    BbpsCategoryModel,
    BbpsServiceModel,
    BbpsVendorModel,
)
from app.infrastructure.db.commercial_charges_models import (
    CommercialChargeHistoryModel,
    CompanyCommercialChargeModel,
    N4yCommercialChargeModel,
    VendorCommercialChargeModel,
)
from app.infrastructure.db.customer_models import CustomerServiceConfigurationModel
from app.infrastructure.db.mobile_recharge_models import (
    MobileRechargeAuditLogModel,
    MobileRechargeBillFetchModel,
    MobileRechargeCircleModel,
    MobileRechargeMockWalletLedgerModel,
    MobileRechargeMockWalletModel,
    MobileRechargeOperatorModel,
    MobileRechargePlanCacheModel,
    MobileRechargeRuleConfigModel,
    MobileRechargeTransactionModel,
    MobileRechargeVendorConfigModel,
)
from app.infrastructure.db.models import (
    AdminUserModel,
    CompanyModel,
    RetailerModel,
    RetailerMpinAuditModel,
    RetailerWalletModel,
    RoleModel,
    UserRoleModel,
    UserSessionModel,
    UserTypeModel,
)
from app.infrastructure.db.payout_workflow_models import CustomerPinModel
from app.main import app


@pytest.fixture
async def env_mr_db(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    MobileRechargeService.reset_runtime_cache()
    tables = [
        CompanyModel.__table__,
        UserTypeModel.__table__,
        RoleModel.__table__,
        UserRoleModel.__table__,
        UserSessionModel.__table__,
        AdminUserModel.__table__,
        RetailerModel.__table__,
        RetailerMpinAuditModel.__table__,
        RetailerWalletModel.__table__,
        CustomerPinModel.__table__,
        CustomerServiceConfigurationModel.__table__,
        BbpsVendorModel.__table__,
        BbpsCategoryModel.__table__,
        BbpsServiceModel.__table__,
        VendorCommercialChargeModel.__table__,
        CompanyCommercialChargeModel.__table__,
        N4yCommercialChargeModel.__table__,
        CommercialChargeHistoryModel.__table__,
        MobileRechargeVendorConfigModel.__table__,
        MobileRechargeOperatorModel.__table__,
        MobileRechargeCircleModel.__table__,
        MobileRechargeRuleConfigModel.__table__,
        MobileRechargePlanCacheModel.__table__,
        MobileRechargeBillFetchModel.__table__,
        MobileRechargeTransactionModel.__table__,
        MobileRechargeAuditLogModel.__table__,
        MobileRechargeMockWalletModel.__table__,
        MobileRechargeMockWalletLedgerModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda sc: Base.metadata.create_all(sc, tables=tables))

    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as s:
        CommercialChargesService._tables_ready = True
        tid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
        s.add(UserTypeModel(user_type_ref_id=1, user_type_code="ADMIN", user_type_name="Admin", code="ADMIN", name="Admin"))
        s.add(UserTypeModel(user_type_ref_id=2, user_type_code="RETAILER", user_type_name="Retailer", code="RETAILER", name="Retailer"))

        c1_id = uuid.UUID("c1111111-1111-1111-1111-111111111111")
        c2_id = uuid.UUID("b1e02b56-7742-4549-a4ef-31f5378f00a8")
        s.add(CompanyModel(id=1, public_id=c1_id, company_ref_id=1, tenant_ref_id=1, tenant_id=tid, tenant_code="NEAR4YOU", company_code="NEAR4YOU", company_name="Near4You Pvt Ltd", legal_name="Near4You Pvt Ltd", display_name="Near4You", status="ACTIVE"))
        s.add(CompanyModel(id=2, public_id=c2_id, company_ref_id=2, tenant_ref_id=1, tenant_id=tid, tenant_code="SMSPAY", company_code="SMSPAY", company_name="SMSPay Pvt Ltd", legal_name="SMSPay Pvt Ltd", display_name="SMSPay", status="ACTIVE"))

        adm1_id, dev1_id = uuid.uuid4(), uuid.uuid4()
        s.add(AdminUserModel(id=1, public_id=adm1_id, admin_user_ref_id=1, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, username="n4y_adm", email="admin@near4you.store", full_name="Near4You Admin", hashed_password="x", user_type="ADMIN", status="ACTIVE"))
        s.add(AdminUserModel(id=2, public_id=dev1_id, admin_user_ref_id=2, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, username="n4y_dev", email="dev@near4you.store", full_name="Near4You Developer", hashed_password="x", user_type="ADMIN", status="ACTIVE"))

        r1_id, r2_id = uuid.uuid4(), uuid.uuid4()
        s.add(RetailerModel(id=101, public_id=r1_id, retailer_ref_id=101, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, retailer_code="N4Y-101", owner_name="Ret One", store_name="Store One", legal_name="Store One", status="ACTIVE"))
        # Company 2 intentionally has NO EarthlyPath credentials configured (tests zero credential use in DEV/MOCK)
        s.add(RetailerModel(id=201, public_id=r2_id, retailer_ref_id=201, tenant_ref_id=1, tenant_id=tid, company_id=c2_id, company_ref_id=2, retailer_code="SMS-201", owner_name="Ret Two", store_name="Store Two", legal_name="Store Two", status="ACTIVE"))

        s.add(RetailerWalletModel(id=1, public_id=uuid.uuid4(), tenant_id=tid, company_id=c1_id, retailer_id=r1_id, user_ref_id=101, user_type_ref_id=2, wallet_balance=2000.0))
        s.add(RetailerWalletModel(id=2, public_id=uuid.uuid4(), tenant_id=tid, company_id=c2_id, retailer_id=r2_id, user_ref_id=201, user_type_ref_id=2, wallet_balance=1500.0))

        # Seed credentials ONLY for Company 1 (with unique secrets to assert non-leakage)
        s.add(
            MobileRechargeVendorConfigModel(
                cmp_ref_id=1,
                user_type_ref_id=1,
                user_ref_id=1,
                vendor_code="EARTHLYPATH",
                vendor_name="EarthlyPath",
                base_url="https://api.Earthlypath.com/api",
                authorised_key="SECRET-AUTH-KEY-PROD-ONLY-9999",
                token_key="SECRET-TOKEN-KEY-PROD-ONLY-8888",
                callback_secret="SECRET-CB-7777",
                timeout_seconds=30,
                is_active=True,
                created_by="seed",
            )
        )
        await s.commit()

    real_wallet_calls = []
    seen_real_txns = set()

    async def spy_real_wallet_update(cls, db: AsyncSession, dto, actor_user=None):
        real_wallet_calls.append((dto.entry_type, dto.txn_id, dto.amount))
        dedupe_key = (dto.txn_id, dto.entry_type, dto.ref_id or dto.txn_id)
        if dedupe_key in seen_real_txns:
            return WalletAdjustmentResult(
                success=False, txn_id=dto.txn_id, entry_type=dto.entry_type, amount=dto.amount,
                payout_amount=dto.payout_amount or dto.amount, charge_amount=dto.charge_amount or 0.0,
                gst_amount=dto.gst_amount or 0.0, balance_before=0.0, balance_after=0.0,
                status="FAILED", error_message="Duplicate txn_id", service_name=dto.service_name or "",
                wallet_type="MAIN", user_ref_id=dto.user_ref_id, user_type_ref_id=2,
                user_code=dto.retailer_code, user_name="Store", narration=dto.narration, timestamp="2026-12-12T00:00:00Z",
            )
        w = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == dto.user_ref_id))).scalars().first()
        before = float(w.wallet_balance)
        if dto.entry_type == "DEBIT":
            if before < float(dto.amount):
                return WalletAdjustmentResult(
                    success=False, txn_id=dto.txn_id, entry_type="DEBIT", amount=dto.amount,
                    payout_amount=dto.payout_amount or dto.amount, charge_amount=dto.charge_amount or 0.0,
                    gst_amount=dto.gst_amount or 0.0, balance_before=before, balance_after=before,
                    status="FAILED", error_message="Insufficient wallet balance.", service_name=dto.service_name or "",
                    wallet_type="MAIN", user_ref_id=dto.user_ref_id, user_type_ref_id=2,
                    user_code=dto.retailer_code, user_name="Store", narration=dto.narration, timestamp="2026-12-12T00:00:00Z",
                )
            w.wallet_balance = round(before - float(dto.amount), 2)
        else:
            w.wallet_balance = round(before + float(dto.amount), 2)
        seen_real_txns.add(dedupe_key)
        await db.commit()
        return WalletAdjustmentResult(
            success=True, txn_id=dto.txn_id, entry_type=dto.entry_type, amount=dto.amount,
            payout_amount=dto.payout_amount or dto.amount, charge_amount=dto.charge_amount or 0.0,
            gst_amount=dto.gst_amount or 0.0, balance_before=before, balance_after=float(w.wallet_balance),
            status="SUCCESS", service_name=dto.service_name or "", wallet_type="MAIN",
            user_ref_id=dto.user_ref_id, user_type_ref_id=2, user_code=dto.retailer_code,
            user_name="Store", narration=dto.narration, timestamp="2026-12-12T00:00:00Z",
        )

    monkeypatch.setattr(WalletBalanceAdjustmentService, "execute_wallet_balance_update", classmethod(spy_real_wallet_update))

    async def override_get_db():
        async with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    MobileRechargeService._tables_created = True
    yield Session, {"adm1": adm1_id, "dev1": dev1_id, "r1": r1_id, "r2": r2_id}, real_wallet_calls
    app.dependency_overrides.clear()
    MobileRechargeService.reset_runtime_cache()
    await engine.dispose()


def _hdr(sub_id, role, cref, rref=None, rcode=None, utype=None):
    user_type_ref_id = utype if utype is not None else (1 if role in ("ADMIN", "DEVELOPER", "TESTER") else 2)
    tok = create_access_token(
        subject=str(sub_id),
        tenant_id="93538c98-0b19-493c-a247-4cdb02a46c68",
        roles=[role],
        company_ref_id=cref,
        user_type_ref_id=user_type_ref_id,
        retailer_ref_id=rref,
        retailer_code=rcode,
    )
    return {"Authorization": f"Bearer {tok}"}


def test_environment_guard_matrix(monkeypatch):
    # 1. DEV + mock -> MOCK enabled
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "mock")
    cfg, provider = MobileRechargeProviderResolver.resolve()
    assert cfg.environment == "DEV"
    assert cfg.execution_mode == "MOCK"
    assert cfg.recharge_enabled is True
    assert isinstance(provider, MockMobileRechargeProvider)

    # 2. TEST + mock -> MOCK enabled
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "mock")
    cfg, provider = MobileRechargeProviderResolver.resolve()
    assert cfg.environment == "TEST"
    assert cfg.execution_mode == "MOCK"
    assert isinstance(provider, MockMobileRechargeProvider)

    # 3. STAGING + missing mode -> MOCK by default
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.delenv("RECHARGE_PROVIDER_MODE", raising=False)
    cfg, provider = MobileRechargeProviderResolver.resolve()
    assert cfg.environment == "STAGING"
    assert cfg.execution_mode == "MOCK"
    assert cfg.recharge_enabled is True
    assert isinstance(provider, MockMobileRechargeProvider)

    # 4. DEV + invalid mode -> defaults safely to MOCK
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "unknown_garbage")
    cfg = validate_recharge_startup_config()
    assert cfg.environment == "DEV"
    assert cfg.execution_mode == "MOCK"
    assert cfg.recharge_enabled is True

    # 5. DEV + live -> BLOCKED (prevent accidental live API execution)
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "live")
    cfg = resolve_recharge_environment()
    assert cfg.environment == "DEV"
    assert cfg.execution_mode == "BLOCKED"
    assert cfg.recharge_enabled is False
    with pytest.raises(PermissionError, match="blocked"):
        MobileRechargeProviderResolver.resolve()

    # 6. PROD + mock -> BLOCKED with explicit warning
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "mock")
    cfg = validate_recharge_startup_config()
    assert cfg.environment == "PROD"
    assert cfg.execution_mode == "BLOCKED"
    assert cfg.recharge_enabled is False
    with pytest.raises(PermissionError, match="prohibited"):
        MobileRechargeProviderResolver.resolve()

    # 7. PROD + missing mode -> BLOCKED (production explicitly requires live)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("RECHARGE_PROVIDER_MODE", raising=False)
    cfg = resolve_recharge_environment()
    assert cfg.environment == "PROD"
    assert cfg.execution_mode == "BLOCKED"
    assert cfg.recharge_enabled is False
    with pytest.raises(PermissionError, match="explicit RECHARGE_PROVIDER_MODE=live"):
        MobileRechargeProviderResolver.resolve()

    # 8. PROD + live -> LIVE enabled
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "live")
    cfg, provider = MobileRechargeProviderResolver.resolve()
    assert cfg.environment == "PROD"
    assert cfg.execution_mode == "LIVE"
    assert cfg.recharge_enabled is True
    assert isinstance(provider, LiveMobileRechargeProvider)


@pytest.mark.asyncio
async def test_dev_mock_zero_outgoing_vendor_http_calls_and_all_scenarios(env_mr_db, monkeypatch):
    """
    Critical Negative Test + Full DEV/MOCK End-to-End Matrix:
    - Instruments BOTH httpx.AsyncClient.post/request AND EarthlyPathRechargeClient.post.
    - Verifies EXACTLY ZERO outgoing HTTP requests to vendor hosts in DEV/MOCK mode.
    - Verifies zero vendor credentials required (Company 2 has no credentials).
    - Verifies zero real wallet mutations (RetailerWalletModel untouched, 0 SP calls).
    - Verifies all 9 mock scenarios + isolated mock wallet CR/DR & commission calculations.
    """
    Session, ids, real_wallet_calls = env_mr_db
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "mock")

    vendor_http_calls = []
    orig_send = httpx.AsyncClient.send

    async def forbid_external_httpx_send(self, request, *args, **kwargs):
        if isinstance(self._transport, ASGITransport):
            return await orig_send(self, request, *args, **kwargs)
        vendor_http_calls.append(str(request.url))
        raise AssertionError(f"CRITICAL: Outgoing HTTP request attempted in DEV/MOCK mode: {request.url}")

    async def forbid_earthlypath(cls, creds, endpoint, payload):
        vendor_http_calls.append(endpoint)
        raise AssertionError(f"CRITICAL: EarthlyPathRechargeClient.post called in DEV/MOCK mode: {endpoint}")

    monkeypatch.setattr(httpx.AsyncClient, "send", forbid_external_httpx_send)
    monkeypatch.setattr(EarthlyPathRechargeClient, "post", classmethod(forbid_earthlypath))

    adm1_hdr = _hdr(ids["adm1"], "ADMIN", 1)
    dev_hdr = _hdr(ids["dev1"], "DEVELOPER", 1, rref=101, rcode="N4Y-101", utype=2)
    r1_hdr = _hdr(ids["r1"], "RETAILER", 1, rref=101, rcode="N4Y-101")
    r2_hdr = _hdr(ids["r2"], "RETAILER", 2, rref=201, rcode="SMS-201")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Configure 2% prepaid commission for Company 1
        r_rule = await client.put(
            "/api/v1/mobile-recharge/admin/rules",
            headers=adm1_hdr,
            json={
                "service_mode": "PREPAID",
                "user_type_ref_id": 2,
                "is_service_enabled": True,
                "allow_custom_prepaid_amount": False,
                "commission_type": "PERCENTAGE",
                "commission_value": 2.0,
                "fee_type": "NONE",
                "fee_value": 0.0,
                "fixed_fee": 0.0,
                "gst_percent": 18.0,
                "min_amount": 10.0,
                "max_amount": 50000.0,
            },
        )
        assert r_rule.status_code == 200

        # Normal retailer catalog: sees DEV/MOCK mode badge, does NOT get scenario controls or secrets
        ret_cat = await client.get("/api/v1/mobile-recharge/catalog", headers=r1_hdr)
        assert ret_cat.status_code == 200
        ret_cat_body = ret_cat.json()
        assert ret_cat_body["is_mock_mode"] is True
        assert ret_cat_body["mode_label"] == "DEV / MOCK"
        assert ret_cat_body["can_select_mock_scenario"] is False
        assert ret_cat_body["mock_scenarios"] == []
        assert ret_cat_body["mock_wallet_balance"] == pytest.approx(100000.0)
        assert "SECRET-AUTH-KEY" not in str(ret_cat_body)
        assert "RECHARGE_PROVIDER_MODE" not in str(ret_cat_body)
        assert "APP_ENV" not in str(ret_cat_body)

        # Authorized developer/tester catalog: gets selectable mock scenarios
        dev_cat = await client.get("/api/v1/mobile-recharge/catalog", headers=dev_hdr)
        assert dev_cat.status_code == 200
        assert dev_cat.json()["can_select_mock_scenario"] is True
        scenario_codes = {s["code"] for s in dev_cat.json()["mock_scenarios"]}
        assert {
            "SUCCESS",
            "FAILURE",
            "PENDING",
            "TIMEOUT",
            "INSUFFICIENT_BALANCE",
            "REVERSAL_SUCCESS",
            "REVERSAL_FAILURE",
        }.issubset(scenario_codes)

        # Fetch plans for Company 2 (which has NO EarthlyPath credentials at all!) -> works in MOCK mode
        plans_c2 = await client.post(
            "/api/v1/mobile-recharge/prepaid/plans",
            headers=r2_hdr,
            json={"operator_code": "JIO", "circle_id": "20"},
        )
        assert plans_c2.status_code == 200
        assert plans_c2.json()["source"] == "mock"
        assert len(plans_c2.json()["plans"]) >= 1

        # Normal retailer recharge in DEV/MOCK succeeds using isolated mock wallet & 0 vendor calls
        ret_ok = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r2_hdr,
            json={
                "mobile_number": "9840192837",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plans_c2.json()["plans"][0]["plan_ref_id"],
                "amount": plans_c2.json()["plans"][0]["amount"],
                "idempotency_key": "dev-ret-ok-1",
            },
        )
        assert ret_ok.status_code == 200
        assert ret_ok.json()["transaction"]["status"] == "SUCCESS"
        assert ret_ok.json()["transaction"]["is_mock"] is True
        assert ret_ok.json()["transaction"]["execution_mode"] == "MOCK"
        assert ret_ok.json()["transaction"]["execution_environment"] == "DEV"

        # Normal retailer CANNOT control mock_scenario -> 403 Forbidden
        ret_forbidden = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9840192837",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plans_c2.json()["plans"][0]["plan_ref_id"],
                "amount": plans_c2.json()["plans"][0]["amount"],
                "mock_scenario": "FAILURE",
            },
        )
        assert ret_forbidden.status_code == 403

        # Fetch plans for Company 1 for developer scenario tests
        plans_c1 = await client.post(
            "/api/v1/mobile-recharge/prepaid/plans",
            headers=dev_hdr,
            json={"operator_code": "JIO", "circle_id": "20"},
        )
        assert plans_c1.status_code == 200
        plan_299 = next(p for p in plans_c1.json()["plans"] if p["amount"] == 299.0)
        plan_199 = next(p for p in plans_c1.json()["plans"] if p["amount"] == 199.0)
        plan_49 = next(p for p in plans_c1.json()["plans"] if p["amount"] == 49.0)
        plan_666 = next(p for p in plans_c1.json()["plans"] if p["amount"] == 666.0)

        # Scenario 1: Prepaid SUCCESS (299 -> 2% comm = 5.98, 18% comm GST = 1.08; net debit = 294.10 -> 99705.90)
        s1 = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=dev_hdr,
            json={
                "mobile_number": "9800000001",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_299["plan_ref_id"],
                "amount": 299.0,
                "mock_scenario": "SUCCESS",
                "idempotency_key": "mock-s1",
            },
        )
        assert s1.status_code == 200
        t1 = s1.json()["transaction"]
        assert t1["status"] == "SUCCESS"
        assert t1["is_mock"] is True
        assert t1["mock_scenario"] == "SUCCESS"
        assert t1["commission_amount"] == pytest.approx(5.98)
        assert t1["gst_amount"] == pytest.approx(1.08)
        assert t1["total_debit_amount"] == pytest.approx(294.10)
        assert t1["closing_balance"] == pytest.approx(99705.90)

        # Scenario 2: Prepaid FAILURE -> automatic reversal (199 debited & reversed -> back to 99705.90)
        s2 = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=dev_hdr,
            json={
                "mobile_number": "9800000002",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_199["plan_ref_id"],
                "amount": 199.0,
                "mock_scenario": "FAILURE",
                "idempotency_key": "mock-s2",
            },
        )
        assert s2.status_code == 200
        t2 = s2.json()["transaction"]
        assert t2["status"] == "REVERSED"
        assert t2["reversal_confirmed"] is True
        assert t2["closing_balance"] == pytest.approx(99705.90)

        # Scenario 3: INSUFFICIENT_BALANCE -> sanitized for retailer/user, preserved for admin, reversed
        s3 = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=dev_hdr,
            json={
                "mobile_number": "9800000003",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_49["plan_ref_id"],
                "amount": 49.0,
                "mock_scenario": "INSUFFICIENT_BALANCE",
                "idempotency_key": "mock-s3",
            },
        )
        assert s3.status_code == 200
        t3 = s3.json()["transaction"]
        assert t3["status"] == "REVERSED"
        assert "Insufficient Balance" not in str(t3)
        assert t3["closing_balance"] == pytest.approx(99705.90)

        # Scenario 4: TIMEOUT -> PENDING (666 debited -> 99039.90)
        s4 = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=dev_hdr,
            json={
                "mobile_number": "9800000004",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_666["plan_ref_id"],
                "amount": 666.0,
                "mock_scenario": "TIMEOUT",
                "idempotency_key": "mock-s4",
            },
        )
        assert s4.status_code == 200
        assert s4.json()["transaction"]["status"] == "PENDING"
        assert s4.json()["transaction"]["closing_balance"] == pytest.approx(99039.90)

        # Scenario 5: PENDING -> sync-status -> SUCCESS (49 debited -> 98990.90, then +0.98 comm - 0.18 gst -> 98991.70)
        s5 = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=dev_hdr,
            json={
                "mobile_number": "9800000005",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_49["plan_ref_id"],
                "amount": 49.0,
                "mock_scenario": "PENDING",
                "idempotency_key": "mock-s5",
            },
        )
        assert s5.status_code == 200
        assert s5.json()["transaction"]["status"] == "PENDING"
        sync5 = await client.post(
            f"/api/v1/mobile-recharge/status/{s5.json()['transaction']['order_id']}",
            headers=dev_hdr,
        )
        assert sync5.status_code == 200
        assert sync5.json()["transaction"]["status"] == "SUCCESS"
        assert sync5.json()["transaction"]["commission_amount"] == pytest.approx(0.98)
        assert sync5.json()["transaction"]["gst_amount"] == pytest.approx(0.18)
        assert sync5.json()["transaction"]["total_debit_amount"] == pytest.approx(48.20)
        assert sync5.json()["transaction"]["closing_balance"] == pytest.approx(98991.70)

        # Scenario 6 & 7: Postpaid bill fetch + SUCCESS & FAILURE
        bf1 = await client.post(
            "/api/v1/mobile-recharge/postpaid/fetch-bill",
            headers=dev_hdr,
            json={"mobile_number": "9800000006", "operator_code": "JIO_POSTPAID"},
        )
        assert bf1.status_code == 200
        assert bf1.json()["bill"]["is_mock"] is True
        pp_ok = await client.post(
            "/api/v1/mobile-recharge/postpaid/pay-bill",
            headers=dev_hdr,
            json={
                "fetch_reference": bf1.json()["bill"]["fetch_reference"],
                "confirmed_amount": bf1.json()["bill"]["bill_amount"],
                "mock_scenario": "SUCCESS",
                "idempotency_key": "mock-pp-ok",
            },
        )
        assert pp_ok.status_code == 200
        assert pp_ok.json()["transaction"]["status"] == "SUCCESS"

        bf2 = await client.post(
            "/api/v1/mobile-recharge/postpaid/fetch-bill",
            headers=dev_hdr,
            json={"mobile_number": "9800000007", "operator_code": "JIO_POSTPAID"},
        )
        assert bf2.status_code == 200
        pp_fail = await client.post(
            "/api/v1/mobile-recharge/postpaid/pay-bill",
            headers=dev_hdr,
            json={
                "fetch_reference": bf2.json()["bill"]["fetch_reference"],
                "confirmed_amount": bf2.json()["bill"]["bill_amount"],
                "mock_scenario": "FAILURE",
                "idempotency_key": "mock-pp-fail",
            },
        )
        assert pp_fail.status_code == 200
        assert pp_fail.json()["transaction"]["status"] == "REVERSED"

        # Scenario 8 & 9: REVERSAL_SUCCESS & REVERSAL_FAILURE
        s8 = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=dev_hdr,
            json={
                "mobile_number": "9800000008",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_199["plan_ref_id"],
                "amount": 199.0,
                "mock_scenario": "REVERSAL_SUCCESS",
                "idempotency_key": "mock-s8",
            },
        )
        assert s8.status_code == 200
        assert s8.json()["transaction"]["status"] == "REVERSED"
        assert s8.json()["transaction"]["reversal_confirmed"] is True

        s9 = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=dev_hdr,
            json={
                "mobile_number": "9800000009",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_299["plan_ref_id"],
                "amount": 299.0,
                "mock_scenario": "REVERSAL_FAILURE",
                "idempotency_key": "mock-s9",
            },
        )
        assert s9.status_code == 200
        t9 = s9.json()["transaction"]
        assert t9["status"] == "FAILED"
        assert t9["reversal_status"] == "REVERSAL_PENDING"
        assert t9["reversal_confirmed"] is False
        assert "has been reversed to your wallet" not in t9["customer_message"]

        # Admin Provider Balance in DEV/MOCK -> zero vendor calls
        bal_res = await client.get("/api/v1/mobile-recharge/admin/provider-balance", headers=adm1_hdr)
        assert bal_res.status_code == 200
        assert bal_res.json()["is_mock"] is True
        assert bal_res.json()["execution_mode"] == "MOCK"

        # Admin Transactions & CSV Export identify DEV, MOCK, mock_scenario, and preserve raw vendor msg
        adm_txns = await client.get("/api/v1/mobile-recharge/admin/transactions", headers=adm1_hdr)
        assert adm_txns.status_code == 200
        s3_adm = next(i for i in adm_txns.json()["items"] if i["order_id"] == t3["order_id"])
        assert s3_adm["execution_environment"] == "DEV"
        assert s3_adm["execution_mode"] == "MOCK"
        assert s3_adm["is_mock"] is True
        assert s3_adm["mock_scenario"] == "INSUFFICIENT_BALANCE"
        assert "Insufficient Balance...!" in s3_adm["vendor_status_message"]

        csv_res = await client.get("/api/v1/mobile-recharge/admin/reports/export", headers=adm1_hdr)
        assert csv_res.status_code == 200
        assert "Environment,Execution Mode,Is Mock,Mock Scenario" in csv_res.text
        assert "DEV,MOCK,YES,INSUFFICIENT_BALANCE" in csv_res.text

    # CRITICAL ASSERTIONS: Zero outgoing vendor HTTP calls & zero real wallet mutations!
    assert len(vendor_http_calls) == 0
    assert len(real_wallet_calls) == 0
    async with Session() as s:
        w1 = (await s.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == 101))).scalars().first()
        w2 = (await s.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == 201))).scalars().first()
        assert float(w1.wallet_balance) == pytest.approx(2000.0)
        assert float(w2.wallet_balance) == pytest.approx(1500.0)
        mock_ledger_rows = (await s.execute(select(MobileRechargeMockWalletLedgerModel))).scalars().all()
        assert len(mock_ledger_rows) >= 10


@pytest.mark.asyncio
async def test_prod_safety_guard_and_live_execution_only_in_explicit_prod(env_mr_db, monkeypatch):
    """
    PROD Safety Tests:
    - PROD + mock blocks recharge operations (403).
    - DEV + live blocks live API calls (403).
    - PROD + live calls real vendor API, forbids mock_scenario (403), never falls back to mock on timeout.
    - Vendor credentials remain backend-only.
    """
    Session, ids, real_wallet_calls = env_mr_db
    adm1_hdr = _hdr(ids["adm1"], "ADMIN", 1)
    dev_hdr = _hdr(ids["dev1"], "DEVELOPER", 1, rref=101, rcode="N4Y-101", utype=2)
    r1_hdr = _hdr(ids["r1"], "RETAILER", 1, rref=101, rcode="N4Y-101")

    vendor_calls = []

    async def fake_post(cls, creds, endpoint, payload):
        vendor_calls.append((creds.authorised_key, endpoint))
        if endpoint == "/PlanFetchApi":
            return {
                "statusCode": "TXN",
                "dataContent": {"records": {"Popular": [{"Rs": "299", "Validity": "28D", "Desc": "Live Plan"}]}},
            }
        if endpoint == "/DoRecharge":
            if payload["MobileNo"] == "9999999999":
                raise httpx.ReadTimeout("Simulated live network timeout")
            return {
                "statusCode": "TXN",
                "statusMsg": "Live Success",
                "dataContent": {
                    "OrderId": payload["orderId"],
                    "TransactionId": "LIVE-EP-555",
                    "OperatorId": "LIVE-OP-555",
                    "Status": "Success",
                },
            }
        raise AssertionError(f"Unexpected endpoint: {endpoint}")

    monkeypatch.setattr(EarthlyPathRechargeClient, "post", classmethod(fake_post))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. DEV + LIVE -> blocked
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "live")
        blk_dev = await client.post(
            "/api/v1/mobile-recharge/prepaid/plans",
            headers=r1_hdr,
            json={"operator_code": "JIO", "circle_id": "20"},
        )
        assert blk_dev.status_code == 403
        assert len(vendor_calls) == 0

        # 2. PROD + MOCK -> blocked
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "mock")
        blk_prod = await client.post(
            "/api/v1/mobile-recharge/prepaid/plans",
            headers=r1_hdr,
            json={"operator_code": "JIO", "circle_id": "20"},
        )
        assert blk_prod.status_code == 403
        assert len(vendor_calls) == 0

        # 3. PROD + LIVE -> real vendor API called & real wallet debited
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "live")

        # Catalog & Admin Overview must NOT expose unmasked credentials or raw env
        prod_cat = await client.get("/api/v1/mobile-recharge/catalog", headers=r1_hdr)
        assert prod_cat.status_code == 200
        assert prod_cat.json()["is_mock_mode"] is False
        assert prod_cat.json()["can_select_mock_scenario"] is False
        assert "SECRET-AUTH-KEY" not in str(prod_cat.json())

        adm_ov = await client.get("/api/v1/mobile-recharge/admin/overview", headers=adm1_hdr)
        assert adm_ov.status_code == 200
        assert "SECRET-AUTH-KEY-PROD-ONLY-9999" not in str(adm_ov.json())
        assert "SECRET-TOKEN-KEY-PROD-ONLY-8888" not in str(adm_ov.json())
        assert adm_ov.json()["recharge_status"]["execution_mode"] == "LIVE"

        plans_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/plans",
            headers=r1_hdr,
            json={"operator_code": "JIO", "circle_id": "20"},
        )
        assert plans_res.status_code == 200
        assert plans_res.json()["source"] == "earthlypath"
        plan_id = plans_res.json()["plans"][0]["plan_ref_id"]

        # Mock scenario MUST be rejected in PROD+LIVE even for developer/admin
        forbid_mock = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=dev_hdr,
            json={
                "mobile_number": "9840192837",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_id,
                "amount": 299.0,
                "mock_scenario": "SUCCESS",
            },
        )
        assert forbid_mock.status_code == 403

        # Live timeout -> stays PENDING (never falls back to mock success)
        timeout_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9999999999",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_id,
                "amount": 299.0,
                "idempotency_key": "prod-timeout-1",
            },
        )
        assert timeout_res.status_code == 200
        assert timeout_res.json()["transaction"]["status"] == "PENDING"
        assert timeout_res.json()["transaction"]["is_mock"] is False
        assert timeout_res.json()["transaction"]["execution_mode"] == "LIVE"

        # Live success -> calls vendor, uses real wallet, preserves idempotency
        ok_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9876543210",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_id,
                "amount": 299.0,
                "idempotency_key": "prod-live-1",
            },
        )
        assert ok_res.status_code == 200
        ok_txn = ok_res.json()["transaction"]
        assert ok_txn["status"] == "SUCCESS"
        assert ok_txn["is_mock"] is False
        assert ok_txn["execution_environment"] == "PROD"
        assert ok_txn["execution_mode"] == "LIVE"
        assert ok_txn["operator_ref"] == "LIVE-OP-555"

        # Idempotent replay does NOT duplicate vendor call
        rep_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9876543210",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_id,
                "amount": 299.0,
                "idempotency_key": "prod-live-1",
            },
        )
        assert rep_res.status_code == 200
        assert rep_res.json()["transaction"]["is_idempotent"] is True
        assert sum(1 for _, ep in vendor_calls if ep == "/DoRecharge") == 2

    # Real wallet: timeout (-299) + success (-299, +1.00 comm, -0.18 comm GST) => 2000 - 598 + 1.00 - 0.18 = 1402.82
    assert len(real_wallet_calls) == 4
    async with Session() as s:
        w1 = (await s.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == 101))).scalars().first()
        assert float(w1.wallet_balance) == pytest.approx(1402.82)
