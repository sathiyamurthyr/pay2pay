import uuid
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock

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
from app.application.ledger_standardization import (
    classify_ledger_component,
    enrich_ledger_description,
    resolve_original_txn_id,
    standardize_service_name,
)
from app.application.mobile_recharge_service import MobileRechargeService
from app.application.wallet_balance_service import (
    WalletAdjustmentDTO,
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
    UserTypeModel,
)
from app.infrastructure.db.payout_workflow_models import CustomerPinModel
from app.infrastructure.db.transaction_engine_models import CentralTransactionModel
from app.main import app


# ==============================================================================
# 1. UNIT TESTS FOR STANDARDIZATION HELPERS (Tests 8, 9, 10)
# ==============================================================================

def test_standardize_service_names_all_variants():
    assert standardize_service_name("MOBILE_PREPAID_RECHARGE", entry_type="DEBIT") == "Mobile Prepaid Recharge"
    assert standardize_service_name("MOBILE_PREPAID_RECHARGE", entry_type="CREDIT", status="REVERSED") == "Mobile Prepaid Reversal"
    assert standardize_service_name("MOBILE_POSTPAID_BILL", entry_type="DEBIT") == "Mobile Postpaid Payment"
    assert standardize_service_name("MOBILE_POSTPAID_BILL", entry_type="CREDIT", narration="Reversal for Mobile Postpaid") == "Mobile Postpaid Reversal"
    assert standardize_service_name("RECHARGE", entry_type="DEBIT") == "Mobile Recharge"
    assert standardize_service_name("PAYOUT", entry_type="DEBIT") == "Payout"
    assert standardize_service_name("PAYOUT", entry_type="CREDIT") == "Payout Reversal"
    assert standardize_service_name("PAYOUT_REVERSAL", entry_type="CREDIT") == "Payout Reversal"
    assert standardize_service_name("MANUAL_ADJUSTMENT", entry_type="CREDIT") == "Wallet Credit"
    assert standardize_service_name("MANUAL_ADJUSTMENT", entry_type="DEBIT") == "Wallet Debit"
    assert standardize_service_name("COMMISSION", entry_type="CREDIT") == "Commission Credit"
    assert standardize_service_name("REFUND", entry_type="CREDIT", txn_id="REV-MR2026121201", ref_id="MR2026121201", narration="Reversal for Mobile Prepaid") == "Mobile Prepaid Reversal"
    assert standardize_service_name("MANUAL_ADJUSTMENT", entry_type="CREDIT", narration="GST Credit for payout") == "GST Credit"
    assert standardize_service_name("MANUAL_ADJUSTMENT", entry_type="CREDIT", narration="TDS Credit Sec 194O") == "TDS Credit"


def test_original_tid_resolution_and_description_enrichment():
    orig, is_rev, rev_ref = resolve_original_txn_id(
        "REV-MR202612120001",
        ref_id="MR202612120001",
        raw_service="REFUND",
        entry_type="CREDIT",
    )
    assert orig == "MR202612120001"
    assert is_rev is True
    assert rev_ref == "REV-MR202612120001"

    orig2, is_rev2, rev_ref2 = resolve_original_txn_id(
        "MR202612120002",
        ref_id="REV-MR202612120002",
        raw_service="MOBILE_PREPAID_RECHARGE",
        entry_type="CREDIT",
        status="REVERSED",
    )
    assert orig2 == "MR202612120002"
    assert is_rev2 is True
    assert rev_ref2 == "REV-MR202612120002"

    desc = enrich_ledger_description(
        "Adjustment",
        raw_service="MANUAL_ADJUSTMENT",
        service_display="Wallet Credit",
        entry_type="CREDIT",
        orig_txn_id="TXN-9001",
        is_reversal=False,
    )
    assert desc != "Adjustment"
    assert "Wallet Credit" in desc
    assert "TXN-9001" in desc
    assert classify_ledger_component("TDS Credit Adjustment", entry_type="CREDIT") == "TDS"


# ==============================================================================
# 2. INTEGRATION FIXTURE WITH SIMULATED SPLIT LEDGER & REVERSAL ACCOUNTING
# ==============================================================================

@pytest.fixture
async def ledger_ctx(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    MobileRechargeService.reset_runtime_cache()
    tables = [
        UserTypeModel.__table__,
        CompanyModel.__table__,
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
        MobileRechargeOperatorModel.__table__,
        MobileRechargeCircleModel.__table__,
        MobileRechargeRuleConfigModel.__table__,
        MobileRechargeVendorConfigModel.__table__,
        MobileRechargePlanCacheModel.__table__,
        MobileRechargeBillFetchModel.__table__,
        MobileRechargeTransactionModel.__table__,
        MobileRechargeAuditLogModel.__table__,
        CentralTransactionModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
        # Minimal compatibility tables queried optionally by transaction_report_router
        await conn.execute(text("CREATE TABLE IF NOT EXISTS company_branding (company_id TEXT, logo_url TEXT)"))
        await conn.execute(text("CREATE TABLE IF NOT EXISTS distributor (distributor_ref_id INTEGER, business_name TEXT, owner_name TEXT)"))
        await conn.execute(text("CREATE TABLE IF NOT EXISTS super_distributor (super_distributor_ref_id INTEGER, business_name TEXT, owner_name TEXT)"))
        await conn.execute(text("CREATE TABLE IF NOT EXISTS regional_manager (id INTEGER, public_id TEXT, full_name TEXT)"))
        await conn.execute(text("CREATE TABLE IF NOT EXISTS retailer_contact (retailer_id TEXT, mobile TEXT)"))
        await conn.execute(text("CREATE TABLE IF NOT EXISTS auth_users (user_id TEXT, public_id TEXT, mobile_number TEXT)"))
        await conn.execute(text("CREATE TABLE IF NOT EXISTS registration_drafts (registration_id TEXT, mobile_number TEXT)"))

    Session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    t_id = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    c1_id = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    c2_id = uuid.UUID("b1e02b56-7742-4549-a4ef-31f5378f00a8")
    r1_id = uuid.uuid4()
    r2_id = uuid.uuid4()

    async with Session() as s:
        s.add_all([
            UserTypeModel(user_type_ref_id=1, user_type_code="ADMIN", user_type_name="Admin", code="ADMIN", name="Admin"),
            UserTypeModel(user_type_ref_id=2, user_type_code="RETAILER", user_type_name="Retailer", code="RETAILER", name="Retailer"),
        ])
        s.add_all([
            CompanyModel(
                id=1, public_id=c1_id, company_ref_id=1, tenant_id=t_id, tenant_ref_id=1, tenant_code="NEAR4YOU",
                company_code="NEAR4YOU", company_name="Near4You", display_name="Near4You",
                legal_name="Near4You Store", status="ACTIVE",
            ),
            CompanyModel(
                id=2, public_id=c2_id, company_ref_id=2, tenant_id=t_id, tenant_ref_id=1, tenant_code="SMSPAY",
                company_code="SMSPAY", company_name="SMSPay", display_name="SMSPay",
                legal_name="SMSPay Pvt Ltd", status="ACTIVE",
            ),
        ])
        s.add_all([
            RetailerModel(
                id=101, public_id=r1_id, retailer_ref_id=101, tenant_id=t_id, tenant_ref_id=1,
                company_id=c1_id, company_ref_id=1, retailer_code="N4U-R101",
                owner_name="Retailer One", store_name="Near4You Store 1", legal_name="Near4You Store 1",
                status="ACTIVE",
            ),
            RetailerModel(
                id=202, public_id=r2_id, retailer_ref_id=202, tenant_id=t_id, tenant_ref_id=1,
                company_id=c2_id, company_ref_id=2, retailer_code="SMS-R202",
                owner_name="Retailer Two", store_name="SMSPay Store 2", legal_name="SMSPay Store 2",
                status="ACTIVE",
            ),
        ])
        s.add_all([
            RetailerWalletModel(
                id=1, public_id=uuid.uuid4(), tenant_id=t_id, company_id=c1_id, retailer_id=r1_id,
                user_ref_id=101, user_type_ref_id=2, wallet_balance=10000.00,
                is_active=True, is_deleted=False,
            ),
            RetailerWalletModel(
                id=2, public_id=uuid.uuid4(), tenant_id=t_id, company_id=c2_id, retailer_id=r2_id,
                user_ref_id=202, user_type_ref_id=2, wallet_balance=5000.00,
                is_active=True, is_deleted=False,
            ),
        ])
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
        s.add_all([
            MobileRechargeOperatorModel(
                cmp_ref_id=1, operator_code="VI", operator_name="Vodafone Idea (Vi)", service_mode="PREPAID",
                earthlypath_op_code="185", is_verified_code=True, supports_plan_fetch=True,
                is_active=True, display_order=1,
            ),
            MobileRechargeOperatorModel(
                cmp_ref_id=1, operator_code="JIO_POSTPAID", operator_name="Jio Postpaid", service_mode="POSTPAID",
                earthlypath_op_code="159", is_verified_code=True, supports_bill_fetch=True,
                is_active=True, display_order=2,
            ),
        ])
        s.add(
            MobileRechargeCircleModel(
                cmp_ref_id=1, circle_id="1", circle_name="Delhi NCR", is_active=True, display_order=1
            )
        )
        s.add_all([
            MobileRechargeRuleConfigModel(
                cmp_ref_id=1, service_mode="PREPAID", is_service_enabled=True,
                allow_custom_prepaid_amount=True,
                min_amount=10.0, max_amount=10000.0,
                commission_type="PERCENTAGE", commission_value=2.0,
                fee_type="FIXED", fee_value=0.0, fixed_fee=0.0, gst_percent=18.0,
            ),
            MobileRechargeRuleConfigModel(
                cmp_ref_id=1, service_mode="POSTPAID", is_service_enabled=True,
                min_amount=10.0, max_amount=50000.0,
                commission_type="PERCENTAGE", commission_value=0.5,
                fee_type="FIXED", fee_value=0.0, fixed_fee=10.0, gst_percent=18.0,
            ),
        ])
        await s.commit()

    seen_keys = set()

    async def sp_sim_wallet_update(cls, db: AsyncSession, dto, actor_user=None):
        """Simulates the updated PostgreSQL `wallet_balance_update` SP with component splitting & idempotency."""
        dedupe_key = (dto.user_ref_id, dto.txn_id, dto.entry_type, dto.ref_id or dto.txn_id)
        if dedupe_key in seen_keys:
            return WalletAdjustmentResult(
                success=False, txn_id=dto.txn_id, entry_type=dto.entry_type, amount=dto.amount,
                payout_amount=dto.payout_amount or dto.amount, charge_amount=dto.charge_amount or 0.0,
                gst_amount=dto.gst_amount or 0.0, balance_before=0.0, balance_after=0.0,
                status="FAILED", error_code="DUPLICATE_TRANSACTION", error_message="Duplicate transaction",
                service_name=dto.service_name or "", wallet_type="MAIN",
                user_ref_id=dto.user_ref_id, user_type_ref_id=2,
                user_code=dto.retailer_code, user_name="Near4You Store 1",
                narration=dto.narration, timestamp=datetime.now(timezone.utc).isoformat(),
            )
        w = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == dto.user_ref_id))).scalars().first()
        ret = (await db.execute(select(RetailerModel).where(RetailerModel.retailer_ref_id == dto.user_ref_id))).scalars().first()
        before = Decimal(str(w.wallet_balance)).quantize(Decimal("0.01"))
        total_d = Decimal(str(dto.amount)).quantize(Decimal("0.01"))
        if dto.entry_type == "DEBIT" and before < total_d:
            return WalletAdjustmentResult(
                success=False, txn_id=dto.txn_id, entry_type="DEBIT", amount=float(total_d),
                payout_amount=0.0, charge_amount=0.0, gst_amount=0.0,
                balance_before=float(before), balance_after=float(before),
                status="FAILED", error_code="INSUFFICIENT_BALANCE", error_message="Insufficient wallet balance",
                service_name=dto.service_name or "", wallet_type="MAIN",
                user_ref_id=dto.user_ref_id, user_type_ref_id=2,
                user_code=dto.retailer_code, user_name="Near4You Store 1",
                narration=dto.narration, timestamp=datetime.now(timezone.utc).isoformat(),
            )

        after = before - total_d if dto.entry_type == "DEBIT" else before + total_d
        w.wallet_balance = float(after)

        p_amt = Decimal(str(dto.payout_amount or 0)).quantize(Decimal("0.01"))
        c_amt = Decimal(str(dto.charge_amount or 0)).quantize(Decimal("0.01"))
        g_amt = Decimal(str(dto.gst_amount or 0)).quantize(Decimal("0.01"))

        components = []
        if p_amt + c_amt + g_amt == total_d and sum(1 for x in (p_amt, c_amt, g_amt) if x > 0) > 1:
            if p_amt > 0:
                components.append((p_amt, f"{dto.narration} – Principal {'Debit' if dto.entry_type == 'DEBIT' else 'Reversal Credit'} (TID: {dto.txn_id})"))
            if c_amt > 0:
                components.append((c_amt, f"{dto.service_name} – Service Charge {'Debit' if dto.entry_type == 'DEBIT' else 'Reversal Credit'} (TID: {dto.txn_id})"))
            if g_amt > 0:
                components.append((g_amt, f"{dto.service_name} – GST {'Debit' if dto.entry_type == 'DEBIT' else 'Credit Reversal'} (TID: {dto.txn_id})"))
        else:
            components.append((total_d, dto.narration or f"{dto.service_name} {dto.entry_type} (TID: {dto.txn_id})"))

        running = before
        for amt_comp, narr_comp in components:
            nxt = running - amt_comp if dto.entry_type == "DEBIT" else running + amt_comp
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
                    retailer_name=ret.store_name,
                    txn_id=dto.txn_id,
                    ref_id=dto.ref_id or dto.txn_id,
                    service_name=dto.service_name,
                    wallet_type="MAIN",
                    user_type="RETAILER",
                    entry_type=dto.entry_type,
                    amount=amt_comp,
                    balance_before=running,
                    balance_after=nxt,
                    status="SUCCESS",
                    narration=narr_comp,
                    partition_year=2026,
                    partition_month=12,
                    partition_day=12,
                    is_active=True,
                    is_deleted=False,
                    created_at=datetime.now(timezone.utc),
                    updated_at=datetime.now(timezone.utc),
                )
            )
            running = nxt
        assert running == after
        seen_keys.add(dedupe_key)
        await db.commit()
        return WalletAdjustmentResult(
            success=True, txn_id=dto.txn_id, entry_type=dto.entry_type, amount=float(total_d),
            payout_amount=float(p_amt), charge_amount=float(c_amt), gst_amount=float(g_amt),
            balance_before=float(before), balance_after=float(after), status="SUCCESS",
            service_name=dto.service_name or "", wallet_type="MAIN",
            user_ref_id=dto.user_ref_id, user_type_ref_id=2, user_code=dto.retailer_code,
            user_name=ret.store_name, narration=dto.narration, timestamp=datetime.now(timezone.utc).isoformat(),
        )

    monkeypatch.setattr(WalletBalanceAdjustmentService, "execute_wallet_balance_update", classmethod(sp_sim_wallet_update))

    import re
    class SqliteCompatSession:
        def __init__(self, real):
            self._real = real

        async def execute(self, stmt, params=None, *args, **kwargs):
            if hasattr(stmt, "text"):
                s_txt = re.sub(r"::(text|varchar|bigint|uuid)", "", stmt.text, flags=re.I)
                s_txt = s_txt.replace("public.", "")
                stmt = text(s_txt)
            return await self._real.execute(stmt, params, *args, **kwargs)

        def __getattr__(self, item):
            return getattr(self._real, item)

    async def override_get_db():
        async with Session() as s:
            yield SqliteCompatSession(s)

    app.dependency_overrides[get_db] = override_get_db
    CommercialChargesService._tables_ready = True
    MobileRechargeService._tables_ready = True
    yield Session, {"r1_uuid": r1_id, "r2_uuid": r2_id}
    app.dependency_overrides.clear()
    await engine.dispose()


def _token_headers(sub_uuid, cref, rref, rcode):
    tok = create_access_token(
        subject=str(sub_uuid),
        tenant_id="93538c98-0b19-493c-a247-4cdb02a46c68",
        roles=["RETAILER"],
        company_ref_id=cref,
        user_type_ref_id=2,
        retailer_ref_id=rref,
        retailer_code=rcode,
    )
    return {"Authorization": f"Bearer {tok}"}


# ==============================================================================
# 3. ACCOUNTING, REVERSAL TID CONSISTENCY, GST/TDS SPLIT & RBAC TESTS
# ==============================================================================

@pytest.mark.asyncio
async def test_failed_recharge_reversal_retains_original_tid_and_reconciles_balance(ledger_ctx, monkeypatch):
    """Tests 1, 2, 5, 7, 10, 11: Successful vs Failed Recharge, Original TID retention, no 0.00 GST/TDS rows, duplicate reversal blocked."""
    Session, ids = ledger_ctx

    monkeypatch.setattr(
        EarthlyPathRechargeClient,
        "do_prepaid_recharge",
        AsyncMock(return_value={"status": "ERR", "error_code": "1", "txid": "EPFAIL", "status_msg": "Operator failed", "data": {"status": "FAILED", "message": "Operator down"}}),
    )

    async with Session() as db:
        res = await MobileRechargeService.execute_prepaid_recharge(
            db,
            cmp_ref_id=1,
            user_type_ref_id=2,
            user_ref_id=101,
            retailer_uuid=ids["r1_uuid"],
            retailer_code="N4U-R101",
            retailer_name="Near4You Store 1",
            actor_email="r1@near4you.store",
            mobile_number="9176669426",
            operator_code="VI",
            circle_id="1",
            amount=100.0,
        )
        orig_order_id = res["order_id"]
        assert res["status"] == "REVERSED"
        assert res["closing_balance"] == 10000.00

        rows = (await db.execute(
            text("SELECT txn_id, ref_id, service_name, entry_type, amount, balance_before, balance_after, narration FROM transactions WHERE txn_id = :tid ORDER BY transactions_ref_id ASC"),
            {"tid": orig_order_id},
        )).fetchall()
        # Because fee=0 and gst=0, NO 0.00 GST/TDS rows are fabricated -> exactly 1 DEBIT + 1 CREDIT
        assert len(rows) == 2
        dr_row, cr_row = rows[0], rows[1]
        assert dr_row[0] == orig_order_id and cr_row[0] == orig_order_id
        assert not cr_row[0].startswith("REV-")
        assert cr_row[1] == f"REV-{orig_order_id}"
        assert cr_row[2] == "MOBILE_PREPAID_RECHARGE"
        assert dr_row[3] == "DEBIT" and float(dr_row[4]) == 100.00
        assert cr_row[3] == "CREDIT" and float(cr_row[4]) == 100.00
        # Sequential balance progression
        assert float(dr_row[5]) == 10000.00 and float(dr_row[6]) == 9900.00
        assert float(cr_row[5]) == 9900.00 and float(cr_row[6]) == 10000.00
        assert "Original TID:" in cr_row[7] and orig_order_id in cr_row[7]

        # Attempt duplicate reversal -> must NOT credit again
        txn_obj = (await db.execute(select(MobileRechargeTransactionModel).where(MobileRechargeTransactionModel.order_id == orig_order_id))).scalars().first()
        await MobileRechargeService._execute_exact_reversal(db, txn_obj, actor_email="retry@test", reason="Retry")
        rows_after = (await db.execute(
            text("SELECT COUNT(*) FROM transactions WHERE txn_id = :tid"),
            {"tid": orig_order_id},
        )).scalar()
        assert rows_after == 2

    # Check detail endpoint GET /api/v1/transactions/{txn_id}
    headers_r1 = _token_headers(ids["r1_uuid"], 1, 101, "N4U-R101")
    headers_r2 = _token_headers(ids["r2_uuid"], 2, 202, "SMS-R202")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        det_res = await client.get(f"/api/v1/transactions/{orig_order_id}", headers=headers_r1)
        assert det_res.status_code == 200
        d = det_res.json()["data"]
        assert d["transaction"]["txn_id"] == orig_order_id
        assert d["transaction"]["original_txn_id"] == orig_order_id
        assert d["transaction"]["is_reversal"] is True
        assert d["transaction"]["reversal_reference"] == f"REV-{orig_order_id}"
        assert d["transaction"]["service"] == "Mobile Prepaid Reversal"
        assert d["service_details"]["operator_name"] == "Vodafone Idea (Vi)"
        assert d["service_details"]["mobile_number"] == "9176669426"
        assert d["service_details"]["masked_mobile"] == "9176669426"
        assert d["customer"]["mobile"] == "9176669426"
        assert len(d["ledger_entries"]) == 2

        # Cross-tenant / retailer isolation check (Test 12)
        forb = await client.get(f"/api/v1/transactions/{orig_order_id}", headers=headers_r2)
        assert forb.status_code == 403


@pytest.mark.asyncio
async def test_split_debit_gst_tds_and_commission_under_same_tid(ledger_ctx, monkeypatch):
    """Tests 3, 4, 6, 7: Fee + GST split entries on Postpaid + separate GST/TDS Credit adjustments reconcile cleanly under same TID."""
    Session, ids = ledger_ctx

    monkeypatch.setattr(
        EarthlyPathRechargeClient,
        "do_postpaid_bill_fetch",
        AsyncMock(return_value={
            "statusCode": "TXN",
            "status": "SUCCESS",
            "dataContent": {
                "status": "SUCCESS",
                "billValidationId": "BV1001",
                "billAmount": "500.00",
                "consumerName": "Sathiya",
                "dueDate": "2026-12-20",
            },
        }),
    )
    monkeypatch.setattr(
        EarthlyPathRechargeClient,
        "do_postpaid_bill_payment",
        AsyncMock(return_value={
            "statusCode": "TXN",
            "status": "SUCCESS",
            "dataContent": {
                "Status": "SUCCESS",
                "TransactionId": "EP9901",
                "OperatorId": "OPREF9901",
            },
        }),
    )

    async with Session() as db:
        fetch_res = await MobileRechargeService.fetch_postpaid_bill(
            db,
            cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101,
            retailer_uuid=ids["r1_uuid"], actor_email="r1@near4you.store",
            mobile_number="9176669426", operator_code="JIO_POSTPAID",
        )
        pay_res = await MobileRechargeService.pay_postpaid_bill(
            db,
            cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101,
            retailer_uuid=ids["r1_uuid"], retailer_code="N4U-R101",
            retailer_name="Near4You Store 1",
            actor_email="r1@near4you.store",
            fetch_reference=fetch_res["fetch_reference"],
        )
        tid = pay_res["order_id"]
        assert pay_res["status"] == "SUCCESS"

        # Now also post a GST Credit and TDS Credit adjustment sharing the exact same original TID
        await WalletBalanceAdjustmentService.execute_wallet_balance_update(
            db,
            WalletAdjustmentDTO(
                user_ref_id=101, user_type_ref_id=2, retailer_code="N4U-R101",
                user_id=str(ids["r1_uuid"]), entry_type="CREDIT", amount=0.90,
                payout_amount=0.90, charge_amount=0.0, gst_amount=0.0,
                service_name="GST_CREDIT", wallet_type="MAIN", user_type="RETAILER",
                txn_id=tid, ref_id=f"GST-{tid}", company_ref_id=1,
                narration=f"GST Credit Adjustment – Mobile Postpaid Payment (TID: {tid})",
            ),
        )
        await WalletBalanceAdjustmentService.execute_wallet_balance_update(
            db,
            WalletAdjustmentDTO(
                user_ref_id=101, user_type_ref_id=2, retailer_code="N4U-R101",
                user_id=str(ids["r1_uuid"]), entry_type="CREDIT", amount=0.13,
                payout_amount=0.13, charge_amount=0.0, gst_amount=0.0,
                service_name="TDS_CREDIT", wallet_type="MAIN", user_type="RETAILER",
                txn_id=tid, ref_id=f"TDS-{tid}", company_ref_id=1,
                narration=f"TDS Credit Adjustment – Section 194H (TID: {tid})",
            ),
        )

        # Verify ALL rows for this order (original txn_id + COMM-/GST- entries via ref_id) share continuous running balances
        rows = (await db.execute(
            text(
                "SELECT txn_id, entry_type, amount, balance_before, balance_after, service_name "
                "FROM transactions WHERE txn_id = :tid OR ref_id = :tid ORDER BY transactions_ref_id ASC"
            ),
            {"tid": tid},
        )).fetchall()
        # 3 Debit split rows (500 + 10 + 1.80) + Commission Credit (2.50) + Commission GST Debit (0.45)
        # + GST Credit Adjustment (0.90) + TDS Credit Adjustment (0.13) = 7 rows
        assert len(rows) == 7
        for i in range(1, len(rows)):
            assert float(rows[i - 1][4]) == float(rows[i][3]), f"Balance discontinuity at row {i}"

    # Verify Details API breaks down Principal, Charge, GST, Commission, GST Credit, TDS Credit & Ledger Entries
    headers_r1 = _token_headers(ids["r1_uuid"], 1, 101, "N4U-R101")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        det_res = await client.get(f"/api/v1/transactions/{tid}", headers=headers_r1)
        assert det_res.status_code == 200
        d = det_res.json()["data"]
        assert d["transaction"]["txn_id"] == tid
        assert d["transaction"]["provider_ref"] == "OPREF9901"
        assert d["financial"]["amount"] == 500.00
        assert d["financial"]["charge"] == 10.00
        assert d["financial"]["gst"] == 2.25
        assert d["financial"]["commission"] == 2.50
        assert d["financial"]["gst_credit"] == 0.90
        assert d["financial"]["tds_credit"] == 0.13
        assert len(d["ledger_entries"]) == 7
        comps = [le["component"] for le in d["ledger_entries"]]
        assert comps == ["Principal", "Service Charge", "GST", "Commission", "GST", "GST", "TDS"]


@pytest.mark.asyncio
async def test_transactions_report_standardization_for_legacy_and_split_entries(ledger_ctx):
    """Test 8 & 12: /api/v1/transactions/report normalizes legacy REV- TIDs, vague descriptions, and raw services."""
    from unittest.mock import MagicMock
    from app.presentation.api.v1.transaction_report_router import get_transaction_report

    Session, ids = ledger_ctx

    class FakeReq:
        def __init__(self, tok):
            self.headers = {"authorization": f"Bearer {tok}"}
            self.query_params = {}
            self.cookies = {}

    tok = create_access_token(
        subject=str(ids["r1_uuid"]),
        tenant_id="93538c98-0b19-493c-a247-4cdb02a46c68",
        roles=["RETAILER"],
        company_ref_id=1,
        user_type_ref_id=2,
        retailer_ref_id=101,
        retailer_code="N4U-R101",
    )

    class FakeDb:
        def __init__(self, real_session):
            self.real = real_session
            self.calls = 0

        async def execute(self, stmt, params=None):
            sql_str = str(stmt)
            if "FROM public.get_transactions_report" in sql_str or ("FROM unified_txns" in sql_str and "ORDER BY" in sql_str):
                res = MagicMock()
                rows = [
                    {
                        "txn_id": "REV-MR202612120099", "ref_id": "MR202612120099",
                        "service": "REFUND", "wallet": "MAIN", "entry": "CREDIT",
                        "amount": Decimal("100.00"), "opening_bal": Decimal("9900.00"), "closing_bal": Decimal("10000.00"),
                        "description": "Reversal for Mobile Prepaid MR202612120099: Operator failed",
                        "date_time": datetime.now(timezone.utc), "status": "REVERSED",
                        "company": "Near4You", "retailer": "Near4You Store 1", "distributor": "", "sd": "", "rm": "",
                    },
                    {
                        "txn_id": "TXN-ADJ-77", "ref_id": "TXN-ADJ-77",
                        "service": "MANUAL_ADJUSTMENT", "wallet": "MAIN", "entry": "CREDIT",
                        "amount": Decimal("50.00"), "opening_bal": Decimal("9850.00"), "closing_bal": Decimal("9900.00"),
                        "description": "Adjustment",
                        "date_time": datetime.now(timezone.utc), "status": "SUCCESS",
                        "company": "Near4You", "retailer": "Near4You Store 1", "distributor": "", "sd": "", "rm": "",
                    },
                ]
                mapped = []
                for r in rows:
                    row_obj = MagicMock()
                    row_obj._mapping = r
                    mapped.append(row_obj)
                res.fetchall.return_value = mapped
                return res
            if "COUNT(*) AS total_transactions" in sql_str:
                res = MagicMock()
                res.fetchone.return_value = (2, 150.00, 150.00, 0.00, 1, 0, 0, 1)
                return res
            return await self.real.execute(stmt, params)

    async with Session() as s:
        fake_db = FakeDb(s)
        out = await get_transaction_report(
            request=FakeReq(tok),
            page=1,
            limit=20,
            from_date=None,
            to_date=None,
            service="ALL",
            entry_type="ALL",
            entry=None,
            status="ALL",
            wallet="ALL",
            user_type=None,
            user_type_ref_id=None,
            user_ref_id=None,
            retailer_ref_id=None,
            search=None,
            sort_by="date_time",
            sort_order="DESC",
            db=fake_db,
        )
        assert out["success"] is True
        items = out["data"]
        assert len(items) == 2
        assert items[0]["txn_id"] == "MR202612120099"
        assert items[0]["is_reversal"] is True
        assert items[0]["service"] == "Mobile Prepaid Reversal"
        assert items[1]["txn_id"] == "TXN-ADJ-77"
        assert items[1]["service"] == "Wallet Credit"
        assert items[1]["description"] != "Adjustment"
        assert "TXN-ADJ-77" in items[1]["description"]
