import uuid
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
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


from app.application.bbps_service import BbpsUnifiedService
from app.application.dmt_dtos import DmtReversalRequest
from app.application.dmt_service import DmtService
from app.application.ledger_standardization import resolve_original_txn_id
from app.application.mobile_recharge_service import MobileRechargeService
from app.infrastructure.db.bbps_models import (
    BbpsBillerMasterModel,
    BbpsCategoryModel,
    BbpsReversalHistoryModel,
    BbpsServiceModel,
    BbpsTransactionAuditLogModel,
    BbpsTransactionModel,
)
from app.infrastructure.db.dmt_models import (
    DmtReversalModel,
    DmtTransactionModel,
    DmtTransactionStatusModel,
)
from app.infrastructure.db.mobile_recharge_models import (
    MobileRechargeAuditLogModel,
    MobileRechargeTransactionModel,
)
from app.presentation.api.v1.enterprise_transaction_report_router import (
    build_unified_transactions_query,
)


def _empty_result():
    res = MagicMock()
    res.scalars.return_value.first.return_value = None
    res.first.return_value = None
    return res


@pytest.mark.asyncio
async def test_recharge_reversal_preserves_single_tid_reconciles_and_is_idempotent():
    """
    Verify Recharge reversal:
    - Preserves original order_id as txn_id across Principal CR, Commission DR, GST CR ledger calls
    - Reconciles net reversal amount cleanly
    - Sets final status='REVERSED' & reversal_status='REVERSED'
    - Prevents duplicate reversal execution on second call
    """
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sc: [
                MobileRechargeTransactionModel.__table__.create(sc, checkfirst=True),
                MobileRechargeAuditLogModel.__table__.create(sc, checkfirst=True),
            ]
        )

    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    order_id = "N4YRCH202612170001"
    ret_uuid = uuid.uuid4()

    async with sm() as db:
        txn = MobileRechargeTransactionModel(
            public_id=uuid.uuid4(),
            order_id=order_id,
            cmp_ref_id=1,
            user_type_ref_id=2,
            user_ref_id=101,
            retailer_uuid=ret_uuid,
            retailer_code="N4Y-101",
            retailer_name="Alpha Store",
            service_mode="PREPAID",
            operator_code="JIO",
            operator_name="Jio Prepaid",
            earthlypath_op_code="JR",
            mobile_number="9888811101",
            masked_mobile="XXXXXX1101",
            recharge_amount=299.0,
            service_fee=2.0,
            gst_amount=0.90,
            commission_amount=3.0,
            total_debit_amount=298.90,
            wallet_debit_txn_id=order_id,
            wallet_debit_status="SUCCESS",
            commission_credit_txn_id=f"COMM-{order_id}",
            commission_credit_status="CREDITED",
            reversal_status="NONE",
            execution_environment="PROD",
            execution_mode="LIVE",
            is_mock=False,
            status="SUCCESS",
            created_at=datetime.now(timezone.utc),
        )
        db.add(txn)
        await db.commit()
        await db.refresh(txn)

        captured_dtos = []

        async def _fake_wallet(_db, dto):
            captured_dtos.append(dto)
            return SimpleNamespace(
                success=True,
                balance_before=5000.0,
                balance_after=5298.90,
                error_code=None,
                error_message=None,
            )

        with (
            patch.object(MobileRechargeService, "_has_ledger_entry", AsyncMock(return_value=False)),
            patch(
                "app.application.mobile_recharge_service.WalletBalanceAdjustmentService.execute_wallet_balance_update",
                AsyncMock(side_effect=_fake_wallet),
            ),
        ):
            await MobileRechargeService._execute_exact_reversal(
                db, txn, actor_email="ops@near4you.store", reason="Operator reversal"
            )

        assert txn.status == "REVERSED"
        assert txn.reversal_status == "REVERSED"
        assert txn.reversal_txn_id == f"REV-{order_id}"
        assert txn.order_id == order_id

        # Principal reversal preserves original order_id as txn_id with internal REV- ref_id;
        # all ledger entries resolve cleanly back to single original TID via resolve_original_txn_id.
        assert len(captured_dtos) == 2
        assert captured_dtos[0].txn_id == order_id
        assert captured_dtos[0].entry_type == "CREDIT"
        assert captured_dtos[0].ref_id == f"REV-{order_id}"
        assert captured_dtos[0].amount == pytest.approx(301.90)  # 299 + 2 + 0.90 fee_gst
        assert captured_dtos[1].entry_type == "DEBIT"
        assert captured_dtos[1].ref_id == order_id
        assert captured_dtos[1].amount == pytest.approx(3.00)
        for d in captured_dtos:
            orig_tid, _, _ = resolve_original_txn_id(d.txn_id, ref_id=d.ref_id)
            assert orig_tid == order_id
        assert txn.reversal_amount == pytest.approx(298.90)

        # Idempotent retry must NOT post any second wallet movement
        captured_dtos.clear()
        with (
            patch.object(MobileRechargeService, "_has_ledger_entry", AsyncMock(return_value=True)),
            patch(
                "app.application.mobile_recharge_service.WalletBalanceAdjustmentService.execute_wallet_balance_update",
                AsyncMock(side_effect=_fake_wallet),
            ),
        ):
            await MobileRechargeService._execute_exact_reversal(
                db, txn, actor_email="ops@near4you.store", reason="Duplicate retry"
            )
        assert captured_dtos == []

    await engine.dispose()


@pytest.mark.asyncio
async def test_bbps_utility_reversal_sets_status_reversed_single_tid_and_idempotent():
    """
    Verify BBPS & Utility reversal:
    - Updates bbps_status='REVERSED' (and reversal_status='REVERSED')
    - Preserves original order_id as WalletAdjustmentDTO.txn_id with internal ref_id='REV-{order_id}'
    - Reconciles reversal amount == total_debit
    - Blocks duplicate BbpsReversalHistoryModel and wallet credits on retry
    """
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sc: [
                BbpsCategoryModel.__table__.create(sc, checkfirst=True),
                BbpsServiceModel.__table__.create(sc, checkfirst=True),
                BbpsBillerMasterModel.__table__.create(sc, checkfirst=True),
                BbpsTransactionModel.__table__.create(sc, checkfirst=True),
                BbpsReversalHistoryModel.__table__.create(sc, checkfirst=True),
                BbpsTransactionAuditLogModel.__table__.create(sc, checkfirst=True),
            ]
        )

    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    order_id = "N4YUTL202612170009"
    ret_uuid = uuid.uuid4()

    async with sm() as db:
        cat = BbpsCategoryModel(category_code="ELECTRICITY", category_name="Electricity", is_active=True)
        db.add(cat)
        await db.flush()
        svc = BbpsServiceModel(
            category_ref_id=cat.bbps_categories_ref_id,
            service_code="ELECTRICITY_BILL",
            service_name="Electricity Bill Payment",
            is_active=True,
        )
        db.add(svc)
        await db.flush()
        bil = BbpsBillerMasterModel(
            company_ref_id=1,
            vendor_ref_id=1,
            category_ref_id=cat.bbps_categories_ref_id,
            service_ref_id=svc.bbps_services_ref_id,
            biller_id="38",
            biller_name="TNEB",
            is_active=True,
        )
        db.add(bil)
        await db.flush()

        txn = BbpsTransactionModel(
            public_id=uuid.uuid4(),
            tenant_id=uuid.uuid4(),
            order_id=order_id,
            company_ref_id=1,
            user_ref_id=101,
            user_type_ref_id=2,
            vendor_ref_id=1,
            category_ref_id=cat.bbps_categories_ref_id,
            service_ref_id=svc.bbps_services_ref_id,
            biller_ref_id=bil.bbps_biller_master_ref_id,
            user_uuid=ret_uuid,
            user_code="N4Y-101",
            user_name="Alpha Store",
            vendor_code="EARTHLYPATH",
            category_name="Electricity",
            service_name="Electricity Bill Payment",
            biller_id="38",
            biller_name="TNEB",
            masked_identifier="0492XXXX890",
            masked_mobile="XXXXXX1101",
            fetch_ref_id="FETCH-1",
            bill_amount=1000.0,
            service_charge=10.0,
            gst_amount=1.80,
            total_debit=1011.80,
            wallet_debit_txn_id=order_id,
            wallet_debit_status="SUCCESS",
            reversal_status="NONE",
            bbps_status="PENDING",
            created_at=datetime.now(timezone.utc),
        )
        db.add(txn)
        await db.commit()
        await db.refresh(txn)

        captured_dtos = []

        async def _fake_wallet(_db, dto):
            captured_dtos.append(dto)
            return SimpleNamespace(success=True, balance_before=4000.0, balance_after=5011.80, error_code=None)

        with patch(
            "app.application.bbps_service.WalletBalanceAdjustmentService.execute_wallet_balance_update",
            AsyncMock(side_effect=_fake_wallet),
        ):
            await BbpsUnifiedService._execute_exact_reversal(
                db, txn, actor_email="retailer@near4you.store", reason="Provider failed"
            )
            await db.commit()

            # Duplicate reversal attempt must be ignored cleanly
            await BbpsUnifiedService._execute_exact_reversal(
                db, txn, actor_email="retailer@near4you.store", reason="Duplicate trigger"
            )
            await db.commit()

        assert txn.bbps_status == "REVERSED"
        assert txn.reversal_status == "REVERSED"
        assert txn.reversal_txn_id == f"REV-{order_id}"
        assert txn.reversal_amount == pytest.approx(1011.80)
        assert len(captured_dtos) == 1
        assert captured_dtos[0].txn_id == order_id
        assert captured_dtos[0].ref_id == f"REV-{order_id}"

        revs = (await db.execute(select(BbpsReversalHistoryModel))).scalars().all()
        assert len(revs) == 1

    await engine.dispose()


def test_enterprise_report_query_no_second_reversal_row_and_tid_resolution():
    """
    Verify Enterprise Transaction Report SQL no longer emits a duplicate second row
    from ENTERPRISE_PAYOUT_REVERSAL and sets reversed rows to status 'REVERSED',
    and verify resolve_original_txn_id normalizes legacy REV-* prefixes consistently.
    """
    final_sql, _, _ = build_unified_transactions_query(limit=25, offset=0)
    assert "ENTERPRISE_PAYOUT_REVERSAL" not in final_sql
    assert "WHEN e.is_reversed = true OR e.reversal_transaction_id IS NOT NULL OR UPPER(e.status::text) = 'REVERSED' THEN 'REVERSED'" in final_sql

    orig, is_rev, rev_ref = resolve_original_txn_id(
        "REV-N4YRCH202612170001",
        entry_type="CREDIT",
        raw_service="MOBILE_PREPAID_RECHARGE",
        status="REVERSED",
    )
    assert orig == "N4YRCH202612170001"
    assert is_rev is True
    assert rev_ref == "REV-N4YRCH202612170001"


@pytest.mark.asyncio
async def test_dmt_reversal_preserves_single_tid_and_prevents_duplicates():
    """
    Verify DMT reversal against SQLite tables:
    - Updates transaction_status='REVERSED' on original DmtTransactionModel
    - Preserves original transaction_number across reverse_transfer & list_transfers/get_transfer
    - Stores internal reversal_number linked to original txn in DmtReversalModel
    - Prevents duplicate DmtReversalModel insertion on retry
    """
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sc: [
                DmtTransactionModel.__table__.create(sc, checkfirst=True),
                DmtReversalModel.__table__.create(sc, checkfirst=True),
                DmtTransactionStatusModel.__table__.create(sc, checkfirst=True),
            ]
        )

    sm = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    txn_uuid = uuid.uuid4()
    tenant_uuid = uuid.uuid4()
    now_dt = datetime.now(timezone.utc)

    async with sm() as db:
        db.add(
            DmtTransactionModel(
                public_id=txn_uuid,
                transaction_number="DMT90001234",
                rrn="RRN202600001",
                utr="UTR202600001",
                reference_number="REF90001234",
                customer_id=uuid.uuid4(),
                beneficiary_id=uuid.uuid4(),
                retailer_id=uuid.uuid4(),
                service_type="DMT",
                transaction_mode="IMPS",
                transfer_amount=5000.0,
                service_charge=22.0,
                gst_amount=3.0,
                total_debit_amount=5025.0,
                net_beneficiary_credit=5000.0,
                currency="INR",
                bank_account_number="987654321012",
                bank_ifsc="HDFC0001234",
                bank_name="HDFC Bank",
                beneficiary_name="Test Receiver",
                transaction_status="SUCCESS",
                initiated_at=now_dt,
                completed_at=now_dt,
                is_active=True,
                is_deleted=False,
                tenant_id=tenant_uuid,
                date_key=20261217,
                created_by="system",
                created_date=now_dt,
                updated_by="system",
                updated_date=now_dt,
                version_no=1,
                record_status="ACTIVE",
            )
        )
        await db.commit()

        res1 = await DmtService.reverse_transfer(db, txn_uuid, DmtReversalRequest(reason="Timeout reversal"))
        res2 = await DmtService.reverse_transfer(db, txn_uuid, DmtReversalRequest(reason="Duplicate retry"))

        assert res1.transaction_number == "DMT90001234"
        assert res2.transaction_number == "DMT90001234"
        assert res1.reversal_number == "REV-DMT90001234"
        assert res2.reversal_id == res1.reversal_id

        rev_rows = (await db.execute(select(DmtReversalModel))).scalars().all()
        assert len(rev_rows) == 1

        detail = await DmtService.get_transfer(db, txn_uuid)
        assert detail is not None
        assert detail.transaction_number == "DMT90001234"
        assert detail.transaction_status == "REVERSED"
        assert detail.reversal_reference == "REV-DMT90001234"
        assert detail.reversal_amount == pytest.approx(5025.0)

    await engine.dispose()
