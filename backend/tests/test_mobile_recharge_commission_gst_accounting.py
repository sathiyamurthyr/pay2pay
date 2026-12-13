import uuid
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import BigInteger, select, text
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
from app.infrastructure.db.transaction_engine_models import CentralTransactionModel
from app.main import app


def _hdr(uid: uuid.UUID, user_type: str, cref: int, rref: int | None = None, rcode: str | None = None) -> dict:
    tok = create_access_token(
        subject=str(uid),
        tenant_id="93538c98-0b19-493c-a247-4cdb02a46c68",
        roles=[user_type],
        company_ref_id=cref,
        user_type_ref_id=1 if user_type == "ADMIN" else 2,
        retailer_ref_id=rref,
        retailer_code=rcode,
    )
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture
async def acct_ctx(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "live")
    monkeypatch.setenv("ENABLE_MOBILE_RECHARGE", "true")
    MobileRechargeService.reset_runtime_cache()

    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    tables = [
        UserTypeModel.__table__,
        CompanyModel.__table__,
        AdminUserModel.__table__,
        RetailerModel.__table__,
        RetailerWalletModel.__table__,
        RetailerMpinAuditModel.__table__,
        CustomerPinModel.__table__,
        RoleModel.__table__,
        UserRoleModel.__table__,
        UserSessionModel.__table__,
        BbpsCategoryModel.__table__,
        BbpsServiceModel.__table__,
        BbpsVendorModel.__table__,
        CustomerServiceConfigurationModel.__table__,
        N4yCommercialChargeModel.__table__,
        VendorCommercialChargeModel.__table__,
        CompanyCommercialChargeModel.__table__,
        CommercialChargeHistoryModel.__table__,
        MobileRechargeOperatorModel.__table__,
        MobileRechargeCircleModel.__table__,
        MobileRechargeRuleConfigModel.__table__,
        MobileRechargeVendorConfigModel.__table__,
        MobileRechargePlanCacheModel.__table__,
        MobileRechargeBillFetchModel.__table__,
        MobileRechargeTransactionModel.__table__,
        MobileRechargeAuditLogModel.__table__,
        MobileRechargeMockWalletModel.__table__,
        MobileRechargeMockWalletLedgerModel.__table__,
        CentralTransactionModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))

    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    t_id = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    c1_id = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    r1_id = uuid.uuid4()
    adm_id = uuid.uuid4()

    async with Session() as s:
        CommercialChargesService._tables_ready = True
        s.add_all([
            UserTypeModel(user_type_ref_id=1, user_type_code="ADMIN", user_type_name="Admin", code="ADMIN", name="Admin"),
            UserTypeModel(user_type_ref_id=2, user_type_code="RETAILER", user_type_name="Retailer", code="RETAILER", name="Retailer"),
        ])
        s.add(
            CompanyModel(
                id=1,
                public_id=c1_id,
                company_ref_id=1,
                tenant_id=t_id,
                tenant_ref_id=1,
                tenant_code="NEAR4YOU",
                company_code="NEAR4YOU",
                company_name="Near4You",
                display_name="Near4You",
                legal_name="Near4You Store",
                status="ACTIVE",
            )
        )
        s.add(
            AdminUserModel(
                id=1,
                public_id=adm_id,
                admin_user_ref_id=1,
                tenant_ref_id=1,
                tenant_id=t_id,
                company_id=c1_id,
                company_ref_id=1,
                username="n4y_adm",
                email="admin@near4you.store",
                full_name="Near4You Admin",
                hashed_password="x",
                user_type="ADMIN",
                status="ACTIVE",
            )
        )
        s.add(
            RetailerModel(
                id=101,
                public_id=r1_id,
                retailer_ref_id=101,
                tenant_id=t_id,
                tenant_ref_id=1,
                company_id=c1_id,
                company_ref_id=1,
                retailer_code="N4U-R101",
                owner_name="Ramesh Kumar",
                store_name="Ramesh Telecom",
                legal_name="Ramesh Telecom",
                status="ACTIVE",
            )
        )
        s.add(
            RetailerWalletModel(
                id=1,
                public_id=uuid.uuid4(),
                tenant_id=t_id,
                company_id=c1_id,
                retailer_id=r1_id,
                user_ref_id=101,
                user_type_ref_id=2,
                wallet_balance=10000.00,
                is_active=True,
                is_deleted=False,
            )
        )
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
                is_active=True,
                created_by="seed",
            )
        )
        # Do NOT seed MobileRechargeRuleConfigModel so ensure_company_ready creates the default Rs 1.00 / 18% GST rules
        s.add_all([
            MobileRechargeOperatorModel(
                cmp_ref_id=1,
                operator_code="JIO",
                operator_name="Reliance Jio",
                service_mode="PREPAID",
                earthlypath_op_code="140",
                is_verified_code=True,
                supports_plan_fetch=True,
                is_active=True,
                display_order=1,
            ),
            MobileRechargeOperatorModel(
                cmp_ref_id=1,
                operator_code="JIO_POSTPAID",
                operator_name="Jio Postpaid",
                service_mode="POSTPAID",
                earthlypath_op_code="159",
                is_verified_code=True,
                supports_bill_fetch=True,
                is_active=True,
                display_order=2,
            ),
        ])
        s.add(
            MobileRechargeCircleModel(
                cmp_ref_id=1,
                circle_id="20",
                circle_name="Tamil Nadu",
                is_active=True,
                display_order=1,
            )
        )
        await s.commit()

    seen_keys = set()

    async def sp_sim_wallet_update(cls, db: AsyncSession, dto, actor_user=None):
        dedupe_key = (dto.user_ref_id, dto.txn_id, dto.entry_type)
        if dedupe_key in seen_keys:
            return WalletAdjustmentResult(
                success=False,
                txn_id=dto.txn_id,
                entry_type=dto.entry_type,
                amount=dto.amount,
                payout_amount=dto.payout_amount or dto.amount,
                charge_amount=dto.charge_amount or 0.0,
                gst_amount=dto.gst_amount or 0.0,
                balance_before=0.0,
                balance_after=0.0,
                status="FAILED",
                error_code="DUPLICATE_TRANSACTION",
                error_message="Duplicate transaction",
                service_name=dto.service_name or "",
                wallet_type="MAIN",
                user_ref_id=dto.user_ref_id,
                user_type_ref_id=2,
                user_code=dto.retailer_code,
                user_name="Ramesh Kumar",
                narration=dto.narration,
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
        w = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == dto.user_ref_id))).scalars().first()
        ret = (await db.execute(select(RetailerModel).where(RetailerModel.retailer_ref_id == dto.user_ref_id))).scalars().first()
        before = Decimal(str(w.wallet_balance)).quantize(Decimal("0.01"))
        total_d = Decimal(str(dto.amount)).quantize(Decimal("0.01"))
        if dto.entry_type == "DEBIT" and before < total_d:
            return WalletAdjustmentResult(
                success=False,
                txn_id=dto.txn_id,
                entry_type="DEBIT",
                amount=float(total_d),
                payout_amount=0.0,
                charge_amount=0.0,
                gst_amount=0.0,
                balance_before=float(before),
                balance_after=float(before),
                status="FAILED",
                error_code="INSUFFICIENT_BALANCE",
                error_message="Insufficient wallet balance",
                service_name=dto.service_name or "",
                wallet_type="MAIN",
                user_ref_id=dto.user_ref_id,
                user_type_ref_id=2,
                user_code=dto.retailer_code,
                user_name="Ramesh Kumar",
                narration=dto.narration,
                timestamp=datetime.now(timezone.utc).isoformat(),
            )

        after = before - total_d if dto.entry_type == "DEBIT" else before + total_d
        w.wallet_balance = float(after)
        db.add(
            CentralTransactionModel(
                public_id=uuid.uuid4(),
                tenant_id=ret.tenant_id,
                company_id=ret.company_id,
                tenant_ref_id=1,
                company_ref_id=ret.company_ref_id,
                retailer_ref_id=ret.retailer_ref_id,
                user_ref_id=ret.retailer_ref_id,
                user_type_ref_id=2,
                retailer_id=ret.public_id,
                retailer_name=ret.owner_name,
                txn_id=dto.txn_id,
                ref_id=dto.ref_id or dto.txn_id,
                service_name=dto.service_name,
                wallet_type="MAIN",
                user_type="RETAILER",
                entry_type=dto.entry_type,
                amount=float(total_d),
                balance_before=float(before),
                balance_after=float(after),
                status="SUCCESS",
                narration=dto.narration,
                partition_year=2026,
                partition_month=12,
                partition_day=12,
                is_active=True,
                is_deleted=False,
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
            )
        )
        await db.commit()
        seen_keys.add(dedupe_key)
        return WalletAdjustmentResult(
            success=True,
            txn_id=dto.txn_id,
            entry_type=dto.entry_type,
            amount=float(total_d),
            payout_amount=float(dto.payout_amount or total_d),
            charge_amount=float(dto.charge_amount or 0.0),
            gst_amount=float(dto.gst_amount or 0.0),
            balance_before=float(before),
            balance_after=float(after),
            status="SUCCESS",
            service_name=dto.service_name or "",
            wallet_type="MAIN",
            user_ref_id=dto.user_ref_id,
            user_type_ref_id=2,
            user_code=dto.retailer_code,
            user_name="Ramesh Kumar",
            narration=dto.narration,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

    monkeypatch.setattr(WalletBalanceAdjustmentService, "execute_wallet_balance_update", classmethod(sp_sim_wallet_update))

    async def override_get_db():
        async with Session() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    MobileRechargeService._tables_created = True
    try:
        yield Session, {"r1_uuid": r1_id, "adm_uuid": adm_id}
    finally:
        app.dependency_overrides.clear()
        MobileRechargeService.reset_runtime_cache()
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("amount", [11.0, 15.0, 199.0, 225.0, 349.0, 999.0])
async def test_prepaid_and_postpaid_live_commission_gst_accounting(acct_ctx, monkeypatch, amount):
    """Verify exact Rs 1.00 commission CR, 18% GST (Rs 0.18) DR, separate ledger rows & net debit for Rs 11, 199, 225, 349, 999."""
    Session, ids = acct_ctx
    r1_hdr = _hdr(ids["r1_uuid"], "RETAILER", 1, 101, "N4U-R101")
    adm_hdr = _hdr(ids["adm_uuid"], "ADMIN", 1)

    async def fake_post(cls, creds, endpoint, payload):
        if endpoint == "/PlanFetchApi":
            return {
                "statusCode": "TXN",
                "status": "Success",
                "dataContent": {
                    "records": {
                        "Popular": [
                            {"Rs": str(int(amount)), "Validity": "28 Days", "Desc": f"Plan Rs {int(amount)}"}
                        ]
                    }
                },
            }
        if endpoint == "/DoRecharge":
            return {
                "statusCode": "TXN",
                "statusMsg": "Recharge Successful",
                "dataContent": {
                    "OrderId": payload["orderId"],
                    "MobileNo": payload["MobileNo"],
                    "BillAmount": payload["Amount"],
                    "Status": "Success",
                    "TransactionId": f"VND{int(amount)}",
                    "OperatorId": f"OP{int(amount)}",
                },
            }
        if endpoint == "/DoPostpaidBillFetch":
            return {
                "statusCode": "TXN",
                "status": "Success",
                "dataContent": {
                    "billValidationId": f"BVID{int(amount)}",
                    "consumerNo": "9840000001",
                    "consumerName": "Ramesh Customer",
                    "billAmount": f"{amount:.2f}",
                    "billDate": "2026-12-01",
                    "dueDate": "2026-12-20",
                },
            }
        if endpoint == "/DoPostpaidBillPayment":
            return {
                "statusCode": "TXN",
                "statusMsg": "Bill Payment Successful",
                "dataContent": {
                    "OrderId": payload["orderId"],
                    "ConsumerNo": payload["consumerNo"],
                    "BillAmount": payload["billAmount"],
                    "Status": "Success",
                    "TransactionId": f"VNDPO{int(amount)}",
                    "OperatorId": f"OPPO{int(amount)}",
                },
            }
        raise AssertionError(f"Unexpected endpoint: {endpoint}")

    monkeypatch.setattr(EarthlyPathRechargeClient, "post", classmethod(fake_post))
    expected_net = round(amount - 1.00 + 0.18, 2)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1) PREPAID Plans + Recharge
        plan_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/plans",
            headers=r1_hdr,
            json={"operator_code": "JIO", "circle_id": "20"},
        )
        assert plan_res.status_code == 200
        plan_ref_id = next(p["plan_ref_id"] for p in plan_res.json()["plans"] if float(p["amount"]) == amount)

        async with Session() as db:
            rules = (
                await db.execute(
                    select(MobileRechargeRuleConfigModel).where(MobileRechargeRuleConfigModel.cmp_ref_id == 1)
                )
            ).scalars().all()
            assert len(rules) == 2
            for ru in rules:
                assert ru.commission_type == "FIXED"
                assert float(ru.commission_value) == pytest.approx(1.0)
                assert ru.fee_type == "NONE"
                assert float(ru.fee_value) == pytest.approx(0.0)
                assert float(ru.fixed_fee) == pytest.approx(0.0)
                assert float(ru.gst_percent) == pytest.approx(18.0)
            w_start = await WalletBalanceAdjustmentService.get_realtime_wallet_balance(db, ids["r1_uuid"])

        pre_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9840000001",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": plan_ref_id,
                "amount": amount,
                "idempotency_key": f"pre-{int(amount)}",
            },
        )
        assert pre_res.status_code == 200, pre_res.text
        pre_txn = pre_res.json()["transaction"]
        assert pre_txn["status"] == "SUCCESS"
        assert pre_txn["recharge_amount"] == pytest.approx(amount)
        assert pre_txn["service_fee"] == pytest.approx(0.0)
        assert pre_txn["commission_amount"] == pytest.approx(1.00)
        assert pre_txn["gst_amount"] == pytest.approx(0.18)
        assert pre_txn["total_debit_entries"] == pytest.approx(round(amount + 0.18, 2))
        assert pre_txn["total_credit_entries"] == pytest.approx(1.00)
        assert pre_txn["net_wallet_debit"] == pytest.approx(expected_net)
        assert pre_txn["total_debit_amount"] == pytest.approx(expected_net)
        assert pre_txn["closing_balance"] == pytest.approx(round(w_start - expected_net, 2))

        # 2) POSTPAID Bill Fetch + Pay
        bf_res = await client.post(
            "/api/v1/mobile-recharge/postpaid/fetch-bill",
            headers=r1_hdr,
            json={"mobile_number": "9840000001", "operator_code": "JIO_POSTPAID"},
        )
        assert bf_res.status_code == 200
        bf = bf_res.json()["bill"]
        assert bf["bill_amount"] == pytest.approx(amount)
        assert bf["commission_amount"] == pytest.approx(1.00)
        assert bf["gst_amount"] == pytest.approx(0.18)
        assert bf["total_debit_entries"] == pytest.approx(round(amount + 0.18, 2))
        assert bf["total_credit_entries"] == pytest.approx(1.00)
        assert bf["net_debit_amount"] == pytest.approx(expected_net)
        assert bf["total_debit_amount"] == pytest.approx(expected_net)

        w_mid = round(w_start - expected_net, 2)
        po_res = await client.post(
            "/api/v1/mobile-recharge/postpaid/pay-bill",
            headers=r1_hdr,
            json={
                "fetch_reference": bf["fetch_reference"],
                "confirmed_amount": amount,
                "idempotency_key": f"po-{int(amount)}",
            },
        )
        assert po_res.status_code == 200
        po_txn = po_res.json()["transaction"]
        assert po_txn["status"] == "SUCCESS"
        assert po_txn["recharge_amount"] == pytest.approx(amount)
        assert po_txn["service_fee"] == pytest.approx(0.0)
        assert po_txn["commission_amount"] == pytest.approx(1.00)
        assert po_txn["gst_amount"] == pytest.approx(0.18)
        assert po_txn["total_debit_amount"] == pytest.approx(expected_net)
        assert po_txn["closing_balance"] == pytest.approx(round(w_mid - expected_net, 2))

        pre_oid = pre_txn["order_id"]
        po_oid = po_txn["order_id"]

        async with Session() as db:
            for oid in (pre_oid, po_oid):
                rows = (
                    await db.execute(
                        text(
                            "SELECT txn_id, ref_id, entry_type, service_name, amount, balance_before, balance_after "
                            "FROM transactions WHERE txn_id = :oid OR ref_id = :oid ORDER BY transactions_ref_id ASC"
                        ),
                        {"oid": oid},
                    )
                ).fetchall()
                assert len(rows) == 3
                assert rows[0][0] == oid and rows[0][2] == "DEBIT" and float(rows[0][4]) == pytest.approx(amount)
                assert rows[1][0] == f"COMM-{oid}" and rows[1][2] == "CREDIT" and rows[1][3] == "COMMISSION" and float(rows[1][4]) == pytest.approx(1.00)
                assert rows[2][0] == f"GST-{oid}" and rows[2][2] == "DEBIT" and rows[2][3] == "GST" and float(rows[2][4]) == pytest.approx(0.18)
                assert float(rows[0][6]) == float(rows[1][5])
                assert float(rows[1][6]) == float(rows[2][5])

        # Verify Admin Recharge Report Grid returns exact ledger-reconciled columns
        rep_res = await client.get(
            "/api/v1/mobile-recharge/reports/grid",
            headers=adm_hdr,
            params={"portal": "admin"},
        )
        assert rep_res.status_code == 200, rep_res.text
        items = rep_res.json()["items"]
        for oid in (pre_oid, po_oid):
            row = next(i for i in items if i["order_id"] == oid)
            assert row["recharge_amount"] == pytest.approx(amount)
            assert row["commission_amount"] == pytest.approx(1.00)
            assert row["gst_amount"] == pytest.approx(0.18)
            assert row["service_fee"] == pytest.approx(0.00)
            assert row["total_debit_amount"] == pytest.approx(expected_net)

        # Verify Retailer Recharge Report Grid, Recent Transactions, and Admin List Endpoint return exact Rs 1.00 commission
        ret_rep_res = await client.get(
            "/api/v1/mobile-recharge/reports/grid",
            headers=r1_hdr,
            params={"portal": "retailer"},
        )
        assert ret_rep_res.status_code == 200, ret_rep_res.text
        ret_items = ret_rep_res.json()["items"]
        for oid in (pre_oid, po_oid):
            r_row = next(i for i in ret_items if i["order_id"] == oid)
            assert r_row["commission_amount"] == pytest.approx(1.00)
            assert r_row["gst_amount"] == pytest.approx(0.18)
            assert r_row["total_debit_amount"] == pytest.approx(expected_net)

        recent_res = await client.get(
            "/api/v1/mobile-recharge/transactions",
            headers=r1_hdr,
            params={"limit": 5},
        )
        assert recent_res.status_code == 200, recent_res.text
        recent_items = recent_res.json()["items"]
        for oid in (pre_oid, po_oid):
            rec_row = next(i for i in recent_items if i["order_id"] == oid)
            assert rec_row["commission_amount"] == pytest.approx(1.00)
            assert rec_row["gst_amount"] == pytest.approx(0.18)
            assert rec_row["total_debit_amount"] == pytest.approx(expected_net)

        adm_list_res = await client.get(
            "/api/v1/mobile-recharge/admin/transactions",
            headers=adm_hdr,
            params={"limit": 10},
        )
        assert adm_list_res.status_code == 200, adm_list_res.text
        adm_items = adm_list_res.json()["items"]
        for oid in (pre_oid, po_oid):
            a_row = next(i for i in adm_items if i["order_id"] == oid)
            assert a_row["commission_amount"] == pytest.approx(1.00)
            assert a_row["gst_amount"] == pytest.approx(0.18)
            assert a_row["total_debit_amount"] == pytest.approx(expected_net)

        # Verify _credit_commission_idempotently retry / pre-existing ledger recovery never duplicates or leaves 0.00
        async with Session() as db:
            txn_obj = (
                await db.execute(
                    select(MobileRechargeTransactionModel).where(
                        MobileRechargeTransactionModel.order_id == pre_oid
                    )
                )
            ).scalars().first()
            txn_obj.commission_credit_status = "PENDING"
            txn_obj.commission_credit_txn_id = None
            txn_obj.commission_amount = 0.0
            await MobileRechargeService._credit_commission_idempotently(
                db, txn_obj, actor_email="retry-callback"
            )
            await db.commit()
            await db.refresh(txn_obj)
            assert txn_obj.commission_credit_status == "CREDITED"
            assert txn_obj.commission_credit_txn_id == f"COMM-{pre_oid}"
            assert float(txn_obj.commission_amount) == pytest.approx(1.00)
            comm_rows = (
                await db.execute(
                    text("SELECT COUNT(*) FROM transactions WHERE txn_id = :cid"),
                    {"cid": f"COMM-{pre_oid}"},
                )
            ).scalar()
            assert comm_rows == 1


@pytest.mark.asyncio
async def test_failure_no_commission_and_post_success_reversal_idempotent(acct_ctx, monkeypatch):
    """
    Verify:
    1) Retailer with exact Rs 199.00 balance succeeds because Rs 1.00 commission credits before Rs 0.18 GST debits (closing 0.82).
    2) Failure awards ZERO commission & ZERO GST, reversing only Rs 199.00.
    3) Reversal of an already-CREDITED SUCCESS recharge reverses Recharge DR (+199), Commission CR (-1.00), and GST DR (+0.18) idempotently with zero duplicates.
    """
    Session, ids = acct_ctx
    r1_hdr = _hdr(ids["r1_uuid"], "RETAILER", 1, 101, "N4U-R101")
    recharge_mode = {"fail": True}

    async def fake_post(cls, creds, endpoint, payload):
        if endpoint == "/PlanFetchApi":
            return {
                "statusCode": "TXN",
                "dataContent": {"records": {"Popular": [{"Rs": "199", "Validity": "28 Days", "Desc": "Plan 199"}]}},
            }
        if endpoint == "/DoRecharge":
            if recharge_mode["fail"]:
                return {
                    "statusCode": "ERR",
                    "statusMsg": "Operator Down",
                    "dataContent": {"OrderId": payload["orderId"], "Status": "Failed", "Msg": "Operator Down"},
                }
            return {
                "statusCode": "TXN",
                "statusMsg": "Success",
                "dataContent": {
                    "OrderId": payload["orderId"],
                    "Status": "Success",
                    "TransactionId": "VND199OK",
                    "OperatorId": "OP199OK",
                },
            }
        raise AssertionError(endpoint)

    monkeypatch.setattr(EarthlyPathRechargeClient, "post", classmethod(fake_post))

    async with Session() as db:
        w = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == 101))).scalars().first()
        w.wallet_balance = 199.00
        await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        plans = await client.post(
            "/api/v1/mobile-recharge/prepaid/plans",
            headers=r1_hdr,
            json={"operator_code": "JIO", "circle_id": "20"},
        )
        assert plans.status_code == 200
        p199 = next(p["plan_ref_id"] for p in plans.json()["plans"] if float(p["amount"]) == 199.0)

        # Case A: Failed recharge on exact 199.00 balance -> reversed cleanly back to 199.00, 0 comm/gst
        recharge_mode["fail"] = True
        fail_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9840000010",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": p199,
                "amount": 199.0,
                "idempotency_key": "fail-199",
            },
        )
        assert fail_res.status_code == 200, fail_res.text
        fail_txn = fail_res.json()["transaction"]
        assert fail_txn["status"] == "REVERSED"
        assert fail_txn["commission_amount"] == pytest.approx(0.0)
        assert fail_txn["gst_amount"] == pytest.approx(0.0)
        assert fail_txn["reversal_amount"] == pytest.approx(199.0)
        assert fail_txn["closing_balance"] == pytest.approx(199.00)

        # Case B: Success on exact 199.00 -> closing 0.82
        recharge_mode["fail"] = False
        ok_res = await client.post(
            "/api/v1/mobile-recharge/prepaid/recharge",
            headers=r1_hdr,
            json={
                "mobile_number": "9840000011",
                "operator_code": "JIO",
                "circle_id": "20",
                "plan_ref_id": p199,
                "amount": 199.0,
                "idempotency_key": "ok-199",
            },
        )
        assert ok_res.status_code == 200
        ok_txn = ok_res.json()["transaction"]
        assert ok_txn["status"] == "SUCCESS"
        assert ok_txn["closing_balance"] == pytest.approx(0.82)
        assert ok_txn["total_debit_amount"] == pytest.approx(198.18)

    async with Session() as db:
        fail_rows = (
            await db.execute(
                text("SELECT txn_id FROM transactions WHERE txn_id = :oid OR ref_id = :oid"),
                {"oid": fail_txn["order_id"]},
            )
        ).fetchall()
        assert len(fail_rows) == 2

        txn_row = (
            await db.execute(
                select(MobileRechargeTransactionModel).where(
                    MobileRechargeTransactionModel.order_id == ok_txn["order_id"]
                )
            )
        ).scalars().first()
        await MobileRechargeService._execute_exact_reversal(
            db, txn_row, actor_email="callback", reason="Operator late refund"
        )
        await db.commit()
        await db.refresh(txn_row)

        assert txn_row.status == "REVERSED"
        assert txn_row.reversal_status == "REVERSED"
        assert float(txn_row.commission_amount) == pytest.approx(0.0)
        assert float(txn_row.gst_amount) == pytest.approx(0.0)
        assert float(txn_row.reversal_amount) == pytest.approx(198.18)
        assert await WalletBalanceAdjustmentService.get_realtime_wallet_balance(db, ids["r1_uuid"]) == pytest.approx(199.00)

        # Second reversal attempt must be a complete no-op
        await MobileRechargeService._execute_exact_reversal(
            db, txn_row, actor_email="callback-dup", reason="Duplicate callback"
        )
        await db.commit()
        assert await WalletBalanceAdjustmentService.get_realtime_wallet_balance(db, ids["r1_uuid"]) == pytest.approx(199.00)

        all_ok_rows = (
            await db.execute(
                text("SELECT txn_id, entry_type, amount FROM transactions WHERE txn_id = :oid OR ref_id = :oid ORDER BY transactions_ref_id ASC"),
                {"oid": ok_txn["order_id"]},
            )
        ).fetchall()
        assert len(all_ok_rows) == 6
        rev_ids = [r[0] for r in all_ok_rows[3:]]
        assert rev_ids == [ok_txn["order_id"], f"REV-COMM-{ok_txn['order_id']}", f"REV-GST-{ok_txn['order_id']}"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "comm_val,expected_gst,expected_net",
    [
        (1.0, 0.18, 199.18),
        (2.0, 0.36, 198.36),
        (5.0, 0.90, 195.90),
        (10.0, 1.80, 191.80),
    ],
)
async def test_dynamic_quote_and_postpaid_bill_fetch_gst_scales_with_commission(
    acct_ctx, monkeypatch, comm_val, expected_gst, expected_net
):
    """Verify PREPAID /quote and POSTPAID /fetch-bill return dynamic commission GST (18% of configured commission) and net debit."""
    Session, ids = acct_ctx
    r1_hdr = _hdr(ids["r1_uuid"], "RETAILER", 1, 101, "N4U-R101")

    async def fake_post(cls, creds, endpoint, payload):
        if endpoint == "/DoPostpaidBillFetch":
            return {
                "statusCode": "TXN",
                "status": "Success",
                "dataContent": {
                    "billValidationId": f"BVID{int(comm_val)}",
                    "consumerNo": "9840000001",
                    "consumerName": "Ramesh Customer",
                    "billAmount": "200.00",
                    "billDate": "2026-12-01",
                    "dueDate": "2026-12-20",
                },
            }
        raise AssertionError(endpoint)

    monkeypatch.setattr(EarthlyPathRechargeClient, "post", classmethod(fake_post))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        async with Session() as db:
            await MobileRechargeService.ensure_company_ready(
                db, cmp_ref_id=1, actor_user_type_ref_id=2, actor_user_ref_id=101
            )
            rules = (
                await db.execute(
                    select(MobileRechargeRuleConfigModel).where(MobileRechargeRuleConfigModel.cmp_ref_id == 1)
                )
            ).scalars().all()
            for ru in rules:
                ru.commission_type = "FIXED"
                ru.commission_value = comm_val
                ru.gst_percent = 18.0
            await db.commit()

        q_res = await client.post(
            "/api/v1/mobile-recharge/quote",
            headers=r1_hdr,
            json={"service_mode": "PREPAID", "operator_code": "JIO", "amount": 200.0},
        )
        assert q_res.status_code == 200, q_res.text
        q = q_res.json()["quote"]
        assert q["principal_amount"] == pytest.approx(200.0)
        assert q["commission_amount"] == pytest.approx(comm_val)
        assert q["commission_gst_amount"] == pytest.approx(expected_gst)
        assert q["gst_percent"] == pytest.approx(18.0)
        assert q["total_debit_entries"] == pytest.approx(round(200.0 + expected_gst, 2))
        assert q["total_credit_entries"] == pytest.approx(comm_val)
        assert q["net_debit_amount"] == pytest.approx(expected_net)
        assert q["total_debit_amount"] == pytest.approx(expected_net)

        bf_res = await client.post(
            "/api/v1/mobile-recharge/postpaid/fetch-bill",
            headers=r1_hdr,
            json={"mobile_number": "9840000001", "operator_code": "JIO_POSTPAID"},
        )
        assert bf_res.status_code == 200, bf_res.text
        bf = bf_res.json()["bill"]
        assert bf["bill_amount"] == pytest.approx(200.0)
        assert bf["commission_amount"] == pytest.approx(comm_val)
        assert bf["commission_gst_amount"] == pytest.approx(expected_gst)
        assert bf["gst_percent"] == pytest.approx(18.0)
        assert bf["total_debit_entries"] == pytest.approx(round(200.0 + expected_gst, 2))
        assert bf["total_credit_entries"] == pytest.approx(comm_val)
        assert bf["net_debit_amount"] == pytest.approx(expected_net)
        assert bf["total_debit_amount"] == pytest.approx(expected_net)
