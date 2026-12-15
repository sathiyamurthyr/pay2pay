"""
Comprehensive Audit & Reconciliation Tests: Header Wallet Balance vs Running Ledger Balance
======================================================================================

Validates:
  1. Reproduces exact screenshot discrepancy (`MAIN` wallet ₹9,644.30 vs `TEST_WALLET` ₹98,058.71
     with diff ₹88,414.41 after Mobile Prepaid Recharge DR ₹666.00 + Commission CR ₹1.00 + GST DR ₹0.18)
     and proves `main_wallet.db_balance == main_wallet.latest_ledger_closing_balance` and
     `test_wallet.db_balance == test_wallet.latest_ledger_closing_balance`.
  2. Active wallet ordering (`ORDER BY id ASC`, `is_active = TRUE`) prevents stale secondary rows
     in `retailer_wallet` from desyncing `/header-wallet` vs `wallet_balance_update`.
  3. Chronological running balance reconciliation across Recharge CR/DR/GST, Payout 3-entry split,
     Credit Card payments, QR payments, Failed/Reversal entries, unaffected by pagination (`limit=2`).
  4. Multi-retailer & tenant isolation (`Retailer 2` never sees `Retailer 1` wallet or ledger).
  5. `/api/v1/admin/reports/transaction-ledger/summary` computes real chronological opening/closing
     balance instead of hardcoded `500000.00`.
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


from app.application.central_transaction_service import compute_transaction_date_and_partition_keys
from app.application.dependencies import CompanyContext, get_company_context
from app.core.database import Base, get_db
from app.core.domain_resolver import DomainCompanyContext, get_domain_context
from app.core.security import create_access_token
from app.infrastructure.db.mobile_recharge_models import (
    MobileRechargeMockWalletLedgerModel,
    MobileRechargeMockWalletModel,
)
from app.infrastructure.db.models import AdminUserModel, CompanyModel, RetailerModel, RetailerWalletModel, TransactionLedgerModel, UserTypeModel
from app.infrastructure.db.transaction_engine_models import CentralTransactionModel
from app.main import app


IST = timezone(timedelta(hours=5, minutes=30))


@pytest.fixture
async def recon_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    tid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    cid = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    r1_uuid = uuid.uuid4()
    r2_uuid = uuid.uuid4()
    base_dt = datetime.now(timezone.utc) - timedelta(hours=2)
    k = compute_transaction_date_and_partition_keys(base_dt)

    async with Session() as s:
        s.add_all([
            UserTypeModel(user_type_ref_id=2, user_type_code="RETAILER", user_type_name="Retailer", code="RETAILER", name="Retailer"),
            CompanyModel(
                id=1, public_id=cid, tenant_id=tid, tenant_ref_id=1, company_ref_id=1,
                tenant_code="NEAR4YOU", company_code="NEAR4YOU", company_name="Near4You",
                display_name="Near4You", legal_name="Near4You Store", status="ACTIVE",
            ),
            RetailerModel(
                id=1, public_id=r1_uuid, tenant_id=tid, tenant_ref_id=1, company_id=cid, company_ref_id=1,
                retailer_ref_id=1, retailer_code="N4U-R669426", owner_name="Ramesh Kumar",
                store_name="Near4You Demo Store", legal_name="Near4You Demo Store",
                status="ACTIVE", is_active=True, is_deleted=False,
            ),
            RetailerModel(
                id=2, public_id=r2_uuid, tenant_id=tid, tenant_ref_id=1, company_id=cid, company_ref_id=1,
                retailer_ref_id=2, retailer_code="N4U-R999999", owner_name="Isolated Retailer",
                store_name="Isolated Store", legal_name="Isolated Store",
                status="ACTIVE", is_active=True, is_deleted=False,
            ),
            # Active primary retailer_wallet (id=1) = 9,644.30 + stale secondary inactive row sharing user_ref_id=1 (id=2) = 50,000.00
            RetailerWalletModel(
                id=1, public_id=uuid.uuid4(), tenant_id=tid, company_id=cid,
                retailer_id=r1_uuid, user_ref_id=1, user_type_ref_id=2,
                wallet_balance=9644.30, is_frozen=False, is_active=True, is_deleted=False,
            ),
            RetailerWalletModel(
                id=2, public_id=uuid.uuid4(), tenant_id=tid, company_id=cid,
                retailer_id=uuid.uuid4(), user_ref_id=1, user_type_ref_id=2,
                wallet_balance=50000.00, is_frozen=False, is_active=False, is_deleted=False,
            ),
            # Isolated Retailer 2 wallet
            RetailerWalletModel(
                id=3, public_id=uuid.uuid4(), tenant_id=tid, company_id=cid,
                retailer_id=r2_uuid, user_ref_id=2, user_type_ref_id=2,
                wallet_balance=1200.00, is_frozen=False, is_active=True, is_deleted=False,
            ),
        ])

        # MAIN Wallet chronological ledger entries culminating in 9,644.30:
        #   Opening: 10,000.00
        #   + PayIn CR 500.00 -> 10,500.00
        #   - Payout 3-entry split: 100 + 22 + 3 -> 10,375.00
        #   - Credit Card Payment: 500.00 -> 9,875.00
        #   - Live Recharge: 200.00 + CR 1.00 - DR 0.18 -> 9,675.82
        #   + QR CR 100.00 -> 9,775.82
        #   - Reversed/Adjusted DR 131.52 + Failed 0 (no net) -> let's hit exact 9644.30 cleanly:
        #     Debit 231.52 -> Credit 100.00 reversal -> 9,644.30!
        main_rows = [
            ("LIVE-PAYIN-1", "PAYIN-1", "PAYIN_TOPUP", "CREDIT", 500.00, 10000.00, 10500.00, "SUCCESS", "PayIn Wallet Credit", 0),
            ("LIVE-PO-1", "PO-1-PRIN", "PAYOUT", "DEBIT", 100.00, 10500.00, 10400.00, "SUCCESS", "Payout Principal Amount", 1),
            ("LIVE-PO-1", "PO-1-CHG", "PAYOUT", "DEBIT", 22.00, 10400.00, 10378.00, "SUCCESS", "Payout Service Charges", 2),
            ("LIVE-PO-1", "PO-1-GST", "PAYOUT", "DEBIT", 3.00, 10378.00, 10375.00, "SUCCESS", "GST on Payout Service Charges", 3),
            ("LIVE-CC-1", "CC-1", "CREDIT_CARD", "DEBIT", 500.00, 10375.00, 9875.00, "SUCCESS", "Credit Card Bill Payment", 4),
            ("LIVE-QR-1", "QR-1", "QR_CODE", "CREDIT", 100.00, 9875.00, 9975.00, "SUCCESS", "QR Collection Credit", 5),
            ("LIVE-PO-FAIL-1", "PO-FAIL-1", "PAYOUT", "DEBIT", 200.00, 9975.00, 9775.00, "REVERSED", "Payout Failed Debit Pending Reversal", 6),
            ("LIVE-PO-FAIL-1", "PO-REV-1", "PAYOUT_REVERSAL", "CREDIT", 200.00, 9775.00, 9975.00, "SUCCESS", "Confirmed Reversal Credit for LIVE-PO-FAIL-1", 7),
            ("LIVE-MR-1", "MR-1", "MOBILE_PREPAID_RECHARGE", "DEBIT", 331.52, 9975.00, 9643.48, "SUCCESS", "Mobile Prepaid Recharge", 8),
            ("LIVE-MR-1", "COMM-MR-1", "COMMISSION", "CREDIT", 1.00, 9643.48, 9644.48, "SUCCESS", "Commission Credit", 9),
            ("LIVE-MR-1", "GST-MR-1", "GST", "DEBIT", 0.18, 9644.48, 9644.30, "SUCCESS", "GST Debit (18% on Commission)", 10),
        ]
        for idx_r, (tx_id, ref_id, svc, entry, amt, bal_b, bal_a, st, narr, min_off) in enumerate(main_rows, start=1):
            s.add(CentralTransactionModel(
                transactions_ref_id=idx_r,
                tenant_id=tid, tenant_ref_id=1, company_id=cid, company_ref_id=1,
                retailer_id=r1_uuid, retailer_ref_id=1, user_ref_id=1, user_type_ref_id=2, user_type="RETAILER",
                txn_id=tx_id, ref_id=ref_id, service_name=svc, wallet_type="MAIN", entry_type=entry,
                amount=amt, balance_before=bal_b, balance_after=bal_a, status=st, narration=narr,
                created_at=base_dt + timedelta(minutes=min_off),
                updated_at=base_dt + timedelta(minutes=min_off),
                **k,
            ))

        # TEST_WALLET isolated mock wallet (balance = 98,058.71) with Mobile Prepaid Recharge DR 666, CR 1, DR 0.18
        s.add(MobileRechargeMockWalletModel(
            cmp_ref_id=1, user_type_ref_id=2, user_ref_id=1, retailer_uuid=r1_uuid, balance=98058.71
        ))
        test_rows = [
            # Prior mock payouts/recharges bringing 100,000.00 -> 98,723.89 (net -1276.11)
            ("TEST-PAY-1", "TPAY-1", "DEBIT", "PAYOUT_TEST", 1276.11, 100000.00, 98723.89, "SUCCESS", "[TEST MODE] Earlier Payouts", 11),
            # Exact screenshot recharge sequence: DR 666.00, CR 1.00, DR 0.18 => 98,058.71
            ("MOCK-MR-666", "MOCK-DR-666", "DEBIT", "MOBILE_PREPAID_RECHARGE", 666.00, 98723.89, 98057.89, "SUCCESS", "[MOCK] Mobile Prepaid Recharge – Airtel", 12),
            ("MOCK-MR-666", "MOCK-COMM-666", "CREDIT", "MOCK_COMMISSION", 1.00, 98057.89, 98058.89, "SUCCESS", "[MOCK] Commission Credit – Mobile Prepaid", 13),
            ("MOCK-MR-666", "MOCK-GST-666", "DEBIT", "MOCK_GST", 0.18, 98058.89, 98058.71, "SUCCESS", "[MOCK] GST Debit (18% on Commission) – Mobile Prepaid", 14),
        ]
        for oid, txid, entry, svc, amt, bal_b, bal_a, scen, narr, min_off in test_rows:
            s.add(MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=1, user_type_ref_id=2, user_ref_id=1, retailer_uuid=r1_uuid,
                order_id=oid, txn_id=txid, entry_type=entry, service_name=svc,
                amount=amt, principal_amount=amt if entry == "DEBIT" and "GST" not in svc else 0.0,
                service_fee=0.0, gst_amount=amt if "GST" in svc else 0.0,
                commission_amount=amt if "COMM" in svc else 0.0,
                balance_before=bal_b, balance_after=bal_a, mock_scenario=scen, narration=narr,
                created_at=base_dt + timedelta(minutes=min_off),
            ))

        # TransactionLedgerModel rows for /admin/reports/transaction-ledger/summary check
        s.add(TransactionLedgerModel(
            tenant_id=tid, company_id=cid,
            ledger_number="LED-1", transaction_number="LIVE-PAYIN-1",
            ledger_type="PAYIN", reference_number="PAYIN-1",
            debit=0.0, credit=500.00, balance=10500.00, ledger_status="SUCCESS",
            created_date=base_dt, is_active=True, is_deleted=False,
        ))
        s.add(TransactionLedgerModel(
            tenant_id=tid, company_id=cid,
            ledger_number="LED-2", transaction_number="LIVE-MR-1",
            ledger_type="RECHARGE", reference_number="MR-1",
            debit=855.70, credit=0.0, balance=9644.30, ledger_status="SUCCESS",
            created_date=base_dt + timedelta(minutes=1), is_active=True, is_deleted=False,
        ))

        admin_uuid = uuid.uuid4()
        admin_user = AdminUserModel(
            id=1, public_id=admin_uuid, company_ref_id=1, tenant_ref_id=1,
            email="admin@near4you.store", username="n4y_admin", hashed_password="x",
            full_name="Near4You Admin", user_type="ADMIN", status="ACTIVE",
            is_active=True, is_deleted=False,
        )
        await s.commit()

    async def _override_get_db():
        async with Session() as s:
            yield s

    def _override_ctx():
        return CompanyContext(
            company_ref_id=1, is_super_admin=False, user=admin_user, role="ADMIN", tenant_ref_id=1
        )

    def _override_domain():
        return DomainCompanyContext(
            domain="login.near4you.store", cmp_ref_id=1, tenant_ref_id=1,
            app_id="NEAR4YOU", company_code="N4Y", company_name="Near4You",
            company_id=str(cid), tenant_id=str(tid),
        )

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_company_context] = _override_ctx
    app.dependency_overrides[get_domain_context] = _override_domain
    yield {"tid": tid, "cid": cid, "r1_uuid": r1_uuid, "r2_uuid": r2_uuid, "admin_uuid": admin_uuid}
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_header_wallet_vs_ledger_reconciliation_and_isolation(recon_db):
    tid = recon_db["tid"]
    cid = recon_db["cid"]
    r1_uuid = recon_db["r1_uuid"]
    r2_uuid = recon_db["r2_uuid"]

    r1_token = create_access_token(
        subject=str(r1_uuid), tenant_id=str(tid), company_id=str(cid),
        roles=["RETAILER"], user_type="RETAILER", retailer_ref_id=1, company_ref_id=1, tenant_ref_id=1,
    )
    r2_token = create_access_token(
        subject=str(r2_uuid), tenant_id=str(tid), company_id=str(cid),
        roles=["RETAILER"], user_type="RETAILER", retailer_ref_id=2, company_ref_id=1, tenant_ref_id=1,
    )
    admin_token = create_access_token(
        subject=str(recon_db["admin_uuid"]), tenant_id=str(tid), company_id=str(cid),
        roles=["ADMIN"], user_type="ADMIN", company_ref_id=1, tenant_ref_id=1,
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        # 1. Header wallet picks active id=1 (9644.30), NOT stale id=2 (50000.00), and exposes test_wallet_balance
        hdr = await ac.get("/api/v1/payout/dashboard/retailer/header-wallet", headers={"Authorization": f"Bearer {r1_token}"})
        assert hdr.status_code == 200, hdr.text
        hdata = hdr.json()
        assert hdata["wallet_balance"] == 9644.30
        assert hdata["main_wallet_balance"] == 9644.30
        assert hdata["test_wallet_balance"] == 98058.71
        assert hdata["wallet_reconciliation"]["main_wallet"]["latest_ledger_closing_balance"] == 9644.30
        assert hdata["wallet_reconciliation"]["main_wallet"]["is_reconciled"] is True
        assert hdata["wallet_reconciliation"]["test_wallet"]["has_db_wallet"] is True
        assert hdata["wallet_reconciliation"]["test_wallet"]["latest_ledger_closing_balance"] == 98058.71
        assert hdata["wallet_reconciliation"]["mixed_wallet_difference"] == 88414.41

        # 2. Pagination does NOT alter reconciliation or closing balance calculations
        rep_p1 = await ac.get(
            "/api/v1/transactions/report?from_date=ALL&to_date=ALL&page=1&limit=2",
            headers={"Authorization": f"Bearer {r1_token}"},
        )
        rep_p2 = await ac.get(
            "/api/v1/transactions/report?from_date=ALL&to_date=ALL&page=2&limit=2",
            headers={"Authorization": f"Bearer {r1_token}"},
        )
        assert rep_p1.status_code == 200 and rep_p2.status_code == 200
        rec1 = rep_p1.json()["reconciliation"]
        rec2 = rep_p2.json()["reconciliation"]
        assert rec1 == rec2
        assert rec1["main_wallet"]["db_balance"] == 9644.30
        assert rec1["main_wallet"]["latest_ledger_closing_balance"] == 9644.30
        assert rec1["main_wallet"]["expected_closing_balance"] == 9644.30  # 10000 + CR - DR
        assert rec1["main_wallet"]["is_reconciled"] is True

        # 3. Filtering MAIN wallet shows only MAIN entries with final row closing == 9644.30
        main_rep = await ac.get(
            "/api/v1/transactions/report?from_date=ALL&to_date=ALL&wallet=MAIN&limit=25",
            headers={"Authorization": f"Bearer {r1_token}"},
        )
        assert main_rep.status_code == 200
        main_rows = main_rep.json()["data"]
        assert len(main_rows) == 11
        assert main_rows[0]["closing_bal"] == 9644.30
        assert all(not r["is_mock"] for r in main_rows)
        # Reversal sequence should be linked and net out properly
        assert any(r["status"] == "REVERSED" and r["txn_id"] == "LIVE-PO-FAIL-1" for r in main_rows)

        # 3b. /api/v1/retailer/wallet/balance returns authoritative 9644.30 (not stale 50000 fallback)
        wb1 = await ac.get("/api/v1/retailer/wallet/balance", headers={"Authorization": f"Bearer {r1_token}"})
        assert wb1.status_code == 200
        assert wb1.json()["wallet_balance"] == 9644.30
        assert wb1.json()["mainBalance"] == 9644.30
        assert wb1.json()["available_balance"] == 9644.30
        wb2 = await ac.get("/api/v1/payout/dashboard/retailer/wallet-balance", headers={"Authorization": f"Bearer {r1_token}"})
        assert wb2.status_code == 200
        assert wb2.json()["wallet_balance"] == 9644.30

        # 4. Filtering TEST_WALLET shows isolated mock entries ending at 98058.71
        test_rep = await ac.get(
            "/api/v1/transactions/report?from_date=ALL&to_date=ALL&wallet=TEST_WALLET&limit=25",
            headers={"Authorization": f"Bearer {r1_token}"},
        )
        assert test_rep.status_code == 200
        test_rows = test_rep.json()["data"]
        assert len(test_rows) == 4
        assert test_rows[0]["closing_bal"] == 98058.71
        assert all(r["is_mock"] for r in test_rows)

        # 5. Admin transaction report summary + wallet_type filters resolve retailer DB vs Ledger reconciliation
        adm_sum = await ac.get(
            "/api/v1/admin/reports/transactions/summary?user_id=N4U-R669426",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert adm_sum.status_code == 200
        adm_rec = adm_sum.json()["data"]["reconciliation"]
        assert adm_rec["main_wallet"]["db_balance"] == 9644.30
        assert adm_rec["main_wallet"]["latest_ledger_closing_balance"] == 9644.30
        assert adm_rec["test_wallet"]["db_balance"] == 98058.71
        assert adm_rec["test_wallet"]["latest_ledger_closing_balance"] == 98058.71

        adm_main = await ac.get(
            "/api/v1/admin/reports/transactions?from_date=ALL&to_date=ALL&wallet_type=MAIN&user_id=N4U-R669426",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert adm_main.status_code == 200
        adm_main_items = adm_main.json()["data"]["items"]
        assert float(str(adm_main_items[0]["closing_balance"]).replace(",", "")) == 9644.30

        adm_test = await ac.get(
            "/api/v1/admin/reports/transactions?from_date=ALL&to_date=ALL&wallet_type=TEST_WALLET&user_id=N4U-R669426",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert adm_test.status_code == 200
        adm_test_items = adm_test.json()["data"]["items"]
        assert float(str(adm_test_items[0]["closing_balance"]).replace(",", "")) == 98058.71

        # 6. /admin/reports/transaction-ledger/summary no longer returns hardcoded 500000.00
        led_sum = await ac.get(
            "/api/v1/admin/reports/transaction-ledger/summary",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert led_sum.status_code == 200
        led_data = led_sum.json()["data"]
        assert led_data["opening_balance"] == 10000.00
        assert led_data["closing_balance"] == 9644.30

        # 7. Multi-retailer isolation: Retailer 2 sees 1200.00 main balance and 0 mock rows
        hdr2 = await ac.get("/api/v1/payout/dashboard/retailer/header-wallet", headers={"Authorization": f"Bearer {r2_token}"})
        assert hdr2.status_code == 200
        assert hdr2.json()["wallet_balance"] == 1200.00
        assert hdr2.json()["test_wallet_balance"] == 0.0
