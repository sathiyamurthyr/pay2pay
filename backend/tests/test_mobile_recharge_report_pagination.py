import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import BigInteger, text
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
from app.application.mobile_recharge_service import MobileRechargeService
from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.infrastructure.db.bbps_models import BbpsCategoryModel, BbpsServiceModel, BbpsVendorModel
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
async def report_db(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "mock")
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
        s.add(CompanyModel(id=1, public_id=c1_id, company_ref_id=1, tenant_ref_id=1, tenant_id=tid, tenant_code="NEAR4YOU", company_code="NEAR4YOU", company_name="Near4You", legal_name="Near4You", display_name="Near4You", status="ACTIVE"))
        s.add(CompanyModel(id=2, public_id=c2_id, company_ref_id=2, tenant_ref_id=1, tenant_id=tid, tenant_code="SMSPAY", company_code="SMSPAY", company_name="SMSPay", legal_name="SMSPay", display_name="SMSPay", status="ACTIVE"))

        r1_id, r1b_id, r2_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        s.add(RetailerModel(id=101, public_id=r1_id, retailer_ref_id=101, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, retailer_code="N4Y-101", owner_name="Ret 101", store_name="Store 101", legal_name="Store 101", status="ACTIVE"))
        s.add(RetailerModel(id=102, public_id=r1b_id, retailer_ref_id=102, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, retailer_code="N4Y-102", owner_name="Ret 102", store_name="Store 102", legal_name="Store 102", status="ACTIVE"))
        s.add(RetailerModel(id=201, public_id=r2_id, retailer_ref_id=201, tenant_ref_id=1, tenant_id=tid, company_id=c2_id, company_ref_id=2, retailer_code="SMS-201", owner_name="Ret 201", store_name="Store 201", legal_name="Store 201", status="ACTIVE"))
        await s.commit()

    async def override_get_db():
        async with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    MobileRechargeService._tables_created = True
    yield Session, {"r1": r1_id, "r1b": r1b_id, "r2": r2_id}
    app.dependency_overrides.clear()
    MobileRechargeService.reset_runtime_cache()
    await engine.dispose()


def _hdr(sub_id, cref, rref, rcode):
    tok = create_access_token(
        subject=str(sub_id),
        tenant_id="93538c98-0b19-493c-a247-4cdb02a46c68",
        roles=["RETAILER"],
        company_ref_id=cref,
        user_type_ref_id=2,
        retailer_ref_id=rref,
        retailer_code=rcode,
    )
    return {"Authorization": f"Bearer {tok}"}


def _seed_txn(cmp_ref_id, user_ref_id, retailer_uuid, order_id, created_at, amount=299.0, status="SUCCESS"):
    return MobileRechargeTransactionModel(
        order_id=order_id,
        cmp_ref_id=cmp_ref_id,
        user_type_ref_id=2,
        user_ref_id=user_ref_id,
        retailer_uuid=retailer_uuid,
        retailer_code=f"RET-{user_ref_id}",
        retailer_name=f"Store {user_ref_id}",
        service_mode="PREPAID",
        mobile_number="9840192837",
        masked_mobile="XXXXXX2837",
        operator_code="JIO",
        operator_name="Reliance Jio",
        earthlypath_op_code="156",
        circle_id="20",
        circle_name="Tamil Nadu",
        plan_description="Heavy detailed plan description " * 10,
        recharge_amount=amount,
        service_fee=0.0,
        gst_amount=0.0,
        commission_amount=5.98,
        commission_credit_status="CREDITED" if status == "SUCCESS" else "NONE",
        total_debit_amount=amount,
        opening_balance=10000.0,
        closing_balance=9701.0,
        wallet_debit_txn_id=f"DR-{order_id}",
        wallet_debit_status="SUCCESS",
        operator_ref=f"OPREF-{order_id}-LONG-REFERENCE",
        status=status,
        status_message="Transaction Successful" if status == "SUCCESS" else "Insufficient Balance...!",
        execution_environment="DEV",
        execution_mode="MOCK",
        is_mock=True,
        created_at=created_at,
    )


@pytest.mark.asyncio
async def test_retailer_100_txns_loads_only_latest_5_and_paginates_without_duplicates(report_db):
    Session, ids = report_db
    r1_hdr = _hdr(ids["r1"], 1, 101, "N4Y-101")
    r1b_hdr = _hdr(ids["r1b"], 1, 102, "N4Y-102")
    r2_hdr = _hdr(ids["r2"], 2, 201, "SMS-201")

    base_ts = datetime(2026, 12, 12, 10, 0, 0, tzinfo=timezone.utc)
    async with Session() as s:
        # 100 transactions for r1 (including tie timestamps in the same second!)
        for i in range(100):
            ts = base_ts + timedelta(seconds=i // 3)
            s.add(_seed_txn(1, 101, ids["r1"], f"ORD-R1-{i:03d}", ts))
        # 3 transactions for r1b (same company, different retailer)
        for i in range(3):
            s.add(_seed_txn(1, 102, ids["r1b"], f"ORD-R1B-{i:03d}", base_ts + timedelta(seconds=i)))
        # r2 has 0 transactions (different company)
        await s.commit()

        # Verify query plan uses idx_mr_txn_scope_created
        plan_rows = (
            await s.execute(
                text(
                    "EXPLAIN QUERY PLAN "
                    "SELECT order_id FROM mobile_recharge_transactions "
                    "WHERE cmp_ref_id = 1 AND user_type_ref_id = 2 AND user_ref_id = 101 "
                    "ORDER BY created_at DESC, mobile_recharge_transactions_ref_id DESC LIMIT 6"
                )
            )
        ).fetchall()
        assert any("idx_mr_txn_scope_created" in str(r) for r in plan_rows)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Initial load (default limit=5) -> ONLY 5 latest rows, compact payload, fast response
        t0 = time.perf_counter()
        p1 = await client.get("/api/v1/mobile-recharge/transactions", headers=r1_hdr)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        assert p1.status_code == 200
        assert elapsed_ms < 1000.0
        b1 = p1.json()
        assert b1["limit"] == 5
        assert b1["count"] == 5
        assert b1["has_more"] is True
        assert b1["next_cursor"] is not None
        assert [x["order_id"] for x in b1["items"]] == [
            "ORD-R1-099",
            "ORD-R1-098",
            "ORD-R1-097",
            "ORD-R1-096",
            "ORD-R1-095",
        ]
        # Verify compact projection excludes heavy receipt-only & internal fields
        first_item = b1["items"][0]
        for omitted_key in ("plan_description", "opening_balance", "closing_balance", "vendor_status_message", "user_agent"):
            assert omitted_key not in first_item

        # 2. Paginate all 20 pages of 5 -> exact 100 unique rows in reverse chronological order
        collected = [x["order_id"] for x in b1["items"]]
        cursor = b1["next_cursor"]
        pages = 1
        while cursor:
            nxt = await client.get(
                "/api/v1/mobile-recharge/transactions",
                headers=r1_hdr,
                params={"limit": 5, "cursor": cursor},
            )
            assert nxt.status_code == 200
            nb = nxt.json()
            collected.extend(x["order_id"] for x in nb["items"])
            cursor = nb["next_cursor"]
            pages += 1
        assert pages == 20
        assert len(collected) == 100
        assert len(set(collected)) == 100
        assert collected == [f"ORD-R1-{i:03d}" for i in range(99, -1, -1)]

        # 3. New transaction inserted -> Refresh returns newest 5 cleanly with no duplicates
        async with Session() as s:
            s.add(_seed_txn(1, 101, ids["r1"], "ORD-R1-NEW-100", base_ts + timedelta(minutes=10)))
            await s.commit()

        refreshed = await client.get("/api/v1/mobile-recharge/transactions", headers=r1_hdr, params={"limit": 5})
        assert refreshed.status_code == 200
        assert [x["order_id"] for x in refreshed.json()["items"]] == [
            "ORD-R1-NEW-100",
            "ORD-R1-099",
            "ORD-R1-098",
            "ORD-R1-097",
            "ORD-R1-096",
        ]

        # 4. Retailer with 3 transactions -> only 3 returned, has_more=False
        p_3 = await client.get("/api/v1/mobile-recharge/transactions", headers=r1b_hdr)
        assert p_3.status_code == 200
        assert p_3.json()["count"] == 3
        assert p_3.json()["has_more"] is False
        assert p_3.json()["next_cursor"] is None
        assert all(x["order_id"].startswith("ORD-R1B-") for x in p_3.json()["items"])

        # 5. Retailer with 0 transactions -> empty state
        p_0 = await client.get("/api/v1/mobile-recharge/transactions", headers=r2_hdr)
        assert p_0.status_code == 200
        assert p_0.json()["count"] == 0
        assert p_0.json()["items"] == []
        assert p_0.json()["has_more"] is False
        assert p_0.json()["next_cursor"] is None

        # 6. Maximum page size enforced (limit > 50 rejected) & invalid cursor rejected
        over_lim = await client.get("/api/v1/mobile-recharge/transactions", headers=r1_hdr, params={"limit": 51})
        assert over_lim.status_code == 422
        bad_cur = await client.get("/api/v1/mobile-recharge/transactions", headers=r1_hdr, params={"cursor": "bad!!!"})
        assert bad_cur.status_code == 400

        # 7. On-demand receipt fetch returns full details for owner & blocks other retailers
        rec_ok = await client.get("/api/v1/mobile-recharge/transactions/ORD-R1-099", headers=r1_hdr)
        assert rec_ok.status_code == 200
        assert rec_ok.json()["transaction"]["order_id"] == "ORD-R1-099"
        assert "Heavy detailed plan description" in rec_ok.json()["transaction"]["plan_description"]

        rec_iso = await client.get("/api/v1/mobile-recharge/transactions/ORD-R1-099", headers=r1b_hdr)
        assert rec_iso.status_code == 404
