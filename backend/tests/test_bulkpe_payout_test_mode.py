"""
End-to-end integration test for BulkPe Payout (/api/v1/payout/bulkpe/initiate) in TEST MODE.

Simulates the exact live Postgres schema subset (e.g. beneficiary_master present while
beneficiaries, beneficiary_bank_accounts, payout_slabs, payout_routing_policies,
payout_gateway_configs, payout_audits, and payout_receipts are ABSENT) and proves:
1. Test Mode debits isolated ServiceTestWalletEngine only and returns TEST-PAY-... with is_mock=True.
2. Zero live vendor HTTP calls occur and zero production wallets/ledgers/payout tables are touched.
3. Normal retailers cannot override outcomes via mock_scenario; authorized controllers can test FAILED -> auto-reversal inside the test wallet.
"""

from decimal import Decimal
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


from app.application.service_test_mode import (
    ServiceTestModeGuard,
    ServiceTestWalletEngine,
)
from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.infrastructure.db.customer_models import CustomerModel
from app.infrastructure.db.epic014_models import BeneficiaryMasterModel
from app.infrastructure.db.mobile_recharge_models import MobileRechargeMockWalletModel
from app.infrastructure.db.models import CompanyModel, RetailerModel, RetailerWalletModel
from app.infrastructure.db.payout_workflow_models import PayoutWorkflowTransactionModel
from app.main import app


@pytest.fixture
async def bulkpe_test_mode_env(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Drop auxiliary tables that do not exist in live VPS Postgres to verify graceful savepoint handling
        for missing_tbl in (
            "beneficiary_bank_accounts",
            "beneficiaries",
            "payout_slabs",
            "payout_routing_policies",
            "payout_gateway_configs",
            "payout_audits",
            "payout_receipts",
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
        db.add(
            CustomerModel(
                public_id=cust_uuid,
                customer_number="CUST-PAY-01",
                customer_category="REGULAR",
                customer_type="INDIVIDUAL",
                kyc_status="VERIFIED",
                kyc_level="FULL_KYC",
                risk_category="LOW",
                customer_status="ACTIVE",
                tenant_id=tenant_uuid,
                first_name="Suresh",
                last_name="Verma",
                full_name="Suresh Verma",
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
                account_holder_name="Suresh Verma",
                account_number="123456789012",
                account_number_masked="XXXX9012",
                ifsc_code="HDFC0000123",
                bank_name="HDFC Bank",
                status="ACTIVE",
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

    app.dependency_overrides[get_db] = override_get_db

    # Block any accidental live vendor HTTP call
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
    tester_token = create_access_token(
        subject=str(ret_uuid),
        tenant_id=str(tenant_uuid),
        company_id=str(comp_uuid),
        roles=["ADMIN", "TESTER"],
        email="qa@near4you.store",
        company_ref_id=1,
        tenant_ref_id=1,
        user_type="ADMIN",
        user_ref_id=101,
        retailer_ref_id=101,
        retailer_code="N4U-R101",
    )

    try:
        yield {
            "session_factory": session_factory,
            "ret_uuid": ret_uuid,
            "cust_uuid": cust_uuid,
            "bene_uuid": bene_uuid,
            "retailer_token": retailer_token,
            "tester_token": tester_token,
        }
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_bulkpe_payout_test_mode_isolated_without_missing_tables_crash(bulkpe_test_mode_env):
    env = bulkpe_test_mode_env
    session_factory = env["session_factory"]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Normal retailer with mock_scenario='FAILED' still executes deterministically as SUCCESS in Test Mode
        res1 = await ac.post(
            "/api/v1/payout/bulkpe/initiate",
            headers={"Authorization": f"Bearer {env['retailer_token']}"},
            json={
                "customer_id": str(env["cust_uuid"]),
                "beneficiary_id": str(env["bene_uuid"]),
                "amount": 100.0,
                "mpin": "2468",
                "mode": "IMPS",
                "mock_scenario": "FAILED",
            },
        )
        assert res1.status_code == 200, res1.text
        d1 = res1.json()
        assert d1["is_mock"] is True
        assert d1["execution_mode"] == "TEST"
        assert d1["status"] == "SUCCESS"
        assert d1["transaction_number"].startswith("TEST-PAY-")
        assert d1["wallet_balance_before"] == pytest.approx(100000.0)
        assert d1["wallet_balance_after"] == pytest.approx(99875.0)  # 100 + 22 charge + 3 gst default

        # 2. Authorized QA/Admin can simulate FAILED -> Test Wallet automatic credit reversal
        bal_before_fail = d1["wallet_balance_after"]
        res2 = await ac.post(
            "/api/v1/payout/bulkpe/initiate",
            headers={"Authorization": f"Bearer {env['tester_token']}"},
            json={
                "customer_id": str(env["cust_uuid"]),
                "beneficiary_id": str(env["bene_uuid"]),
                "amount": 100.0,
                "mpin": "2468",
                "mode": "IMPS",
                "mock_scenario": "FAILED",
            },
        )
        assert res2.status_code == 200, res2.text
        d2 = res2.json()
        assert d2["is_mock"] is True
        assert d2["status"] == "FAILED"
        assert d2["reversal_status"] == "REFUND_COMPLETED"
        assert d2["wallet_balance_after"] == pytest.approx(bal_before_fail)

    # Confirm production wallet & payout tables were NEVER modified
    async with session_factory() as db:
        prod_w = (await db.execute(select(RetailerWalletModel))).scalars().first()
        assert float(prod_w.wallet_balance) == pytest.approx(500.0)
        prod_wf = (await db.execute(select(PayoutWorkflowTransactionModel))).scalars().all()
        assert len(prod_wf) == 0
        test_w = (await db.execute(select(MobileRechargeMockWalletModel))).scalars().first()
        assert float(test_w.balance) == pytest.approx(99875.0)
