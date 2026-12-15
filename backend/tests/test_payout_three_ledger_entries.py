"""
Tests verifying that every successful Payout creates three separate sequential DEBIT ledger
entries (Principal Amount, Service Charges, GST on Service Charges), reverses each entry
independently on failure/reversal, prevents duplicate postings via idempotency, and
displays all three linked entries in /api/v1/admin/reports/transactions.
"""

from datetime import datetime, timezone
import uuid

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


from app.application.ledger_standardization import (
    build_payout_ledger_components,
    resolve_original_txn_id,
)
from app.application.service_test_mode import (
    ServiceTestModeGuard,
    ServiceTestWalletEngine,
)
from app.core.database import Base, get_db
from app.core.domain_resolver import DomainCompanyContext, get_domain_context
from app.core.security import create_access_token, hash_password
from app.infrastructure.db.customer_models import CustomerModel
from app.infrastructure.db.epic014_models import BeneficiaryMasterModel
from app.infrastructure.db.mobile_recharge_models import (
    MobileRechargeMockWalletLedgerModel,
    MobileRechargeMockWalletModel,
)
from app.infrastructure.db.models import (
    CompanyModel,
    RetailerModel,
    RetailerWalletModel,
)
from app.main import app


@pytest.fixture
async def payout_split_env(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for missing_tbl in (
            "beneficiary_bank_accounts",
            "beneficiaries",
            "payout_slab",
            "payout_routing_policies",
            "payout_gateway_configs",
            "payout_audits",
            "payout_receipts",
            "retailer_verifications",
        ):
            await conn.execute(text(f"DROP TABLE IF EXISTS {missing_tbl}"))

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    comp_uuid = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    tenant_uuid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    ret_uuid = uuid.uuid4()
    cust_uuid = uuid.uuid4()
    bene_uuid = uuid.uuid4()

    async with session_factory() as db:
        db.add(
            CompanyModel(
                id=1,
                public_id=comp_uuid,
                tenant_id=tenant_uuid,
                tenant_code="NEAR4YOU",
                company_code="N4Y",
                company_name="Near4You",
                legal_name="Near4You",
                display_name="Near4You",
                company_ref_id=1,
                tenant_ref_id=1,
                status="ACTIVE",
                is_active=True,
                is_deleted=False,
            )
        )
        db.add(
            RetailerModel(
                id=101,
                public_id=ret_uuid,
                tenant_id=tenant_uuid,
                company_id=comp_uuid,
                company_ref_id=1,
                tenant_ref_id=1,
                retailer_ref_id=101,
                retailer_code="N4U-R101",
                store_name="Ramesh Telecom",
                legal_name="Ramesh Telecom",
                owner_name="Ramesh Kumar",
                mpin_hash=hash_password("2468"),
                mpin_locked=False,
                mpin_failed_attempts=0,
                mpin_max_attempts=5,
                status="ACTIVE",
                is_active=True,
                is_deleted=False,
            )
        )
        db.add(
            RetailerWalletModel(
                id=1,
                public_id=uuid.uuid4(),
                tenant_id=tenant_uuid,
                company_id=comp_uuid,
                retailer_id=ret_uuid,
                user_type_ref_id=2,
                user_ref_id=101,
                wallet_balance=500.00,
                is_frozen=False,
                is_active=True,
                is_deleted=False,
            )
        )
        # Seed starting isolated TEST wallet balance = Rs 1000.00
        db.add(
            MobileRechargeMockWalletModel(
                cmp_ref_id=1,
                user_type_ref_id=2,
                user_ref_id=101,
                retailer_uuid=ret_uuid,
                balance=1000.0,
            )
        )
        db.add(
            CustomerModel(
                public_id=cust_uuid,
                customer_number="CUST-PAY-SPLIT-01",
                customer_category="REGULAR",
                customer_type="INDIVIDUAL",
                kyc_status="VERIFIED",
                kyc_level="FULL_KYC",
                risk_category="LOW",
                customer_status="ACTIVE",
                tenant_id=tenant_uuid,
                first_name="Walkin",
                last_name="Customer",
                full_name="Walkin Customer",
                mobile_number="9876543210",
                mpin_enabled=True,
                record_status="ACTIVE",
                is_active=True,
                is_deleted=False,
            )
        )
        db.add(
            BeneficiaryMasterModel(
                public_id=bene_uuid,
                tenant_id=tenant_uuid,
                company_id=comp_uuid,
                tenant_ref_id=1,
                company_ref_id=1,
                account_holder_name="Suresh Bene",
                account_number="123456789012",
                account_number_masked="XXXX9012",
                ifsc_code="HDFC0000123",
                bank_name="HDFC Bank",
                status="ACTIVE",
                verification_status="VERIFIED",
                is_active=True,
                is_deleted=False,
            )
        )
        await ServiceTestModeGuard.set_service_mode(
            db,
            company_ref_id=1,
            service_code="PAYOUT",
            target_mode="TEST",
            actor_email="admin@near4you.store",
            confirm_live_switch=True,
        )
        await db.commit()

    async def override_get_db():
        async with session_factory() as s:
            yield s

    async def override_domain_ctx():
        return DomainCompanyContext(
            domain="admin.near4you.store",
            app_id="NEAR4YOU",
            cmp_ref_id=1,
            company_id=str(comp_uuid),
            tenant_id=str(tenant_uuid),
            tenant_ref_id=1,
            company_code="N4Y",
            company_name="Near4You",
            legal_name="Near4You",
            display_name="Near4You",
        )

    async def fake_lookup(*args, **kwargs):
        return await override_domain_ctx()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_domain_context] = override_domain_ctx
    monkeypatch.setattr("app.core.domain_resolver._lookup_company_in_db_by_host", fake_lookup)

    async def forbidden_http(*args, **kwargs):
        raise AssertionError("Live HTTP call attempted during PAYOUT TEST MODE!")

    monkeypatch.setattr("app.application.urbanrupee_client.UrbanRupeeApiClient.initiate_payout", forbidden_http)
    monkeypatch.setattr("app.application.utkaldigital_client.UtkalDigitalApiClient.initiate_payout", forbidden_http)
    monkeypatch.setattr("app.application.wowpe_client.WowPeApiClient.initiate_payout", forbidden_http)
    monkeypatch.setattr("app.application.bulkpe_client.BulkPeApiClient.initiate_payout", forbidden_http)

    retailer_token = create_access_token(
        subject=str(ret_uuid),
        tenant_id=str(tenant_uuid),
        company_id=str(comp_uuid),
        roles=["RETAILER"],
        email="ramesh@near4you.store",
        company_ref_id=1,
        tenant_ref_id=1,
        user_type="RETAILER",
        user_ref_id=101,
        retailer_ref_id=101,
        retailer_code="N4U-R101",
    )
    admin_token = create_access_token(
        subject=str(ret_uuid),
        tenant_id=str(tenant_uuid),
        company_id=str(comp_uuid),
        roles=["SUPER_ADMIN", "ADMIN", "TESTER"],
        email="admin@near4you.store",
        company_ref_id=1,
        tenant_ref_id=1,
        user_type="ADMIN",
        is_super_admin=True,
        user_ref_id=101,
        retailer_ref_id=101,
        retailer_code="N4U-R101",
    )

    try:
        yield session_factory, ret_uuid, cust_uuid, bene_uuid, retailer_token, admin_token
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def test_build_payout_ledger_components_sequential_math():
    lines = build_payout_ledger_components(
        tx_number="PAY20261213001",
        opening_balance=1000.0,
        principal_amount=100.0,
        charge_amount=22.0,
        gst_amount=3.0,
        entry_type="DEBIT",
    )
    assert len(lines) == 3
    assert [(l["amount"], l["balance_before"], l["balance_after"]) for l in lines] == [
        (100.0, 1000.0, 900.0),
        (22.0, 900.0, 878.0),
        (3.0, 878.0, 875.0),
    ]
    assert len({l["ref_id"] for l in lines}) == 3

    rev_lines = build_payout_ledger_components(
        tx_number="PAY20261213001",
        opening_balance=875.0,
        principal_amount=100.0,
        charge_amount=22.0,
        gst_amount=3.0,
        entry_type="CREDIT",
    )
    assert [(l["amount"], l["balance_before"], l["balance_after"]) for l in rev_lines] == [
        (100.0, 875.0, 975.0),
        (22.0, 975.0, 997.0),
        (3.0, 997.0, 1000.0),
    ]


@pytest.mark.asyncio
async def test_payout_creates_three_separate_debit_entries_and_admin_report(payout_split_env):
    session_factory, ret_uuid, cust_uuid, bene_uuid, retailer_token, admin_token = payout_split_env

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        res = await ac.post(
            "/api/v1/payout/bulkpe/initiate",
            headers={"Authorization": f"Bearer {retailer_token}"},
            json={
                "customer_id": str(cust_uuid),
                "beneficiary_id": str(bene_uuid),
                "amount": 100.0,
                "mode": "IMPS",
                "mpin": "2468",
            },
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["success"] is True
        assert body["status"] == "SUCCESS"
        assert body["amount"] == pytest.approx(100.0)
        assert body["charges"] == pytest.approx(22.0)
        assert body["gst"] == pytest.approx(3.0)
        assert body["net_debit"] == pytest.approx(125.0)
        assert body["wallet_balance_before"] == pytest.approx(1000.0)
        assert body["wallet_balance_after"] == pytest.approx(875.0)
        payout_tid = body["transaction_number"]

        async with session_factory() as db:
            prod_wal = (
                await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == ret_uuid))
            ).scalars().first()
            assert float(prod_wal.wallet_balance) == pytest.approx(500.0)

            test_wal = (
                await db.execute(select(MobileRechargeMockWalletModel).where(MobileRechargeMockWalletModel.user_ref_id == 101))
            ).scalars().first()
            assert float(test_wal.balance) == pytest.approx(875.0)

            ledger_rows = (
                await db.execute(
                    select(MobileRechargeMockWalletLedgerModel)
                    .where(MobileRechargeMockWalletLedgerModel.order_id == payout_tid)
                    .order_by(MobileRechargeMockWalletLedgerModel.mobile_recharge_mock_wallet_ledger_ref_id.asc())
                )
            ).scalars().all()
            assert len(ledger_rows) == 3

            assert [(r.entry_type, float(r.amount), float(r.balance_before), float(r.balance_after)) for r in ledger_rows] == [
                ("DEBIT", 100.0, 1000.0, 900.0),
                ("DEBIT", 22.0, 900.0, 878.0),
                ("DEBIT", 3.0, 878.0, 875.0),
            ]
            assert "Payout Principal Amount" in ledger_rows[0].narration
            assert "Payout Service Charges" in ledger_rows[1].narration
            assert "GST on Payout Service Charges" in ledger_rows[2].narration
            assert len({r.txn_id for r in ledger_rows}) == 3
            for r in ledger_rows:
                assert resolve_original_txn_id(r.txn_id, ref_id=r.order_id)[0] == payout_tid

            dup_res = await ServiceTestWalletEngine.post_payout_split_entries(
                db,
                cmp_ref_id=1,
                user_type_ref_id=2,
                user_ref_id=101,
                retailer_uuid=ret_uuid,
                retailer_code="N4U-R101",
                order_id=payout_tid,
                principal_amount=100.0,
                service_fee_amount=22.0,
                gst_amount=3.0,
                mock_scenario="SUCCESS",
            )
            assert dup_res["success"] is False
            assert dup_res["error_code"] == "DUPLICATE_TRANSACTION"

        # Verify Admin Unified Transactions Report displays all 3 entries independently
        rep_res = await ac.get(
            "/api/v1/admin/reports/transactions",
            headers={"Authorization": f"Bearer {admin_token}"},
            params={"service_name": "PAYOUT", "page": 1, "limit": 25},
        )
        assert rep_res.status_code == 200, rep_res.text
        rep_items = rep_res.json()["data"]["items"]
        matching = [it for it in rep_items if it["txn_id"] == payout_tid]
        assert len(matching) == 3
        assert len({it["service_reference"] for it in matching}) == 3
        for it in matching:
            assert it["service_name"] == "PAYOUT"
            assert it["is_mock"] is True
            assert it["wallet_type"] == "TEST_WALLET"
            assert it["entry_type"] == "DEBIT"
        assert sorted((it["dr"], it["opening_balance"], it["closing_balance"]) for it in matching) == sorted([
            (100.0, 1000.0, 900.0),
            (22.0, 900.0, 878.0),
            (3.0, 878.0, 875.0),
        ])

        sum_res = await ac.get(
            "/api/v1/admin/reports/transactions/summary",
            headers={"Authorization": f"Bearer {admin_token}"},
            params={"service_name": "PAYOUT"},
        )
        assert sum_res.status_code == 200
        sum_data = sum_res.json()["data"]
        assert sum_data["total_count"] == 3
        assert sum_data["total_debit"] == pytest.approx(125.0)

        det_res = await ac.get(
            f"/api/v1/admin/reports/transactions/{matching[0]['service_reference']}",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert det_res.status_code == 200, det_res.text
        assert det_res.json()["data"]["txn_id"] == payout_tid
        assert det_res.json()["data"]["is_mock"] is True


@pytest.mark.asyncio
async def test_failed_payout_reverses_three_entries_separately(payout_split_env):
    session_factory, ret_uuid, cust_uuid, bene_uuid, _, admin_token = payout_split_env

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        res = await ac.post(
            "/api/v1/payout/bulkpe/initiate",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={
                "customer_id": str(cust_uuid),
                "beneficiary_id": str(bene_uuid),
                "amount": 100.0,
                "mode": "IMPS",
                "mpin": "2468",
                "mock_scenario": "FAILED",
            },
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["success"] is False
        assert body["status"] == "FAILED"
        assert body["wallet_balance_after"] == pytest.approx(1000.0)
        payout_tid = body["transaction_number"]

        async with session_factory() as db:
            rows = (
                await db.execute(
                    select(MobileRechargeMockWalletLedgerModel)
                    .where(MobileRechargeMockWalletLedgerModel.order_id == payout_tid)
                    .order_by(MobileRechargeMockWalletLedgerModel.mobile_recharge_mock_wallet_ledger_ref_id.asc())
                )
            ).scalars().all()
            assert len(rows) == 6
            assert [(r.entry_type, float(r.amount), float(r.balance_before), float(r.balance_after)) for r in rows] == [
                ("DEBIT", 100.0, 1000.0, 900.0),
                ("DEBIT", 22.0, 900.0, 878.0),
                ("DEBIT", 3.0, 878.0, 875.0),
                ("CREDIT", 100.0, 875.0, 975.0),
                ("CREDIT", 22.0, 975.0, 997.0),
                ("CREDIT", 3.0, 997.0, 1000.0),
            ]
            assert len({r.txn_id for r in rows}) == 6
