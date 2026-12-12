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
from app.application.menu_favorite_service import MenuFavoriteService, ResolvedFavoriteIdentity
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
from app.infrastructure.db.menu_favorite_models import (
    FavoriteMenuModel,
    MenuModel,
    RoleMenuPermissionModel,
)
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
        MenuModel.__table__,
        RoleMenuPermissionModel.__table__,
        FavoriteMenuModel.__table__,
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


@pytest.mark.asyncio
async def test_dedicated_recharge_report_grid_filters_summary_sorting_export_and_isolation(report_db):
    Session, ids = report_db
    r1_hdr = _hdr(ids["r1"], 1, 101, "N4Y-101")
    r1b_hdr = _hdr(ids["r1b"], 1, 102, "N4Y-102")

    base_ts = datetime(2026, 12, 12, 6, 0, 0, tzinfo=timezone.utc)
    async with Session() as s:
        s.add(
            MobileRechargeOperatorModel(
                cmp_ref_id=1,
                service_mode="PREPAID",
                operator_code="JIO",
                operator_name="Reliance Jio",
                earthlypath_op_code="156",
                is_verified_code=True,
                is_active=True,
            )
        )
        s.add(
            MobileRechargeOperatorModel(
                cmp_ref_id=1,
                service_mode="POSTPAID",
                operator_code="AIRTEL_POSTPAID",
                operator_name="Airtel Postpaid",
                earthlypath_op_code="182",
                is_verified_code=True,
                is_active=True,
            )
        )

        # Retailer 101: 4 varied recharge records (Prepaid Success, Postpaid Success, Pending, Reversed)
        t1 = _seed_txn(1, 101, ids["r1"], "RCG-G-001", base_ts, amount=299.0, status="SUCCESS")
        t1.service_fee = 2.0
        t1.gst_amount = 0.36
        t1.commission_amount = 6.0
        t1.total_debit_amount = 301.36

        t2 = _seed_txn(1, 101, ids["r1"], "RCG-G-002", base_ts + timedelta(minutes=5), amount=799.0, status="SUCCESS")
        t2.service_mode = "POSTPAID"
        t2.operator_code = "AIRTEL_POSTPAID"
        t2.operator_name = "Airtel Postpaid"
        t2.mobile_number = "9988776655"
        t2.masked_mobile = "XXXXXX6655"
        t2.service_fee = 5.0
        t2.gst_amount = 0.90
        t2.commission_amount = 4.0
        t2.total_debit_amount = 804.90

        t3 = _seed_txn(1, 101, ids["r1"], "RCG-G-003", base_ts + timedelta(minutes=10), amount=199.0, status="PENDING")
        t3.commission_amount = 0.0
        t3.total_debit_amount = 199.0

        t4 = _seed_txn(1, 101, ids["r1"], "RCG-G-004", base_ts + timedelta(minutes=15), amount=499.0, status="REVERSED")
        t4.commission_amount = 0.0
        t4.total_debit_amount = 499.0
        t4.reversal_txn_id = "REV-RCG-G-004"
        t4.reversal_status = "REVERSED"
        t4.reversal_amount = 499.0

        # Retailer 102 in same company: must be completely isolated
        t_other = _seed_txn(1, 102, ids["r1b"], "RCG-OTHER-001", base_ts + timedelta(minutes=20), amount=555.0, status="SUCCESS")

        s.add_all([t1, t2, t3, t4, t_other])
        await s.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Summary, pagination & PayIn field separation
        res = await client.get(
            "/api/v1/mobile-recharge/reports/grid",
            headers=r1_hdr,
            params={"page": 1, "limit": 2, "sort_by": "recharge_amount", "sort_dir": "asc"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["pagination"] == {"page": 1, "limit": 2, "total_records": 4, "total_pages": 2}
        assert [x["order_id"] for x in body["items"]] == ["RCG-G-003", "RCG-G-001"]
        summary = body["summary"]
        assert summary["total_transactions"] == 4
        assert summary["successful_transactions"] == 2
        assert summary["pending_transactions"] == 1
        assert summary["reversed_transactions"] == 1
        assert summary["total_volume"] == 1098.0
        assert summary["total_commission"] == 10.0
        assert summary["total_service_fee"] == 7.0
        assert summary["total_gst"] == 1.26
        assert summary["total_debit_amount"] == 1106.26
        assert summary["success_rate"] == 50.0
        # Ensure PayIn fields & raw vendor errors never leak, while recharge mobile number is plain text
        first = body["items"][0]
        assert "gateway" not in first
        assert "payin_vendor_ref_id" not in first
        assert first["mobile_number"] == "9840192837"
        assert first["masked_mobile"] == "9840192837"
        assert "Insufficient Balance" not in (first.get("status_message") or "")

        # 2. Combined filters (Postpaid + Airtel + Mobile + Date range)
        f_res = await client.get(
            "/api/v1/mobile-recharge/reports/grid",
            headers=r1_hdr,
            params={
                "service_mode": "POSTPAID",
                "operator_code": "AIRTEL_POSTPAID",
                "mobile": "6655",
                "from_date": "2026-12-12",
                "to_date": "2026-12-12",
            },
        )
        assert f_res.status_code == 200
        fb = f_res.json()
        assert fb["pagination"]["total_records"] == 1
        assert fb["items"][0]["order_id"] == "RCG-G-002"

        # 3. Tenant/retailer isolation even when non-admin tries portal=admin & cmp_ref_id=1
        iso_res = await client.get(
            "/api/v1/mobile-recharge/reports/grid",
            headers=r1b_hdr,
            params={"portal": "admin", "cmp_ref_id": 1},
        )
        assert iso_res.status_code == 200
        ib = iso_res.json()
        assert ib["pagination"]["total_records"] == 1
        assert ib["items"][0]["order_id"] == "RCG-OTHER-001"

        # 4. CSV export uses strictly Recharge data & honours filters
        exp_res = await client.get(
            "/api/v1/mobile-recharge/reports/export",
            headers=r1_hdr,
            params={"status": "REVERSED"},
        )
        assert exp_res.status_code == 200
        csv_text = exp_res.text
        assert "Order ID,Service,Operator,Circle,Mobile No,Recharge Amount (INR)" in csv_text
        assert "RCG-G-004" in csv_text
        assert "REV-RCG-G-004" in csv_text
        assert "RCG-G-001" not in csv_text
        assert "RCG-OTHER-001" not in csv_text
        assert "Insufficient Balance" not in csv_text


def _admin_hdr(cref, roles):
    tok = create_access_token(
        subject=str(uuid.uuid4()),
        tenant_id="93538c98-0b19-493c-a247-4cdb02a46c68",
        roles=roles,
        company_ref_id=cref,
        user_type_ref_id=1,
        user_ref_id=9001,
    )
    return {"Authorization": f"Bearer {tok}"}


@pytest.mark.asyncio
async def test_admin_recharge_report_company_retailer_filters_and_isolation(report_db):
    Session, ids = report_db
    comp_admin_hdr = _admin_hdr(1, ["ADMIN"])
    super_admin_hdr = _admin_hdr(1, ["SUPER_ADMIN"])

    base_ts = datetime(2026, 12, 12, 8, 0, 0, tzinfo=timezone.utc)
    async with Session() as s:
        s.add(
            MobileRechargeOperatorModel(
                cmp_ref_id=1,
                service_mode="PREPAID",
                operator_code="JIO",
                operator_name="Reliance Jio",
                earthlypath_op_code="156",
                is_verified_code=True,
                is_active=True,
            )
        )
        t_c1_r1 = _seed_txn(1, 101, ids["r1"], "ADM-C1-101", base_ts, amount=199.0, status="SUCCESS")
        t_c1_r1.vendor_txn_id = "EP-ADM-101"
        t_c1_r1.vendor_commission_amount = 7.50
        t_c1_r1.company_commission_amount = 1.52

        t_c1_r2 = _seed_txn(1, 102, ids["r1b"], "ADM-C1-102", base_ts + timedelta(minutes=2), amount=399.0, status="REVERSED")
        t_c1_r2.vendor_txn_id = "EP-ADM-102"
        t_c1_r2.reversal_txn_id = "REV-ADM-102"
        t_c1_r2.reversal_status = "REVERSED"
        t_c1_r2.reversal_amount = 399.0
        t_c1_r2.execution_mode = "LIVE"
        t_c1_r2.execution_environment = "PROD"
        t_c1_r2.is_mock = False

        t_c2_r1 = _seed_txn(2, 201, ids["r2"], "ADM-C2-201", base_ts + timedelta(minutes=5), amount=499.0, status="SUCCESS")
        t_c2_r1.vendor_txn_id = "EP-ADM-201"
        s.add_all([t_c1_r1, t_c1_r2, t_c2_r1])
        await s.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Company Admin sees only Company 1 records + Retailer & Company filter options
        res = await client.get(
            "/api/v1/mobile-recharge/reports/grid",
            headers=comp_admin_hdr,
            params={"portal": "admin"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["pagination"]["total_records"] == 2
        assert {x["order_id"] for x in body["items"]} == {"ADM-C1-101", "ADM-C1-102"}
        assert body["items"][0]["company_code"] == "NEAR4YOU"
        assert body["items"][0]["tid"] in ("EP-ADM-101", "EP-ADM-102")
        assert len(body["filter_options"]["companies"]) == 1
        assert body["filter_options"]["companies"][0]["company_code"] == "NEAR4YOU"
        assert {r["value"] for r in body["filter_options"]["retailers"]} == {"101", "102"}

        # 2. Company Admin filtering by retailer_ref_id & execution_mode
        ret_res = await client.get(
            "/api/v1/mobile-recharge/reports/grid",
            headers=comp_admin_hdr,
            params={"portal": "admin", "retailer_ref_id": 102, "execution_mode": "LIVE"},
        )
        assert ret_res.status_code == 200
        assert ret_res.json()["pagination"]["total_records"] == 1
        assert ret_res.json()["items"][0]["order_id"] == "ADM-C1-102"

        # 3. Company Admin blocked from cross-company access
        blocked_all = await client.get(
            "/api/v1/mobile-recharge/reports/grid",
            headers=comp_admin_hdr,
            params={"portal": "admin", "all_companies": "true"},
        )
        assert blocked_all.status_code == 403

        blocked_other = await client.get(
            "/api/v1/mobile-recharge/reports/grid",
            headers=comp_admin_hdr,
            params={"portal": "admin", "cmp_ref_id": 2},
        )
        assert blocked_other.status_code == 403

        # 4. Super Admin can query all companies & export Admin CSV with Company/Retailer/TID
        sa_res = await client.get(
            "/api/v1/mobile-recharge/reports/grid",
            headers=super_admin_hdr,
            params={"portal": "admin", "all_companies": "true"},
        )
        assert sa_res.status_code == 200
        assert sa_res.json()["pagination"]["total_records"] == 3
        assert len(sa_res.json()["filter_options"]["companies"]) == 2

        exp_res = await client.get(
            "/api/v1/mobile-recharge/reports/export",
            headers=super_admin_hdr,
            params={"portal": "admin", "all_companies": "true", "retailer_ref_id": 201},
        )
        assert exp_res.status_code == 200
        assert "Order ID,Company,Retailer,Retailer ID,Vendor Txn ID" in exp_res.text
        assert "ADM-C2-201" in exp_res.text
        assert "SMSPay" in exp_res.text
        assert "EP-ADM-201" in exp_res.text
        assert "ADM-C1-101" not in exp_res.text

        # 5. Super Admin can fetch detail & receipt across companies
        det_res = await client.get("/api/v1/mobile-recharge/transactions/ADM-C2-201", headers=super_admin_hdr)
        assert det_res.status_code == 200
        assert det_res.json()["transaction"]["cmp_ref_id"] == 2


@pytest.mark.asyncio
async def test_admin_menu_seed_includes_recharge_report_under_reports(report_db):
    Session, _ = report_db
    MenuFavoriteService._seeded_flag = False
    tid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    async with Session() as s:
        s.add(RoleModel(id=2, tenant_id=tid, code="SUPER_ADMIN", name="Super Admin", is_deleted=False))
        s.add(RoleModel(id=9, tenant_id=tid, code="FINANCE", name="Finance Manager", is_deleted=False))
        await s.commit()

        sa_identity = ResolvedFavoriteIdentity(
            company_ref_id=1,
            user_ref_id=1,
            retailer_ref_id=None,
            user_type_ref_id=1,
            role_ref_id=2,
            role_codes=["SUPER_ADMIN"],
            is_admin=True,
            is_super_admin=True,
            actor_email="admin@near4you.store",
        )
        sa_menus = await MenuFavoriteService.get_permitted_menus(s, sa_identity)
        rpt_codes = {m.menu_code: m for m in sa_menus}
        assert "ADMIN_RPT_RECHARGE" in rpt_codes
        assert rpt_codes["ADMIN_RPT_RECHARGE"].menu_href == "/admin/reports/recharge-transactions"
        assert rpt_codes["ADMIN_RPT_RECHARGE"].menu_category == "Reports, Monitoring & Error Audit"

        fin_identity = ResolvedFavoriteIdentity(
            company_ref_id=1,
            user_ref_id=2,
            retailer_ref_id=None,
            user_type_ref_id=1,
            role_ref_id=9,
            role_codes=["FINANCE"],
            is_admin=True,
            is_super_admin=False,
            actor_email="finance@near4you.store",
        )
        fin_menus = await MenuFavoriteService.get_permitted_menus(s, fin_identity)
        fin_codes = {m.menu_code for m in fin_menus}
        assert "ADMIN_RPT_PAYIN" in fin_codes
        assert "ADMIN_RPT_RECHARGE" in fin_codes
    MenuFavoriteService._seeded_flag = False


@pytest.mark.asyncio
async def test_admin_recharge_report_resolves_actual_retailer_name_and_never_uses_company_fallback(report_db):
    from sqlalchemy import select

    Session, ids = report_db
    comp_admin_hdr = _admin_hdr(1, ["ADMIN"])
    super_admin_hdr = _admin_hdr(1, ["SUPER_ADMIN"])

    base_ts = datetime(2026, 12, 12, 9, 0, 0, tzinfo=timezone.utc)
    async with Session() as s:
        r101 = (await s.execute(select(RetailerModel).where(RetailerModel.retailer_ref_id == 101))).scalar_one()
        r101.retailer_code = "N4U-R669426"
        r101.owner_name = "Ramesh Kumar"
        r101.store_name = "Ramesh Telecom"
        r101.legal_name = "Ramesh Telecom"

        r102 = (await s.execute(select(RetailerModel).where(RetailerModel.retailer_ref_id == 102))).scalar_one()
        r102.retailer_code = "N4U-R999999"
        r102.owner_name = "Near4You"
        r102.store_name = "NEAR4YOU"
        r102.legal_name = "Near4You"

        # Stored retailer_name was corrupted with retailer_code ("N4U-R669426")
        t_good = _seed_txn(1, 101, ids["r1"], "RET-RES-001", base_ts)
        t_good.retailer_code = "N4U-R669426"
        t_good.retailer_name = "N4U-R669426"

        # Retailer record only contains company name/code and transaction stores company name
        t_missing = _seed_txn(1, 102, ids["r1b"], "RET-RES-002", base_ts + timedelta(minutes=1))
        t_missing.retailer_code = "N4U-R999999"
        t_missing.retailer_name = "Near4You"

        # Company 2 transaction with same retailer_ref_id=101 must stay isolated from Company 1
        t_c2 = _seed_txn(2, 201, ids["r2"], "RET-RES-C2-001", base_ts + timedelta(minutes=2))
        t_c2.retailer_code = "SMS-201"
        t_c2.retailer_name = "SMS-201"

        s.add_all([t_good, t_missing, t_c2])
        await s.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get(
            "/api/v1/mobile-recharge/reports/grid",
            headers=comp_admin_hdr,
            params={"portal": "admin"},
        )
        assert res.status_code == 200
        by_order = {x["order_id"]: x for x in res.json()["items"]}
        assert by_order["RET-RES-001"]["retailer_name"] == "Ramesh Kumar"
        assert by_order["RET-RES-001"]["retailer_code"] == "N4U-R669426"
        # Must NEVER fall back to company name when retailer name is unavailable
        assert by_order["RET-RES-002"]["retailer_name"] == "Retailer Name Unavailable"
        assert by_order["RET-RES-002"]["retailer_code"] == "N4U-R999999"

        # Retailer filter dropdown must also show resolved retailer names
        opt_map = {r["value"]: r for r in res.json()["filter_options"]["retailers"]}
        assert opt_map["101"]["retailer_name"] == "Ramesh Kumar"
        assert opt_map["102"]["retailer_name"] == "Retailer Name Unavailable"
        # Company 2 retailer must not leak into Company 1 admin response
        assert "201" not in opt_map

        # Super Admin detail endpoint must also return clean retailer_name
        det = await client.get("/api/v1/mobile-recharge/transactions/RET-RES-001", headers=super_admin_hdr)
        assert det.status_code == 200
        assert det.json()["transaction"]["retailer_name"] == "Ramesh Kumar"
        assert det.json()["transaction"]["retailer_code"] == "N4U-R669426"



