import os
import sys
import uuid
from decimal import Decimal
from typing import Any, Dict, List
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import BigInteger, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"

from app.main import app
from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.infrastructure.db.payout_workflow_models import CustomerPinModel
from app.application.wallet_balance_service import WalletAdjustmentResult
from app.infrastructure.db.models import (
    CompanyModel,
    RetailerContactModel,
    RetailerModel,
    RetailerWalletModel,
    TenantModel,
)
from app.infrastructure.db.bbps_models import (
    BbpsReversalHistoryModel,
    BbpsTransactionModel,
    BbpsVendorModel,
)


@pytest.fixture
async def utility_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with session_maker() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db

    t1 = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    t2 = uuid.UUID("fa480c2d-2725-43bd-a7ba-6fc60a89a1cb")
    c1 = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    c2 = uuid.UUID("c2222222-2222-2222-2222-222222222222")
    r1a = uuid.uuid4()
    r1b = uuid.uuid4()
    r2a = uuid.uuid4()

    async with session_maker() as db:
        db.add_all([
            TenantModel(public_id=t1, tenant_id=t1, tenant_ref_id=1, name="Near4You Tenant", code="T1", status="ACTIVE"),
            TenantModel(public_id=t2, tenant_id=t2, tenant_ref_id=2, name="SMSPay Tenant", code="T2", status="ACTIVE"),
            CompanyModel(public_id=c1, tenant_id=t1, tenant_code="T1", company_ref_id=1, company_code="NEAR4YOU", company_name="Near4You", legal_name="Sathus Technology Pvt Ltd", status="ACTIVE"),
            CompanyModel(public_id=c2, tenant_id=t2, company_id=c2, tenant_code="T2", company_ref_id=2, company_code="SMSPAY", company_name="SMSPay", legal_name="Inspel Technologies Pvt Ltd", status="ACTIVE"),
            RetailerModel(public_id=r1a, tenant_id=t1, company_id=c1, tenant_ref_id=1, company_ref_id=1, retailer_ref_id=101, retailer_code="N4Y-101", store_name="Alpha Utilities", legal_name="Alpha Utilities", owner_name="Arun", status="ACTIVE", is_active=True, is_deleted=False),
            RetailerModel(public_id=r1b, tenant_id=t1, company_id=c1, tenant_ref_id=1, company_ref_id=1, retailer_ref_id=102, retailer_code="N4Y-102", store_name="Beta Store", legal_name="Beta Store", owner_name="Bala", status="ACTIVE", is_active=True, is_deleted=False),
            RetailerModel(public_id=r2a, tenant_id=t2, company_id=c2, tenant_ref_id=2, company_ref_id=2, retailer_ref_id=201, retailer_code="SMS-201", store_name="SMSPay Outlet", legal_name="SMSPay Outlet", owner_name="Vikram", status="ACTIVE", is_active=True, is_deleted=False),
            RetailerContactModel(public_id=uuid.uuid4(), tenant_id=t1, company_id=c1, retailer_id=r1a, primary_contact="Arun", mobile="9888811101", email="r1a@near4you.store", is_deleted=False),
            RetailerContactModel(public_id=uuid.uuid4(), tenant_id=t1, company_id=c1, retailer_id=r1b, primary_contact="Bala", mobile="9888811102", email="r1b@near4you.store", is_deleted=False),
            RetailerContactModel(public_id=uuid.uuid4(), tenant_id=t2, company_id=c2, retailer_id=r2a, primary_contact="Vikram", mobile="9888822201", email="r2a@smspay.store", is_deleted=False),
            RetailerWalletModel(public_id=uuid.uuid4(), tenant_id=t1, company_id=c1, retailer_id=r1a, wallet_balance=25000.0),
            RetailerWalletModel(public_id=uuid.uuid4(), tenant_id=t1, company_id=c1, retailer_id=r1b, wallet_balance=10000.0),
            RetailerWalletModel(public_id=uuid.uuid4(), tenant_id=t2, company_id=c2, retailer_id=r2a, wallet_balance=15000.0),
            BbpsVendorModel(company_ref_id=1, vendor_code="EARTHLYPATH", vendor_name="EarthlyPath Utility", base_url="https://api.Earthlypath.com/api", authorised_key="TEST-AUTH-KEY-1", token_key="TEST-TOKEN-1", priority=1, is_active=True),
            BbpsVendorModel(company_ref_id=2, vendor_code="EARTHLYPATH", vendor_name="EarthlyPath Utility", base_url="https://api.Earthlypath.com/api", authorised_key="TEST-AUTH-KEY-2", token_key="TEST-TOKEN-2", priority=1, is_active=True),
        ])
        await db.commit()

    yield {
        "session_maker": session_maker,
        "tok_r1a": create_access_token(subject=str(r1a), tenant_id=str(t1), company_id=str(c1), roles=["RETAILER"], company_ref_id=1, tenant_ref_id=1, user_type="RETAILER", user_type_ref_id=2, user_ref_id=101, retailer_ref_id=101, retailer_code="N4Y-101", email="r1a@near4you.store"),
        "tok_r1b": create_access_token(subject=str(r1b), tenant_id=str(t1), company_id=str(c1), roles=["RETAILER"], company_ref_id=1, tenant_ref_id=1, user_type="RETAILER", user_type_ref_id=2, user_ref_id=102, retailer_ref_id=102, retailer_code="N4Y-102", email="r1b@near4you.store"),
        "tok_r2a": create_access_token(subject=str(r2a), tenant_id=str(t2), company_id=str(c2), roles=["RETAILER"], company_ref_id=2, tenant_ref_id=2, user_type="RETAILER", user_type_ref_id=2, user_ref_id=201, retailer_ref_id=201, retailer_code="SMS-201", email="r2a@smspay.store"),
        "tok_audit": create_access_token(subject=str(uuid.uuid4()), tenant_id=str(t1), company_id=str(c1), roles=["AUDIT_USER"], company_ref_id=1, tenant_ref_id=1, user_type="AUDIT_USER", user_type_ref_id=5, audit_portal_only=True, email="aud@near4you.store"),
        "r1a": r1a,
        "r1b": r1b,
        "r2a": r2a,
    }

    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_unified_utility_services_all_categories_lifecycle_reports_and_isolation(utility_db):
    session_maker = utility_db["session_maker"]
    provider_calls: List[tuple] = []

    async def fake_wallet_update(db: AsyncSession, dto):
        ret = (
            await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == uuid.UUID(str(dto.user_id))))
        ).scalars().first()
        bal_before = float(ret.wallet_balance)
        amt = float(dto.amount)
        if dto.entry_type == "DEBIT":
            if bal_before < amt:
                return WalletAdjustmentResult(
                    success=False,
                    txn_id=dto.txn_id or "FAIL",
                    entry_type="DEBIT",
                    amount=amt,
                    payout_amount=float(dto.payout_amount or amt),
                    charge_amount=float(dto.charge_amount or 0),
                    gst_amount=float(dto.gst_amount or 0),
                    balance_before=bal_before,
                    balance_after=bal_before,
                    status="FAILED",
                    error_message="Insufficient wallet balance",
                    service_name=dto.service_name or "BBPS",
                    wallet_type="MAIN",
                    user_ref_id=dto.user_ref_id,
                    user_type_ref_id=dto.user_type_ref_id,
                    user_code=dto.retailer_code,
                    user_name=dto.actor_name,
                    narration=dto.narration,
                    timestamp="2026-12-15T00:00:00Z",
                )
            ret.wallet_balance = bal_before - amt
        else:
            ret.wallet_balance = bal_before + amt
        return WalletAdjustmentResult(
            success=True,
            txn_id=f"WTXN-{uuid.uuid4().hex[:8].upper()}",
            entry_type=dto.entry_type,
            amount=amt,
            payout_amount=float(dto.payout_amount or amt),
            charge_amount=float(dto.charge_amount or 0),
            gst_amount=float(dto.gst_amount or 0),
            balance_before=bal_before,
            balance_after=float(ret.wallet_balance),
            status="SUCCESS",
            service_name=dto.service_name or "BBPS",
            wallet_type="MAIN",
            user_ref_id=dto.user_ref_id,
            user_type_ref_id=dto.user_type_ref_id,
            user_code=dto.retailer_code,
            user_name=dto.actor_name,
            narration=dto.narration,
            timestamp="2026-12-15T00:00:00Z",
        )

    async def fake_earthlypath_post(creds, endpoint: str, payload: Dict[str, Any]):
        provider_calls.append((endpoint, dict(payload)))
        cno = str(payload.get("consumerNo") or "")

        if endpoint in ("/BbpsBillFetch", "/FastagBillFetch", "/InsuranceBillFetch", "/GasBillFetch", "/DoPostpaidBillFetch"):
            if cno == "NOTFOUND999":
                return {"statusCode": "ERR", "status": "Failed", "statusMsg": "Bill not found for consumer.", "dataContent": None}
            if cno == "TIMEOUT999":
                raise httpx.ReadTimeout("Simulated gateway timeout")
            return {
                "statusCode": "1",
                "status": "TXN",
                "statusMsg": "Bill Fetched Successfully..!",
                "dataContent": {
                    "billValidationId": f"VAL-{endpoint.strip('/')}-{cno}",
                    "consumerNo": cno,
                    "consumerName": f"Verified {endpoint.strip('/')}",
                    "billDate": "01-Dec-2026",
                    "dueDate": "20-Dec-2026",
                    "billAmount": "500.00",
                    "billNumber": f"BN-{cno[-4:]}",
                },
            }

        if endpoint == "/PlanFetchApi":
            return {
                "statusCode": "TXN",
                "status": True,
                "dataContent": {"records": {"South Super Value": [{"Rs": "350", "Validity": "30 days", "Desc": "HD Pack"}]}},
            }

        if endpoint == "/BbpsCheckStatus":
            oid = str(payload.get("OrderId") or "")
            if provider_calls[-1][1].get("OrderId") == oid:
                # Pending flow checked here turns to Failed (triggering reversal) unless tagged _OK
                return {
                    "statusCode": "TXN",
                    "status": "Success",
                    "statusMsg": "Provider reversed pending transaction",
                    "dataContent": {"agentId": oid, "TransactionId": f"EPT-{oid[-6:]}", "OperatorId": f"OP-{oid[-6:]}", "status": "Failed", "Amount": 500},
                }

        # Pay endpoints
        if cno == "PENDING999":
            return {"statusCode": "TUP", "status": "Transaction Pending", "statusMsg": "Transaction Pending", "dataContent": None}
        if cno == "FAIL999":
            return {"statusCode": "ERR", "status": "Failed", "statusMsg": "Biller declined transaction", "dataContent": {"OrderId": payload.get("orderId"), "Status": "Failed"}}
        return {
            "statusCode": "TXN",
            "status": "Success",
            "statusMsg": "Bill Paid Successfully..!",
            "dataContent": {"OrderId": payload.get("orderId"), "Status": "Success", "OperatorId": f"OP-{str(payload.get('orderId'))[-6:]}"},
        }

    with (
        patch("app.application.wallet_balance_service.WalletBalanceAdjustmentService.execute_wallet_balance_update", side_effect=fake_wallet_update),
        patch("app.application.earthlypath_recharge_client.EarthlyPathRechargeClient.post", side_effect=fake_earthlypath_post),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            h1a = {"Authorization": f"Bearer {utility_db['tok_r1a']}"}
            h1b = {"Authorization": f"Bearer {utility_db['tok_r1b']}"}
            h2a = {"Authorization": f"Bearer {utility_db['tok_r2a']}"}
            haud = {"Authorization": f"Bearer {utility_db['tok_audit']}"}

            # 0. AUDIT_USER blocked
            assert (await client.get("/api/v1/bbps/utility/catalog", headers=haud)).status_code == 403

            # 1. Catalog & API Coverage Matrix
            cat_res = await client.get("/api/v1/bbps/utility/catalog", headers=h1a)
            assert cat_res.status_code == 200
            cat_data = cat_res.json()
            enabled_codes = {c["category_code"] for c in cat_data["categories"]}
            assert enabled_codes == {"ELECTRICITY", "FASTAG", "INSURANCE", "GAS", "LPG", "POSTPAID", "DTH"}
            missing_codes = {u["category_code"] for u in cat_data["unsupported_categories"]}
            assert {"EDUCATION", "WATER", "BROADBAND", "LANDLINE", "CABLE_TV", "MUNICIPAL_TAX", "LOAN_REPAYMENT", "HOUSING_SOCIETY", "GENERAL_HEALTH_INSURANCE"}.issubset(missing_codes)

            # 2. Input validation + stripping irrelevant fields
            bad_ins = await client.post(
                "/api/v1/bbps/utility/fetch-bill",
                headers=h1a,
                json={"category_code": "INSURANCE", "biller_id": "119", "inputs": {"consumerNo": "POL12345"}},
            )
            assert bad_ins.status_code == 400  # Missing DOB & Mobile

            # Timeout and Bill-Not-Found handling
            tmo_res = await client.post(
                "/api/v1/bbps/utility/fetch-bill",
                headers=h1a,
                json={"category_code": "ELECTRICITY", "biller_id": "38", "inputs": {"consumerNo": "TIMEOUT999", "consumerMobileNo": "9888811101"}},
            )
            assert tmo_res.status_code == 422

            # Wallet must NOT be debited when fetching bill
            nf_res = await client.post(
                "/api/v1/bbps/utility/fetch-bill",
                headers=h1a,
                json={"category_code": "ELECTRICITY", "biller_id": "38", "inputs": {"consumerNo": "NOTFOUND999", "consumerMobileNo": "9888811101"}},
            )
            assert nf_res.status_code == 422

            # 3. End-to-End across ALL 7 supported categories
            cases = [
                ("ELECTRICITY", "38", {"consumerNo": "EB1002003", "consumerMobileNo": "9888811101", "irrelevantField": "MUST_NOT_SEND"}, "/BbpsBillFetch", "/BbpsBillPayment"),
                ("FASTAG", "198", {"consumerNo": "tn01ab1234", "consumerMobileNo": "9888811101"}, "/FastagBillFetch", "/FastagBillPayment"),
                ("INSURANCE", "119", {"consumerNo": "LIC889900", "dob": "1992-05-14", "consumerMobileNo": "9888811101", "email": "arun@example.com"}, "/InsuranceBillFetch", "/InsuranceBillPayment"),
                ("GAS", "108", {"consumerNo": "IGL778899", "consumerMobileNo": "9888811101"}, "/GasBillFetch", "/GasBillPay"),
                ("LPG", "116", {"consumerNo": "HPG123456", "consumerMobileNo": "9888811101"}, "/GasBillFetch", "/GasBillPay"),
                ("POSTPAID", "157", {"consumerNo": "9876543210"}, "/DoPostpaidBillFetch", "/DoPostpaidBillPayment"),
                ("DTH", "187", {"consumerNo": "1029384756", "directAmount": "350"}, None, "/DoRecharge"),
            ]

            order_ids: List[str] = []
            for cat, op, inp, expected_fetch_ep, expected_pay_ep in cases:
                if cat == "DTH":
                    plan_r = await client.post("/api/v1/bbps/utility/dth/plans", headers=h1a, json={"biller_id": op, "circle_id": "20"})
                    assert plan_r.status_code == 200
                    assert len(plan_r.json()["plans"]) == 1

                f_res = await client.post(
                    "/api/v1/bbps/utility/fetch-bill",
                    headers=h1a,
                    json={"category_code": cat, "biller_id": op, "inputs": inp},
                )
                assert f_res.status_code == 200, f"{cat} fetch failed: {f_res.text}"
                bill = f_res.json()["bill"]
                assert bill["bbps_status"] == "FETCHED"
                assert bill["wallet_debit_status"] == "NOT_STARTED"
                oid = bill["order_id"]
                order_ids.append(oid)

                if expected_fetch_ep:
                    ep_called, sent_body = provider_calls[-1]
                    assert ep_called == expected_fetch_ep
                    assert "irrelevantField" not in sent_body

                # Isolation check BEFORE pay: r1b & r2a CANNOT pay r1a's order
                assert (await client.post("/api/v1/bbps/utility/pay", headers=h1b, json={"order_id": oid, "idempotency_key": f"bad-{oid}"})).status_code == 404
                assert (await client.post("/api/v1/bbps/utility/pay", headers=h2a, json={"order_id": oid, "idempotency_key": f"bad2-{oid}"})).status_code == 404

                idemp = f"IDEMP-{cat}-{oid}"
                p_res = await client.post(
                    "/api/v1/bbps/utility/pay",
                    headers=h1a,
                    json={"order_id": oid, "idempotency_key": idemp},
                )
                assert p_res.status_code == 200, f"{cat} pay failed: {p_res.text}"
                txn = p_res.json()["transaction"]
                assert txn["bbps_status"] == "SUCCESS"
                assert txn["wallet_debit_status"] == "SUCCESS"
                ep_pay, _ = provider_calls[-1]
                assert ep_pay == expected_pay_ep

                # Duplicate idempotency key replay must NOT debit again
                dup_res = await client.post(
                    "/api/v1/bbps/utility/pay",
                    headers=h1a,
                    json={"order_id": oid, "idempotency_key": idemp},
                )
                assert dup_res.status_code == 200
                assert dup_res.json()["transaction"]["is_idempotent"] is True

            # Wallet balance check after 6x500 + 1x350 = 3350 debited -> 25000 - 3350 = 21650
            async with session_maker() as db:
                w1 = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == utility_db["r1a"]))).scalars().first()
                assert float(w1.wallet_balance) == pytest.approx(21650.0)

            # 4. Pending (TUP) -> Check Status -> Failed -> Exact Reversal
            pf = await client.post(
                "/api/v1/bbps/utility/fetch-bill",
                headers=h1a,
                json={"category_code": "ELECTRICITY", "biller_id": "38", "inputs": {"consumerNo": "PENDING999", "consumerMobileNo": "9888811101"}},
            )
            p_oid = pf.json()["bill"]["order_id"]
            pp = await client.post("/api/v1/bbps/utility/pay", headers=h1a, json={"order_id": p_oid, "idempotency_key": f"p-{p_oid}"})
            assert pp.status_code == 200
            assert pp.json()["transaction"]["bbps_status"] == "PENDING"
            assert pp.json()["transaction"]["reversal_status"] == "NONE"

            st_sync = await client.post(f"/api/v1/bbps/utility/status/{p_oid}", headers=h1a)
            assert st_sync.status_code == 200
            st_txn = st_sync.json()["transaction"]
            assert st_txn["bbps_status"] == "REVERSED"
            assert st_txn["reversal_status"] == "REVERSED"

            # Direct failure (ERR) -> immediate reversal
            ff = await client.post(
                "/api/v1/bbps/utility/fetch-bill",
                headers=h1a,
                json={"category_code": "GAS", "biller_id": "108", "inputs": {"consumerNo": "FAIL999", "consumerMobileNo": "9888811101"}},
            )
            f_oid = ff.json()["bill"]["order_id"]
            fp = await client.post("/api/v1/bbps/utility/pay", headers=h1a, json={"order_id": f_oid, "idempotency_key": f"f-{f_oid}"})
            assert fp.json()["transaction"]["reversal_status"] == "REVERSED"

            async with session_maker() as db:
                w1 = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == utility_db["r1a"]))).scalars().first()
                # Both failed/reversed txns credited back -> still 21650.0!
                assert float(w1.wallet_balance) == pytest.approx(21650.0)
                revs = (await db.execute(select(BbpsReversalHistoryModel))).scalars().all()
                assert len(revs) == 2

            # 5. Report, Isolation, Detail & Exports (CSV + XLSX)
            rep1a = await client.get("/api/v1/bbps/utility/transactions", headers=h1a)
            assert rep1a.status_code == 200
            rep_d = rep1a.json()
            assert rep_d["summary"]["successful"] == 7
            assert rep_d["summary"]["reversed"] == 2
            assert rep_d["summary"]["total_bill_amount"] == pytest.approx(3350.0)

            # Retailer 1B and Company 2 Retailer 2A see ZERO of Retailer 1A's rows (even if passing query overrides)
            assert (await client.get("/api/v1/bbps/utility/transactions?company_ref_id=1&user_ref_id=101", headers=h1b)).json()["count"] == 0
            assert (await client.get("/api/v1/bbps/utility/transactions?company_ref_id=1&user_ref_id=101", headers=h2a)).json()["count"] == 0
            assert (await client.get(f"/api/v1/bbps/utility/transactions/{order_ids[0]}", headers=h1b)).status_code == 404
            assert (await client.get(f"/api/v1/bbps/utility/transactions/{order_ids[0]}", headers=h2a)).status_code == 404
            assert (await client.post(f"/api/v1/bbps/utility/status/{order_ids[0]}", headers=h2a)).status_code in (403, 404)

            # Untrusted identity fields inside fetch inputs must be ignored & stripped
            sec_f = await client.post(
                "/api/v1/bbps/utility/fetch-bill",
                headers=h1a,
                json={
                    "category_code": "ELECTRICITY",
                    "biller_id": "38",
                    "inputs": {
                        "consumerNo": "ELEC10099",
                        "consumerMobileNo": "9888811101",
                        "company_ref_id": 2,
                        "user_ref_id": 201,
                    },
                },
            )
            assert sec_f.status_code == 200
            sec_oid = sec_f.json()["bill"]["order_id"]
            # Must still belong strictly to Company 1 / Retailer 101, invisible to Company 2
            assert (await client.get(f"/api/v1/bbps/utility/transactions/{sec_oid}", headers=h2a)).status_code == 404
            assert (await client.post("/api/v1/bbps/utility/pay", headers=h2a, json={"order_id": sec_oid, "idempotency_key": f"sec-{sec_oid}"})).status_code in (403, 404)

            # Detail & Exports
            det = await client.get(f"/api/v1/bbps/utility/transactions/{order_ids[0]}", headers=h1a)
            assert det.status_code == 200
            assert len(det.json()["transaction"]["fetch_history"]) == 1
            assert len(det.json()["transaction"]["payment_history"]) == 1

            csv_res = await client.get("/api/v1/bbps/utility/reports/export?fmt=csv", headers=h1a)
            assert csv_res.status_code == 200
            assert "Transaction ID" in csv_res.text

            xlsx_res = await client.get("/api/v1/bbps/utility/reports/export?fmt=xlsx", headers=h1a)
            assert xlsx_res.status_code == 200
            assert xlsx_res.content[:2] == b"PK"


@pytest.mark.asyncio
async def test_utility_pay_mpin_verification_no_leak_timeout_and_isolation(utility_db):
    session_maker = utility_db["session_maker"]
    provider_calls: List[tuple] = []

    async with session_maker() as db:
        r1a_obj = (await db.execute(select(RetailerModel).where(RetailerModel.public_id == utility_db["r1a"]))).scalars().first()
        r1a_obj.mpin_hash = hash_password("1212")
        db.add(
            CustomerPinModel(
                customer_id=r1a_obj.public_id,
                hashed_pin=r1a_obj.mpin_hash,
                pin_length=4,
                is_locked=False,
                failed_attempts=0,
                last_changed_at=r1a_obj.created_date,
                tenant_id=r1a_obj.tenant_id,
            )
        )
        await db.commit()

    async def fake_wallet_update(db: AsyncSession, dto):
        ret = (
            await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == uuid.UUID(str(dto.user_id))))
        ).scalars().first()
        bal_before = float(ret.wallet_balance)
        amt = float(dto.amount)
        ret.wallet_balance = bal_before - amt if dto.entry_type == "DEBIT" else bal_before + amt
        return WalletAdjustmentResult(
            success=True,
            txn_id=f"WTXN-{uuid.uuid4().hex[:8].upper()}",
            entry_type=dto.entry_type,
            amount=amt,
            payout_amount=float(dto.payout_amount or amt),
            charge_amount=float(dto.charge_amount or 0),
            gst_amount=float(dto.gst_amount or 0),
            balance_before=bal_before,
            balance_after=float(ret.wallet_balance),
            status="SUCCESS",
            service_name=dto.service_name or "BBPS",
            wallet_type="MAIN",
            user_ref_id=dto.user_ref_id,
            user_type_ref_id=dto.user_type_ref_id,
            user_code=dto.retailer_code,
            user_name=dto.actor_name,
            narration=dto.narration,
            timestamp="2026-12-15T00:00:00Z",
        )

    async def fake_earthlypath_post(creds, endpoint: str, payload: Dict[str, Any]):
        provider_calls.append((endpoint, dict(payload)))
        cno = str(payload.get("consumerNo") or "")
        if endpoint == "/BbpsBillFetch":
            return {
                "statusCode": "1",
                "status": "TXN",
                "statusMsg": "Bill Fetched Successfully..!",
                "dataContent": {
                    "billValidationId": f"VAL-{cno}",
                    "consumerNo": cno,
                    "consumerName": "MPIN Test User",
                    "billDate": "01-Dec-2026",
                    "dueDate": "20-Dec-2026",
                    "billAmount": "500.00",
                    "billNumber": "BN-MPIN1",
                },
            }
        if endpoint == "/BbpsBillPayment":
            if cno == "PAYTMO999":
                raise httpx.ReadTimeout("Simulated payment gateway timeout")
            return {
                "statusCode": "TXN",
                "status": "Success",
                "statusMsg": "Bill Paid Successfully..!",
                "dataContent": {"OrderId": payload.get("orderId"), "Status": "Success", "OperatorId": "OP-MPIN01"},
            }
        if endpoint == "/BbpsCheckStatus":
            oid = str(payload.get("OrderId") or "")
            return {
                "statusCode": "TXN",
                "status": "Success",
                "statusMsg": "Provider confirmed timed-out transaction",
                "dataContent": {"agentId": oid, "TransactionId": f"EPT-{oid[-6:]}", "OperatorId": "OP-SYNC01", "status": "Success", "Amount": 500},
            }
        raise AssertionError(f"Unexpected endpoint {endpoint}")

    with (
        patch("app.application.wallet_balance_service.WalletBalanceAdjustmentService.execute_wallet_balance_update", side_effect=fake_wallet_update),
        patch("app.application.earthlypath_recharge_client.EarthlyPathRechargeClient.post", side_effect=fake_earthlypath_post),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            h1a = {"Authorization": f"Bearer {utility_db['tok_r1a']}"}
            h1b = {"Authorization": f"Bearer {utility_db['tok_r1b']}"}
            h2a = {"Authorization": f"Bearer {utility_db['tok_r2a']}"}

            # 1. Fetch bill for MPIN-enabled retailer
            f1 = await client.post(
                "/api/v1/bbps/utility/fetch-bill",
                headers=h1a,
                json={"category_code": "ELECTRICITY", "biller_id": "38", "inputs": {"consumerNo": "ELEC5555", "consumerMobileNo": "9888811101"}},
            )
            assert f1.status_code == 200
            oid1 = f1.json()["bill"]["order_id"]

            # 2. Wrong MPIN -> exact HTTP 400 (not 422), zero provider pay calls, zero wallet debit
            calls_before = len(provider_calls)
            bad_pin = await client.post(
                "/api/v1/bbps/utility/pay",
                headers=h1a,
                json={"order_id": oid1, "idempotency_key": f"badpin-{oid1}", "mpin": "0000"},
            )
            assert bad_pin.status_code == 400, bad_pin.text
            assert len(provider_calls) == calls_before
            async with session_maker() as db:
                w1 = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == utility_db["r1a"]))).scalars().first()
                assert float(w1.wallet_balance) == pytest.approx(25000.0)

            # 3. Valid 4-digit MPIN succeeds and NEVER leaks MPIN to external biller client
            ok_pin = await client.post(
                "/api/v1/bbps/utility/pay",
                headers=h1a,
                json={"order_id": oid1, "idempotency_key": f"okpin-{oid1}", "mpin": "1212"},
            )
            assert ok_pin.status_code == 200, ok_pin.text
            assert ok_pin.json()["transaction"]["bbps_status"] == "SUCCESS"
            ep_pay, sent_payload = provider_calls[-1]
            assert ep_pay == "/BbpsBillPayment"
            assert "mpin" not in sent_payload and "1212" not in str(sent_payload)

            # 4. Company / user isolation on paid/fetched orders
            assert (await client.post("/api/v1/bbps/utility/pay", headers=h1b, json={"order_id": oid1, "idempotency_key": f"iso1-{oid1}", "mpin": "1212"})).status_code in (403, 404)
            assert (await client.post("/api/v1/bbps/utility/pay", headers=h2a, json={"order_id": oid1, "idempotency_key": f"iso2-{oid1}", "mpin": "1212"})).status_code in (403, 404)
            assert (await client.post(f"/api/v1/bbps/utility/status/{oid1}", headers=h2a)).status_code in (403, 404)

            # 5. Provider timeout on pay -> PENDING without duplicate debit, resolved cleanly via /status
            f2 = await client.post(
                "/api/v1/bbps/utility/fetch-bill",
                headers=h1a,
                json={"category_code": "ELECTRICITY", "biller_id": "38", "inputs": {"consumerNo": "PAYTMO999", "consumerMobileNo": "9888811101"}},
            )
            assert f2.status_code == 200
            oid2 = f2.json()["bill"]["order_id"]

            tmo_pay = await client.post(
                "/api/v1/bbps/utility/pay",
                headers=h1a,
                json={"order_id": oid2, "idempotency_key": f"tmo-{oid2}", "mpin": "1212"},
            )
            assert tmo_pay.status_code == 200, tmo_pay.text
            assert tmo_pay.json()["transaction"]["bbps_status"] == "PENDING"

            # Verify via status check instead of re-debiting
            st_res = await client.post(f"/api/v1/bbps/utility/status/{oid2}", headers=h1a)
            assert st_res.status_code == 200
            assert st_res.json()["transaction"]["bbps_status"] == "SUCCESS"
            async with session_maker() as db:
                w1 = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == utility_db["r1a"]))).scalars().first()
                assert float(w1.wallet_balance) == pytest.approx(24000.0)


@pytest.mark.asyncio
async def test_utility_catalog_caching_isolation_payload_shaping_and_resilience(utility_db):
    """
    Verifies:
    1. Cold MISS -> Warm HIT cache lifecycle with slim directory, categories-only & single biller schema loading.
    2. Strict tenant/company & domain cache isolation (Company 1 cache never leaks to Company 2).
    3. Wallet balance is NEVER cached stale (realtime balance changes reflect immediately on HIT).
    4. Stale fallback serves read-only directory on upstream error while keeping write flows fail-closed.
    5. Cross-worker cache invalidation bumps version immediately.
    """
    from app.application.utility_bbps_service import UtilityBbpsService
    from app.core.redis_cache import CentralizedCacheManager
    from app.infrastructure.db.customer_models import CustomerServiceConfigurationModel
    from sqlalchemy import select as sa_select

    CentralizedCacheManager._local._data.clear()
    await UtilityBbpsService.invalidate_company_catalog_cache(1)
    await UtilityBbpsService.invalidate_company_catalog_cache(2)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h1a = {"Authorization": f"Bearer {utility_db['tok_r1a']}", "x-domain": "login.near4you.store"}
        h2a = {"Authorization": f"Bearer {utility_db['tok_r2a']}", "x-domain": "login.smspay.store"}

        # 1. Categories-only lightweight call (cold MISS -> warm HIT)
        c1 = await client.get(
            "/api/v1/bbps/utility/catalog?include_billers=false&include_schemas=false&include_wallet=false&include_mpin=false",
            headers=h1a,
        )
        assert c1.status_code == 200
        d1 = c1.json()
        assert d1["cache_status"] == "MISS"
        assert d1["billers"] == []
        assert d1["wallet_balance"] is None
        assert len(d1["categories"]) == 7

        c2 = await client.get(
            "/api/v1/bbps/utility/catalog?include_billers=false&include_schemas=false&include_wallet=false&include_mpin=false",
            headers=h1a,
        )
        assert c2.status_code == 200
        assert c2.json()["cache_status"].startswith("HIT_")

        # 2. Slim directory payload omits bulky fields[] while full single-biller fetch hydrates fields[]
        slim = await client.get(
            "/api/v1/bbps/utility/catalog?include_billers=true&include_schemas=false&include_wallet=false&include_mpin=false",
            headers=h1a,
        )
        assert slim.status_code == 200
        slim_data = slim.json()
        assert slim_data["schemas_included"] is False
        assert len(slim_data["billers"]) >= 180
        first_b = slim_data["billers"][0]
        assert first_b["input_schema"]["fields"] == []
        assert first_b["input_schema"].get("fields_deferred") is True

        # 3. Pagination + Search
        paged = await client.get(
            f"/api/v1/bbps/utility/catalog?category_code={first_b['category_code']}&include_schemas=false&include_wallet=false&search={first_b['biller_id']}&page=1&page_size=5",
            headers=h1a,
        )
        assert paged.status_code == 200
        p_data = paged.json()
        assert p_data["total_billers"] >= 1
        assert len(p_data["billers"]) <= 5

        # 4. On-demand single biller schema fetch
        detail = await client.get(
            f"/api/v1/bbps/utility/catalog?category_code={first_b['category_code']}&biller_id={first_b['biller_id']}&include_schemas=true&include_wallet=false&include_mpin=true",
            headers=h1a,
        )
        assert detail.status_code == 200
        det_data = detail.json()
        assert det_data["schemas_included"] is True
        assert len(det_data["billers"]) == 1
        assert len(det_data["billers"][0]["input_schema"]["fields"]) >= 1

        # 5. Company 2 (SMSPAY) isolation: cache is isolated and disabling Co 2 BBPS blocks only Co 2
        c_co2 = await client.get(
            "/api/v1/bbps/utility/catalog?include_schemas=false&include_wallet=false&include_mpin=false",
            headers=h2a,
        )
        assert c_co2.status_code == 200
        d_co2 = c_co2.json()
        assert d_co2["company_ref_id"] == 2
        assert d_co2["cache_status"] == "MISS"

        async with utility_db["session_maker"]() as sess:
            sess.add(
                CustomerServiceConfigurationModel(
                    public_id=uuid.uuid4(),
                    tenant_id=uuid.UUID("fa480c2d-2725-43bd-a7ba-6fc60a89a1cb"),
                    company_ref_id=2,
                    service_code="BBPS",
                    service_name="Utility Bill Payments",
                    is_enabled=False,
                    config_status="DISABLED",
                    is_deleted=False,
                )
            )
            await sess.commit()
        await UtilityBbpsService.invalidate_company_catalog_cache(2)
        c_co2_dis = await client.get("/api/v1/bbps/utility/catalog", headers=h2a)
        assert c_co2_dis.status_code == 403
        # Company 1 cache remains unaffected & accessible
        c_co1_ok = await client.get(
            "/api/v1/bbps/utility/catalog?include_schemas=false&include_wallet=false&include_mpin=false",
            headers=h1a,
        )
        assert c_co1_ok.status_code == 200

        # 6. Wallet balance MUST ALWAYS reflect live DB (never cached stale on directory HIT)
        live1 = await client.get("/api/v1/bbps/utility/catalog?category_code=ELECTRICITY", headers=h1a)
        assert live1.status_code == 200
        bal_before = float(live1.json()["wallet_balance"])
        async with utility_db["session_maker"]() as sess:
            w = (
                await sess.execute(
                    sa_select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == utility_db["r1a"])
                )
            ).scalars().first()
            w.wallet_balance = float(w.wallet_balance) + 777.0
            await sess.commit()
        live2 = await client.get("/api/v1/bbps/utility/catalog?category_code=ELECTRICITY", headers=h1a)
        assert live2.status_code == 200
        assert live2.json()["cache_status"].startswith("HIT_")
        assert float(live2.json()["wallet_balance"]) == pytest.approx(bal_before + 777.0)

        # 7. Stale cache resilience when force_refresh fails upstream/DB
        with patch.object(UtilityBbpsService, "ensure_company_utility_ready", side_effect=RuntimeError("Transient DB blip")):
            stale_res = await client.get(
                "/api/v1/bbps/utility/catalog?include_billers=true&include_schemas=false&include_wallet=false&include_mpin=false&force_refresh=true",
                headers=h1a,
            )
        assert stale_res.status_code == 200
        assert stale_res.json()["stale"] is True
        assert stale_res.json()["cache_status"] == "STALE_CACHE"

        # 8. Cache invalidation triggers fresh MISS
        await UtilityBbpsService.invalidate_company_catalog_cache(1)
        after_inv = await client.get(
            "/api/v1/bbps/utility/catalog?include_billers=false&include_schemas=false&include_wallet=false&include_mpin=false",
            headers=h1a,
        )
        assert after_inv.status_code == 200
        assert after_inv.json()["cache_status"] == "MISS"

        telem = UtilityBbpsService.get_telemetry()
        assert telem["catalog_requests"] >= 7
        assert telem["catalog_stale_serves"] >= 1


class _SharedFakeRedis:
    """In-memory async Redis double shared across simulated independent worker processes."""

    def __init__(self, fail: bool = False):
        self.store: dict[str, str] = {}
        self.published: list[tuple[str, str]] = []
        self.fail = fail

    async def get(self, key: str):
        if self.fail:
            raise ConnectionError("Simulated Redis outage")
        return self.store.get(key)

    async def setex(self, key: str, ttl: int, val: str):
        if self.fail:
            raise ConnectionError("Simulated Redis outage")
        self.store[key] = val

    async def delete(self, key: str):
        if self.fail:
            raise ConnectionError("Simulated Redis outage")
        self.store.pop(key, None)

    async def publish(self, channel: str, msg: str):
        if self.fail:
            return 0
        self.published.append((channel, msg))
        return 1

    async def ping(self):
        if self.fail:
            raise ConnectionError("Simulated Redis outage")
        return True


@pytest.mark.asyncio
async def test_server_only_l1_redis_multiworker_auth_revocation_and_failover(utility_db):
    """
    Covers Section 8 requirements:
    - Strict L1 -> Redis -> PostgreSQL lookup order across multiple simulated workers
    - Bounded & thread-safe Worker L1 cache eviction
    - Multi-worker cross-invalidation (version bump + Pub/Sub purge events)
    - Company + Domain + User-Type cache key isolation
    - Revoked JWT session rejection & disabled-user auth invalidation
    - Graceful fallback to PostgreSQL/L1 when Redis fails
    """
    from app.application.utility_bbps_service import UtilityBbpsService
    from app.core.redis_cache import CentralizedCacheManager, _LocalTTLCache
    from app.core.security import create_access_token, decode_access_token
    from app.infrastructure.db.models import UserSessionModel
    from sqlalchemy import select as sa_select

    fake_redis = _SharedFakeRedis()
    orig_client = CentralizedCacheManager._client
    orig_local = CentralizedCacheManager._local
    orig_circuit = CentralizedCacheManager._circuit_open_until

    CentralizedCacheManager._local = _LocalTTLCache(max_items=500)
    CentralizedCacheManager._circuit_open_until = 0.0

    try:
        with patch.object(CentralizedCacheManager, "_get_redis", return_value=fake_redis):
            # Clean slate
            await UtilityBbpsService.invalidate_company_catalog_cache(1)
            CentralizedCacheManager._local.clear()

            # 1. Verify scoped_key encodes Company + Domain + User Type + Version cleanly
            k_ut2 = CentralizedCacheManager.scoped_key(
                1, "bbps_catalog", "v1:cats_only", user_type_ref_id=2, domain_scope="login.near4you.store"
            )
            k_ut1 = CentralizedCacheManager.scoped_key(
                1, "bbps_catalog", "v1:cats_only", user_type_ref_id=1, domain_scope="login.near4you.store"
            )
            k_dom2 = CentralizedCacheManager.scoped_key(
                1, "bbps_catalog", "v1:cats_only", user_type_ref_id=2, domain_scope="alt.near4you.store"
            )
            assert k_ut2 != k_ut1
            assert k_ut2 != k_dom2
            assert k_ut2 == "cmp:1:dom:login.near4you.store:ut:2:bbps_catalog:v1:cats_only"

            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                h1 = {"Authorization": f"Bearer {utility_db['tok_r1a']}", "x-domain": "login.near4you.store"}

                # Worker 1 Cold Request -> MISS (populates BOTH Worker 1 L1 and Shared Redis)
                r1 = await client.get(
                    "/api/v1/bbps/utility/catalog?include_billers=false&include_schemas=false&include_wallet=false&include_mpin=false",
                    headers=h1,
                )
                assert r1.status_code == 200
                assert r1.json()["cache_status"] == "MISS"
                assert any("cats_only" in k for k in fake_redis.store.keys())

                # Worker 1 Warm Request -> HIT_MEMORY (L1 checked BEFORE Redis)
                stats_before_l1 = CentralizedCacheManager.stats()
                r2 = await client.get(
                    "/api/v1/bbps/utility/catalog?include_billers=false&include_schemas=false&include_wallet=false&include_mpin=false",
                    headers=h1,
                )
                assert r2.status_code == 200
                assert r2.json()["cache_status"] == "HIT_MEMORY"
                stats_after_l1 = CentralizedCacheManager.stats()
                assert stats_after_l1["local_hits"] == stats_before_l1["local_hits"] + 1
                assert stats_after_l1["redis_hits"] == stats_before_l1["redis_hits"]

                # Simulate Worker 2 (fresh empty L1 RAM, shared Redis intact) -> HIT_REDIS, populates Worker 2 L1
                CentralizedCacheManager._local = _LocalTTLCache(max_items=500)
                r3 = await client.get(
                    "/api/v1/bbps/utility/catalog?include_billers=false&include_schemas=false&include_wallet=false&include_mpin=false",
                    headers=h1,
                )
                assert r3.status_code == 200
                assert r3.json()["cache_status"] == "HIT_REDIS"
                assert r3.json()["db_ms"] == 0.0

                # Worker 2 next request -> HIT_MEMORY
                r4 = await client.get(
                    "/api/v1/bbps/utility/catalog?include_billers=false&include_schemas=false&include_wallet=false&include_mpin=false",
                    headers=h1,
                )
                assert r4.status_code == 200
                assert r4.json()["cache_status"] == "HIT_MEMORY"

                # Cross-worker invalidation: Worker 1 bumps version -> Worker 2 L1 cache sees new version & misses stale L1
                await UtilityBbpsService.invalidate_company_catalog_cache(1)
                assert len(fake_redis.published) >= 1
                # Even if Worker 2 hasn't processed Pub/Sub yet, version monotonic lookup ensures no stale L1 read
                r5 = await client.get(
                    "/api/v1/bbps/utility/catalog?include_billers=false&include_schemas=false&include_wallet=false&include_mpin=false",
                    headers=h1,
                )
                assert r5.status_code == 200
                assert r5.json()["cache_status"] == "MISS"

                # Bounded L1 eviction safety under capacity cap
                small_l1 = _LocalTTLCache(max_items=100)
                for idx in range(150):
                    small_l1.set(f"k:{idx}", idx, ttl_sec=60)
                assert small_l1.size() <= 100
                assert small_l1.evictions() >= 50

                # Pub/Sub apply_invalidation_event purges Worker 2 L1 entries cleanly
                CentralizedCacheManager._local.set("cmp:1:dom:login.near4you.store:testkey", {"ok": True}, ttl_sec=60)
                assert CentralizedCacheManager._local.get("cmp:1:dom:login.near4you.store:testkey") == {"ok": True}
                removed = CentralizedCacheManager.apply_invalidation_event({"prefix": "cmp:1:"})
                assert removed >= 1
                assert CentralizedCacheManager._local.get("cmp:1:dom:login.near4you.store:testkey") is None

                # Role & domain invalidation bumps versions cleanly
                v_role_before = await CentralizedCacheManager.get_namespace_version(0, "role_perm")
                await CentralizedCacheManager.invalidate_roles_and_permissions(1)
                v_role_after = await CentralizedCacheManager.get_namespace_version(0, "role_perm")
                assert v_role_after == v_role_before + 1

                v_dom_before = await CentralizedCacheManager.get_namespace_version(0, "domain_cfg")
                await CentralizedCacheManager.invalidate_domain("login.near4you.store", company_ref_id=1)
                v_dom_after = await CentralizedCacheManager.get_namespace_version(0, "domain_cfg", scope="login.near4you.store")
                assert v_dom_after >= 2

                # Revoked session JWT is rejected immediately (401)
                tok_revoked = create_access_token(
                    subject=str(utility_db["r1a"]),
                    tenant_id="fa480c2d-2725-43bd-a7ba-6fc60a89a1cb",
                    company_id=str(uuid.uuid4()),
                    roles=["RETAILER"],
                    company_ref_id=1,
                    tenant_ref_id=1,
                    user_type="RETAILER",
                    user_type_ref_id=2,
                    user_ref_id=101,
                    retailer_ref_id=101,
                    retailer_code="N4Y-101",
                    email="r1a@near4you.store",
                )
                rev_jti = str(decode_access_token(tok_revoked)["jti"])
                await CentralizedCacheManager.mark_session_revoked(1, rev_jti)
                rev_resp = await client.get(
                    "/api/v1/bbps/utility/catalog",
                    headers={"Authorization": f"Bearer {tok_revoked}", "x-domain": "login.near4you.store"},
                )
                assert rev_resp.status_code == 401

                # Redis failure failover: outage degrades safely to PostgreSQL without raising 500
                fake_redis.fail = True
                CentralizedCacheManager._local.clear()
                failover_resp = await client.get(
                    "/api/v1/bbps/utility/catalog?category_code=ELECTRICITY",
                    headers=h1,
                )
                assert failover_resp.status_code == 200
                assert failover_resp.json()["cache_status"] == "MISS"
                assert float(failover_resp.json()["wallet_balance"]) >= 0.0
    finally:
        CentralizedCacheManager._client = orig_client
        CentralizedCacheManager._local = orig_local
        CentralizedCacheManager._circuit_open_until = orig_circuit


@pytest.mark.asyncio
async def test_utility_report_retailer_and_admin_filters_pagination_isolation_and_export(utility_db):
    """
    Verifies Retailer & Admin Utility / BBPS Transaction Reports:
    - Persisted records across SUCCESS, PENDING, FAILED, REVERSED states
    - Server-side pagination, sorting, date bounds, and all report filters
    - Strict Retailer user_ref_id isolation (no cross-retailer or admin escalation)
    - Strict Admin company & domain isolation (Company 1 Admin blocked from Co 2, Super Admin domain filter scopes retailers & rows)
    - CSV and Excel (.xlsx) exports respect active filters and tenant scope
    """
    from app.core.security import create_access_token
    from app.infrastructure.db.bbps_models import (
        BbpsBillerMasterModel,
        BbpsCategoryModel,
        BbpsServiceModel,
        BbpsTransactionModel,
    )
    from app.infrastructure.db.models import AdminUserModel, CompanyConfigurationModel
    from datetime import datetime, timezone

    sm = utility_db["session_maker"]
    t1 = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    t2 = uuid.UUID("fa480c2d-2725-43bd-a7ba-6fc60a89a1cb")
    c1 = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    c2 = uuid.UUID("c2222222-2222-2222-2222-222222222222")
    adm_c1 = uuid.uuid4()
    adm_sa = uuid.uuid4()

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
        bil1 = BbpsBillerMasterModel(
            company_ref_id=1,
            vendor_ref_id=1,
            category_ref_id=cat.bbps_categories_ref_id,
            service_ref_id=svc.bbps_services_ref_id,
            biller_id="38",
            biller_name="TNEB Electricity",
            is_active=True,
        )
        bil2 = BbpsBillerMasterModel(
            company_ref_id=1,
            vendor_ref_id=1,
            category_ref_id=cat.bbps_categories_ref_id,
            service_ref_id=svc.bbps_services_ref_id,
            biller_id="2",
            biller_name="BESCOM Electricity",
            is_active=True,
        )
        db.add_all([bil1, bil2])
        await db.flush()

        db.add_all([
            CompanyConfigurationModel(
                public_id=uuid.uuid4(),
                tenant_id=t1,
                company_id=c1,
                config_key="domains",
                config_value=["login.near4you.store", "portal.near4you.store"],
                category="SYSTEM",
                is_active=True,
                is_deleted=False,
            ),
            CompanyConfigurationModel(
                public_id=uuid.uuid4(),
                tenant_id=t2,
                company_id=c2,
                config_key="domains",
                config_value=["login.smspay.store"],
                category="SYSTEM",
                is_active=True,
                is_deleted=False,
            ),
            AdminUserModel(
                public_id=adm_c1,
                tenant_id=t1,
                company_ref_id=1,
                tenant_ref_id=1,
                admin_user_ref_id=1001,
                email="admin1@near4you.store",
                username="admin1",
                hashed_password="x",
                full_name="Company 1 Admin",
                user_type="ADMIN",
                status="ACTIVE",
                is_deleted=False,
            ),
            AdminUserModel(
                public_id=adm_sa,
                tenant_id=t1,
                company_ref_id=1,
                tenant_ref_id=1,
                admin_user_ref_id=1002,
                email="super@near4you.store",
                username="superadmin",
                hashed_password="x",
                full_name="Super Admin",
                user_type="SUPER_ADMIN",
                status="ACTIVE",
                is_deleted=False,
            ),
        ])

        now_utc = datetime.now(timezone.utc)
        txns = [
            BbpsTransactionModel(
                order_id="UTL-R1A-SUCC",
                tenant_id=t1,
                company_ref_id=1,
                user_ref_id=101,
                user_type_ref_id=2,
                vendor_ref_id=1,
                category_ref_id=cat.bbps_categories_ref_id,
                service_ref_id=svc.bbps_services_ref_id,
                biller_ref_id=bil1.bbps_biller_master_ref_id,
                user_uuid=utility_db["r1a"],
                user_code="N4Y-101",
                user_name="Alpha Utilities",
                vendor_code="EARTHLYPATH",
                category_name="Electricity",
                service_name="Electricity Bill Payment",
                biller_id="38",
                biller_name="TNEB Electricity",
                masked_identifier="0492XXXX890",
                masked_mobile="XXXXXX1101",
                customer_name="KARTHIK R",
                fetch_ref_id="VAL-101",
                bill_number="BILL-101",
                bill_date="2026-12-10",
                due_date="2026-12-25",
                bill_amount=500.0,
                service_charge=10.0,
                gst_amount=1.8,
                total_debit=511.8,
                wallet_debit_txn_id="WLT-101",
                wallet_debit_status="SUCCESS",
                reversal_status="NONE",
                bbps_operator_id="OP-SUCC-101",
                bbps_status="SUCCESS",
                status_message="Paid cleanly",
                created_at=now_utc,
            ),
            BbpsTransactionModel(
                order_id="UTL-R1A-PEND",
                tenant_id=t1,
                company_ref_id=1,
                user_ref_id=101,
                user_type_ref_id=2,
                vendor_ref_id=1,
                category_ref_id=cat.bbps_categories_ref_id,
                service_ref_id=svc.bbps_services_ref_id,
                biller_ref_id=bil2.bbps_biller_master_ref_id,
                user_uuid=utility_db["r1a"],
                user_code="N4Y-101",
                user_name="Alpha Utilities",
                vendor_code="EARTHLYPATH",
                category_name="Electricity",
                service_name="Electricity Bill Payment",
                biller_id="2",
                biller_name="BESCOM Electricity",
                masked_identifier="8812XXXX334",
                masked_mobile="XXXXXX1101",
                customer_name="MEERA S",
                fetch_ref_id="VAL-102",
                bill_number="BILL-102",
                bill_amount=300.0,
                service_charge=5.0,
                gst_amount=0.9,
                total_debit=305.9,
                wallet_debit_txn_id="WLT-102",
                wallet_debit_status="SUCCESS",
                reversal_status="NONE",
                bbps_status="PENDING",
                status_message="Pending verification",
                created_at=now_utc,
            ),
            BbpsTransactionModel(
                order_id="UTL-R1A-FAIL",
                tenant_id=t1,
                company_ref_id=1,
                user_ref_id=101,
                user_type_ref_id=2,
                vendor_ref_id=1,
                category_ref_id=cat.bbps_categories_ref_id,
                service_ref_id=svc.bbps_services_ref_id,
                biller_ref_id=bil1.bbps_biller_master_ref_id,
                user_uuid=utility_db["r1a"],
                user_code="N4Y-101",
                user_name="Alpha Utilities",
                vendor_code="EARTHLYPATH",
                category_name="Electricity",
                service_name="Electricity Bill Payment",
                biller_id="38",
                biller_name="TNEB Electricity",
                masked_identifier="0492XXXX999",
                masked_mobile="XXXXXX1101",
                fetch_ref_id="VAL-103",
                bill_number="BILL-103",
                bill_amount=200.0,
                service_charge=0.0,
                gst_amount=0.0,
                total_debit=200.0,
                wallet_debit_status="FAILED",
                reversal_status="NONE",
                bbps_status="FAILED",
                status_message="Operator declined",
                created_at=now_utc,
            ),
            BbpsTransactionModel(
                order_id="UTL-R1A-REV",
                tenant_id=t1,
                company_ref_id=1,
                user_ref_id=101,
                user_type_ref_id=2,
                vendor_ref_id=1,
                category_ref_id=cat.bbps_categories_ref_id,
                service_ref_id=svc.bbps_services_ref_id,
                biller_ref_id=bil1.bbps_biller_master_ref_id,
                user_uuid=utility_db["r1a"],
                user_code="N4Y-101",
                user_name="Alpha Utilities",
                vendor_code="EARTHLYPATH",
                category_name="Electricity",
                service_name="Electricity Bill Payment",
                biller_id="38",
                biller_name="TNEB Electricity",
                masked_identifier="0492XXXX777",
                masked_mobile="XXXXXX1101",
                fetch_ref_id="VAL-104",
                bill_number="BILL-104",
                bill_amount=400.0,
                service_charge=0.0,
                gst_amount=0.0,
                total_debit=400.0,
                wallet_debit_txn_id="WLT-104",
                wallet_debit_status="SUCCESS",
                reversal_txn_id="REV-104",
                reversal_status="REVERSED",
                reversal_amount=400.0,
                bbps_status="FAILED",
                status_message="Auto reversed",
                created_at=now_utc,
            ),
            BbpsTransactionModel(
                order_id="UTL-R1B-SUCC",
                tenant_id=t1,
                company_ref_id=1,
                user_ref_id=102,
                user_type_ref_id=2,
                vendor_ref_id=1,
                category_ref_id=cat.bbps_categories_ref_id,
                service_ref_id=svc.bbps_services_ref_id,
                biller_ref_id=bil1.bbps_biller_master_ref_id,
                user_uuid=utility_db["r1b"],
                user_code="N4Y-102",
                user_name="Beta Store",
                vendor_code="EARTHLYPATH",
                category_name="Electricity",
                service_name="Electricity Bill Payment",
                biller_id="38",
                biller_name="TNEB Electricity",
                masked_identifier="1122XXXX334",
                masked_mobile="XXXXXX1102",
                fetch_ref_id="VAL-105",
                bill_number="BILL-105",
                bill_amount=900.0,
                service_charge=15.0,
                gst_amount=2.7,
                total_debit=917.7,
                wallet_debit_txn_id="WLT-105",
                wallet_debit_status="SUCCESS",
                reversal_status="NONE",
                bbps_operator_id="OP-SUCC-105",
                bbps_status="SUCCESS",
                created_at=now_utc,
            ),
            BbpsTransactionModel(
                order_id="UTL-R2A-CO2",
                tenant_id=t2,
                company_ref_id=2,
                user_ref_id=201,
                user_type_ref_id=2,
                vendor_ref_id=2,
                category_ref_id=cat.bbps_categories_ref_id,
                service_ref_id=svc.bbps_services_ref_id,
                biller_ref_id=bil1.bbps_biller_master_ref_id,
                user_uuid=utility_db["r2a"],
                user_code="SMS-201",
                user_name="SMSPay Outlet",
                vendor_code="EARTHLYPATH",
                category_name="Electricity",
                service_name="Electricity Bill Payment",
                biller_id="38",
                biller_name="TNEB Electricity",
                masked_identifier="9988XXXX111",
                masked_mobile="XXXXXX2201",
                fetch_ref_id="VAL-201",
                bill_number="BILL-201",
                bill_amount=1200.0,
                service_charge=0.0,
                gst_amount=0.0,
                total_debit=1200.0,
                wallet_debit_txn_id="WLT-201",
                wallet_debit_status="SUCCESS",
                reversal_status="NONE",
                bbps_operator_id="OP-SUCC-201",
                bbps_status="SUCCESS",
                created_at=now_utc,
            ),
        ]
        db.add_all(txns)
        await db.commit()

    tok_admin_c1 = create_access_token(
        subject=str(adm_c1),
        tenant_id=str(t1),
        company_id=str(c1),
        roles=["ADMIN"],
        company_ref_id=1,
        tenant_ref_id=1,
        user_type="ADMIN",
        user_type_ref_id=1,
        user_ref_id=1001,
        email="admin1@near4you.store",
    )
    tok_super = create_access_token(
        subject=str(adm_sa),
        tenant_id=str(t1),
        company_id=str(c1),
        roles=["SUPER_ADMIN"],
        company_ref_id=1,
        tenant_ref_id=1,
        user_type="SUPER_ADMIN",
        user_type_ref_id=1,
        user_ref_id=1002,
        email="super@near4you.store",
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        h_r1a = {"Authorization": f"Bearer {utility_db['tok_r1a']}", "x-domain": "login.near4you.store"}
        h_adm1 = {"Authorization": f"Bearer {tok_admin_c1}", "x-domain": "login.near4you.store"}
        h_sa = {"Authorization": f"Bearer {tok_super}", "x-domain": "login.near4you.store"}

        # 1. Retailer isolation & summary totals: Retailer 101 sees ONLY their 4 records even when tampering params
        ret_p1 = await client.get(
            "/api/v1/bbps/utility/transactions?portal=admin&cmp_ref_id=2&retailer_ref_id=102&page=1&limit=2&sort_by=bill_amount&sort_dir=asc",
            headers=h_r1a,
        )
        assert ret_p1.status_code == 200
        d_p1 = ret_p1.json()
        assert d_p1["pagination"]["total_records"] == 4
        assert d_p1["pagination"]["total_pages"] == 2
        assert len(d_p1["items"]) == 2
        assert all(it["user_ref_id"] == 101 and it["company_ref_id"] == 1 for it in d_p1["items"])
        assert d_p1["summary"]["successful"] == 1
        assert d_p1["summary"]["pending"] == 1
        assert d_p1["summary"]["failed"] == 1
        assert d_p1["summary"]["reversed"] == 1
        # Active financial sums (SUCCESS 500+10+1.8=511.8 + PENDING 300+5+0.9=305.9)
        assert d_p1["summary"]["total_bill_amount"] == pytest.approx(800.0)
        assert d_p1["summary"]["total_convenience_fee"] == pytest.approx(15.0)
        assert d_p1["summary"]["total_gst"] == pytest.approx(2.7)
        assert d_p1["summary"]["total_wallet_debit"] == pytest.approx(817.7)

        # Page 2 returns remaining 2 records
        ret_p2 = await client.get(
            "/api/v1/bbps/utility/transactions?portal=retailer&page=2&limit=2&sort_by=bill_amount&sort_dir=asc",
            headers=h_r1a,
        )
        assert ret_p2.status_code == 200
        assert len(ret_p2.json()["items"]) == 2
        assert {it["order_id"] for it in ret_p1.json()["items"] + ret_p2.json()["items"]} == {
            "UTL-R1A-SUCC",
            "UTL-R1A-PEND",
            "UTL-R1A-FAIL",
            "UTL-R1A-REV",
        }

        # Filter by biller_id, bill_number, customer_ref, provider_ref, status
        f_bill = await client.get(
            "/api/v1/bbps/utility/transactions?portal=retailer&biller_id=2&bill_number=BILL-102&customer_ref=8812&status=PENDING",
            headers=h_r1a,
        )
        assert f_bill.status_code == 200
        assert [i["order_id"] for i in f_bill.json()["items"]] == ["UTL-R1A-PEND"]

        # 2. Company 1 Admin sees Co 1 (101 + 102 = 5 txns), CANNOT see Co 2 or tamper cmp_ref_id=2
        adm_co1 = await client.get("/api/v1/bbps/utility/transactions?portal=admin", headers=h_adm1)
        assert adm_co1.status_code == 200
        adm_data = adm_co1.json()
        assert adm_data["pagination"]["total_records"] == 5
        assert {i["company_ref_id"] for i in adm_data["items"]} == {1}
        assert {c["value"] for c in adm_data["filter_options"]["companies"]} == {"1"}
        assert {d["value"] for d in adm_data["filter_options"]["domains"]} == {"login.near4you.store", "portal.near4you.store"}
        assert {r["value"] for r in adm_data["filter_options"]["retailers"]} == {"101", "102"}

        forb_co2 = await client.get("/api/v1/bbps/utility/transactions?portal=admin&cmp_ref_id=2", headers=h_adm1)
        assert forb_co2.status_code == 403
        forb_all = await client.get("/api/v1/bbps/utility/transactions?portal=admin&all_companies=true", headers=h_adm1)
        assert forb_all.status_code == 403

        # 3. Super Admin domain filter isolates SMSPay domain & retailers cleanly
        sa_dom = await client.get(
            "/api/v1/bbps/utility/transactions?portal=admin&all_companies=true&domain=login.smspay.store&provider_ref=OP-SUCC-201",
            headers=h_sa,
        )
        assert sa_dom.status_code == 200
        sa_d = sa_dom.json()
        assert sa_d["pagination"]["total_records"] == 1
        assert sa_d["items"][0]["order_id"] == "UTL-R2A-CO2"
        assert sa_d["items"][0]["domain_name"] == "login.smspay.store"
        assert {r["value"] for r in sa_d["filter_options"]["retailers"]} == {"201"}

        # 4. CSV & Excel (.xlsx) exports respect filters and isolation
        exp_csv = await client.get(
            "/api/v1/bbps/utility/reports/export?fmt=csv&portal=retailer&status=SUCCESS",
            headers=h_r1a,
        )
        assert exp_csv.status_code == 200
        csv_txt = exp_csv.content.decode("utf-8-sig")
        assert "UTL-R1A-SUCC" in csv_txt
        assert "UTL-R1B-SUCC" not in csv_txt
        assert "UTL-R2A-CO2" not in csv_txt

        exp_xlsx = await client.get(
            "/api/v1/bbps/utility/reports/export?fmt=xlsx&portal=admin",
            headers=h_adm1,
        )
        assert exp_xlsx.status_code == 200
        assert "spreadsheetml" in exp_xlsx.headers.get("content-type", "")
        assert len(exp_xlsx.content) > 500
