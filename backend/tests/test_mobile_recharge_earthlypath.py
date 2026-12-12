import uuid
from decimal import Decimal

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
from app.application.mobile_recharge_service import MobileRechargeService
from app.application.wallet_balance_service import (
    WalletAdjustmentResult,
    WalletBalanceAdjustmentService,
)
from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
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
async def mr_db(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "live")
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
        s.add(CompanyModel(id=1, public_id=c1_id, company_ref_id=1, tenant_ref_id=1, tenant_id=tid, tenant_code="NEAR4YOU", company_code="NEAR4YOU", company_name="SATHUS TECHNOLOGY PRIVATE LIMITED", legal_name="SATHUS TECHNOLOGY PRIVATE LIMITED", display_name="Near4You", status="ACTIVE"))
        s.add(CompanyModel(id=2, public_id=c2_id, company_ref_id=2, tenant_ref_id=1, tenant_id=tid, tenant_code="SMSPAY", company_code="SMSPAY", company_name="INSPEL TECHNOLOGIES SOLUTIONS PVT", legal_name="INSPEL TECHNOLOGIES SOLUTIONS PVT", display_name="SMSPAY", status="ACTIVE"))

        adm1_id, adm2_id = uuid.uuid4(), uuid.uuid4()
        s.add(AdminUserModel(id=1, public_id=adm1_id, admin_user_ref_id=1, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, username="n4y_adm", email="admin@near4you.store", full_name="Near4You Admin", hashed_password="x", user_type="ADMIN", status="ACTIVE"))
        s.add(AdminUserModel(id=2, public_id=adm2_id, admin_user_ref_id=2, tenant_ref_id=1, tenant_id=tid, company_id=c2_id, company_ref_id=2, username="sms_adm", email="admin@smspay.in", full_name="SMSPAY Admin", hashed_password="x", user_type="ADMIN", status="ACTIVE"))

        r1_id, r1b_id, r2_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        s.add(RetailerModel(id=101, public_id=r1_id, retailer_ref_id=101, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, retailer_code="N4Y-101", owner_name="N4Y Ret A", store_name="N4Y Store A", legal_name="N4Y Store A", status="ACTIVE"))
        s.add(RetailerModel(id=102, public_id=r1b_id, retailer_ref_id=102, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, retailer_code="N4Y-102", owner_name="N4Y Ret B", store_name="N4Y Store B", legal_name="N4Y Store B", status="ACTIVE"))
        s.add(RetailerModel(id=201, public_id=r2_id, retailer_ref_id=201, tenant_ref_id=1, tenant_id=tid, company_id=c2_id, company_ref_id=2, retailer_code="SMS-201", owner_name="SMS Ret", store_name="SMS Store", legal_name="SMS Store", status="ACTIVE"))

        s.add(RetailerWalletModel(id=1, public_id=uuid.uuid4(), tenant_id=tid, company_id=c1_id, retailer_id=r1_id, user_ref_id=101, user_type_ref_id=2, wallet_balance=2000.0))
        s.add(RetailerWalletModel(id=2, public_id=uuid.uuid4(), tenant_id=tid, company_id=c1_id, retailer_id=r1b_id, user_ref_id=102, user_type_ref_id=2, wallet_balance=1500.0))
        s.add(RetailerWalletModel(id=3, public_id=uuid.uuid4(), tenant_id=tid, company_id=c2_id, retailer_id=r2_id, user_ref_id=201, user_type_ref_id=2, wallet_balance=1000.0))

        # Seed BBPS EarthlyPath vendor for Company 1 so commercial charges sync runs
        s.add(
            BbpsVendorModel(
                company_ref_id=1,
                vendor_code="EARTHLYPATH",
                vendor_name="EarthlyPath",
                base_url="https://api.Earthlypath.com/api",
                authorised_key="AUTH-KEY-C1",
                token_key="TOK-KEY-C1",
                priority=1,
                is_active=True,
                created_by="seed",
            )
        )
        # Seed company-isolated EarthlyPath credentials ONLY for company 1
        s.add(
            MobileRechargeVendorConfigModel(
                cmp_ref_id=1,
                user_type_ref_id=1,
                user_ref_id=1,
                vendor_code="EARTHLYPATH",
                vendor_name="EarthlyPath",
                base_url="https://api.Earthlypath.com/api",
                authorised_key="AUTH-KEY-C1",
                token_key="TOK-KEY-C1",
                callback_secret="CB-SECRET-1",
                timeout_seconds=30,
                is_active=True,
                created_by="seed",
            )
        )
        await s.commit()

    seen_txns = set()

    async def mock_wallet_update(cls, db: AsyncSession, dto, actor_user=None):
        dedupe_key = (dto.txn_id, dto.entry_type, dto.ref_id or dto.txn_id)
        if dedupe_key in seen_txns:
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
        seen_txns.add(dedupe_key)
        await db.commit()
        return WalletAdjustmentResult(
            success=True, txn_id=dto.txn_id, entry_type=dto.entry_type, amount=dto.amount,
            payout_amount=dto.payout_amount or dto.amount, charge_amount=dto.charge_amount or 0.0,
            gst_amount=dto.gst_amount or 0.0, balance_before=before, balance_after=float(w.wallet_balance),
            status="SUCCESS", service_name=dto.service_name or "", wallet_type="MAIN",
            user_ref_id=dto.user_ref_id, user_type_ref_id=2, user_code=dto.retailer_code,
            user_name="Store", narration=dto.narration, timestamp="2026-12-12T00:00:00Z",
        )

    monkeypatch.setattr(WalletBalanceAdjustmentService, "execute_wallet_balance_update", classmethod(mock_wallet_update))

    async def override_get_db():
        async with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    MobileRechargeService._tables_created = True
    yield Session, {"adm1": adm1_id, "adm2": adm2_id, "r1": r1_id, "r1b": r1b_id, "r2": r2_id}
    app.dependency_overrides.clear()
    MobileRechargeService.reset_runtime_cache()
    await engine.dispose()


def _hdr(sub_id, user_type, cref, rref=None, rcode=None):
    tok = create_access_token(
        subject=str(sub_id),
        tenant_id="93538c98-0b19-493c-a247-4cdb02a46c68",
        roles=[user_type],
        company_ref_id=cref,
        user_type_ref_id=1 if user_type == "ADMIN" else 2,
        retailer_ref_id=rref,
        retailer_code=rcode,
    )
    return {"Authorization": f"Bearer {tok}"}


def test_mobile_recharge_schema_conventions():
    models = [
        (MobileRechargeVendorConfigModel, "mobile_recharge_vendor_config_ref_id"),
        (MobileRechargeOperatorModel, "mobile_recharge_operators_ref_id"),
        (MobileRechargeCircleModel, "mobile_recharge_circles_ref_id"),
        (MobileRechargeRuleConfigModel, "mobile_recharge_rule_configs_ref_id"),
        (MobileRechargePlanCacheModel, "mobile_recharge_plan_cache_ref_id"),
        (MobileRechargeBillFetchModel, "mobile_recharge_bill_fetches_ref_id"),
        (MobileRechargeTransactionModel, "mobile_recharge_transactions_ref_id"),
        (MobileRechargeAuditLogModel, "mobile_recharge_audit_logs_ref_id"),
    ]
    for model, expected_pk in models:
        cols = set(model.__table__.columns.keys())
        assert expected_pk in cols
        assert {"cmp_ref_id", "user_type_ref_id", "user_ref_id"}.issubset(cols)


@pytest.mark.asyncio
async def test_prepaid_plan_enforcement_success_idempotency_and_commission(mr_db, monkeypatch):
    Session, ids = mr_db
    adm1_hdr = _hdr(ids["adm1"], "ADMIN", 1)
    r1_hdr = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-101")
    r1b_hdr = _hdr(ids["r1b"], "RETAILER", 1, 102, "N4Y-102")

    calls = []

    async def fake_post(cls, creds, endpoint, payload):
        calls.append((creds.authorised_key, endpoint, payload))
        if endpoint == "/PlanFetchApi":
            return {
                "statusCode": "TXN",
                "dataContent": {
                    "records": {
                        "Popular": [
                            {"Rs": "299", "Validity": "28 Days", "Desc": "2GB/Day Unlimited 5G"}
                        ]
                    }
                },
            }
        if endpoint == "/DoRecharge":
            return {
                "statusCode": "TXN",
                "statusMsg": "Transaction Successful",
                "dataContent": {
                    "OrderId": payload["orderId"],
                    "MobileNo": payload["MobileNo"],
                    "BillAmount": payload["Amount"],
                    "Status": "Success",
                    "OperatorId": "OP-JIO-9988",
                },
            }
        raise AssertionError(f"Unexpected endpoint: {endpoint}")

    monkeypatch.setattr(EarthlyPathRechargeClient, "post", classmethod(fake_post))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Admin configures 2% prepaid commission
        rule_res = await client.put(
            "/api/v1/mobile-recharge/admin/rules",
            headers=adm1_hdr,
            json={
                "service_mode": "PREPAID",
                "user_type_ref_id": 2,
                "is_service_enabled": True,
                "allow_custom_prepaid_amount": False,
                "commission_type": "PERCENTAGE",
                "commission_value": 2.0,
                "vendor_commission_type": "PERCENTAGE",
                "vendor_commission_value": 1.20,
                "vendor_gst_applicable": True,
                "vendor_gst_rate": 18.0,
                "company_commission_type": "PERCENTAGE",
                "company_commission_value": 0.50,
                "company_gst_applicable": True,
                "company_gst_rate": 18.0,
                "fee_type": "NONE",
                "fee_value": 0.0,
                "fixed_fee": 0.0,
                "gst_percent": 18.0,
                "min_amount": 10.0,
                "max_amount": 10000.0,
            },
        )
        assert rule_res.status_code == 200

        # Custom unverified prepaid amount MUST be rejected
        bad_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={"mobile_number": "9840192837", "operator_code": "JIO", "circle_id": "20", "amount": 123},
        )
        assert bad_res.status_code == 400
        assert "Browse Plans" in bad_res.json()["detail"]

        # Fetch plans from EarthlyPath /PlanFetchApi
        plan_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/plans",
            headers=r1_hdr,
            json={"operator_code": "JIO", "circle_id": "20"},
        )
        assert plan_res.status_code == 200
        plans = plan_res.json()["plans"]
        assert len(plans) == 1
        plan_id = plans[0]["plan_ref_id"]

        # Execute prepaid recharge with idempotency key
        r_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9840192837",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_id,
                "amount": 299,
                "idempotency_key": "idem-jio-299-1",
            },
        )
        assert r_res.status_code == 200
        txn = r_res.json()["transaction"]
        assert txn["status"] == "SUCCESS"
        assert txn["operator_ref"] == "OP-JIO-9988"
        assert txn["commission_amount"] == pytest.approx(5.98)
        assert txn["vendor_commission_amount"] == pytest.approx(3.59)
        assert txn["vendor_gst_amount"] == pytest.approx(0.65)
        assert txn["company_commission_amount"] == pytest.approx(1.50)
        assert txn["company_gst_amount"] == pytest.approx(0.27)
        assert txn["commission_credit_status"] == "CREDITED"
        assert txn["cmp_ref_id"] == 1
        assert txn["user_ref_id"] == 101

        # Replay with same idempotency_key must NOT call EarthlyPath again or double debit
        replay = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9840192837",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_id,
                "amount": 299,
                "idempotency_key": "idem-jio-299-1",
            },
        )
        assert replay.status_code == 200
        assert replay.json()["transaction"]["order_id"] == txn["order_id"]
        assert replay.json()["transaction"]["is_idempotent"] is True
        assert sum(1 for _, ep, _ in calls if ep == "/DoRecharge") == 1

        # Another retailer in same company CANNOT view r1's receipt
        iso_res = await client.get(
            f"/api/v1/mobile-recharge/transactions/{txn['order_id']}",
            headers=r1b_hdr,
        )
        assert iso_res.status_code == 404

    # Verify net wallet balance: 2000 - 299 + 5.98 (comm) - 1.08 (18% comm GST) = 1705.90
    async with Session() as s:
        w = (await s.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == 101))).scalars().first()
        assert float(w.wallet_balance) == pytest.approx(1705.90)


@pytest.mark.asyncio
async def test_prepaid_failure_reverses_wallet_atomically(mr_db, monkeypatch):
    Session, ids = mr_db
    r1_hdr = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-101")

    async def fake_post(cls, creds, endpoint, payload):
        if endpoint == "/PlanFetchApi":
            return {
                "statusCode": "TXN",
                "dataContent": {"records": {"Popular": [{"Rs": "199", "Validity": "14 Days", "Desc": "1.5GB/Day"}]}},
            }
        if endpoint == "/DoRecharge":
            return {"statusCode": "ERR", "statusMsg": "Operator circle mismatch", "dataContent": {"Status": "Failed"}}
        raise AssertionError(endpoint)

    monkeypatch.setattr(EarthlyPathRechargeClient, "post", classmethod(fake_post))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        plan_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/plans",
            headers=r1_hdr,
            json={"operator_code": "JIO", "circle_id": "20"},
        )
        plan_id = plan_res.json()["plans"][0]["plan_ref_id"]

        res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9840192837",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_id,
                "amount": 199,
            },
        )
        assert res.status_code == 200
        txn = res.json()["transaction"]
        assert txn["status"] == "REVERSED"
        assert txn["reversal_status"] == "REVERSED"
        assert txn["reversal_amount"] == pytest.approx(199.0)

    async with Session() as s:
        w = (await s.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == 101))).scalars().first()
        assert float(w.wallet_balance) == pytest.approx(2000.0)


@pytest.mark.asyncio
async def test_postpaid_bill_fetch_pay_and_tamper_protection(mr_db, monkeypatch):
    Session, ids = mr_db
    adm1_hdr = _hdr(ids["adm1"], "ADMIN", 1)
    r1_hdr = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-101")
    r2_hdr = _hdr(ids["r2"], "RETAILER", 2, 201, "SMS-201")

    async def fake_post(cls, creds, endpoint, payload):
        if endpoint == "/DoPostpaidBillFetch":
            return {
                "statusCode": "1",
                "status": "TXN",
                "dataContent": {
                    "billValidationId": "VAL-PP-7788",
                    "consumerNo": payload["consumerNo"],
                    "consumerName": "SATHIYA MURTHY",
                    "billDate": "01-12-2026",
                    "dueDate": "20-12-2026",
                    "billAmount": "599.00",
                },
            }
        if endpoint == "/DoPostpaidBillPayment":
            return {
                "statusCode": "TXN",
                "statusMsg": "SUCCESS",
                "dataContent": {
                    "OrderId": payload["orderId"],
                    "ConsumerNo": payload["consumerNo"],
                    "BillAmount": payload["billAmount"],
                    "Status": "Success",
                    "OperatorId": "OP-PP-5544",
                },
            }
        raise AssertionError(endpoint)

    monkeypatch.setattr(EarthlyPathRechargeClient, "post", classmethod(fake_post))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Admin configures verified Airtel Postpaid operator code for Company 1
        op_res = await client.put(
            "/api/v1/mobile-recharge/admin/operators",
            headers=adm1_hdr,
            json={
                "service_mode": "POSTPAID",
                "operator_code": "AIRTEL_POSTPAID",
                "operator_name": "Airtel Postpaid",
                "earthlypath_op_code": "401",
                "is_verified_code": True,
                "is_active": True,
                "min_amount": 10.0,
                "max_amount": 25000.0,
            },
        )
        assert op_res.status_code == 200

        # Non-admin cannot access admin endpoints
        forbidden_adm = await client.get("/api/v1/mobile-recharge/admin/overview", headers=r1_hdr)
        assert forbidden_adm.status_code == 403

        # Fetch postpaid bill
        f_res = await client.post(
            "/api/v1/mobile-recharge/postpaid/fetch-bill",
            headers=r1_hdr,
            json={"mobile_number": "9176669426", "operator_code": "AIRTEL_POSTPAID"},
        )
        assert f_res.status_code == 200
        bill = f_res.json()["bill"]
        assert bill["bill_amount"] == pytest.approx(599.0)
        assert bill["bill_validation_id"] == "VAL-PP-7788"

        # Tampering with amount must be rejected
        tamper_res = await client.post(
            "/api/v1/mobile-recharge/postpaid/pay-bill",
            headers=r1_hdr,
            json={"fetch_reference": bill["fetch_reference"], "confirmed_amount": 100.0},
        )
        assert tamper_res.status_code == 400
        assert "cannot be modified" in tamper_res.json()["detail"]

        # Cross-company retailer cannot use r1's fetch_reference
        cross_res = await client.post(
            "/api/v1/mobile-recharge/postpaid/pay-bill",
            headers=r2_hdr,
            json={"fetch_reference": bill["fetch_reference"], "confirmed_amount": 599.0},
        )
        assert cross_res.status_code == 404

        # Pay valid bill
        pay_res = await client.post(
            "/api/v1/mobile-recharge/postpaid/pay-bill",
            headers=r1_hdr,
            json={"fetch_reference": bill["fetch_reference"], "confirmed_amount": 599.0},
        )
        assert pay_res.status_code == 200
        assert pay_res.json()["transaction"]["status"] == "SUCCESS"
        assert pay_res.json()["transaction"]["operator_ref"] == "OP-PP-5544"

        # Second payment on same consumed fetch_reference MUST fail
        dup_pay = await client.post(
            "/api/v1/mobile-recharge/postpaid/pay-bill",
            headers=r1_hdr,
            json={"fetch_reference": bill["fetch_reference"], "confirmed_amount": 599.0},
        )
        assert dup_pay.status_code == 400
        assert "already submitted" in dup_pay.json()["detail"]


@pytest.mark.asyncio
async def test_pending_callback_verifies_server_side_before_finalizing(mr_db, monkeypatch):
    Session, ids = mr_db
    r1_hdr = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-101")

    state = {"status": "PENDING"}

    async def fake_post(cls, creds, endpoint, payload):
        if endpoint == "/PlanFetchApi":
            return {
                "statusCode": "TXN",
                "dataContent": {"records": {"Popular": [{"Rs": "399", "Validity": "28 Days", "Desc": "3GB/Day"}]}},
            }
        if endpoint == "/DoRecharge":
            return {
                "statusCode": "TUP",
                "statusMsg": "Pending",
                "dataContent": {"OrderId": payload["orderId"], "Status": "Pending"},
            }
        if endpoint == "/BbpsCheckStatus":
            return {
                "statusCode": "TXN",
                "statusMsg": "Transaction Successful" if state["status"] == "SUCCESS" else "Pending",
                "dataContent": {
                    "agentId": payload["OrderId"],
                    "TransactionId": "EP-TXN-8899",
                    "OperatorId": "OP-JIO-FINAL",
                    "status": "Success" if state["status"] == "SUCCESS" else "Pending",
                    "Amount": "399",
                },
            }
        raise AssertionError(endpoint)

    monkeypatch.setattr(EarthlyPathRechargeClient, "post", classmethod(fake_post))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        plan_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/plans",
            headers=r1_hdr,
            json={"operator_code": "JIO", "circle_id": "20"},
        )
        plan_id = plan_res.json()["plans"][0]["plan_ref_id"]

        sub_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9840192837",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_id,
                "amount": 399,
            },
        )
        txn = sub_res.json()["transaction"]
        assert txn["status"] == "PENDING"

        # Wrong callback secret rejected
        bad_cb = await client.get(
            "/api/v1/mobile-recharge/callback/earthlypath",
            params={"agentId": txn["order_id"], "status": "SUCCESS", "secret": "WRONG"},
        )
        assert bad_cb.status_code == 403

        # Even if callback claims SUCCESS, server verifies via /BbpsCheckStatus first
        still_pend = await client.get(
            "/api/v1/mobile-recharge/callback/earthlypath",
            params={"agentId": txn["order_id"], "status": "SUCCESS", "secret": "CB-SECRET-1"},
        )
        assert still_pend.status_code == 200
        assert still_pend.json()["status"] == "PENDING"

        # Once EarthlyPath /BbpsCheckStatus reports Success, transaction finalizes cleanly
        state["status"] = "SUCCESS"
        ok_cb = await client.get(
            "/api/v1/mobile-recharge/callback/earthlypath",
            params={"agentId": txn["order_id"], "status": "SUCCESS", "secret": "CB-SECRET-1"},
        )
        assert ok_cb.status_code == 200
        assert ok_cb.json()["status"] == "SUCCESS"


@pytest.mark.asyncio
async def test_postpaid_default_vendor_commission_and_editable_company_override(mr_db):
    Session, ids = mr_db
    adm1_hdr = _hdr(ids["adm1"], "ADMIN", 1)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ov_res = await client.get("/api/v1/mobile-recharge/admin/overview", headers=adm1_hdr)
        assert ov_res.status_code == 200
        rules = ov_res.json()["rules"]
        postpaid_rule = next(r for r in rules if r["service_mode"] == "POSTPAID" and r["operator_code"] is None)
        assert postpaid_rule["vendor_commission_type"] == "PERCENTAGE"
        assert postpaid_rule["vendor_commission_value"] == pytest.approx(0.30)
        assert postpaid_rule["vendor_gst_applicable"] is True
        assert postpaid_rule["vendor_gst_rate"] == pytest.approx(18.0)

        # Update both Vendor and Company commission on Postpaid cleanly
        upd = await client.put(
            "/api/v1/mobile-recharge/admin/rules",
            headers=adm1_hdr,
            json={
                "service_mode": "POSTPAID",
                "user_type_ref_id": 2,
                "is_service_enabled": True,
                "allow_custom_prepaid_amount": False,
                "commission_type": "PERCENTAGE",
                "commission_value": 0.15,
                "vendor_commission_type": "PERCENTAGE",
                "vendor_commission_value": 0.35,
                "vendor_gst_applicable": True,
                "vendor_gst_rate": 18.0,
                "company_commission_type": "FIXED",
                "company_commission_value": 2.0,
                "company_gst_applicable": True,
                "company_gst_rate": 18.0,
                "fee_type": "NONE",
                "fee_value": 0.0,
                "fixed_fee": 0.0,
                "gst_percent": 18.0,
                "min_amount": 10.0,
                "max_amount": 50000.0,
            },
        )
        assert upd.status_code == 200
        updated_postpaid = next(
            r for r in upd.json()["rules"] if r["service_mode"] == "POSTPAID" and r["operator_code"] is None
        )
        assert updated_postpaid["vendor_commission_value"] == pytest.approx(0.35)
        assert updated_postpaid["company_commission_type"] == "FIXED"
        assert updated_postpaid["company_commission_value"] == pytest.approx(2.0)
        assert updated_postpaid["commission_value"] == pytest.approx(0.15)


@pytest.mark.asyncio
async def test_all_mobile_operators_enabled_by_default_and_admin_can_disable(mr_db):
    Session, ids = mr_db
    adm1_hdr = _hdr(ids["adm1"], "ADMIN", 1)
    r1_hdr = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-101")
    r2_hdr = _hdr(ids["r2"], "RETAILER", 2, 201, "SMS-201")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # All 9 default Prepaid & Postpaid operators should be active by default for Retailer
        cat1 = await client.get("/api/v1/mobile-recharge/catalog", headers=r1_hdr)
        assert cat1.status_code == 200
        codes1 = {(o["service_mode"], o["operator_code"]) for o in cat1.json()["operators"]}
        expected = {
            ("PREPAID", "JIO"),
            ("PREPAID", "AIRTEL"),
            ("PREPAID", "VI"),
            ("PREPAID", "BSNL"),
            ("PREPAID", "MTNL"),
            ("POSTPAID", "JIO_POSTPAID"),
            ("POSTPAID", "AIRTEL_POSTPAID"),
            ("POSTPAID", "VI_POSTPAID"),
            ("POSTPAID", "BSNL_POSTPAID"),
        }
        assert expected.issubset(codes1)

        # Verify all 9 default operators have verified official EarthlyPath OpCodes
        ov1 = await client.get("/api/v1/mobile-recharge/admin/overview", headers=adm1_hdr)
        assert ov1.status_code == 200
        op_map = {(o["service_mode"], o["operator_code"]): o for o in ov1.json()["operators"]}
        assert op_map[("PREPAID", "JIO")]["earthlypath_op_code"] == "156"
        assert op_map[("PREPAID", "AIRTEL")]["earthlypath_op_code"] == "182"
        assert op_map[("PREPAID", "VI")]["earthlypath_op_code"] == "185"
        assert op_map[("PREPAID", "BSNL")]["earthlypath_op_code"] == "183"
        assert op_map[("PREPAID", "MTNL")]["earthlypath_op_code"] == "184"
        assert op_map[("POSTPAID", "JIO_POSTPAID")]["earthlypath_op_code"] == "159"
        assert op_map[("POSTPAID", "AIRTEL_POSTPAID")]["earthlypath_op_code"] == "157"
        assert op_map[("POSTPAID", "VI_POSTPAID")]["earthlypath_op_code"] == "160"
        assert op_map[("POSTPAID", "BSNL_POSTPAID")]["earthlypath_op_code"] == "158"
        assert all(op_map[k]["has_verified_provider_code"] is True for k in expected)

        # Admin disables AIRTEL for Company 1 without needing to supply an OpCode
        dis = await client.put(
            "/api/v1/mobile-recharge/admin/operators",
            headers=adm1_hdr,
            json={
                "service_mode": "PREPAID",
                "operator_code": "AIRTEL",
                "operator_name": "Bharti Airtel",
                "earthlypath_op_code": None,
                "is_verified_code": False,
                "is_active": False,
                "min_amount": 10.0,
                "max_amount": 50000.0,
            },
        )
        assert dis.status_code == 200

        # Reset runtime cache and re-query catalog: Company 1 hides AIRTEL (preserved!), Company 2 still sees AIRTEL
        MobileRechargeService.reset_runtime_cache()
        cat1_after = await client.get("/api/v1/mobile-recharge/catalog", headers=r1_hdr)
        assert ("PREPAID", "AIRTEL") not in {(o["service_mode"], o["operator_code"]) for o in cat1_after.json()["operators"]}

        cat2 = await client.get("/api/v1/mobile-recharge/catalog", headers=r2_hdr)
        assert ("PREPAID", "AIRTEL") in {(o["service_mode"], o["operator_code"]) for o in cat2.json()["operators"]}

        # Admin can re-enable AIRTEL anytime
        re_en = await client.put(
            "/api/v1/mobile-recharge/admin/operators",
            headers=adm1_hdr,
            json={
                "service_mode": "PREPAID",
                "operator_code": "AIRTEL",
                "operator_name": "Bharti Airtel",
                "earthlypath_op_code": None,
                "is_verified_code": False,
                "is_active": True,
                "min_amount": 10.0,
                "max_amount": 50000.0,
            },
        )
        assert re_en.status_code == 200
        cat1_re = await client.get("/api/v1/mobile-recharge/catalog", headers=r1_hdr)
        assert ("PREPAID", "AIRTEL") in {(o["service_mode"], o["operator_code"]) for o in cat1_re.json()["operators"]}


@pytest.mark.asyncio
async def test_mobile_recharge_mpin_enforcement_length_and_no_debit_on_failure(mr_db, monkeypatch):
    session_factory, ids = mr_db
    tid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    r1_hdr = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-101")

    async with session_factory() as s:
        r_obj = (await s.execute(select(RetailerModel).where(RetailerModel.retailer_ref_id == 101))).scalars().first()
        r_obj.mpin_hash = hash_password("739204")
        s.add(
            CustomerPinModel(
                customer_id=r_obj.public_id,
                hashed_pin=r_obj.mpin_hash,
                pin_length=6,
                is_locked=False,
                failed_attempts=0,
                last_changed_at=r_obj.created_date,
                tenant_id=tid,
            )
        )
        await s.commit()

    provider_calls = {"count": 0}

    async def fake_post(cls, creds, endpoint, payload):
        if endpoint == "/PlanFetchApi":
            return {
                "statusCode": "TXN",
                "dataContent": {
                    "records": {
                        "Popular": [
                            {"Rs": "199", "Validity": "28 Days", "Desc": "Unlimited"}
                        ]
                    }
                },
            }
        if endpoint == "/DoRecharge":
            provider_calls["count"] += 1
            return {
                "statusCode": "TXN",
                "statusMsg": "Transaction Successful",
                "dataContent": {
                    "OrderId": payload["orderId"],
                    "MobileNo": payload["MobileNo"],
                    "BillAmount": payload["Amount"],
                    "Status": "Success",
                    "OperatorId": "OP199",
                },
            }
        raise AssertionError(f"Unexpected endpoint: {endpoint}")

    monkeypatch.setattr(EarthlyPathRechargeClient, "post", classmethod(fake_post))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        cat = await client.get("/api/v1/mobile-recharge/catalog", headers=r1_hdr)
        assert cat.status_code == 200
        mpin_cfg = cat.json()["mpin_config"]
        assert mpin_cfg["mpin_enabled"] is True
        assert mpin_cfg["mpin_length"] == 6
        assert mpin_cfg["mpin_locked"] is False

        plans_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/plans",
            headers=r1_hdr,
            json={"operator_code": "JIO", "circle_id": "20", "force_refresh": True},
        )
        assert plans_res.status_code == 200
        plan_id = plans_res.json()["plans"][0]["plan_ref_id"]

        # 1. Missing MPIN when MPIN is enabled -> 403, ZERO wallet debit, ZERO provider calls
        missing_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9876543210",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_id,
                "amount": 199.0,
                "idempotency_key": "mpin-miss-1",
            },
        )
        assert missing_res.status_code == 403
        assert provider_calls["count"] == 0

        # 2. Invalid MPIN -> 400 Incorrect MPIN, ZERO wallet debit, ZERO provider calls
        bad_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9876543210",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_id,
                "amount": 199.0,
                "idempotency_key": "mpin-bad-1",
                "mpin": "000000",
            },
        )
        assert bad_res.status_code == 400
        assert "Incorrect MPIN" in bad_res.json()["detail"]
        assert provider_calls["count"] == 0

        async with session_factory() as s:
            w_after_bad = (await s.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == 101))).scalars().first()
            assert float(w_after_bad.wallet_balance) == pytest.approx(2000.0, abs=0.01)

        # 3. Valid 6-digit MPIN -> 200 SUCCESS, exactly 1 provider call + idempotent replay protection
        ok_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9876543210",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_id,
                "amount": 199.0,
                "idempotency_key": "mpin-ok-1",
                "mpin": "739204",
            },
        )
        assert ok_res.status_code == 200
        assert ok_res.json()["transaction"]["status"] == "SUCCESS"
        assert provider_calls["count"] == 1

        replay_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9876543210",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_id,
                "amount": 199.0,
                "idempotency_key": "mpin-ok-1",
                "mpin": "739204",
            },
        )
        assert replay_res.status_code == 200
        assert replay_res.json()["transaction"]["is_idempotent"] is True
        assert provider_calls["count"] == 1


@pytest.mark.asyncio
async def test_vendor_error_separation_retailer_vs_admin_and_db_preservation(mr_db, monkeypatch):
    """
    When EarthlyPath returns internal error 'Insufficient Balance...!':
    1. Raw vendor response MUST stay unchanged in DB status_message & audit log.
    2. Retailer API responses (execute, list, detail) MUST return friendly message and NEVER leak 'Insufficient Balance'.
    3. Admin API responses (/admin/transactions, /admin/reports/export) MUST preserve original 'Insufficient Balance...!'.
    4. Reversal confirmation MUST be backed by confirmed SP wallet reversal with exact amount & original order_id.
    """
    session_factory, ids = mr_db
    adm1_hdr = _hdr(ids["adm1"], "ADMIN", 1)
    r1_hdr = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-101")

    async def fake_post(cls, creds, endpoint, payload):
        if endpoint == "/PlanFetchApi":
            return {
                "statusCode": "TXN",
                "dataContent": {
                    "records": {
                        "Popular": [
                            {"Rs": "10", "Validity": "1 Day", "Desc": "Topup"}
                        ]
                    }
                },
            }
        if endpoint == "/DoRecharge":
            return {
                "statusCode": "ERR",
                "statusMsg": "Insufficient Balance...!",
                "dataContent": {
                    "OrderId": payload["orderId"],
                    "Status": "Failed",
                    "Msg": "Insufficient Balance...!",
                },
            }
        raise AssertionError(f"Unexpected endpoint: {endpoint}")

    monkeypatch.setattr(EarthlyPathRechargeClient, "post", classmethod(fake_post))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        plans_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/plans",
            headers=r1_hdr,
            json={"operator_code": "JIO", "circle_id": "20", "force_refresh": True},
        )
        assert plans_res.status_code == 200
        plan_id = plans_res.json()["plans"][0]["plan_ref_id"]

        res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9176669426",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_id,
                "amount": 10.0,
                "idempotency_key": "vendor-err-sep-1",
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["success"] is False
        ret_txn = body["transaction"]
        order_id = ret_txn["order_id"]

        # Original TID preserved; confirmed reversal returned with exact debit amount
        assert not order_id.startswith("REV-")
        assert ret_txn["status"] == "REVERSED"
        assert ret_txn["reversal_status"] == "REVERSED"
        assert ret_txn["reversal_confirmed"] is True
        assert ret_txn["reversal_amount"] == ret_txn["total_debit_amount"]

        # Retailer response NEVER leaks vendor internal 'Insufficient Balance...!'
        assert "Service Temporarily Unavailable" in ret_txn["customer_message"]
        assert "has been reversed to your wallet" in ret_txn["customer_message"]
        assert ret_txn["status_message"] == ret_txn["customer_message"]
        assert ret_txn["vendor_status_message"] is None
        assert "Insufficient Balance" not in str(ret_txn)

        # Retailer list & receipt endpoints ALSO mask vendor internal message
        ret_list = await client.get("/api/v1/mobile-recharge/transactions", headers=r1_hdr)
        assert ret_list.status_code == 200
        listed_ret = next(i for i in ret_list.json()["items"] if i["order_id"] == order_id)
        assert "Insufficient Balance" not in str(listed_ret)
        assert "Service Temporarily Unavailable" in listed_ret["customer_message"]

        ret_detail = await client.get(f"/api/v1/mobile-recharge/transactions/{order_id}", headers=r1_hdr)
        assert ret_detail.status_code == 200
        assert "Insufficient Balance" not in str(ret_detail.json()["transaction"])

        # Admin endpoints & CSV export MUST preserve original vendor response unchanged
        adm_list = await client.get("/api/v1/mobile-recharge/admin/transactions", headers=adm1_hdr)
        assert adm_list.status_code == 200
        listed_adm = next(i for i in adm_list.json()["items"] if i["order_id"] == order_id)
        assert listed_adm["status_message"] == "Insufficient Balance...!"
        assert listed_adm["vendor_status_message"] == "Insufficient Balance...!"

        adm_csv = await client.get("/api/v1/mobile-recharge/admin/reports/export", headers=adm1_hdr)
        assert adm_csv.status_code == 200
        assert "Vendor Status Message" in adm_csv.text
        assert "Insufficient Balance...!" in adm_csv.text

    # Backend DB MUST store raw vendor response untouched (never overwritten)
    async with session_factory() as s:
        db_txn = (
            await s.execute(
                select(MobileRechargeTransactionModel).where(MobileRechargeTransactionModel.order_id == order_id)
            )
        ).scalars().first()
        assert db_txn is not None
        assert db_txn.status_message == "Insufficient Balance...!"
        assert db_txn.reversal_status == "REVERSED"

        audit_rows = (
            await s.execute(
                select(MobileRechargeAuditLogModel).where(MobileRechargeAuditLogModel.order_id == order_id)
            )
        ).scalars().all()
        assert any(
            isinstance(a.response_payload, dict)
            and a.response_payload.get("statusMsg") == "Insufficient Balance...!"
            for a in audit_rows
        )


@pytest.mark.asyncio
async def test_reversal_unconfirmed_never_claims_wallet_refund_success(mr_db, monkeypatch):
    """If SP wallet reversal fails (REVERSAL_PENDING), API MUST NOT claim amount has been reversed."""
    session_factory, ids = mr_db
    r1_hdr = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-101")

    async def fake_post(cls, creds, endpoint, payload):
        if endpoint == "/PlanFetchApi":
            return {
                "statusCode": "TXN",
                "dataContent": {"records": {"Popular": [{"Rs": "10", "Validity": "1 Day", "Desc": "Topup"}]}},
            }
        if endpoint == "/DoRecharge":
            return {"statusCode": "ERR", "statusMsg": "Insufficient Balance...!"}
        raise AssertionError(f"Unexpected endpoint: {endpoint}")

    orig_wallet_exec = WalletBalanceAdjustmentService.execute_wallet_balance_update

    async def sp_fail_reversal_only(cls, db, dto, actor_user=None):
        if dto.entry_type == "CREDIT":
            return WalletAdjustmentResult(
                success=False,
                txn_id=dto.txn_id,
                entry_type="CREDIT",
                amount=dto.amount,
                payout_amount=dto.payout_amount,
                charge_amount=dto.charge_amount,
                gst_amount=dto.gst_amount,
                balance_before=1990.0,
                balance_after=1990.0,
                status="FAILED",
                error_code="SP_TIMEOUT",
                error_message="Simulated SP failure",
                service_name=dto.service_name,
                wallet_type="MAIN",
                user_ref_id=dto.user_ref_id,
                user_type_ref_id=dto.user_type_ref_id,
                user_code=dto.retailer_code,
                user_name="N4Y Store A",
                narration=dto.narration,
                timestamp="",
            )
        return await orig_wallet_exec(db, dto, actor_user=actor_user)

    monkeypatch.setattr(EarthlyPathRechargeClient, "post", classmethod(fake_post))
    monkeypatch.setattr(
        WalletBalanceAdjustmentService,
        "execute_wallet_balance_update",
        classmethod(sp_fail_reversal_only),
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        plans_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/plans",
            headers=r1_hdr,
            json={"operator_code": "JIO", "circle_id": "20", "force_refresh": True},
        )
        plan_id = plans_res.json()["plans"][0]["plan_ref_id"]

        res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9176669426",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_id,
                "amount": 10.0,
                "idempotency_key": "vendor-err-unconf-1",
            },
        )
        assert res.status_code == 200
        txn = res.json()["transaction"]
        assert txn["status"] == "FAILED"
        assert txn["reversal_status"] == "REVERSAL_PENDING"
        assert txn["reversal_confirmed"] is False
        assert "has been reversed to your wallet" not in txn["customer_message"]
        assert "Service Temporarily Unavailable" in txn["customer_message"]
        assert "Insufficient Balance" not in str(txn)
