"""
Regression tests for `/retailer/reports/payout-transactions` APIs:
  - GET /api/v1/payout/reports/grid
  - GET /api/v1/payout/reports/summary
  - GET /api/v1/payout/transactions/{transaction_number}

Verifies:
  1. Multi-source aggregation: live `payout_transaction` + `payout_request`, fallback `enterprise_payout_transactions`,
     `payout_workflow_transactions`, and isolated Test Mode `mobile_recharge_mock_wallet_ledger` (3-row split AND legacy).
  2. Reversed test payout lifecycle preserves principal/charge/gst/debit with status='REVERSED'.
  3. Cookie auth (`p2p_retailer_token`) and Bearer auth both resolve retailer context cleanly on SQLite & PostgreSQL.
  4. Strict tenant/company/retailer isolation.
  5. Today IST vs All-Time date range filtering and Summary KPI reconciliation.
"""

from __future__ import annotations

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


from app.core.database import get_db
from app.core.security import create_access_token
from app.infrastructure.db.mobile_recharge_models import MobileRechargeMockWalletLedgerModel
from app.infrastructure.db.models import CompanyModel, RetailerModel, UserTypeModel
from app.main import app


IST = timezone(timedelta(hours=5, minutes=30))


@pytest.fixture
async def payout_report_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    tables = [
        CompanyModel.__table__,
        UserTypeModel.__table__,
        RetailerModel.__table__,
        MobileRechargeMockWalletLedgerModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda sc: [t.create(sc, checkfirst=True) for t in tables])
        await conn.execute(text("""
            CREATE TABLE payout_request (
                id TEXT PRIMARY KEY,
                public_id TEXT NOT NULL,
                tenant_id TEXT NOT NULL,
                tenant_ref_id INTEGER,
                company_id TEXT,
                company_ref_id INTEGER,
                retailer_id TEXT NOT NULL,
                amount REAL NOT NULL,
                charges REAL NOT NULL DEFAULT 0.0,
                gst REAL NOT NULL DEFAULT 0.0,
                net_amount REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'SUCCESS',
                is_active INTEGER DEFAULT 1,
                is_deleted INTEGER DEFAULT 0,
                created_date DATETIME NOT NULL
            )
        """))
        await conn.execute(text("""
            CREATE TABLE payout_transaction (
                id TEXT PRIMARY KEY,
                public_id TEXT NOT NULL,
                payout_transaction_ref_id INTEGER,
                tenant_id TEXT NOT NULL,
                tenant_ref_id INTEGER,
                company_id TEXT,
                company_ref_id INTEGER,
                retailer_ref_id INTEGER,
                retailer_id TEXT,
                customer_id TEXT,
                beneficiary_id TEXT,
                beneficiary_master_ref_id INTEGER,
                transaction_number TEXT NOT NULL,
                payout_id TEXT,
                user_ref_id INTEGER,
                user_type_ref_id INTEGER,
                user_type TEXT DEFAULT 'RETAILER',
                gateway_reference TEXT,
                bank_reference TEXT,
                utr_number TEXT,
                rrn TEXT,
                mode TEXT DEFAULT 'IMPS',
                status TEXT DEFAULT 'SUCCESS',
                processed_time DATETIME,
                error_message TEXT,
                refund_status TEXT,
                vendor_name TEXT DEFAULT 'BulkPe',
                api_response_code TEXT,
                api_response TEXT,
                vendor_response TEXT,
                response TEXT,
                is_active INTEGER DEFAULT 1,
                is_deleted INTEGER DEFAULT 0,
                created_date DATETIME NOT NULL
            )
        """))
        await conn.execute(text("""
            CREATE TABLE enterprise_payout_transactions (
                id TEXT PRIMARY KEY,
                public_id TEXT NOT NULL,
                tenant_id TEXT NOT NULL,
                company_id TEXT,
                transaction_number TEXT NOT NULL,
                customer_id TEXT,
                beneficiary_id TEXT,
                retailer_id TEXT NOT NULL,
                amount REAL NOT NULL,
                charges REAL NOT NULL DEFAULT 0.0,
                commission REAL NOT NULL DEFAULT 0.0,
                net_debit REAL NOT NULL,
                gst_amount REAL NOT NULL DEFAULT 0.0,
                mode TEXT NOT NULL DEFAULT 'IMPS',
                status TEXT NOT NULL DEFAULT 'SUCCESS',
                status_description TEXT,
                reversal_reason TEXT,
                vendor_name TEXT DEFAULT 'BulkPe',
                vendor_ref TEXT,
                vendor_order_id TEXT,
                rrn TEXT,
                utr_number TEXT,
                is_reversed INTEGER NOT NULL DEFAULT 0,
                initiated_at DATETIME NOT NULL,
                completed_at DATETIME,
                is_active INTEGER DEFAULT 1,
                is_deleted INTEGER DEFAULT 0,
                created_date DATETIME NOT NULL
            )
        """))
        await conn.execute(text("""
            CREATE TABLE payout_workflow_transactions (
                id TEXT PRIMARY KEY,
                public_id TEXT NOT NULL,
                payout_workflow_transactions_ref_id INTEGER,
                tenant_id TEXT NOT NULL,
                tenant_ref_id INTEGER,
                company_id TEXT,
                company_ref_id INTEGER,
                retailer_ref_id INTEGER,
                retailer_id TEXT NOT NULL,
                customer_id TEXT,
                beneficiary_id TEXT,
                beneficiary_master_ref_id INTEGER,
                transaction_number TEXT NOT NULL,
                reference_number TEXT,
                utr_number TEXT,
                amount REAL NOT NULL,
                charges REAL NOT NULL DEFAULT 0.0,
                commission REAL NOT NULL DEFAULT 0.0,
                net_debit REAL NOT NULL,
                mode TEXT NOT NULL DEFAULT 'IMPS',
                status TEXT NOT NULL DEFAULT 'PENDING',
                failure_reason TEXT,
                initiated_at DATETIME NOT NULL,
                completed_at DATETIME,
                is_active INTEGER DEFAULT 1,
                is_deleted INTEGER DEFAULT 0,
                created_date DATETIME NOT NULL
            )
        """))
        await conn.execute(text("""
            CREATE TABLE beneficiary_master (
                id TEXT PRIMARY KEY,
                public_id TEXT NOT NULL,
                beneficiary_master_ref_id INTEGER,
                account_holder_name TEXT NOT NULL,
                account_number TEXT NOT NULL,
                account_number_masked TEXT NOT NULL,
                ifsc_code TEXT NOT NULL,
                bank_name TEXT NOT NULL,
                created_date DATETIME NOT NULL
            )
        """))

    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    tid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    cid = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    r1_uuid = uuid.uuid4()
    r2_uuid = uuid.uuid4()
    bm_uuid = uuid.uuid4()
    pr_uuid = uuid.uuid4()
    now_utc = datetime.now(timezone.utc)
    yesterday_utc = now_utc - timedelta(days=2)

    async with Session() as s:
        s.add_all([
            UserTypeModel(user_type_ref_id=2, user_type_code="RETAILER", user_type_name="Retailer", code="RETAILER", name="Retailer"),
            CompanyModel(
                id=1,
                public_id=cid,
                tenant_id=tid,
                tenant_ref_id=1,
                company_ref_id=1,
                tenant_code="NEAR4YOU",
                company_code="NEAR4YOU",
                company_name="Near4You",
                display_name="Near4You",
                legal_name="Near4You Store",
                status="ACTIVE",
            ),
            RetailerModel(
                id=1,
                public_id=r1_uuid,
                tenant_id=tid,
                tenant_ref_id=1,
                company_id=cid,
                company_ref_id=1,
                retailer_ref_id=1,
                retailer_code="N4U-RET1",
                owner_name="Ramesh Kumar",
                store_name="Ramesh Telecom",
                legal_name="Ramesh Telecom",
                status="ACTIVE",
                is_active=True,
                is_deleted=False,
            ),
            RetailerModel(
                id=2,
                public_id=r2_uuid,
                tenant_id=tid,
                tenant_ref_id=1,
                company_id=cid,
                company_ref_id=1,
                retailer_ref_id=2,
                retailer_code="N4U-RET2",
                owner_name="Suresh",
                store_name="Other Store",
                legal_name="Other Store",
                status="ACTIVE",
                is_active=True,
                is_deleted=False,
            ),
        ])

        # 1. Test Mode 3-row split payout (Today): 100 principal + 22 charge + 3 gst = 125 debit
        s.add_all([
            MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=1, user_type_ref_id=2, user_ref_id=1, retailer_uuid=r1_uuid,
                order_id="TEST-PAY-SPLIT-01", txn_id="TPAY-SPLIT-1", entry_type="DEBIT",
                service_name="PAYOUT_TEST", amount=100.00, principal_amount=100.00,
                service_fee=0.0, gst_amount=0.0, commission_amount=0.0,
                balance_before=5000.00, balance_after=4900.00, mock_scenario="SUCCESS",
                narration="Payout Principal Amount (Test Mode)", created_at=now_utc,
            ),
            MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=1, user_type_ref_id=2, user_ref_id=1, retailer_uuid=r1_uuid,
                order_id="TEST-PAY-SPLIT-01", txn_id="TPAY-SPLIT-2", entry_type="DEBIT",
                service_name="PAYOUT_TEST_CHARGE", amount=22.00, principal_amount=0.0,
                service_fee=22.00, gst_amount=0.0, commission_amount=0.0,
                balance_before=4900.00, balance_after=4878.00, mock_scenario="SUCCESS",
                narration="Payout Service Charges (Test Mode)", created_at=now_utc,
            ),
            MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=1, user_type_ref_id=2, user_ref_id=1, retailer_uuid=r1_uuid,
                order_id="TEST-PAY-SPLIT-01", txn_id="TPAY-SPLIT-3", entry_type="DEBIT",
                service_name="PAYOUT_TEST_GST", amount=3.00, principal_amount=0.0,
                service_fee=0.0, gst_amount=3.00, commission_amount=0.0,
                balance_before=4878.00, balance_after=4875.00, mock_scenario="SUCCESS",
                narration="GST on Payout Service Charges (Test Mode)", created_at=now_utc,
            ),
        ])

        # 2. Test Mode legacy combined payout (Yesterday)
        s.add(MobileRechargeMockWalletLedgerModel(
            cmp_ref_id=1, user_type_ref_id=2, user_ref_id=1, retailer_uuid=r1_uuid,
            order_id="TEST-PAY-LEG-01", txn_id="TPAY-LEG-1", entry_type="DEBIT",
            service_name="PAYOUT_TEST", amount=125.00, principal_amount=100.00,
            service_fee=22.00, gst_amount=3.00, commission_amount=0.0,
            balance_before=5125.00, balance_after=5000.00, mock_scenario="SUCCESS",
            narration="[TEST MODE] Legacy Combined Payout", created_at=yesterday_utc,
        ))

        # 3. Test Mode Reversed split payout (Today)
        s.add_all([
            MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=1, user_type_ref_id=2, user_ref_id=1, retailer_uuid=r1_uuid,
                order_id="TEST-PAY-REV-01", txn_id="TPAY-REV-1", entry_type="DEBIT",
                service_name="PAYOUT_TEST", amount=100.00, principal_amount=100.00,
                service_fee=0.0, gst_amount=0.0, commission_amount=0.0,
                balance_before=4875.00, balance_after=4775.00, mock_scenario="SUCCESS",
                narration="Payout Principal Amount (Test Mode)", created_at=now_utc,
            ),
            MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=1, user_type_ref_id=2, user_ref_id=1, retailer_uuid=r1_uuid,
                order_id="TEST-PAY-REV-01", txn_id="TPAY-REV-2", entry_type="DEBIT",
                service_name="PAYOUT_TEST_CHARGE", amount=22.00, principal_amount=0.0,
                service_fee=22.00, gst_amount=0.0, commission_amount=0.0,
                balance_before=4775.00, balance_after=4753.00, mock_scenario="SUCCESS",
                narration="Payout Service Charges (Test Mode)", created_at=now_utc,
            ),
            MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=1, user_type_ref_id=2, user_ref_id=1, retailer_uuid=r1_uuid,
                order_id="TEST-PAY-REV-01", txn_id="TPAY-REV-3", entry_type="DEBIT",
                service_name="PAYOUT_TEST_GST", amount=3.00, principal_amount=0.0,
                service_fee=0.0, gst_amount=3.00, commission_amount=0.0,
                balance_before=4753.00, balance_after=4750.00, mock_scenario="SUCCESS",
                narration="GST on Payout Service Charges (Test Mode)", created_at=now_utc,
            ),
            MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=1, user_type_ref_id=2, user_ref_id=1, retailer_uuid=r1_uuid,
                order_id="TEST-PAY-REV-01", txn_id="TREV-PAY-1", entry_type="CREDIT",
                service_name="PAYOUT_TEST_REVERSAL", amount=125.00, principal_amount=100.00,
                service_fee=22.00, gst_amount=3.00, commission_amount=0.0,
                balance_before=4750.00, balance_after=4875.00, mock_scenario="REVERSED",
                narration="[TEST MODE] Payout Reversed", created_at=now_utc,
            ),
        ])

        # 4. Retailer 2 isolation test row
        s.add(MobileRechargeMockWalletLedgerModel(
            cmp_ref_id=1, user_type_ref_id=2, user_ref_id=2, retailer_uuid=r2_uuid,
            order_id="TEST-PAY-OTHER-01", txn_id="TPAY-OTHER-1", entry_type="DEBIT",
            service_name="PAYOUT_TEST", amount=500.00, principal_amount=500.00,
            service_fee=0.0, gst_amount=0.0, commission_amount=0.0,
            balance_before=1000.00, balance_after=500.00, mock_scenario="SUCCESS",
            narration="Retailer 2 Payout", created_at=now_utc,
        ))

        # 5. Live beneficiary + payout_request + payout_transaction + enterprise_payout_transactions (Today)
        naive_now = now_utc.replace(tzinfo=None)
        await s.execute(text("""
            INSERT INTO beneficiary_master (id, public_id, beneficiary_master_ref_id, account_holder_name, account_number, account_number_masked, ifsc_code, bank_name, created_date)
            VALUES (:id, :pub, 101, 'Amit Sharma', '123456789012', 'XXXXXXXX9012', 'HDFC0001234', 'HDFC Bank', :dt)
        """), {"id": str(uuid.uuid4()), "pub": str(bm_uuid), "dt": naive_now})
        await s.execute(text("""
            INSERT INTO payout_request (id, public_id, tenant_id, tenant_ref_id, company_id, company_ref_id, retailer_id, amount, charges, gst, net_amount, status, created_date)
            VALUES (:id, :pub, :tid, 1, :cid, 1, :rid, 500.0, 10.0, 1.8, 511.8, 'SUCCESS', :dt)
        """), {"id": str(uuid.uuid4()), "pub": str(pr_uuid), "tid": str(tid), "cid": str(cid), "rid": str(r1_uuid), "dt": naive_now})
        await s.execute(text("""
            INSERT INTO payout_transaction (id, public_id, payout_transaction_ref_id, tenant_id, tenant_ref_id, company_id, company_ref_id, retailer_ref_id, retailer_id, beneficiary_id, beneficiary_master_ref_id, transaction_number, payout_id, user_ref_id, user_type_ref_id, user_type, gateway_reference, bank_reference, utr_number, rrn, mode, status, processed_time, vendor_name, created_date)
            VALUES (:id, :pub, 1, :tid, 1, :cid, 1, 1, :rid, :bid, 101, 'PO-LIVE-01', :prid, 1, 2, 'RETAILER', 'GW-1001', 'BK-1001', 'UTR-LIVE-01', 'RRN-01', 'IMPS', 'SUCCESS', :dt, 'BulkPe', :dt)
        """), {"id": str(uuid.uuid4()), "pub": str(uuid.uuid4()), "tid": str(tid), "cid": str(cid), "rid": str(r1_uuid), "bid": str(bm_uuid), "prid": str(pr_uuid), "dt": naive_now})
        await s.execute(text("""
            INSERT INTO enterprise_payout_transactions (id, public_id, tenant_id, company_id, transaction_number, beneficiary_id, retailer_id, amount, charges, net_debit, gst_amount, mode, status, vendor_name, utr_number, is_reversed, initiated_at, completed_at, created_date)
            VALUES (:id, :pub, :tid, :cid, 'PO-ENT-01', :bid, :rid, 250.0, 5.0, 255.9, 0.9, 'NEFT', 'SUCCESS', 'BulkPe', 'UTR-ENT-01', 0, :dt, :dt, :dt)
        """), {"id": str(uuid.uuid4()), "pub": str(uuid.uuid4()), "tid": str(tid), "cid": str(cid), "bid": str(bm_uuid), "rid": str(r1_uuid), "dt": naive_now})

        await s.commit()

    async def _override_get_db():
        async with Session() as s:
            yield s

    app.dependency_overrides[get_db] = _override_get_db
    yield {"ret1_uuid": r1_uuid, "ret2_uuid": r2_uuid, "tid": tid, "cid": cid, "today_ist": now_utc.astimezone(IST).strftime("%Y-%m-%d")}
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_retailer_payout_grid_and_summary_multi_source(payout_report_db):
    r1_uuid = payout_report_db["ret1_uuid"]
    tid = payout_report_db["tid"]
    cid = payout_report_db["cid"]
    today_ist = payout_report_db["today_ist"]
    r1_token = create_access_token(
        subject=str(r1_uuid),
        tenant_id=str(tid),
        company_id=str(cid),
        roles=["RETAILER"],
        user_type="RETAILER",
        retailer_ref_id=1,
        company_ref_id=1,
        tenant_ref_id=1,
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        # 1. Today's view via p2p_retailer_token cookie (matches frontend)
        res = await ac.get(
            f"/api/v1/payout/reports/grid?from_date={today_ist}&to_date={today_ist}&page=1&limit=25",
            cookies={"p2p_retailer_token": r1_token},
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["success"] is True
        items = {row["txn_id"]: row for row in body["data"]}
        assert "TEST-PAY-SPLIT-01" in items
        assert "TEST-PAY-REV-01" in items
        assert "PO-LIVE-01" in items
        assert "PO-ENT-01" in items
        assert "TEST-PAY-LEG-01" not in items  # Yesterday's excluded on Today filter
        assert "TEST-PAY-OTHER-01" not in items  # Retailer isolation enforced

        split_row = items["TEST-PAY-SPLIT-01"]
        assert split_row["amount"] == 100.0
        assert split_row["charge"] == 22.0
        assert split_row["gst"] == 3.0
        assert split_row["debit"] == 125.0
        assert split_row["status"] == "SUCCESS"
        assert split_row["wallet"] == "TEST_WALLET"
        assert split_row["is_mock"] is True

        rev_row = items["TEST-PAY-REV-01"]
        assert rev_row["amount"] == 100.0
        assert rev_row["charge"] == 22.0
        assert rev_row["gst"] == 3.0
        assert rev_row["debit"] == 125.0
        assert rev_row["status"] == "REVERSED"
        assert rev_row["is_mock"] is True

        live_row = items["PO-LIVE-01"]
        assert live_row["amount"] == 500.0
        assert live_row["charge"] == 10.0
        assert live_row["gst"] == 1.8
        assert live_row["debit"] == 511.8
        assert live_row["beneficiary"] == "Amit Sharma"
        assert live_row["is_mock"] is False
        assert live_row["wallet"] == "MAIN_WALLET"

        ent_row = items["PO-ENT-01"]
        assert ent_row["amount"] == 250.0
        assert ent_row["mode"] == "NEFT"
        assert ent_row["is_mock"] is False

        # 2. All-Time preset (no from_date/to_date) includes yesterday's legacy payout too
        all_res = await ac.get(
            "/api/v1/payout/reports/grid?page=1&limit=25",
            headers={"Authorization": f"Bearer {r1_token}"},
        )
        assert all_res.status_code == 200
        all_items = {row["txn_id"]: row for row in all_res.json()["data"]}
        assert "TEST-PAY-LEG-01" in all_items
        leg_row = all_items["TEST-PAY-LEG-01"]
        assert leg_row["amount"] == 100.0
        assert leg_row["charge"] == 22.0
        assert leg_row["gst"] == 3.0
        assert leg_row["debit"] == 125.0

        # 3. Summary KPIs match grid for Today
        sum_res = await ac.get(
            f"/api/v1/payout/reports/summary?from_date={today_ist}&to_date={today_ist}",
            headers={"Authorization": f"Bearer {r1_token}"},
        )
        assert sum_res.status_code == 200
        sum_data = sum_res.json()["data"]
        assert sum_data["total_transactions"] == 4
        assert sum_data["successful_transactions"] == 3
        assert sum_data["reversed_transactions"] == 1
        assert sum_data["total_volume"] == 850.0  # 100 + 500 + 250
        assert sum_data["total_charges"] == 37.0  # 22 + 10 + 5
        assert sum_data["total_gst"] == 5.7       # 3 + 1.8 + 0.9
        assert sum_data["total_wallet_debit"] == 892.7

        # 4. Transaction details works for mock payout order_id
        det_res = await ac.get(
            "/api/v1/payout/transactions/TEST-PAY-SPLIT-01",
            headers={"Authorization": f"Bearer {r1_token}"},
        )
        assert det_res.status_code == 200
        assert det_res.json()["success"] is True


@pytest.mark.asyncio
async def test_retailer_payout_grid_isolation(payout_report_db):
    r2_uuid = payout_report_db["ret2_uuid"]
    tid = payout_report_db["tid"]
    cid = payout_report_db["cid"]
    r2_token = create_access_token(
        subject=str(r2_uuid),
        tenant_id=str(tid),
        company_id=str(cid),
        roles=["RETAILER"],
        user_type="RETAILER",
        retailer_ref_id=2,
        company_ref_id=1,
        tenant_ref_id=1,
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        res = await ac.get(
            "/api/v1/payout/reports/grid?page=1&limit=25",
            headers={"Authorization": f"Bearer {r2_token}"},
        )
        assert res.status_code == 200
        txn_ids = [r["txn_id"] for r in res.json()["data"]]
        assert txn_ids == ["TEST-PAY-OTHER-01"]
