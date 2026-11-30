import uuid
from unittest.mock import AsyncMock

import pytest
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


from app.application.bbps_cc_service import BbpsCcService
from app.application.wallet_balance_service import WalletAdjustmentResult, WalletBalanceAdjustmentService
from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.infrastructure.db.bbps_cc_models import (
    BbpsCcBillerCacheModel,
    BbpsCcServiceConfigModel,
    BbpsCcTransactionModel,
    BbpsVendorConfigModel,
)
from app.infrastructure.db.models import (
    AdminUserModel,
    CompanyModel,
    RetailerModel,
    RetailerWalletModel,
    RoleModel,
    UserRoleModel,
    UserSessionModel,
    UserTypeModel,
)
from app.main import app


@pytest.fixture
async def bbps_cc_db(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    tables = [
        CompanyModel.__table__,
        UserTypeModel.__table__,
        RoleModel.__table__,
        UserRoleModel.__table__,
        UserSessionModel.__table__,
        AdminUserModel.__table__,
        RetailerModel.__table__,
        RetailerWalletModel.__table__,
        BbpsVendorConfigModel.__table__,
        BbpsCcServiceConfigModel.__table__,
        BbpsCcBillerCacheModel.__table__,
        BbpsCcTransactionModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda sc: Base.metadata.create_all(sc, tables=tables))

    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as s:
        tid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
        s.add(UserTypeModel(user_type_ref_id=1, user_type_code="ADMIN", user_type_name="Admin", code="ADMIN", name="Admin"))
        s.add(UserTypeModel(user_type_ref_id=2, user_type_code="RETAILER", user_type_name="Retailer", code="RETAILER", name="Retailer"))

        c1_id = uuid.UUID("c1111111-1111-1111-1111-111111111111")
        c2_id = uuid.UUID("b1e02b56-7742-4549-a4ef-31f5378f00a8")
        s.add(CompanyModel(id=1, public_id=c1_id, company_ref_id=1, tenant_ref_id=1, tenant_id=tid, tenant_code="NEAR4YOU", company_code="NEAR4YOU", company_name="SATHUS TECHNOLOGY PRIVATE LIMITED", legal_name="SATHUS TECHNOLOGY PRIVATE LIMITED", display_name="Near4You", status="ACTIVE"))
        s.add(CompanyModel(id=2, public_id=c2_id, company_ref_id=2, tenant_ref_id=1, tenant_id=tid, tenant_code="SMSPAY", company_code="SMSPAY", company_name="INSPEL TECHNOLOGIES SOLUTIONS PVT", legal_name="INSPEL TECHNOLOGIES SOLUTIONS PVT", display_name="SMSPAY", status="ACTIVE"))

        adm1_id, adm2_id = uuid.uuid4(), uuid.uuid4()
        s.add(AdminUserModel(id=1, public_id=adm1_id, admin_user_ref_id=1, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, username="n4y_adm", email="admin@near4you.store", full_name="Near4You Admin", hashed_password="x", user_type="ADMIN", status="ACTIVE"))
        s.add(AdminUserModel(id=2, public_id=adm2_id, admin_user_ref_id=2, tenant_ref_id=1, tenant_id=tid, company_id=c2_id, company_ref_id=2, username="sms_adm", email="admin@smspay.in", full_name="SMSPAY Admin", hashed_password="x", user_type="ADMIN", status="ACTIVE"))

        r1_id, r2_id = uuid.uuid4(), uuid.uuid4()
        s.add(RetailerModel(id=101, public_id=r1_id, retailer_ref_id=101, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, retailer_code="N4Y-101", owner_name="N4Y Ret", store_name="N4Y Store", legal_name="N4Y Store", status="ACTIVE"))
        s.add(RetailerModel(id=201, public_id=r2_id, retailer_ref_id=201, tenant_ref_id=1, tenant_id=tid, company_id=c2_id, company_ref_id=2, retailer_code="SMS-201", owner_name="SMS Ret", store_name="SMS Store", legal_name="SMS Store", status="ACTIVE"))

        s.add(RetailerWalletModel(id=1, public_id=uuid.uuid4(), tenant_id=tid, company_id=c1_id, retailer_id=r1_id, user_ref_id=101, user_type_ref_id=2, wallet_balance=3000.0))
        await s.commit()

    # Mock WalletBalanceAdjustmentService.execute_wallet_balance_update atomically on SQLite
    seen_txns = set()

    async def mock_wallet_update(cls, db: AsyncSession, dto, actor_user=None):
        if dto.txn_id in seen_txns:
            return WalletAdjustmentResult(
                success=False, txn_id=dto.txn_id, entry_type=dto.entry_type, amount=dto.amount,
                payout_amount=dto.payout_amount or dto.amount, charge_amount=dto.charge_amount or 0.0,
                gst_amount=dto.gst_amount or 0.0, balance_before=0.0, balance_after=0.0,
                status="FAILED", error_message="Duplicate txn_id", service_name=dto.service_name or "",
                wallet_type="MAIN", user_ref_id=dto.user_ref_id, user_type_ref_id=2,
                user_code=dto.retailer_code, user_name="N4Y Store", narration=dto.narration, timestamp="2026-11-30T00:00:00Z",
            )
        w = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == dto.user_ref_id))).scalars().first()
        before = float(w.wallet_balance)
        if dto.entry_type == "DEBIT":
            if before < float(dto.amount):
                return WalletAdjustmentResult(
                    success=False, txn_id=dto.txn_id, entry_type="DEBIT", amount=dto.amount,
                    payout_amount=dto.payout_amount or dto.amount, charge_amount=dto.charge_amount or 0.0,
                    gst_amount=dto.gst_amount or 0.0, balance_before=before, balance_after=before,
                    status="FAILED", error_message="Insufficient wallet balance.", service_name=dto.service_name or "",
                    wallet_type="MAIN", user_ref_id=dto.user_ref_id, user_type_ref_id=2,
                    user_code=dto.retailer_code, user_name="N4Y Store", narration=dto.narration, timestamp="2026-11-30T00:00:00Z",
                )
            w.wallet_balance = round(before - float(dto.amount), 2)
        else:
            w.wallet_balance = round(before + float(dto.amount), 2)
        seen_txns.add(dto.txn_id)
        await db.commit()
        return WalletAdjustmentResult(
            success=True, txn_id=dto.txn_id, entry_type=dto.entry_type, amount=dto.amount,
            payout_amount=dto.payout_amount or dto.amount, charge_amount=dto.charge_amount or 0.0,
            gst_amount=dto.gst_amount or 0.0, balance_before=before, balance_after=float(w.wallet_balance),
            status="SUCCESS", service_name=dto.service_name or "", wallet_type="MAIN",
            user_ref_id=dto.user_ref_id, user_type_ref_id=2, user_code=dto.retailer_code,
            user_name="N4Y Store", narration=dto.narration, timestamp="2026-11-30T00:00:00Z",
        )

    monkeypatch.setattr(WalletBalanceAdjustmentService, "execute_wallet_balance_update", classmethod(mock_wallet_update))

    async def override_get_db():
        async with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    BbpsCcService._tables_ready = True
    yield Session, {"adm1": adm1_id, "adm2": adm2_id, "r1": r1_id, "r2": r2_id}
    app.dependency_overrides.clear()
    await engine.dispose()


def _hdr(sub_id, user_type, cref, rref=None, rcode=None):
    tok = create_access_token(
        subject=str(sub_id),
        tenant_id="93538c98-0b19-493c-a247-4cdb02a46c68",
        roles=[user_type],
        company_ref_id=cref,
        user_type_ref_id=1 if user_type == "ADMIN" else 2,
        retailer_ref_id=rref,
        retailer_code=rcode,
    )
    return {"Authorization": f"Bearer {tok}"}


@pytest.mark.asyncio
async def test_near4you_only_isolation_and_dynamic_vendor_toggle(bbps_cc_db):
    _, ids = bbps_cc_db
    adm1 = _hdr(ids["adm1"], "ADMIN", 1)
    adm2 = _hdr(ids["adm2"], "ADMIN", 2)
    r2 = _hdr(ids["r2"], "RETAILER", 2, 201, "SMS-201")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Non-Near4You blocked (403)
        assert (await client.get("/api/v1/bbps/cc/billers", headers=r2)).status_code == 403
        assert (await client.get("/api/v1/bbps/cc/admin/config", headers=adm2)).status_code == 403
        assert (await client.get("/api/v1/bbps/cc/admin/reports", headers=adm2)).status_code == 403

        # Near4You Admin adds EarthlyPath vendor + MDR config
        v_res = await client.post("/api/v1/bbps/cc/admin/vendors", headers=adm1, json={
            "vendor_code": "EARTHLYPATH",
            "vendor_name": "EarthlyPath BBPS",
            "base_url": "https://api.Earthlypath.com/api",
            "authorised_key": "test-auth-key",
            "token_key": "test-token-key",
            "priority": 1,
            "is_active": True,
        })
        assert v_res.status_code == 200
        assert "test-auth-key" not in str(v_res.json())  # Secret masked

        # Disabling service blocks billers
        await client.post("/api/v1/bbps/cc/admin/config", headers=adm1, json={
            "is_enabled": False, "active_vendor_code": "EARTHLYPATH",
            "mdr_percent": 1.0, "fixed_charge": 10.0, "gst_percent": 18.0, "calc_method": "PERCENT_PLUS_FIXED",
        })
        r1 = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-101")
        assert (await client.get("/api/v1/bbps/cc/billers", headers=r1)).status_code == 403


@pytest.mark.asyncio
async def test_bbps_cc_full_sequence_debit_pay_pending_status_and_reversal(bbps_cc_db, monkeypatch):
    Session, ids = bbps_cc_db
    adm1 = _hdr(ids["adm1"], "ADMIN", 1)
    r1 = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-101")

    vendor_calls = []

    async def mock_post_vendor(cls, vendor, endpoint, payload):
        vendor_calls.append((vendor.vendor_code, endpoint, payload))
        if endpoint == "/CCBiller" and payload.get("requestType") == "GETBILLERS":
            return {
                "statusCode": "TXN",
                "status": "Success",
                "dataContent": [{"billerId": "SBIC00000NATDN", "billerName": "SBI Card", "categoryKey": "C15", "categoryName": "Credit Card"}],
            }
        if endpoint == "/CCBiller" and payload.get("requestType") == "FETCHBILL":
            if payload.get("cardNumber") == "4000000000009999":
                return {"statusCode": "ERR", "status": "Failed", "statusMsg": "Bill not available"}
            return {
                "statusCode": "TXN",
                "status": "Success",
                "statusMsg": "Bill fetched successfully",
                "dataContent": {
                    "fetchRefId": "CF20261130TEST01",
                    "billerId": "SBIC00000NATDN",
                    "customerName": "Test Customer",
                    "billAmount": 1000.00,
                    "dueDate": "2026-12-05",
                    "billPeriod": "MONTHLY",
                    "minAmountDue": 100.00,
                    "minPermissibleAmount": 1000.00,
                    "maxPermissibleAmount": 1000.00,
                    "outstandingAmount": 1000.00,
                },
            }
        if endpoint == "/CCBillPay":
            if payload.get("customerPan") == "FAILPAN123":
                return {"statusCode": "ERR", "status": "Failed", "statusMsg": "Bank Declined", "dataContent": {"Status": "Failed"}}
            if payload.get("customerPan") == "PENDPAN123":
                return {"statusCode": "TUP", "status": "Success", "statusMsg": "PENDING", "dataContent": {"OperatorId": "OP_PEND_1", "Status": "Pending"}}
            return {"statusCode": "TXN", "status": "Success", "statusMsg": "Transaction Successful", "dataContent": {"OperatorId": "OP_SUCC_1", "Status": "Success"}}
        if endpoint == "/BbpsCheckStatus":
            return {"statusCode": "TXN", "status": "Success", "dataContent": {"TransactionId": "TXN_FIN_1", "OperatorId": "OP_PEND_1", "status": "Failed", "Amount": 1000}}
        return {}

    monkeypatch.setattr(BbpsCcService, "_post_vendor", classmethod(mock_post_vendor))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Setup vendor + MDR (1% + 10 fixed + 18% GST => on 1000: charge=20, gst=3.60, total=1023.60)
        await client.post("/api/v1/bbps/cc/admin/vendors", headers=adm1, json={
            "vendor_code": "EARTHLYPATH", "vendor_name": "EarthlyPath BBPS",
            "base_url": "https://api.Earthlypath.com/api", "authorised_key": "k", "token_key": "t",
            "priority": 1, "is_active": True,
        })
        await client.post("/api/v1/bbps/cc/admin/config", headers=adm1, json={
            "is_enabled": True, "active_vendor_code": "EARTHLYPATH",
            "mdr_percent": 1.0, "fixed_charge": 10.0, "gst_percent": 18.0, "calc_method": "PERCENT_PLUS_FIXED",
        })

        # 1. Fetch Billers
        b_res = await client.get("/api/v1/bbps/cc/billers", headers=r1)
        assert b_res.status_code == 200
        assert b_res.json()["billers"][0]["billerId"] == "SBIC00000NATDN"

        # 2. Invalid card & Bill Not Available
        assert (await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "123", "mobile_no": "9876543210",
        })).status_code == 422
        assert (await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "4000000000009999", "mobile_no": "9876543210",
        })).status_code == 422

        # 3. Valid Fetch Bill -> Verify charge calculation & masked card
        f1 = await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "4111222233331672", "mobile_no": "9876543210",
        })
        assert f1.status_code == 200
        bill1 = f1.json()["bill"]
        assert bill1["masked_card_number"] == "XXXXXXXXXXXX1672"
        assert bill1["service_charge"] == 20.0
        assert bill1["gst_amount"] == 3.6
        assert bill1["total_debit"] == 1023.6

        # 4. Success Payment + Duplicate Payment Blocked
        p1 = await client.post("/api/v1/bbps/cc/pay", headers=r1, json={"order_id": bill1["order_id"]})
        assert p1.status_code == 200
        assert p1.json()["transaction"]["bbps_status"] == "SUCCESS"
        assert p1.json()["transaction"]["wallet_balance_after"] == pytest.approx(1976.4)

        dup = await client.post("/api/v1/bbps/cc/pay", headers=r1, json={"order_id": bill1["order_id"]})
        assert dup.status_code == 422

        # 5. Pending -> Status Check -> Definitive Failure -> Exact Reversal
        f2 = await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "4111222233331672", "mobile_no": "9876543210",
        })
        oid2 = f2.json()["bill"]["order_id"]
        p2 = await client.post("/api/v1/bbps/cc/pay", headers=r1, json={"order_id": oid2, "customer_pan": "PENDPAN123"})
        assert p2.status_code == 200
        assert p2.json()["transaction"]["bbps_status"] == "PENDING"
        assert p2.json()["transaction"]["reversal_status"] == "NONE"  # No reversal while uncertain!

        st2 = await client.get(f"/api/v1/bbps/cc/status/{oid2}", headers=r1)
        assert st2.status_code == 200
        assert st2.json()["transaction"]["bbps_status"] == "FAILED"
        assert st2.json()["transaction"]["reversal_status"] == "REVERSED"
        assert st2.json()["transaction"]["reversal_amount"] == pytest.approx(1023.6)

        # Wallet balance restored to 1976.4
        async with Session() as s:
            w = (await s.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == 101))).scalar_one()
            assert float(w.wallet_balance) == pytest.approx(1976.4)

        # 6. Insufficient Balance -> Debit fails, BBPS Pay NOT called
        async with Session() as s:
            w = (await s.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == 101))).scalar_one()
            w.wallet_balance = 100.0
            await s.commit()

        f3 = await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "4111222233331672", "mobile_no": "9876543210",
        })
        oid3 = f3.json()["bill"]["order_id"]
        calls_before = len(vendor_calls)
        p3 = await client.post("/api/v1/bbps/cc/pay", headers=r1, json={"order_id": oid3})
        assert p3.status_code == 422
        assert len(vendor_calls) == calls_before  # /CCBillPay NEVER called!

        # 7. Admin Report & CSV Export
        rep = await client.get("/api/v1/bbps/cc/admin/reports", headers=adm1)
        assert rep.status_code == 200
        assert len(rep.json()["items"]) == 3
        csv_res = await client.get("/api/v1/bbps/cc/admin/reports/export", headers=adm1)
        assert csv_res.status_code == 200
        assert "SBIC00000NATDN" in csv_res.text or "SBI Card" in csv_res.text
