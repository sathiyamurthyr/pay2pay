import uuid
from datetime import date

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.application.bank_deposit_service import BankDepositService, amount_to_indian_words
from app.application.wallet_balance_service import WalletAdjustmentResult, WalletBalanceAdjustmentService
from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.infrastructure.db.bank_deposit_models import (
    BankDepositAuditLogModel,
    BankDepositSlipModel,
    CompanyDepositBankHistoryModel,
    CompanyDepositBankModel,
    DepositChargeConfigHistoryModel,
    DepositChargeConfigModel,
)
from app.infrastructure.db.models import (
    AdminUserModel,
    CompanyModel,
    RetailerContactModel,
    RetailerModel,
    RetailerWalletModel,
    RoleModel,
    TenantModel,
    UserRoleModel,
    UserSessionModel,
    UserTypeModel,
)
from app.main import app


@pytest.fixture
async def deposit_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    tables = [
        CompanyModel.__table__,
        UserTypeModel.__table__,
        RoleModel.__table__,
        UserRoleModel.__table__,
        UserSessionModel.__table__,
        AdminUserModel.__table__,
        RetailerModel.__table__,
        RetailerContactModel.__table__,
        RetailerWalletModel.__table__,
        CompanyDepositBankModel.__table__,
        CompanyDepositBankHistoryModel.__table__,
        DepositChargeConfigModel.__table__,
        DepositChargeConfigHistoryModel.__table__,
        BankDepositSlipModel.__table__,
        BankDepositAuditLogModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda sc: Base.metadata.create_all(sc, tables=tables))

    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as s:
        tenant_id = uuid.UUID("547aa7bb-a790-4fe2-bd5b-27214ed176c8")
        s.add(UserTypeModel(user_type_ref_id=1, user_type_code="ADMIN", user_type_name="Admin", code="ADMIN", name="Admin"))
        s.add(UserTypeModel(user_type_ref_id=2, user_type_code="RETAILER", user_type_name="Retailer", code="RETAILER", name="Retailer"))

        c1_id = uuid.uuid4()
        c2_id = uuid.uuid4()
        s.add(CompanyModel(id=1, public_id=c1_id, company_ref_id=1, tenant_ref_id=1, tenant_id=tenant_id, tenant_code="NEAR4YOU", company_code="NEAR4YOU", company_name="Near4You", legal_name="Near4You Pvt Ltd", display_name="Near4You", status="ACTIVE"))
        s.add(CompanyModel(id=2, public_id=c2_id, company_ref_id=2, tenant_ref_id=1, tenant_id=tenant_id, tenant_code="SMSPAY", company_code="SMSPAY", company_name="SMSPAY", legal_name="SMSPAY Pvt Ltd", display_name="SMSPAY", status="ACTIVE"))

        adm1_id = uuid.uuid4()
        s.add(AdminUserModel(id=1, public_id=adm1_id, admin_user_ref_id=1, tenant_ref_id=1, tenant_id=tenant_id, company_id=c1_id, company_ref_id=1, username="adm1", email="admin@near4you.store", full_name="Admin User", hashed_password="x", user_type="ADMIN", status="ACTIVE"))

        r1_id = uuid.uuid4()
        r2_id = uuid.uuid4()
        s.add(RetailerModel(id=101, public_id=r1_id, retailer_ref_id=101, tenant_ref_id=1, tenant_id=tenant_id, company_id=c1_id, company_ref_id=1, retailer_code="RET-101", owner_name="Sathiya", store_name="Sathiya Store", legal_name="Sathiya Store", status="ACTIVE"))
        s.add(RetailerModel(id=202, public_id=r2_id, retailer_ref_id=202, tenant_ref_id=1, tenant_id=tenant_id, company_id=c2_id, company_ref_id=2, retailer_code="RET-202", owner_name="Other", store_name="Other Store", legal_name="Other Store", status="ACTIVE"))
        s.add(RetailerWalletModel(id=1, public_id=uuid.uuid4(), tenant_id=tenant_id, company_id=c1_id, retailer_id=r1_id, user_ref_id=101, user_type_ref_id=2, wallet_balance=1000.0))
        await s.commit()

    async def override_get_db():
        async with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    yield Session, {"adm1": adm1_id, "r1": r1_id, "r2": r2_id}
    app.dependency_overrides.clear()
    await engine.dispose()


def test_amount_to_indian_words():
    assert amount_to_indian_words(50000) == "Rupees Fifty Thousand Only"
    assert amount_to_indian_words(125500.50) == "Rupees One Lakh Twenty Five Thousand Five Hundred and Fifty Paise Only"


@pytest.mark.asyncio
async def test_bank_deposit_end_to_end_and_net_wallet_credit(deposit_db, monkeypatch):
    Session, ids = deposit_db
    BankDepositService._tables_ready = True

    # Mock WalletBalanceAdjustmentService to update SQLite RetailerWalletModel atomically
    async def mock_wallet_update(cls, db: AsyncSession, dto, actor_user=None):
        wallet = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == dto.user_ref_id))).scalars().first()
        before = float(wallet.wallet_balance)
        wallet.wallet_balance = before + float(dto.amount)
        await db.commit()
        return WalletAdjustmentResult(
            success=True, txn_id=dto.txn_id, entry_type="CREDIT", amount=dto.amount,
            payout_amount=dto.amount, charge_amount=0.0, gst_amount=0.0,
            balance_before=before, balance_after=float(wallet.wallet_balance),
            status="SUCCESS", service_name="BANK_DEPOSIT", wallet_type="MAIN",
            user_ref_id=dto.user_ref_id, user_type_ref_id=2, user_code=dto.retailer_code,
            user_name="Sathiya Store", narration=dto.narration, timestamp="2026-11-29T00:00:00Z",
        )

    monkeypatch.setattr(WalletBalanceAdjustmentService, "execute_wallet_balance_update", classmethod(mock_wallet_update))

    tid = "547aa7bb-a790-4fe2-bd5b-27214ed176c8"
    adm_tok = create_access_token(subject=str(ids["adm1"]), tenant_id=tid, roles=["ADMIN"], company_ref_id=1, user_type_ref_id=1, email="admin@near4you.store")
    ret1_tok = create_access_token(subject=str(ids["r1"]), tenant_id=tid, roles=["RETAILER"], company_ref_id=1, retailer_ref_id=101, user_type_ref_id=2, retailer_code="RET-101")
    ret2_tok = create_access_token(subject=str(ids["r2"]), tenant_id=tid, roles=["RETAILER"], company_ref_id=2, retailer_ref_id=202, user_type_ref_id=2, retailer_code="RET-202")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
        # 1. Admin creates 2 banks, disables 1
        b1 = (await ac.post("/api/v1/admin/bank-deposits/banks", headers={"Authorization": f"Bearer {adm_tok}"}, json={
            "bank_name": "HDFC Bank", "account_holder_name": "Near4You Pvt Ltd", "account_number": "50200012345678", "ifsc_code": "HDFC0001234", "branch_name": "Chennai", "account_type": "CURRENT", "is_enabled": True
        })).json()["bank"]
        b2 = (await ac.post("/api/v1/admin/bank-deposits/banks", headers={"Authorization": f"Bearer {adm_tok}"}, json={
            "bank_name": "ICICI Bank", "account_holder_name": "Near4You Pvt Ltd", "account_number": "000105009999", "ifsc_code": "ICIC0000001", "is_enabled": False
        })).json()["bank"]

        # Retailer sees ONLY enabled bank
        ret_banks = (await ac.get("/api/v1/retailer/bank-deposits/banks", headers={"Authorization": f"Bearer {ret1_tok}"})).json()["banks"]
        assert [b["bank_ref_id"] for b in ret_banks] == [b1["bank_ref_id"]]

        # 2. Admin configures charges: ₹100 fixed + 18% GST -> ₹118 total debit on ₹50,000
        await ac.post("/api/v1/admin/bank-deposits/charges", headers={"Authorization": f"Bearer {adm_tok}"}, json={
            "fixed_charge": 100.0, "percent_charge": 0.0, "min_charge": 0.0, "max_charge": 0.0, "gst_percent": 18.0, "effective_date": date.today().isoformat(), "is_enabled": True
        })

        # 3. Retailer generates deposit slip for ₹50,000
        slip_res = await ac.post("/api/v1/retailer/bank-deposits", headers={"Authorization": f"Bearer {ret1_tok}"}, json={
            "company_deposit_bank_ref_id": b1["bank_ref_id"],
            "txn_amount": 50000,
            "source_bank_name": "SBI",
            "depositor_name": "Sathiya",
            "deposit_mode": "NEFT",
            "cheque_or_utr_no": "UTR50000XYZ",
            "deposit_date": date.today().isoformat(),
        })
        assert slip_res.status_code == 200
        slip = slip_res.json()["deposit"]
        assert slip["txn_status"] == "SLIP_GENERATED"
        assert slip["amount_in_words"] == "Rupees Fifty Thousand Only"
        assert slip["processing_charge"] == 100.0
        assert slip["gst_amount"] == 18.0
        assert slip["net_credit_amount"] == 49882.0

        # Duplicate UTR rejected
        dup_res = await ac.post("/api/v1/retailer/bank-deposits", headers={"Authorization": f"Bearer {ret1_tok}"}, json={
            "company_deposit_bank_ref_id": b1["bank_ref_id"], "txn_amount": 10000, "source_bank_name": "SBI", "depositor_name": "Sathiya", "deposit_mode": "NEFT", "cheque_or_utr_no": "UTR50000XYZ",
        })
        assert dup_res.status_code == 409

        # Cross-company retailer isolation
        iso_res = await ac.get(f"/api/v1/retailer/bank-deposits/{slip['slip_ref_id']}", headers={"Authorization": f"Bearer {ret2_tok}"})
        assert iso_res.status_code == 404

        # 4. Cannot approve before acknowledgement upload
        pre_appr = await ac.post(f"/api/v1/admin/bank-deposits/submissions/{slip['slip_ref_id']}/approve", headers={"Authorization": f"Bearer {adm_tok}"}, json={})
        assert pre_appr.status_code == 400

        # 5. Retailer uploads acknowledgement receipt
        up_res = await ac.post(
            f"/api/v1/retailer/bank-deposits/{slip['slip_ref_id']}/upload-ack",
            headers={"Authorization": f"Bearer {ret1_tok}"},
            files={"file": ("bank_ack.pdf", b"%PDF-1.4 test receipt", "application/pdf")},
            data={"utr_number": "UTR50000XYZ"},
        )
        assert up_res.status_code == 200
        assert up_res.json()["deposit"]["txn_status"] == "SUBMITTED"

        # 6. Admin approves -> credits ONLY net ₹49,882.00 to wallet (1000 + 49882 = 50882)
        appr_res = await ac.post(f"/api/v1/admin/bank-deposits/submissions/{slip['slip_ref_id']}/approve", headers={"Authorization": f"Bearer {adm_tok}"}, json={"admin_remarks": "Verified in HDFC statement"})
        assert appr_res.status_code == 200
        credited = appr_res.json()["deposit"]
        assert credited["txn_status"] == "CREDITED"
        assert credited["net_credit_amount"] == 49882.0
        assert credited["wallet_credit_ref"].startswith("DEPCR-")

        # Duplicate approval blocked
        dup_appr = await ac.post(f"/api/v1/admin/bank-deposits/submissions/{slip['slip_ref_id']}/approve", headers={"Authorization": f"Bearer {adm_tok}"}, json={})
        assert dup_appr.status_code == 409

    async with Session() as s:
        w = (await s.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == 101))).scalars().first()
        assert float(w.wallet_balance) == 50882.0
