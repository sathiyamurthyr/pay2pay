"""
Comprehensive tests for Enterprise MDR & Commercial Charges Management.
Covers:
- Vendor vs Near4You commercial charge separation
- Company, Vendor, and Service isolation (no cross-company/cross-vendor leakage)
- Fixed, Percentage, Min/Max, GST on/off, Enabled/Disabled, Effective dates
- Initial Vendor Rate Card seeding (8 services)
- Dynamic Calculation Engine & Retailer Wallet Debit (Vendor charge NEVER debited)
- Profit calculation (gross_commercial_margin = n4y_commercial_charge - vendor_commercial_charge)
- End-to-end BBPS CC payment + CR/DR wallet debit + snapshot immutability + reversal
- Admin Audit & Profitability reports + CSV export + Retailer 403 isolation
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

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
from app.core.database import get_db
from app.core.security import create_access_token
from app.infrastructure.db.bbps_models import (
    BbpsBillerMasterModel,
    BbpsBillFetchHistoryModel,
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
async def commercial_db(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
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
        await conn.run_sync(lambda sc: [t.create(sc, checkfirst=True) for t in tables])

    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    BbpsUnifiedService._tables_ready = True
    CommercialChargesService._tables_ready = True

    tid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    c1_id = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    c2_id = uuid.UUID("b1e02b56-7742-4549-a4ef-31f5378f00a8")
    adm1_id = uuid.uuid4()
    adm2_id = uuid.uuid4()
    r1_id = uuid.uuid4()

    async with Session() as s:
        s.add_all([
            UserTypeModel(user_type_ref_id=1, user_type_code="ADMIN", user_type_name="Admin", code="ADMIN", name="Admin"),
            UserTypeModel(user_type_ref_id=2, user_type_code="RETAILER", user_type_name="Retailer", code="RETAILER", name="Retailer"),
            CompanyModel(id=1, public_id=c1_id, company_ref_id=1, tenant_ref_id=1, tenant_id=tid, tenant_code="NEAR4YOU", company_code="NEAR4YOU", company_name="SATHUS TECHNOLOGY PRIVATE LIMITED", legal_name="SATHUS TECHNOLOGY PRIVATE LIMITED", display_name="Near4You", status="ACTIVE"),
            CompanyModel(id=2, public_id=c2_id, company_ref_id=2, tenant_ref_id=1, tenant_id=tid, tenant_code="SMSPAY", company_code="SMSPAY", company_name="INSPEL TECHNOLOGIES SOLUTIONS PVT", legal_name="INSPEL TECHNOLOGIES SOLUTIONS PVT", display_name="SMSPAY", status="ACTIVE"),
            AdminUserModel(id=1, public_id=adm1_id, admin_user_ref_id=1, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, username="n4y_adm", email="admin@near4you.store", full_name="Near4You Admin", hashed_password="x", user_type="ADMIN", status="ACTIVE"),
            AdminUserModel(id=2, public_id=adm2_id, admin_user_ref_id=2, tenant_ref_id=1, tenant_id=tid, company_id=c2_id, company_ref_id=2, username="sms_adm", email="admin@smspay.in", full_name="SMSPAY Admin", hashed_password="x", user_type="ADMIN", status="ACTIVE"),
            RetailerModel(id=101, public_id=r1_id, retailer_ref_id=101, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, retailer_code="N4Y-101", owner_name="N4Y Retailer", store_name="N4Y Store", legal_name="N4Y Store", status="ACTIVE"),
            RetailerWalletModel(id=1, public_id=uuid.uuid4(), tenant_id=tid, company_id=c1_id, retailer_id=r1_id, user_ref_id=101, user_type_ref_id=2, wallet_balance=50000.0),
        ])
        await s.commit()
        await BbpsUnifiedService._seed_masters(s)

    seen_txns = set()

    async def mock_wallet_update(cls, db: AsyncSession, dto, actor_user=None):
        if dto.txn_id in seen_txns:
            return WalletAdjustmentResult(
                success=False, txn_id=dto.txn_id, entry_type=dto.entry_type, amount=dto.amount,
                payout_amount=dto.payout_amount or dto.amount, charge_amount=dto.charge_amount or 0.0,
                gst_amount=dto.gst_amount or 0.0, balance_before=0.0, balance_after=0.0,
                status="FAILED", error_message="Duplicate txn_id", service_name=dto.service_name or "",
                wallet_type="MAIN", user_ref_id=dto.user_ref_id, user_type_ref_id=2,
                user_code=dto.retailer_code, user_name="N4Y Store", narration=dto.narration, timestamp="2026-12-03T00:00:00Z",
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
                    user_code=dto.retailer_code, user_name="N4Y Store", narration=dto.narration, timestamp="2026-12-03T00:00:00Z",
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
            user_name="N4Y Store", narration=dto.narration, timestamp="2026-12-03T00:00:00Z",
        )

    monkeypatch.setattr(WalletBalanceAdjustmentService, "execute_wallet_balance_update", classmethod(mock_wallet_update))

    async def override_get_db():
        async with Session() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    yield Session, {"adm1": adm1_id, "adm2": adm2_id, "r1": r1_id}
    app.dependency_overrides.clear()
    await engine.dispose()


def _hdr(uid: uuid.UUID, role: str, cmp_ref: int, user_ref: int = 0, code: str = ""):
    tok = create_access_token(
        subject=str(uid),
        tenant_id="93538c98-0b19-493c-a247-4cdb02a46c68",
        roles=[role],
        company_ref_id=cmp_ref,
        user_type_ref_id=1 if role == "ADMIN" else 2,
        retailer_ref_id=user_ref or None,
        retailer_code=code or None,
    )
    return {"Authorization": f"Bearer {tok}"}


@pytest.mark.asyncio
async def test_commercial_engine_and_isolation(commercial_db, monkeypatch):
    Session, ids = commercial_db
    adm1 = _hdr(ids["adm1"], "ADMIN", 1)
    adm2 = _hdr(ids["adm2"], "ADMIN", 2)
    r1 = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-101")

    async def mock_post_vendor(cls, vendor, endpoint, payload):
        if endpoint == "/CCBiller" and payload.get("requestType") == "FETCHBILL":
            return {
                "statusCode": "TXN", "status": "Success", "statusMsg": "Bill fetched successfully",
                "dataContent": {
                    "fetchRefId": "CF_COMM_001", "billerId": "ICIC00000NATSI",
                    "customerName": "Commercial User", "billAmount": 10000.0,
                    "dueDate": "2026-12-10", "minAmountDue": 1000.0,
                    "minPermissibleAmount": 10000.0, "maxPermissibleAmount": 10000.0,
                    "outstandingAmount": 10000.0,
                },
            }
        if endpoint == "/CCBillPay":
            return {"statusCode": "TXN", "status": "Success", "statusMsg": "Transaction Successful", "dataContent": {"OperatorId": "OP_COMM_1", "Status": "Success"}}
        return {"statusCode": "TXN", "status": "Success", "dataContent": []}

    monkeypatch.setattr(BbpsUnifiedService, "_post_vendor", classmethod(mock_post_vendor))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Setup 2 vendors (V1 for company 1, V2 for company 1) + vendor for company 2
        v1 = (await client.post("/api/v1/bbps/cc/admin/vendors", headers=adm1, json={
            "vendor_code": "EARTHLYPATH", "vendor_name": "EarthlyPath",
            "base_url": "https://api.Earthlypath.com/api", "authorised_key": "k", "token_key": "t", "priority": 1, "is_active": True,
        })).json()["vendor"]
        await client.post("/api/v1/bbps/cc/admin/config", headers=adm1, json={
            "is_enabled": True, "active_vendor_code": "EARTHLYPATH", "mdr_percent": 0.0, "fixed_charge": 0.0, "gst_percent": 18.0, "calc_method": "FIXED_ONLY",
        })
        async with Session() as s:
            v2 = BbpsVendorModel(company_ref_id=1, vendor_code="ALT_VENDOR", vendor_name="Alt Vendor", base_url="https://alt.test", authorised_key="k", token_key="t", priority=2, is_active=True)
            v_c2 = BbpsVendorModel(company_ref_id=2, vendor_code="C2_VENDOR", vendor_name="C2 Vendor", base_url="https://c2.test", authorised_key="k", token_key="t", priority=1, is_active=True)
            s.add_all([v2, v_c2])
            await s.commit()
            await s.refresh(v2)
            await s.refresh(v_c2)
            v2_id, vc2_id = v2.bbps_vendors_ref_id, v_c2.bbps_vendors_ref_id

        # 2. Retailer is blocked (403) from Admin commercial endpoints
        assert (await client.get("/api/v1/admin/commercial/metadata", headers=r1)).status_code == 403
        assert (await client.get("/api/v1/admin/commercial/audit", headers=r1)).status_code == 403

        # 3. Company 1 admin cannot access Company 2 data (403)
        assert (await client.get("/api/v1/admin/commercial/vendor-charges?cmp_ref_id=2", headers=adm1)).status_code == 403

        # 4. Verify initial Vendor Rate Card seeded for all 8 services
        meta = (await client.get("/api/v1/admin/commercial/metadata", headers=adm1)).json()
        svc_by_code = {s["service_code"]: s["service_ref_id"] for s in meta["services"]}
        assert len(svc_by_code) >= 8
        cc_svc_id = svc_by_code["CC_BILL_PAY"]
        elec_svc_id = svc_by_code["ELECTRICITY_BILL"]
        postpaid_svc_id = svc_by_code["MOBILE_POSTPAID_BILL"]

        v_list = (await client.get("/api/v1/admin/commercial/vendor-charges", headers=adm1)).json()["items"]
        assert len(v_list) >= 8  # Initial 8 services seeded

        # 5. Update Vendor CC charge to ₹3 (internal cost), configure N4Y CC charge to ₹5 + 18% GST = ₹0.90
        cc_v_cfg = next(x for x in v_list if x["service_ref_id"] == cc_svc_id)
        await client.put(f"/api/v1/admin/commercial/vendor-charges/{cc_v_cfg['ref_id']}", headers=adm1, json={
            "cmp_ref_id": 1, "vendor_ref_id": v1["bbps_vendors_ref_id"], "service_ref_id": cc_svc_id,
            "charge_type": "FIXED", "charge_value": 3.0, "gst_applicable": True, "gst_rate": 18.0, "is_enabled": True,
        })
        n4y_cc = (await client.post("/api/v1/admin/commercial/n4y-charges", headers=adm1, json={
            "cmp_ref_id": 1, "vendor_ref_id": v1["bbps_vendors_ref_id"], "service_ref_id": cc_svc_id,
            "charge_type": "FIXED", "charge_value": 5.0, "gst_applicable": True, "gst_rate": 18.0, "is_enabled": True,
        })).json()["item"]

        # 5b. Configure Company MDR = ₹4 (internal/reporting ONLY — NEVER added to retailer debit) & test duplicate active guard
        cmp_cc_res = await client.post("/api/v1/admin/commercial/company-charges", headers=adm1, json={
            "cmp_ref_id": 1, "service_ref_id": cc_svc_id,
            "charge_type": "FIXED", "charge_value": 4.0, "gst_applicable": False, "gst_rate": 0.0, "is_enabled": True,
        })
        assert cmp_cc_res.status_code == 200
        dup_cmp = await client.post("/api/v1/admin/commercial/company-charges", headers=adm1, json={
            "cmp_ref_id": 1, "service_ref_id": cc_svc_id,
            "charge_type": "FIXED", "charge_value": 8.0, "gst_applicable": False, "gst_rate": 0.0, "is_enabled": True,
        })
        assert dup_cmp.status_code == 409

        # 6. Simulate exact business rule example: ₹10,000 -> Vendor=₹3, Company=₹4, N4Y=₹5, GST=₹0.90, Debit=₹10,005.90, Margin=₹2
        sim = (await client.post("/api/v1/admin/commercial/simulate", headers=adm1, json={
            "cmp_ref_id": 1, "vendor_ref_id": v1["bbps_vendors_ref_id"], "service_ref_id": cc_svc_id, "txn_amount": 10000.0,
        })).json()["calculation"]
        assert sim["vendor_commercial_charge"] == 3.0
        assert sim["company_commercial_charge"] == 4.0
        assert sim["n4y_commercial_charge"] == 5.0
        assert sim["n4y_gst_amount"] == 0.90
        assert sim["retailer_debit_amount"] == 10005.90
        assert sim["gross_commercial_margin"] == 2.0

        # 7. Cross-vendor & cross-company isolation: V2 has NO N4Y config -> N4Y charge must be 0.0
        sim_v2 = (await client.post("/api/v1/admin/commercial/simulate", headers=adm1, json={
            "cmp_ref_id": 1, "vendor_ref_id": v2_id, "service_ref_id": cc_svc_id, "txn_amount": 10000.0,
        })).json()["calculation"]
        assert sim_v2["n4y_commercial_charge"] == 0.0
        assert sim_v2["retailer_debit_amount"] == 10000.0

        # Company 2 has different N4Y charge (PERCENTAGE 1% with min=10, max=50, GST disabled)
        await client.post("/api/v1/admin/commercial/n4y-charges", headers=adm2, json={
            "cmp_ref_id": 2, "vendor_ref_id": vc2_id, "service_ref_id": postpaid_svc_id,
            "charge_type": "PERCENTAGE", "charge_value": 1.0, "min_charge": 10.0, "max_charge": 50.0,
            "gst_applicable": False, "gst_rate": 0.0, "is_enabled": True,
        })
        sim_c2 = (await client.post("/api/v1/admin/commercial/simulate", headers=adm2, json={
            "cmp_ref_id": 2, "vendor_ref_id": vc2_id, "service_ref_id": postpaid_svc_id, "txn_amount": 500.0,
        })).json()["calculation"]
        assert sim_c2["n4y_commercial_charge"] == 10.0  # clamped to min 10
        assert sim_c2["n4y_gst_amount"] == 0.0
        assert sim_c2["retailer_debit_amount"] == 510.0

        # 8. Effective date validation (expired config must NOT apply)
        past = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
        await client.post("/api/v1/admin/commercial/n4y-charges", headers=adm1, json={
            "cmp_ref_id": 1, "vendor_ref_id": v1["bbps_vendors_ref_id"], "service_ref_id": elec_svc_id,
            "charge_type": "FIXED", "charge_value": 20.0, "gst_applicable": True, "gst_rate": 18.0,
            "effective_to": past, "is_enabled": True,
        })
        sim_exp = (await client.post("/api/v1/admin/commercial/simulate", headers=adm1, json={
            "cmp_ref_id": 1, "vendor_ref_id": v1["bbps_vendors_ref_id"], "service_ref_id": elec_svc_id, "txn_amount": 1000.0,
        })).json()["calculation"]
        assert sim_exp["n4y_commercial_charge"] == 0.0

        # 9. End-to-End Retailer BBPS CC Payment: debits ₹10,005.90 (NEVER Vendor ₹3), hides vendor cost from retailer!
        f1 = await client.post("/api/v1/bbps/cc/fetch-bill", headers=r1, json={
            "biller_id": "ICIC00000NATSI", "card_number": "4035621286492008", "mobile_no": "9176669426",
        })
        assert f1.status_code == 200
        bill = f1.json()["bill"]
        assert bill["service_charge"] == 5.0
        assert bill["gst_amount"] == 0.90
        assert bill["total_debit"] == 10005.90
        assert "vendor_commercial_charge" not in bill
        assert "gross_commercial_margin" not in bill

        p1 = await client.post("/api/v1/bbps/cc/pay", headers=r1, json={"order_id": bill["order_id"]})
        assert p1.status_code == 200
        txn = p1.json()["transaction"]
        assert txn["total_debit"] == 10005.90
        assert txn["wallet_balance_after"] == pytest.approx(50000.0 - 10005.90)
        assert "vendor_commercial_charge" not in txn

        # 10. Historical snapshot immutability: update N4Y CC charge to ₹50, verify audit snapshot still has ₹5 + ₹0.90
        await client.put(f"/api/v1/admin/commercial/n4y-charges/{n4y_cc['ref_id']}", headers=adm1, json={
            "cmp_ref_id": 1, "vendor_ref_id": v1["bbps_vendors_ref_id"], "service_ref_id": cc_svc_id,
            "charge_type": "FIXED", "charge_value": 50.0, "gst_applicable": True, "gst_rate": 18.0, "is_enabled": True,
        })
        audit = (await client.get("/api/v1/admin/commercial/audit", headers=adm1)).json()["items"]
        assert len(audit) == 1
        assert audit[0]["txn_reference"] == bill["order_id"]
        assert audit[0]["vendor_commercial_charge"] == 3.0
        assert audit[0]["n4y_commercial_charge"] == 5.0
        assert audit[0]["n4y_gst_amount"] == 0.90
        assert audit[0]["retailer_debit_amount"] == 10005.90
        assert audit[0]["gross_commercial_margin"] == 2.0

        # 11. Profitability Report & CSV export
        prof = (await client.get("/api/v1/admin/commercial/profitability", headers=adm1)).json()
        assert prof["summary"]["total_volume"] == 1
        assert prof["summary"]["total_n4y_revenue"] == 5.0
        assert prof["summary"]["total_vendor_cost"] == 3.0
        assert prof["summary"]["total_gross_margin"] == 2.0

        csv_res = await client.get("/api/v1/admin/commercial/audit/export", headers=adm1)
        assert csv_res.status_code == 200 and bill["order_id"] in csv_res.text

        # 12. Unified MDR Matrix & Inline Update (Fixed & Percentage + VGST/Vtotal/CGST/Ctotal)
        mat = (await client.get("/api/v1/admin/commercial/mdr-matrix", headers=adm1)).json()["items"]
        assert len(mat) >= 2  # V1 and V2 for CC-Bill-Pay
        cc_v1_row = next(r for r in mat if r["vendor_ref_id"] == v1["bbps_vendors_ref_id"])
        assert cc_v1_row["service_name"] == "CC-Bill-Pay"
        assert cc_v1_row["rate"] == 3.0
        assert cc_v1_row["vgst"] == 0.54
        assert cc_v1_row["vtotal"] == 3.54
        assert cc_v1_row["cmp_mdr"] == 4.0

        # Inline update to PERCENTAGE: Vendor 0.50% + 18% VGST, Company 0.25% + 18% CGST on ₹10,000
        upd = await client.put("/api/v1/admin/commercial/mdr-matrix/inline", headers=adm1, json={
            "cmp_ref_id": 1, "vendor_ref_id": v1["bbps_vendors_ref_id"], "service_ref_id": cc_svc_id,
            "charge_type": "PERCENTAGE", "rate": 0.5, "vgst_rate": 18.0,
            "cmp_mdr": 0.25, "cgst_rate": 18.0, "is_enabled": True, "sample_amount": 10000.0,
        })
        assert upd.status_code == 200
        item = upd.json()["item"]
        assert item["vendor_mdr_amount"] == 50.0
        assert item["vgst"] == 9.0
        assert item["vtotal"] == 59.0
        assert item["company_mdr_amount"] == 25.0
        assert item["cgst"] == 4.5
        assert item["ctotal"] == 29.5
