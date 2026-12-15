"""
Comprehensive Unit & Integration Tests for Credit Card Payment Receipt (Single, Bulk,
Success/Failure/Pending/Reversal, Test Mode Isolation, PDF, QR Verification & Idempotency).
"""

import uuid

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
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


from app.application.dependencies import get_optional_current_user
from app.application.menu_favorite_service import ResolvedFavoriteIdentity
from app.application.retailer_card_receipt_service import RetailerCardReceiptService
from app.application.retailer_card_service import RetailerCardService
from app.application.service_test_mode import (
    ServiceTestModeGuard,
    ServiceTestWalletEngine,
)
from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.infrastructure.db.models import (
    CompanyModel,
    RetailerModel,
    RetailerWalletModel,
    UserSessionModel,
)
from app.main import app


@pytest.fixture
async def cc_receipt_env(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    comp_uuid = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    tenant_uuid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    ret1_uuid = uuid.uuid4()
    ret2_uuid = uuid.uuid4()

    async with session_factory() as db:
        db.add(
            CompanyModel(
                id=1,
                public_id=comp_uuid,
                tenant_id=tenant_uuid,
                tenant_code="NEAR4YOU",
                company_code="N4Y",
                company_name="SATHUS TECHNOLOGY PRIVATE LIMITED",
                legal_name="SATHUS TECHNOLOGY PRIVATE LIMITED",
                display_name="Near4You",
                website="https://near4you.store",
                company_ref_id=1,
                tenant_ref_id=1,
                status="ACTIVE",
                is_active=True,
                is_deleted=False,
            )
        )
        db.add_all(
            [
                RetailerModel(
                    id=101,
                    public_id=ret1_uuid,
                    tenant_id=tenant_uuid,
                    company_id=comp_uuid,
                    company_ref_id=1,
                    tenant_ref_id=1,
                    retailer_ref_id=101,
                    retailer_code="N4U-R101",
                    store_name="Ramesh Store",
                    legal_name="Ramesh Store",
                    owner_name="Ramesh Kumar",
                    status="ACTIVE",
                    is_active=True,
                    is_deleted=False,
                ),
                RetailerModel(
                    id=102,
                    public_id=ret2_uuid,
                    tenant_id=tenant_uuid,
                    company_id=comp_uuid,
                    company_ref_id=1,
                    tenant_ref_id=1,
                    retailer_ref_id=102,
                    retailer_code="N4U-R102",
                    store_name="Other Store",
                    legal_name="Other Store",
                    owner_name="Suresh",
                    status="ACTIVE",
                    is_active=True,
                    is_deleted=False,
                ),
            ]
        )
        db.add(
            RetailerWalletModel(
                id=1,
                public_id=uuid.uuid4(),
                tenant_id=tenant_uuid,
                company_id=comp_uuid,
                retailer_id=ret1_uuid,
                user_type_ref_id=2,
                user_ref_id=101,
                wallet_balance=5000.00,
                is_frozen=False,
                is_active=True,
                is_deleted=False,
            )
        )
        await ServiceTestModeGuard.set_service_mode(
            db,
            company_ref_id=1,
            service_code="CREDIT_CARD",
            target_mode="TEST",
            actor_email="admin@near4you.store",
            confirm_live_switch=True,
        )
        await db.commit()

    async def override_get_db():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_optional_current_user] = lambda: None

    ret1_token = create_access_token(
        subject=str(ret1_uuid),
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
    ret2_token = create_access_token(
        subject=str(ret2_uuid),
        tenant_id=str(tenant_uuid),
        company_id=str(comp_uuid),
        roles=["RETAILER"],
        email="suresh@near4you.store",
        company_ref_id=1,
        tenant_ref_id=1,
        user_type="RETAILER",
        user_ref_id=102,
        retailer_ref_id=102,
        retailer_code="N4U-R102",
    )

    ret1_identity = ResolvedFavoriteIdentity(
        company_ref_id=1,
        user_ref_id=101,
        retailer_ref_id=101,
        user_type_ref_id=2,
        role_ref_id=2,
        role_codes=["RETAILER"],
        is_admin=False,
        is_super_admin=False,
        actor_email="ramesh@near4you.store",
        retailer_code="N4U-R101",
        retailer_name="Ramesh Kumar",
        user_public_id=str(ret1_uuid),
    )

    yield {
        "session_factory": session_factory,
        "ret1_identity": ret1_identity,
        "ret1_uuid": ret1_uuid,
        "ret1_token": ret1_token,
        "ret2_token": ret2_token,
    }

    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_single_cc_payment_receipt_pdf_qr_and_failure_lifecycles(cc_receipt_env):
    ret1_identity = cc_receipt_env["ret1_identity"]

    async with cc_receipt_env["session_factory"]() as db:
        c1 = await RetailerCardService.create_card(
            db,
            ret1_identity,
            card_name="Ramesh HDFC",
            mobile_no="9840000001",
            card_number="4111111111111111",
            card_type="Visa",
            bank_name="HDFC BANK",
            bill_gen_day=5,
            bill_due_day=22,
            bill_amount=1000.00,
        )
        card1_id = c1["card"]["ref_id"]

        # 1. Single SUCCESS in TEST mode + Idempotency Check
        bal_before = float(
            await ServiceTestWalletEngine.get_balance(
                db, cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101, retailer_uuid=cc_receipt_env["ret1_uuid"]
            )
        )
        conf_ok = await RetailerCardService.confirm_bill_payments(
            db,
            ret1_identity,
            items=[{"card_ref_id": card1_id, "bill_amount": 1000.00}],
            confirmed=True,
            mode="SINGLE",
            idempotency_key="idem-single-001",
        )
        assert conf_ok["status"] == "SUCCESS"
        assert conf_ok["is_mock"] is True
        assert conf_ok["execution_mode"] == "TEST"
        assert len(conf_ok["receipts"]) == 1
        rec_ok = conf_ok["receipts"][0]
        assert rec_ok["status"] == "SUCCESS"
        assert rec_ok["masked_card_no"].endswith("1111")
        assert "411111" not in str(rec_ok)

        bal_after = float(
            await ServiceTestWalletEngine.get_balance(
                db, cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101, retailer_uuid=cc_receipt_env["ret1_uuid"]
            )
        )
        assert bal_after == pytest.approx(bal_before - rec_ok["total_payable"])

        # Real production wallet MUST remain untouched
        real_w = (
            await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == cc_receipt_env["ret1_uuid"]))
        ).scalars().first()
        assert float(real_w.wallet_balance) == pytest.approx(5000.00)

        # Idempotent replay must NOT debit twice
        conf_replay = await RetailerCardService.confirm_bill_payments(
            db,
            ret1_identity,
            items=[{"card_ref_id": card1_id, "bill_amount": 1000.00}],
            confirmed=True,
            mode="SINGLE",
            idempotency_key="idem-single-001",
        )
        assert conf_replay.get("idempotent_replay") is True
        assert conf_replay["order_id"] == conf_ok["order_id"]
        bal_after_replay = float(
            await ServiceTestWalletEngine.get_balance(
                db, cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101, retailer_uuid=cc_receipt_env["ret1_uuid"]
            )
        )
        assert bal_after_replay == pytest.approx(bal_after)

        # 2. Failure without debit, Failure with refund pending, Reversed, Pending
        fail_nodeb = await RetailerCardService.confirm_bill_payments(
            db,
            ret1_identity,
            items=[{"card_ref_id": card1_id, "bill_amount": 200.00}],
            confirmed=True,
            mode="SINGLE",
            mock_scenario="FAILED_NO_DEBIT",
            allow_mock_scenario_control=True,
        )
        assert fail_nodeb["status"] == "FAILED"
        fail_nodeb_payload = await RetailerCardReceiptService.build_receipt_payload(
            db, order_id=fail_nodeb["order_id"], company_ref_id=1, retailer_ref_id=101, is_admin=False
        )
        assert fail_nodeb_payload["transaction"]["failure_stage"] == "FAILED_NO_DEBIT"
        assert fail_nodeb_payload["transaction"]["wallet_debit_status"] == "NOT_STARTED"

        fail_refpend = await RetailerCardService.confirm_bill_payments(
            db,
            ret1_identity,
            items=[{"card_ref_id": card1_id, "bill_amount": 200.00}],
            confirmed=True,
            mode="SINGLE",
            mock_scenario="FAILED_REFUND_PENDING",
            allow_mock_scenario_control=True,
        )
        fail_refpend_payload = await RetailerCardReceiptService.build_receipt_payload(
            db, order_id=fail_refpend["order_id"], company_ref_id=1, retailer_ref_id=101, is_admin=False
        )
        assert fail_refpend_payload["transaction"]["failure_stage"] == "FAILED_REFUND_PENDING"
        assert fail_refpend_payload["transaction"]["reversal_status"] == "PENDING"

        rev_res = await RetailerCardService.confirm_bill_payments(
            db,
            ret1_identity,
            items=[{"card_ref_id": card1_id, "bill_amount": 200.00}],
            confirmed=True,
            mode="SINGLE",
            mock_scenario="REVERSED",
            allow_mock_scenario_control=True,
        )
        assert rev_res["status"] == "REVERSED"
        assert rev_res["receipts"][0]["reversal_status"] == "REVERSED"

        pend_res = await RetailerCardService.confirm_bill_payments(
            db,
            ret1_identity,
            items=[{"card_ref_id": card1_id, "bill_amount": 200.00}],
            confirmed=True,
            mode="SINGLE",
            mock_scenario="PENDING",
            allow_mock_scenario_control=True,
        )
        assert pend_res["status"] == "PENDING"

    # 3. HTTP Receipt Data, PDF Download, Public QR Verification & Cross-Retailer Isolation
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r_data = await client.get(
            f"/api/v1/retailer/cards/receipts/{rec_ok['order_id']}",
            headers={"Authorization": f"Bearer {cc_receipt_env['ret1_token']}"},
        )
        assert r_data.status_code == 200
        body = r_data.json()
        assert body["receipt_title"] == "CREDIT CARD PAYMENT RECEIPT"
        assert body["transaction"]["tid"] == rec_ok["tid"]
        assert body["transaction"]["retailer_name"] == "Ramesh Kumar"
        assert body["transaction"]["retailer_id"] == "N4U-R101"
        assert body["transaction"]["is_mock"] is True
        assert body["verification"]["qr_data_uri"].startswith("data:image/png;base64,")

        r_pdf = await client.get(
            f"/api/v1/retailer/cards/receipts/{rec_ok['order_id']}/pdf",
            headers={"Authorization": f"Bearer {cc_receipt_env['ret1_token']}"},
        )
        assert r_pdf.status_code == 200
        assert r_pdf.headers["content-type"] == "application/pdf"
        assert r_pdf.content.startswith(b"%PDF")
        assert f"Near4You_CreditCard_Receipt_{rec_ok['tid']}.pdf" in r_pdf.headers["content-disposition"]

        # Public QR verification works with opaque verify_token
        verify_tok = body["verification"]["verify_token"]
        r_pub = await client.get(f"/api/v1/public/receipt/{verify_tok}")
        assert r_pub.status_code == 200
        pub_json = r_pub.json()
        assert pub_json["valid"] is True
        assert pub_json["receiptType"] == "CREDIT_CARD_PAYMENT"
        assert pub_json["maskedCardNo"].endswith("1111")

        # Tenant/retailer isolation: Retailer #102 cannot read Retailer #101 receipt
        r_unauth = await client.get(
            f"/api/v1/retailer/cards/receipts/{rec_ok['order_id']}",
            headers={"Authorization": f"Bearer {cc_receipt_env['ret2_token']}"},
        )
        assert r_unauth.status_code == 404


@pytest.mark.asyncio
async def test_bulk_cc_payment_mixed_outcomes_and_individual_receipts(cc_receipt_env):
    ret1_identity = cc_receipt_env["ret1_identity"]

    async with cc_receipt_env["session_factory"]() as db:
        c1 = await RetailerCardService.create_card(
            db,
            ret1_identity,
            card_name="Card One",
            mobile_no="9840000001",
            card_number="4111111111111111",
            card_type="Visa",
            bank_name="HDFC BANK",
            bill_gen_day=5,
            bill_due_day=22,
            bill_amount=500.00,
        )
        c2 = await RetailerCardService.create_card(
            db,
            ret1_identity,
            card_name="Card Two",
            mobile_no="9840000002",
            card_number="5500000000000004",
            card_type="MasterCard",
            bank_name="ICICI BANK",
            bill_gen_day=10,
            bill_due_day=28,
            bill_amount=300.00,
        )
        c3 = await RetailerCardService.create_card(
            db,
            ret1_identity,
            card_name="Card Three",
            mobile_no="9840000003",
            card_number="4242424242424242",
            card_type="Visa",
            bank_name="SBI CARD",
            bill_gen_day=12,
            bill_due_day=29,
            bill_amount=200.00,
        )

        bulk = await RetailerCardService.confirm_bill_payments(
            db,
            ret1_identity,
            items=[
                {"card_ref_id": c1["card"]["ref_id"], "mock_scenario": "SUCCESS"},
                {"card_ref_id": c2["card"]["ref_id"], "mock_scenario": "FAILED_NO_DEBIT"},
                {"card_ref_id": c3["card"]["ref_id"], "mock_scenario": "PENDING"},
            ],
            confirmed=True,
            mode="BULK",
            allow_mock_scenario_control=True,
        )

        assert bulk["status"] == "PARTIAL"
        assert bulk["batch_status"] == "PARTIAL"
        summary = bulk["batch_summary"]
        assert summary["total_selected_cards"] == 3
        assert summary["success_count"] == 1
        assert summary["failed_count"] == 1
        assert summary["pending_count"] == 1
        assert summary["reversed_count"] == 0
        assert len(bulk["receipts"]) == 3

        # Each card has its own distinct order_id & receipt payload
        order_ids = [r["order_id"] for r in bulk["receipts"]]
        assert len(set(order_ids)) == 3
        for rec in bulk["receipts"]:
            r_payload = await RetailerCardReceiptService.build_receipt_payload(
                db, order_id=rec["order_id"], company_ref_id=1, retailer_ref_id=101, is_admin=False
            )
            assert r_payload["transaction"]["status"] == rec["status"]
