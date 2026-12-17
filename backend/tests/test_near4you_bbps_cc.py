import uuid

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


from app.application.bbps_service import BbpsUnifiedService
from app.application.commercial_charges_service import CommercialChargesService
from app.application.wallet_balance_service import WalletAdjustmentResult, WalletBalanceAdjustmentService
from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.infrastructure.db.bbps_models import (
    BbpsBillFetchHistoryModel,
    BbpsBillerMasterModel,
    BbpsCategoryModel,
    BbpsChargeConfigModel,
    BbpsPaymentRequestHistoryModel,
    BbpsReversalHistoryModel,
    BbpsServiceModel,
    BbpsStatusCheckHistoryModel,
    BbpsTransactionAuditLogModel,
    BbpsTransactionModel,
    BbpsVendorModel,
    BbpsVendorServiceMappingModel,
)
from app.infrastructure.db.commercial_charges_models import (
    CommercialChargeHistoryModel,
    CommercialTransactionSnapshotModel,
    CompanyCommercialChargeModel,
    N4yCommercialChargeModel,
    VendorCommercialChargeModel,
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
async def bbps_unified_db(monkeypatch):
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
        BbpsVendorModel.__table__,
        BbpsCategoryModel.__table__,
        BbpsServiceModel.__table__,
        BbpsBillerMasterModel.__table__,
        BbpsVendorServiceMappingModel.__table__,
        BbpsChargeConfigModel.__table__,
        BbpsTransactionModel.__table__,
        BbpsBillFetchHistoryModel.__table__,
        BbpsPaymentRequestHistoryModel.__table__,
        BbpsStatusCheckHistoryModel.__table__,
        BbpsReversalHistoryModel.__table__,
        BbpsTransactionAuditLogModel.__table__,
        VendorCommercialChargeModel.__table__,
        CompanyCommercialChargeModel.__table__,
        N4yCommercialChargeModel.__table__,
        CommercialChargeHistoryModel.__table__,
        CommercialTransactionSnapshotModel.__table__,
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

        await BbpsUnifiedService._seed_masters(s)

    seen_txns = set()

    async def mock_wallet_update(cls, db: AsyncSession, dto, actor_user=None):
        dedupe_key = (dto.txn_id, dto.entry_type, dto.ref_id or dto.txn_id)
        if dedupe_key in seen_txns:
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
        seen_txns.add(dedupe_key)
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
    BbpsUnifiedService._tables_ready = True
    CommercialChargesService._tables_ready = True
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
async def test_unified_isolation_masters_and_vendor_mapping(bbps_unified_db):
    _, ids = bbps_unified_db
    adm1 = _hdr(ids["adm1"], "ADMIN", 1)
    adm2 = _hdr(ids["adm2"], "ADMIN", 2)
    r2 = _hdr(ids["r2"], "RETAILER", 2, 201, "SMS-201")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/api/v1/bbps/cc/billers", headers=r2)).status_code == 403
        assert (await client.get("/api/v1/bbps/cc/admin/config", headers=adm2)).status_code == 403
        assert (await client.get("/api/v1/bbps/cc/admin/reports", headers=adm2)).status_code == 403

        # Verify Phase 1 active vs future inactive categories/services
        cats = (await client.get("/api/v1/bbps/cc/admin/categories", headers=adm1)).json()
        active_cats = [c["category_code"] for c in cats["categories"] if c["is_active"]]
        inactive_cats = [c["category_code"] for c in cats["categories"] if not c["is_active"]]
        assert active_cats == ["CREDIT_CARD"]
        assert "ELECTRICITY" in inactive_cats and "MOBILE_PREPAID" in inactive_cats

        # Add EarthlyPath vendor -> auto-creates vendor_service_mapping
        v_res = await client.post("/api/v1/bbps/cc/admin/vendors", headers=adm1, json={
            "vendor_code": "EARTHLYPATH", "vendor_name": "EarthlyPath BBPS",
            "base_url": "https://api.Earthlypath.com/api", "authorised_key": "secret-k",
            "token_key": "secret-t", "priority": 1, "is_active": True,
        })
        assert v_res.status_code == 200
        assert "secret-k" not in str(v_res.json())

        maps = (await client.get("/api/v1/bbps/cc/admin/vendor-mappings", headers=adm1)).json()
        assert len(maps["mappings"]) == 1
        assert maps["mappings"][0]["vendor_ref_id"] == v_res.json()["vendor"]["vendor_ref_id"]


@pytest.mark.asyncio
async def test_unified_bbps_transactions_all_refs_histories_and_reversal(bbps_unified_db, monkeypatch):
    Session, ids = bbps_unified_db
    adm1 = _hdr(ids["adm1"], "ADMIN", 1)
    r1 = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-101")

    vendor_calls = []

    async def mock_post_vendor(cls, vendor, endpoint, payload):
        vendor_calls.append((vendor.vendor_code, endpoint, payload))
        if endpoint == "/CCBiller" and payload.get("requestType") == "GETBILLERS":
            return {"statusCode": "TXN", "status": "Success", "dataContent": [{"billerId": "SBIC00000NATDN", "billerName": "SBI Card"}]}
        if endpoint == "/CCBiller" and payload.get("requestType") == "FETCHBILL":
            if payload.get("cardNumber") == "9999":
                return {"statusCode": "ERR", "status": "Failed", "statusMsg": "Bill not available"}
            if payload.get("mobileNo") == "9000000002":
                # Partial/minimum payment supported by biller
                return {
                    "statusCode": "TXN", "status": "Success", "statusMsg": "Bill fetched successfully",
                    "dataContent": {
                        "fetchRefId": "CF20261130PART01", "billerId": "SBIC00000NATDN",
                        "customerName": "Partial User", "billAmount": 1000.0, "dueDate": "2026-12-05",
                        "minAmountDue": 100.0, "minPermissibleAmount": 100.0, "maxPermissibleAmount": 1000.0,
                        "outstandingAmount": 1000.0,
                    },
                }
            return {
                "statusCode": "TXN", "status": "Success", "statusMsg": "Bill fetched successfully",
                "dataContent": {"fetchRefId": "CF20261130TEST01", "billerId": "SBIC00000NATDN", "customerName": "Test User", "billAmount": 1000.0, "dueDate": "2026-12-05", "minAmountDue": 100.0, "minPermissibleAmount": 1000.0, "maxPermissibleAmount": 1000.0, "outstandingAmount": 1000.0},
            }
        if endpoint == "/CCBillPay":
            if payload.get("customerPan") == "PENDPAN123":
                return {"statusCode": "TUP", "status": "Success", "statusMsg": "PENDING", "dataContent": {"OperatorId": "OP_PEND_1", "Status": "Pending"}}
            return {"statusCode": "TXN", "status": "Success", "statusMsg": "Transaction Successful", "dataContent": {"OperatorId": "OP_SUCC_1", "Status": "Success"}}
        if endpoint == "/BbpsCheckStatus":
            return {"statusCode": "TXN", "status": "Success", "dataContent": {"TransactionId": "TXN_FIN_1", "OperatorId": "OP_PEND_1", "status": "Failed", "Amount": 1000}}
        return {}

    monkeypatch.setattr(BbpsUnifiedService, "_post_vendor", classmethod(mock_post_vendor))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/api/v1/bbps/cc/admin/vendors", headers=adm1, json={
            "vendor_code": "EARTHLYPATH", "vendor_name": "EarthlyPath BBPS",
            "base_url": "https://api.Earthlypath.com/api", "authorised_key": "k", "token_key": "t",
            "priority": 1, "is_active": True,
        })
        await client.post("/api/v1/bbps/cc/admin/config", headers=adm1, json={
            "is_enabled": True, "active_vendor_code": "EARTHLYPATH",
            "mdr_percent": 1.0, "fixed_charge": 10.0, "gst_percent": 18.0, "calc_method": "PERCENT_PLUS_FIXED",
        })

        # Fetch billers & validate 15-16 digit card input (reject <15, >16, non-digits)
        assert (await client.get("/api/v1/bbps/cc/billers", headers=r1)).status_code == 200
        assert (await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "1672", "mobile_no": "9876543210",
        })).status_code == 422
        assert (await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "411122223333167a", "mobile_no": "9876543210",
        })).status_code == 422
        assert (await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "41112222333344445", "mobile_no": "9876543210",
        })).status_code == 422
        f1 = await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "4111222233331672", "mobile_no": "9876543210",
        })
        assert f1.status_code == 200
        bill1 = f1.json()["bill"]
        assert bill1["masked_card_number"] == "4XXXXXXXXXXX1672"
        assert bill1["supports_min_due"] is False
        for ref_col in ("company_ref_id", "user_ref_id", "user_type_ref_id", "vendor_ref_id", "category_ref_id", "service_ref_id", "biller_ref_id"):
            assert bill1[ref_col] is not None and int(bill1[ref_col]) > 0

        # Unsupported partial payment must be rejected on backend
        calls_before_unsup = len(vendor_calls)
        assert (await client.post("/api/v1/bbps/cc/pay", headers=r1, json={
            "order_id": bill1["order_id"], "payment_mode": "MINIMUM",
        })).status_code == 422
        assert len(vendor_calls) == calls_before_unsup

        # Supported Minimum Due payment -> dynamic MDR + GST recalculation
        f_min = await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "4111222233331672", "mobile_no": "9000000002",
        })
        assert f_min.status_code == 200
        bill_min = f_min.json()["bill"]
        assert bill_min["supports_min_due"] is True
        assert bill_min["min_due_charges"]["bill_amount"] == 100.0
        assert bill_min["min_due_charges"]["service_charge"] == 11.0
        assert bill_min["min_due_charges"]["gst_amount"] == pytest.approx(1.98)
        assert bill_min["min_due_charges"]["total_debit"] == pytest.approx(112.98)
        p_min = await client.post("/api/v1/bbps/cc/pay", headers=r1, json={
            "order_id": bill_min["order_id"], "payment_mode": "MINIMUM",
        })
        assert p_min.status_code == 200
        txn_min = p_min.json()["transaction"]
        assert txn_min["payment_mode"] == "MINIMUM"
        assert txn_min["bill_amount"] == 100.0
        assert txn_min["total_debit"] == pytest.approx(112.98)
        assert txn_min["original_outstanding_amount"] == 1000.0

        # Success pay + duplicate guard
        p1 = await client.post("/api/v1/bbps/cc/pay", headers=r1, json={"order_id": bill1["order_id"]})
        assert p1.status_code == 200 and p1.json()["transaction"]["bbps_status"] == "SUCCESS"
        assert (await client.post("/api/v1/bbps/cc/pay", headers=r1, json={"order_id": bill1["order_id"]})).status_code == 422

        # Pending -> Status Check -> Reversal + full history audit verification
        f2 = await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "4111222233331672", "mobile_no": "9876543210",
        })
        oid2 = f2.json()["bill"]["order_id"]
        p2 = await client.post("/api/v1/bbps/cc/pay", headers=r1, json={"order_id": oid2, "customer_pan": "PENDPAN123"})
        assert p2.json()["transaction"]["bbps_status"] == "PENDING"
        assert p2.json()["transaction"]["reversal_status"] == "NONE"

        st2 = await client.get(f"/api/v1/bbps/cc/status/{oid2}", headers=r1)
        assert st2.json()["transaction"]["bbps_status"] == "REVERSED"
        assert st2.json()["transaction"]["reversal_status"] == "REVERSED"
        assert st2.json()["transaction"]["reversal_amount"] == pytest.approx(1023.6)

        # Lifecycle histories recorded on unified tables
        hist = (await client.get(f"/api/v1/bbps/cc/admin/transactions/{oid2}/history", headers=adm1)).json()
        assert len(hist["bill_fetches"]) == 1
        assert len(hist["payment_requests"]) == 1
        assert len(hist["status_checks"]) == 1
        assert len(hist["reversals"]) == 1
        assert len(hist["audit_logs"]) >= 4

        # Insufficient balance -> /CCBillPay NOT called
        async with Session() as s:
            w = (await s.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == 101))).scalar_one()
            w.wallet_balance = 50.0
            await s.commit()
        f3 = await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "4111222233331672", "mobile_no": "9876543210",
        })
        calls_before = len(vendor_calls)
        assert (await client.post("/api/v1/bbps/cc/pay", headers=r1, json={"order_id": f3.json()["bill"]["order_id"]})).status_code == 422
        assert len(vendor_calls) == calls_before

        # Unified report filters + export
        rep = await client.get(f"/api/v1/bbps/cc/admin/reports?vendor_ref_id={bill1['vendor_ref_id']}", headers=adm1)
        assert rep.status_code == 200 and len(rep.json()["items"]) == 4
        csv_res = await client.get("/api/v1/bbps/cc/admin/reports/export", headers=adm1)
        assert csv_res.status_code == 200 and "EARTHLYPATH" in csv_res.text

        # Near4You BBPS Card Registration (/retailer/cards/bbps-register)
        r2 = _hdr(ids["r2"], "RETAILER", 2, 201, "P2P-201")
        assert (await client.post("/api/v1/retailer/cards/bbps-register", headers=r2, json={
            "biller_id": "SBIC00000NATDN", "card_number": "4111222233331672", "mobile_no": "9876543210",
        })).status_code == 403

        # Validation errors
        assert (await client.post("/api/v1/retailer/cards/bbps-register", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "1234", "mobile_no": "9876543210",
        })).status_code == 422
        assert (await client.post("/api/v1/retailer/cards/bbps-register", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "4111222233331672", "mobile_no": "999",
        })).status_code == 422
        assert (await client.post("/api/v1/retailer/cards/bbps-register", headers=r1, json={
            "biller_id": "X", "card_number": "4111222233331672", "mobile_no": "9876543210",
        })).status_code == 422

        # BBPS fetch failure -> must NOT save incomplete card
        assert (await client.post("/api/v1/retailer/cards/bbps-register", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "card_number": "9999", "mobile_no": "9876543210",
        })).status_code == 422

        # Successful registration
        reg1 = await client.post("/api/v1/retailer/cards/bbps-register", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "biller_name": "SBI Card", "card_number": "4111222233331672", "mobile_no": "9876543210",
        })
        assert reg1.status_code == 200
        reg1_data = reg1.json()
        assert reg1_data["message"] == "Credit Card Successfully Registered"
        assert reg1_data["action"] == "CREATED"
        assert reg1_data["card"]["masked_card_no"] == "4XXXXXXXXXXX1672"

        # Re-register same card -> updates existing record, no duplicate
        reg2 = await client.post("/api/v1/retailer/cards/bbps-register", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "biller_name": "SBI Card", "card_number": "4111222233331672", "mobile_no": "9876543210",
        })
        assert reg2.status_code == 200
        assert reg2.json()["action"] == "UPDATED"
        assert reg2.json()["card"]["ref_id"] == reg1_data["card"]["ref_id"]

        cards_dash = (await client.get("/api/v1/retailer/cards", headers=r1)).json()
        assert len(cards_dash["cards"]) == 1

        # Save Card from /bbps/cc/fetch-bill:
        # 1) save_card=False -> does NOT create a second card
        f_nosave = await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "biller_name": "SBI Card", "card_number": "5111222233334444", "mobile_no": "9876543210", "save_card": False,
        })
        assert f_nosave.status_code == 200
        assert f_nosave.json().get("saved_card") is None
        assert len((await client.get("/api/v1/retailer/cards", headers=r1)).json()["cards"]) == 1

        # 2) save_card=True -> saves encrypted card ref (never plaintext PAN in DB or response!)
        f_save = await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "SBIC00000NATDN", "biller_name": "SBI Card", "card_number": "5111222233334444", "mobile_no": "9876543210", "save_card": True,
        })
        assert f_save.status_code == 200
        saved_info = f_save.json().get("saved_card")
        assert saved_info and saved_info["action"] == "CREATED"
        assert saved_info["masked_card_no"] == "5XXXXXXXXXXX4444"
        saved_ref_id = saved_info["ref_id"]

        # Verify plaintext PAN is NOT stored in DB encrypted_card_ref
        from app.infrastructure.db.retailer_card_models import RetailerCreditCardModel
        async with Session() as s:
            card_row = (await s.execute(select(RetailerCreditCardModel).where(RetailerCreditCardModel.ref_id == saved_ref_id))).scalar_one()
            assert card_row.encrypted_card_ref is not None
            assert "5111222233334444" not in card_row.encrypted_card_ref
            assert card_row.masked_card_no == "5XXXXXXXXXXX4444"

        # 3) Fetch latest bill for saved card -> decrypts server-side & calls BBPS
        latest_res = await client.post(f"/api/v1/retailer/cards/{saved_ref_id}/fetch-latest-bill", headers=r1)
        assert latest_res.status_code == 200
        assert latest_res.json()["bill"]["masked_card_number"] == "5XXXXXXXXXXX4444"
        assert "encrypted_card_ref" not in latest_res.json()["card"]

        # 4) Other company cannot fetch latest bill or view Near4You admin cards
        assert (await client.post(f"/api/v1/retailer/cards/{saved_ref_id}/fetch-latest-bill", headers=r2)).status_code == 403
        assert (await client.get("/api/v1/retailer/cards/admin/company-cards", headers=adm1)).status_code == 200
        adm2 = _hdr(ids["adm2"], "ADMIN", 2)
        assert (await client.get("/api/v1/retailer/cards/admin/company-cards", headers=adm2)).status_code == 403
