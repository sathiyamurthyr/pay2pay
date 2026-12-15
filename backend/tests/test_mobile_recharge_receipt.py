import io
import uuid
from datetime import datetime, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from pypdf import PdfReader
from sqlalchemy import BigInteger
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from app.application.mobile_recharge_service import MobileRechargeService
from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.infrastructure.db.mobile_recharge_models import MobileRechargeTransactionModel
from app.infrastructure.db.models import (
    AdminUserModel,
    CompanyBrandingModel,
    CompanyContactModel,
    CompanyModel,
    RetailerModel,
    RoleModel,
    UserRoleModel,
    UserSessionModel,
    UserTypeModel,
)
from app.main import app


@pytest.fixture
async def receipt_db(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "mock")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    MobileRechargeService.reset_runtime_cache()
    tables = [
        CompanyModel.__table__,
        CompanyContactModel.__table__,
        CompanyBrandingModel.__table__,
        UserTypeModel.__table__,
        RoleModel.__table__,
        UserRoleModel.__table__,
        UserSessionModel.__table__,
        AdminUserModel.__table__,
        RetailerModel.__table__,
        MobileRechargeTransactionModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda sc: Base.metadata.create_all(sc, tables=tables))

    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    tid_uuid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    c1_id = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    r1_id, r2_id = uuid.uuid4(), uuid.uuid4()

    async with Session() as s:
        s.add(UserTypeModel(user_type_ref_id=2, user_type_code="RETAILER", user_type_name="Retailer", code="RETAILER", name="Retailer"))
        s.add(
            CompanyModel(
                id=1,
                public_id=c1_id,
                company_ref_id=1,
                tenant_ref_id=1,
                tenant_id=tid_uuid,
                tenant_code="NEAR4YOU",
                company_code="NEAR4YOU",
                company_name="SATHUS TECHNOLOGY PRIVATE LIMITED",
                legal_name="SATHUS TECHNOLOGY PRIVATE LIMITED",
                display_name="Near4You",
                website="https://near4you.store",
                cin_number="U72900TN2020PTC123456",
                gst_number="33AABCS1234F1Z5",
                status="ACTIVE",
            )
        )
        s.add(
            CompanyBrandingModel(
                company_id=c1_id,
                tenant_id=tid_uuid,
                logo_url="/branding/logo.svg",
                favicon_url="/branding/near4you-favicon.png",
                primary_colour="#A20A3A",
                secondary_colour="#FF9933",
            )
        )
        s.add(
            CompanyContactModel(
                company_id=c1_id,
                tenant_id=tid_uuid,
                primary_contact="Support Desk",
                mobile="+91 98400 11223",
                support_phone="+91 44 4000 1234",
                email="support@near4you.store",
                support_email="support@near4you.store",
            )
        )
        s.add(
            RetailerModel(
                id=101,
                public_id=r1_id,
                retailer_ref_id=101,
                tenant_ref_id=1,
                tenant_id=tid_uuid,
                company_id=c1_id,
                company_ref_id=1,
                retailer_code="N4Y-RET-101",
                owner_name="Arun Kumar",
                store_name="Arun Telecom World",
                legal_name="Arun Telecom World",
                status="ACTIVE",
            )
        )
        s.add(
            RetailerModel(
                id=102,
                public_id=r2_id,
                retailer_ref_id=102,
                tenant_ref_id=1,
                tenant_id=tid_uuid,
                company_id=c1_id,
                company_ref_id=1,
                retailer_code="N4Y-RET-102",
                owner_name="Other Retailer",
                store_name="Other Store",
                legal_name="Other Store",
                status="ACTIVE",
            )
        )

        now = datetime(2026, 12, 12, 11, 30, 0, tzinfo=timezone.utc)
        s.add(
            MobileRechargeTransactionModel(
                order_id="N4YPR202612120001",
                cmp_ref_id=1,
                user_type_ref_id=2,
                user_ref_id=101,
                retailer_uuid=r1_id,
                retailer_code="N4Y-RET-101",
                retailer_name="Arun Telecom World",
                service_mode="PREPAID",
                mobile_number="9840192837",
                masked_mobile="XXXXXX2837",
                operator_code="JIO",
                operator_name="Reliance Jio",
                earthlypath_op_code="156",
                circle_id="20",
                circle_name="Tamil Nadu",
                recharge_amount=199.0,
                service_fee=2.0,
                gst_amount=0.36,
                commission_amount=5.97,
                total_debit_amount=201.36,
                wallet_debit_txn_id="TID-99887766",
                wallet_debit_status="SUCCESS",
                operator_ref="JIOOPREF554433",
                status="SUCCESS",
                status_message="Transaction Successful",
                execution_environment="DEV",
                execution_mode="MOCK",
                is_mock=True,
                created_at=now,
                completed_at=now,
            )
        )
        s.add(
            MobileRechargeTransactionModel(
                order_id="N4YPO202612120002",
                cmp_ref_id=1,
                user_type_ref_id=2,
                user_ref_id=101,
                retailer_uuid=r1_id,
                retailer_code="N4Y-RET-101",
                retailer_name="Arun Telecom World",
                service_mode="POSTPAID",
                mobile_number="9884011223",
                masked_mobile="XXXXXX1223",
                operator_code="AIRTEL_POSTPAID",
                operator_name="Airtel Postpaid",
                earthlypath_op_code="182",
                circle_id="20",
                circle_name="Tamil Nadu",
                recharge_amount=799.0,
                service_fee=5.0,
                gst_amount=0.90,
                commission_amount=4.0,
                total_debit_amount=804.90,
                wallet_debit_txn_id="TID-POST-2233",
                wallet_debit_status="SUCCESS",
                operator_ref="AIRTELPP1122",
                status="SUCCESS",
                status_message="Postpaid Bill Paid",
                execution_environment="DEV",
                execution_mode="MOCK",
                is_mock=True,
                created_at=now,
                completed_at=now,
            )
        )
        s.add(
            MobileRechargeTransactionModel(
                order_id="N4YPR202612120003",
                cmp_ref_id=1,
                user_type_ref_id=2,
                user_ref_id=101,
                retailer_uuid=r1_id,
                retailer_code="N4Y-RET-101",
                retailer_name="Arun Telecom World",
                service_mode="PREPAID",
                mobile_number="9840192837",
                masked_mobile="XXXXXX2837",
                operator_code="JIO",
                operator_name="Reliance Jio",
                earthlypath_op_code="156",
                circle_id="20",
                circle_name="Tamil Nadu",
                recharge_amount=299.0,
                total_debit_amount=299.0,
                wallet_debit_txn_id="TID-PEND-3344",
                status="PENDING",
                status_message="Awaiting operator confirmation.",
                execution_environment="DEV",
                execution_mode="MOCK",
                is_mock=True,
                created_at=now,
            )
        )
        await s.commit()

    async def override_get_db():
        async with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    MobileRechargeService._tables_created = True
    yield {"r1": r1_id, "r2": r2_id}
    app.dependency_overrides.clear()
    MobileRechargeService.reset_runtime_cache()
    await engine.dispose()


def _hdr(sub_id, rref, rcode):
    tok = create_access_token(
        subject=str(sub_id),
        tenant_id="93538c98-0b19-493c-a247-4cdb02a46c68",
        roles=["RETAILER"],
        company_ref_id=1,
        user_type_ref_id=2,
        retailer_ref_id=rref,
        retailer_code=rcode,
    )
    return {"Authorization": f"Bearer {tok}"}


@pytest.mark.asyncio
async def test_recharge_success_receipt_data_pdf_qr_and_isolation(receipt_db):
    ids = receipt_db
    r1_hdr = _hdr(ids["r1"], 101, "N4Y-RET-101")
    r2_hdr = _hdr(ids["r2"], 102, "N4Y-RET-102")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Prepaid Success Receipt Data
        res = await client.get(
            "/api/v1/mobile-recharge/transactions/N4YPR202612120001/receipt-data",
            headers=r1_hdr,
        )
        assert res.status_code == 200
        body = res.json()
        t = body["transaction"]
        b = body["brand"]
        v = body["verification"]

        assert body["receipt_title"] == "MOBILE RECHARGE RECEIPT"
        assert b["display_name"] == "Near4You"
        assert b["support_phone"] == "+91 44 4000 1234"
        assert b["support_email"] == "support@near4you.store"
        assert b["website"] == "https://near4you.store"
        # No company legal details or financial summary fields exposed
        for forbidden_key in ("company_name", "legal_name", "cin", "gstin", "headquarters"):
            assert forbidden_key not in b
        for forbidden_fin in ("gst_amount", "tds_amount", "commission_amount", "total_debit_amount", "service_fee"):
            assert forbidden_fin not in t

        assert t["mobile_number"] == "9840192837"
        assert "X" not in t["mobile_number"]
        assert t["retailer_name"] == "Arun Telecom World"
        assert t["retailer_id"] == "N4Y-RET-101"
        assert t["tid"] == "TID-99887766"
        assert t["order_id"] == "N4YPR202612120001"
        assert t["service_type_label"] == "Prepaid Recharge"
        assert t["operator_name"] == "Reliance Jio"
        assert t["operator_ref"] == "JIOOPREF554433"
        assert t["status"] == "SUCCESS"
        assert v["qr_data_uri"].startswith("data:image/png;base64,")
        assert "/r/" in v["verify_url"]
        # QR URL must not expose unmasked customer mobile or sensitive data
        assert "9840192837" not in v["verify_url"]

        # 2. Download A4 PDF for Prepaid Success
        pdf_res = await client.get(
            "/api/v1/mobile-recharge/transactions/N4YPR202612120001/receipt-pdf",
            headers=r1_hdr,
        )
        assert pdf_res.status_code == 200
        assert pdf_res.headers["content-type"] == "application/pdf"
        assert "Near4You_Recharge_Receipt_TID-99887766.pdf" in pdf_res.headers["content-disposition"]
        assert pdf_res.content.startswith(b"%PDF")

        reader = PdfReader(io.BytesIO(pdf_res.content))
        assert len(reader.pages) == 1
        pdf_text = reader.pages[0].extract_text()
        assert "Near4You" in pdf_text
        assert "MOBILE RECHARGE RECEIPT" in pdf_text
        assert "Recharge Successful" in pdf_text
        assert "9840192837" in pdf_text
        assert "Arun Telecom World" in pdf_text
        assert "N4Y-RET-101" in pdf_text
        assert "TID-99887766" in pdf_text
        assert "N4YPR202612120001" in pdf_text
        assert "Reliance Jio" in pdf_text
        assert "JIOOPREF554433" in pdf_text
        assert "support@near4you.store" in pdf_text
        # Zero registered company name or Financial Summary in PDF
        assert "SATHUS TECHNOLOGY" not in pdf_text
        assert "33AABCS1234F1Z5" not in pdf_text
        assert "Commission" not in pdf_text
        assert "Financial Summary" not in pdf_text

        # 3. Postpaid Success Receipt Data & PDF
        pp_res = await client.get(
            "/api/v1/mobile-recharge/transactions/N4YPO202612120002/receipt-data",
            headers=r1_hdr,
        )
        assert pp_res.status_code == 200
        assert pp_res.json()["transaction"]["service_type_label"] == "Postpaid Payment"
        assert pp_res.json()["transaction"]["mobile_number"] == "9884011223"

        # 4. Pending transaction must NOT show Recharge Successful in PDF
        pend_pdf = await client.get(
            "/api/v1/mobile-recharge/transactions/N4YPR202612120003/receipt-pdf",
            headers=r1_hdr,
        )
        assert pend_pdf.status_code == 200
        pend_text = PdfReader(io.BytesIO(pend_pdf.content)).pages[0].extract_text()
        assert "Recharge Successful" not in pend_text
        assert "Transaction Pending" in pend_text

        # 5. Tenant/Retailer isolation: another retailer gets 404
        iso_res = await client.get(
            "/api/v1/mobile-recharge/transactions/N4YPR202612120001/receipt-data",
            headers=r2_hdr,
        )
        assert iso_res.status_code == 404

        # 6. Public QR Verification endpoint resolves encrypted opaque capability token
        qr_res = await client.get(f"/api/v1/public/receipt/{v['verify_token']}")
        assert qr_res.status_code == 200
        qr_body = qr_res.json()
        assert qr_body["valid"] is True
        assert qr_body["receiptType"] == "MOBILE_RECHARGE"
        assert qr_body["orderId"] == "N4YPR202612120001"
        assert qr_body["status"] == "SUCCESS"
        assert qr_body["maskedMobile"] == "XXXXXX2837"
        assert "mobile_number" not in qr_body
        assert "SATHUS TECHNOLOGY" not in str(qr_body)
