"""
Regression tests for Retailer Unified Transactions Report (`/api/v1/transactions/report` & `/api/v1/transactions/{txn_id}`):
- Returns LIVE `transactions` (Recharge, Payout, PayIn Top-Up, Bene Verify), fallback `payin_transactions` & `bbps_cc_transactions`, AND isolated TEST MODE entries (`mobile_recharge_mock_wallet_ledger`) across PayIn, Payout, Credit Card, QR Code, Recharge.
- Enforces retailer isolation and service filters (`PAYIN`, `PAYOUT`, `CREDIT_CARD`, `QR_CODE`, `RECHARGE`).
- Verifies Detail API works for both LIVE and TEST MODE ledger entries.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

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


from app.core.database import get_db
from app.core.security import create_access_token
from app.infrastructure.db.mobile_recharge_models import MobileRechargeMockWalletLedgerModel
from app.infrastructure.db.models import CompanyModel, RetailerModel, UserTypeModel
from app.infrastructure.db.payin_models import PayinTransactionModel
from app.application.central_transaction_service import compute_transaction_date_and_partition_keys
from app.infrastructure.db.transaction_engine_models import CentralTransactionModel
from app.main import app


@pytest.fixture
async def ret_report_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    tables = [
        CompanyModel.__table__,
        UserTypeModel.__table__,
        RetailerModel.__table__,
        CentralTransactionModel.__table__,
        PayinTransactionModel.__table__,
        MobileRechargeMockWalletLedgerModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda sc: [t.create(sc, checkfirst=True) for t in tables])
        await conn.execute(text("""
            CREATE TABLE bbps_cc_transactions (
                bbps_cc_txn_ref_id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id TEXT NOT NULL,
                company_ref_id INTEGER,
                retailer_ref_id INTEGER,
                retailer_code TEXT,
                retailer_name TEXT,
                biller_name TEXT,
                masked_card_number TEXT,
                bill_amount NUMERIC,
                service_charge NUMERIC,
                gst_amount NUMERIC,
                total_debit NUMERIC,
                wallet_balance_before NUMERIC,
                wallet_balance_after NUMERIC,
                bbps_txn_id TEXT,
                wallet_debit_txn_id TEXT,
                bbps_status TEXT,
                status_message TEXT,
                created_at DATETIME,
                updated_at DATETIME
            )
        """))

    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    tid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    cid = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    r1_uuid = uuid.uuid4()
    r2_uuid = uuid.uuid4()
    now_dt = datetime.now(timezone.utc)
    k = compute_transaction_date_and_partition_keys(now_dt)

    async with Session() as s:
        s.add_all([
            UserTypeModel(user_type_ref_id=2, user_type_code="RETAILER", user_type_name="Retailer", code="RETAILER", name="Retailer"),
            CompanyModel(id=1, public_id=cid, company_ref_id=1, tenant_ref_id=1, tenant_id=tid, tenant_code="NEAR4YOU", company_code="NEAR4YOU", company_name="Near4You", legal_name="Near4You", display_name="Near4You", status="ACTIVE"),
            RetailerModel(id=101, public_id=r1_uuid, retailer_ref_id=101, tenant_ref_id=1, tenant_id=tid, company_id=cid, company_ref_id=1, retailer_code="N4U-R101", owner_name="Ramesh", store_name="Ramesh Store", legal_name="Ramesh Store", status="ACTIVE", is_active=True, is_deleted=False),
            RetailerModel(id=202, public_id=r2_uuid, retailer_ref_id=202, tenant_ref_id=1, tenant_id=tid, company_id=cid, company_ref_id=1, retailer_code="N4U-R202", owner_name="Other", store_name="Other Store", legal_name="Other Store", status="ACTIVE", is_active=True, is_deleted=False),
        ])

        # 1. Live `transactions` rows (one with user_ref_id=None to verify retailer_ref_id fallback)
        s.add_all([
            CentralTransactionModel(
                tenant_id=tid, tenant_ref_id=1, company_id=cid, company_ref_id=1,
                retailer_id=r1_uuid, retailer_ref_id=101, user_ref_id=None, user_type_ref_id=2, user_type="RETAILER",
                txn_id="LIVE-PAYIN-1001", ref_id="PV-1001", service_name="PAYIN_TOPUP", wallet_type="MAIN",
                entry_type="CREDIT", amount=500.00, balance_before=100.00, balance_after=600.00,
                status="SUCCESS", narration="PayIn Wallet Credit", created_at=now_dt, updated_at=now_dt, **k
            ),
            # Other retailer's txn (must remain isolated)
            CentralTransactionModel(
                tenant_id=tid, tenant_ref_id=1, company_id=cid, company_ref_id=1,
                retailer_id=r2_uuid, retailer_ref_id=202, user_ref_id=202, user_type_ref_id=2, user_type="RETAILER",
                txn_id="OTHER-RET-999", ref_id="OTHER-999", service_name="PAYOUT", wallet_type="MAIN",
                entry_type="DEBIT", amount=250.00, balance_before=1000.00, balance_after=750.00,
                status="SUCCESS", narration="Other Retailer Payout", created_at=now_dt, updated_at=now_dt, **k
            ),
        ])

        # 2. Live PayIn PENDING (only in `payin_transactions`) + duplicate settled PayIn (already in `transactions`)
        s.add_all([
            PayinTransactionModel(
                tid="LIVE-PAYIN-PENDING-1", company_ref_id=1, retailer_ref_id=101, user_ref_id=101, user_type_ref_id=2,
                payin_vendor_ref_id=1, svc_type_ref_id=1, pay_mode_ref_id=1,
                cust_name="Arun", cust_mobile="9876543210", idempotency_key="idem-pend-1",
                txn_amount=1000.00, mdr_amount=0.0, tax_amount=0.0, total_charges=0.0, customer_payable=1000.00, retailer_credit=990.00,
                txn_status="PENDING", initiated_at=now_dt, created_at=now_dt, updated_at=now_dt,
            ),
            PayinTransactionModel(
                tid="LIVE-PAYIN-1001", company_ref_id=1, retailer_ref_id=101, user_ref_id=101, user_type_ref_id=2,
                payin_vendor_ref_id=1, svc_type_ref_id=1, pay_mode_ref_id=1,
                cust_name="Dup Check", cust_mobile="9876543211", idempotency_key="idem-dup-1",
                txn_amount=500.00, mdr_amount=0.0, tax_amount=0.0, total_charges=0.0, customer_payable=500.00, retailer_credit=500.00,
                txn_status="SUCCESS", initiated_at=now_dt, created_at=now_dt, updated_at=now_dt,
            ),
        ])

        # 3. Live BBPS Credit Card txn
        await s.execute(text("""
            INSERT INTO bbps_cc_transactions (
                order_id, company_ref_id, retailer_ref_id, retailer_code, retailer_name,
                biller_name, masked_card_number, bill_amount, service_charge, gst_amount, total_debit,
                wallet_balance_before, wallet_balance_after, bbps_status, created_at, updated_at
            ) VALUES (
                :oid, 1, 101, 'N4U-R101', 'Ramesh Store',
                'HDFC Credit Card', 'XXXX-XXXX-XXXX-4242', 1200.00, 10.00, 1.80, 1211.80,
                2000.00, 788.20, 'SUCCESS', :dt, :dt
            )
        """), {"oid": "CC-LIVE-3001", "dt": now_dt})

        # 4. Isolated TEST MODE ledger entries across Payout, Credit Card, PayIn, QR Code, Recharge
        s.add_all([
            MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101, retailer_uuid=r1_uuid,
                order_id="TEST-PAY-111", txn_id="TPAY-TEST-PAY-111", entry_type="DEBIT", service_name="PAYOUT_TEST",
                amount=125.00, balance_before=100000.00, balance_after=99875.00, mock_scenario="SUCCESS",
                narration="[TEST MODE] Payout debit TEST-PAY-111", created_at=now_dt,
            ),
            MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101, retailer_uuid=r1_uuid,
                order_id="MOCKCC222", txn_id="TCC222", entry_type="DEBIT", service_name="CC_BILL_PAY_TEST",
                amount=10.31, balance_before=99875.00, balance_after=99864.69, mock_scenario="SUCCESS",
                narration="[TEST MODE] CC Bill Pay XXXX-2008", created_at=now_dt,
            ),
            MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101, retailer_uuid=r1_uuid,
                order_id="MOCKPAYIN333", txn_id="TPAYIN-MOCKPAYIN333", entry_type="CREDIT", service_name="PAYIN_TEST",
                amount=500.00, balance_before=99864.69, balance_after=100364.69, mock_scenario="SUCCESS",
                narration="[TEST MODE] PayIn Credit", created_at=now_dt,
            ),
            MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101, retailer_uuid=r1_uuid,
                order_id="MOCKQR444", txn_id="TQR-MOCKQR444", entry_type="CREDIT", service_name="QR_TEST",
                amount=250.00, balance_before=100364.69, balance_after=100614.69, mock_scenario="SUCCESS",
                narration="[TEST MODE] QR Collection", created_at=now_dt,
            ),
            MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101, retailer_uuid=r1_uuid,
                order_id="MOCKPR555", txn_id="MOCK-DR-MOCKPR555", entry_type="DEBIT", service_name="MOBILE_PREPAID_RECHARGE",
                amount=299.00, balance_before=100614.69, balance_after=100315.69, mock_scenario="SUCCESS",
                narration="[MOCK] Mobile Prepaid Recharge", created_at=now_dt,
            ),
        ])
        await s.commit()

    async def override_get_db():
        async with Session() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    token = create_access_token(
        subject=str(r1_uuid), tenant_id=str(tid), company_id=str(cid),
        roles=["RETAILER"], user_type="RETAILER", retailer_ref_id=101, company_ref_id=1, tenant_ref_id=1,
    )
    yield {"token": token}
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_retailer_transaction_report_shows_all_services_and_filters(ret_report_db):
    headers = {"Authorization": f"Bearer {ret_report_db['token']}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. ALL services today
        res = await ac.get("/api/v1/transactions/report?from_date=ALL&to_date=ALL&limit=50", headers=headers)
        assert res.status_code == 200, res.text
        data = res.json()["data"]
        tx_ids = {r["txn_id"] for r in data}
        ledger_ids = {r["ledger_txn_id"] for r in data}

        assert "OTHER-RET-999" not in ledger_ids
        assert "LIVE-PAYIN-1001" in ledger_ids
        assert "LIVE-PAYIN-PENDING-1" in ledger_ids
        assert "CC-LIVE-3001" in ledger_ids
        assert "TPAY-TEST-PAY-111" in ledger_ids
        assert "TCC222" in ledger_ids
        assert "TPAYIN-MOCKPAYIN333" in ledger_ids
        assert "TQR-MOCKQR444" in ledger_ids
        assert "MOCK-DR-MOCKPR555" in ledger_ids
        # Verify duplicate settled PayIn is NOT emitted twice
        assert sum(1 for r in data if r["ledger_txn_id"] == "LIVE-PAYIN-1001") == 1
        # Total = 1 (transactions) + 1 (pending payin) + 1 (live CC) + 5 (mock) = 8
        assert len(data) == 8

        # 2. Service filters
        for svc, expected_count in [("PAYIN", 3), ("PAYOUT", 1), ("CREDIT_CARD", 2), ("QR_CODE", 1), ("RECHARGE", 1)]:
            f_res = await ac.get(f"/api/v1/transactions/report?from_date=ALL&to_date=ALL&service={svc}", headers=headers)
            assert f_res.status_code == 200, f_res.text
            assert len(f_res.json()["data"]) == expected_count, (svc, f_res.json()["data"])

        # 3. Detail endpoint for TEST MODE Payout and LIVE Credit Card
        d1 = await ac.get("/api/v1/transactions/TEST-PAY-111", headers=headers)
        assert d1.status_code == 200, d1.text
        d2 = await ac.get("/api/v1/transactions/CC-LIVE-3001", headers=headers)
        assert d2.status_code == 200, d2.text
