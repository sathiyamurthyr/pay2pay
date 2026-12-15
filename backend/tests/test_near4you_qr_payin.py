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

from app.application.unisus_pay_service import UnisusPayService
from app.application.qr_receipt_ocr_service import QrReceiptOcrService, NOT_DETECTED
from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.infrastructure.db.models import (
    AdminUserModel,
    CompanyModel,
    RetailerModel,
    RetailerWalletModel,
    RoleModel,
    TopupRequestModel,
    UserRoleModel,
    UserSessionModel,
    UserTypeModel,
)
from app.infrastructure.db.unisus_pay_models import (
    UnisusPayConfigModel,
    UnisusPayPaymentRequestModel,
    UnisusPayQrCodeModel,
    UnisusQrMdrConfigModel,
    UnisusQrReceiptSubmissionModel,
)
from app.main import app


@pytest.fixture
async def near4you_qr_db():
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
        TopupRequestModel.__table__,
        UnisusPayQrCodeModel.__table__,
        UnisusPayPaymentRequestModel.__table__,
        UnisusPayConfigModel.__table__,
        UnisusQrMdrConfigModel.__table__,
        UnisusQrReceiptSubmissionModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda sc: Base.metadata.create_all(sc, tables=tables))

    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as s:
        tenant_id = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
        s.add(UserTypeModel(user_type_ref_id=1, user_type_code="ADMIN", user_type_name="Admin", code="ADMIN", name="Admin"))
        s.add(UserTypeModel(user_type_ref_id=2, user_type_code="RETAILER", user_type_name="Retailer", code="RETAILER", name="Retailer"))

        c1_id = uuid.UUID("c1111111-1111-1111-1111-111111111111")
        c2_id = uuid.UUID("b1e02b56-7742-4549-a4ef-31f5378f00a8")
        c47_id = uuid.UUID("ea4d39d8-b7c1-471c-a59f-daf98ba648f1")
        s.add(CompanyModel(id=1, public_id=c1_id, company_ref_id=1, tenant_ref_id=1, tenant_id=tenant_id, tenant_code="NEAR4YOU", company_code="NEAR4YOU", company_name="SATHUS TECHNOLOGY PRIVATE LIMITED", legal_name="SATHUS TECHNOLOGY PRIVATE LIMITED", display_name="Near4You", gst_number="29AABCS1234F1Z5", status="ACTIVE"))
        s.add(CompanyModel(id=2, public_id=c2_id, company_ref_id=2, tenant_ref_id=1, tenant_id=tenant_id, tenant_code="SMSPAY", company_code="SMSPAY", company_name="INSPEL TECHNOLOGIES SOLUTIONS PVT", legal_name="INSPEL TECHNOLOGIES SOLUTIONS PVT", display_name="SMSPAY", status="ACTIVE"))
        s.add(CompanyModel(id=47, public_id=c47_id, company_ref_id=47, tenant_ref_id=1, tenant_id=tenant_id, tenant_code="PAY2PAY", company_code="PAY2PAY", company_name="SUPER REX PRODUCTS PRIVATE LIMITED", legal_name="SUPER REX PRODUCTS PRIVATE LIMITED", display_name="Pay2Pay", status="ACTIVE"))

        adm1_id = uuid.uuid4()
        adm2_id = uuid.uuid4()
        adm47_id = uuid.uuid4()
        s.add(AdminUserModel(id=1, public_id=adm1_id, admin_user_ref_id=1, tenant_ref_id=1, tenant_id=tenant_id, company_id=c1_id, company_ref_id=1, username="n4y_adm", email="admin@near4you.store", full_name="Near4You Admin", hashed_password="x", user_type="ADMIN", status="ACTIVE"))
        s.add(AdminUserModel(id=2, public_id=adm2_id, admin_user_ref_id=2, tenant_ref_id=1, tenant_id=tenant_id, company_id=c2_id, company_ref_id=2, username="sms_adm", email="admin@smspay.in", full_name="SMSPAY Admin", hashed_password="x", user_type="ADMIN", status="ACTIVE"))
        s.add(AdminUserModel(id=47, public_id=adm47_id, admin_user_ref_id=47, tenant_ref_id=1, tenant_id=tenant_id, company_id=c47_id, company_ref_id=47, username="p2p_adm", email="admin@pay2pay.in", full_name="Pay2Pay Admin", hashed_password="x", user_type="ADMIN", status="ACTIVE"))

        r1_id = uuid.uuid4()
        r1b_id = uuid.uuid4()
        r2_id = uuid.uuid4()
        r47_id = uuid.uuid4()
        s.add(RetailerModel(id=101, public_id=r1_id, retailer_ref_id=101, tenant_ref_id=1, tenant_id=tenant_id, company_id=c1_id, company_ref_id=1, retailer_code="N4Y-101", owner_name="N4Y Retailer One", store_name="N4Y Store 1", legal_name="N4Y Store 1", status="ACTIVE"))
        s.add(RetailerModel(id=102, public_id=r1b_id, retailer_ref_id=102, tenant_ref_id=1, tenant_id=tenant_id, company_id=c1_id, company_ref_id=1, retailer_code="N4Y-102", owner_name="N4Y Retailer Two", store_name="N4Y Store 2", legal_name="N4Y Store 2", status="ACTIVE"))
        s.add(RetailerModel(id=201, public_id=r2_id, retailer_ref_id=201, tenant_ref_id=1, tenant_id=tenant_id, company_id=c2_id, company_ref_id=2, retailer_code="SMS-201", owner_name="SMS Retailer", store_name="SMS Store", legal_name="SMS Store", status="ACTIVE"))
        s.add(RetailerModel(id=471, public_id=r47_id, retailer_ref_id=471, tenant_ref_id=1, tenant_id=tenant_id, company_id=c47_id, company_ref_id=47, retailer_code="P2P-471", owner_name="P2P Retailer", store_name="P2P Store", legal_name="P2P Store", status="ACTIVE"))

        s.add(RetailerWalletModel(id=1, public_id=uuid.uuid4(), tenant_id=tenant_id, company_id=c1_id, retailer_id=r1_id, user_ref_id=101, user_type_ref_id=2, wallet_balance=500.0))
        s.add(UnisusPayConfigModel(id=1, service_name="UNISUSPAY"))
        s.add(UnisusPayQrCodeModel(id=1, qr_id="QR0001", title="Near4You Main QR", qr_image_base64="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", is_default_qr=True, is_active=True))
        await s.commit()

    async def override_get_db():
        async with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    UnisusPayService._tables_ready = True
    yield Session, {
        "adm1": adm1_id,
        "adm2": adm2_id,
        "adm47": adm47_id,
        "r1": r1_id,
        "r1b": r1b_id,
        "r2": r2_id,
        "r47": r47_id,
    }
    app.dependency_overrides.clear()
    await engine.dispose()


def _auth_header(
    sub_id: uuid.UUID,
    user_type: str,
    company_ref_id: int,
    company_id: str,
    retailer_ref_id: int | None = None,
    retailer_code: str | None = None,
):
    tid = "93538c98-0b19-493c-a247-4cdb02a46c68"
    utype_ref = 1 if user_type == "ADMIN" else 2
    tok = create_access_token(
        subject=str(sub_id),
        tenant_id=tid,
        roles=[user_type],
        company_ref_id=company_ref_id,
        user_type_ref_id=utype_ref,
        retailer_ref_id=retailer_ref_id,
        retailer_code=retailer_code,
    )
    return {"Authorization": f"Bearer {tok}"}


@pytest.mark.asyncio
async def test_company_isolation_only_near4you_allowed(near4you_qr_db):
    _, ids = near4you_qr_db
    c1 = "c1111111-1111-1111-1111-111111111111"
    c2 = "b1e02b56-7742-4549-a4ef-31f5378f00a8"
    c47 = "ea4d39d8-b7c1-471c-a59f-daf98ba648f1"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Near4You retailer allowed
        res = await client.get("/api/v1/unisus/qrs", headers=_auth_header(ids["r1"], "RETAILER", 1, c1, 101, "N4Y-101"))
        assert res.status_code == 200
        assert len(res.json()["data"]["qrs"]) == 1

        # SMSPAY & Pay2Pay retailers blocked (403)
        for uid, cid, cref, rref, rcode in [
            (ids["r2"], c2, 2, 201, "SMS-201"),
            (ids["r47"], c47, 47, 471, "P2P-471"),
        ]:
            h = _auth_header(uid, "RETAILER", cref, cid, rref, rcode)
            assert (await client.get("/api/v1/unisus/qrs", headers=h)).status_code == 403
            assert (await client.get("/api/v1/unisus/mdr-preview?amount=1000", headers=h)).status_code == 403
            assert (await client.get("/api/v1/unisus/payment-requests", headers=h)).status_code == 403

        # SMSPAY & Pay2Pay admins blocked (403)
        for uid, cid, cref in [(ids["adm2"], c2, 2), (ids["adm47"], c47, 47)]:
            h = _auth_header(uid, "ADMIN", cref, cid)
            assert (await client.get("/api/v1/unisus/admin/mdr-config", headers=h)).status_code == 403
            assert (await client.get("/api/v1/unisus/admin/transactions", headers=h)).status_code == 403
            assert (await client.get("/api/v1/unisus/balance", headers=h)).status_code == 403


@pytest.mark.asyncio
async def test_near4you_qr_payin_mdr_submit_webhook_and_statement(near4you_qr_db, monkeypatch):
    Session, ids = near4you_qr_db
    c1 = "c1111111-1111-1111-1111-111111111111"
    adm_headers = _auth_header(ids["adm1"], "ADMIN", 1, c1)
    r1_headers = _auth_header(ids["r1"], "RETAILER", 1, c1, 101, "N4Y-101")
    r1b_headers = _auth_header(ids["r1b"], "RETAILER", 1, c1, 102, "N4Y-102")

    mock_submit = AsyncMock(return_value={
        "code": 200,
        "status": True,
        "data": {"id": 88801, "payment_request_id": "88801", "status": "PENDING"},
        "msg": "Submitted to UnisusPay",
    })
    monkeypatch.setattr(UnisusPayService, "_make_api_request", mock_submit)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Admin configures MDR: 1.5% + Rs 5 fixed + 18% GST
        cfg_res = await client.post(
            "/api/v1/unisus/admin/mdr-config",
            headers=adm_headers,
            json={"mdr_percent": 1.5, "fixed_charge": 5.0, "gst_percent": 18.0, "is_enabled": True},
        )
        assert cfg_res.status_code == 200
        assert cfg_res.json()["config"]["mdr_percent"] == 1.5

        # 2. Retailer previews MDR for 1000
        prev_res = await client.get("/api/v1/unisus/mdr-preview?amount=1000", headers=r1_headers)
        assert prev_res.status_code == 200
        prev = prev_res.json()
        assert prev["mdr_amount"] == 20.0
        assert prev["gst_amount"] == 3.6
        assert prev["total_charges"] == 23.6
        assert prev["net_amount"] == 976.4

        # 3. Retailer 1 submits QR payment request
        sub_res = await client.post(
            "/api/v1/unisus/submit-payment-request",
            headers=r1_headers,
            json={
                "amount": 1000,
                "reference_no": "UTR99887766",
                "qr_id": "QR0001",
                "receipt_image": "data:image/png;base64,AAAA",
                "note": "Test QR payin",
            },
        )
        assert sub_res.status_code == 200
        sub_data = sub_res.json()
        assert sub_data["payment_request_id"] == "88801"

        # 4. Retailer 2 cannot see Retailer 1's transaction
        r2_hist = await client.get("/api/v1/unisus/payment-requests", headers=r1b_headers)
        assert r2_hist.status_code == 200
        assert len(r2_hist.json()["items"]) == 0

        # 5. Retailer 1 sees transaction with MDR snapshot
        r1_hist = await client.get("/api/v1/unisus/payment-requests", headers=r1_headers)
        assert r1_hist.status_code == 200
        assert len(r1_hist.json()["items"]) == 1
        assert r1_hist.json()["items"][0]["net_amount"] == 976.4
        tx_id = r1_hist.json()["items"][0]["id"]

        # 6. Webhook marks SUCCESS -> credits net_amount (976.4) to wallet (500 + 976.4 = 1476.4)
        wh_res = await client.post(
            "/api/v1/unisus/webhook",
            json={
                "event": "PAYMENT_REQUEST_STATUS",
                "payment_request_id": "88801",
                "reference_no": "UTR99887766",
                "amount": 1000,
                "status": "SUCCESS",
                "admin_remark": "Settled by bank",
            },
        )
        assert wh_res.status_code == 200

        async with Session() as s:
            wallet = (await s.execute(select(RetailerWalletModel).where(RetailerWalletModel.user_ref_id == 101))).scalar_one()
            assert float(wallet.wallet_balance) == pytest.approx(1476.4)

        # 7. Admin views filtered transactions & generates MDR statement
        adm_tx = await client.get("/api/v1/unisus/admin/transactions?status=SUCCESS&reference_no=UTR99887766", headers=adm_headers)
        assert adm_tx.status_code == 200
        assert len(adm_tx.json()["items"]) == 1
        assert adm_tx.json()["items"][0]["retailer_code"] == "N4Y-101"

        stmt_res = await client.get(f"/api/v1/unisus/admin/transactions/{tx_id}/statement", headers=adm_headers)
        assert stmt_res.status_code == 200
        stmt = stmt_res.json()["statement"]
        assert stmt["display_name"] == "Near4You"
        assert stmt["gross_amount"] == 1000.0
        assert stmt["total_charges"] == 23.6
        assert stmt["net_settlement_amount"] == 976.4


@pytest.mark.asyncio
async def test_admin_qr_sync_3_per_day_limit_and_retailer_db_read(near4you_qr_db, monkeypatch):
    _, ids = near4you_qr_db
    c1 = "c1111111-1111-1111-1111-111111111111"
    adm_headers = _auth_header(ids["adm1"], "ADMIN", 1, c1)
    r1_headers = _auth_header(ids["r1"], "RETAILER", 1, c1, 101, "N4Y-101")

    mock_qr = AsyncMock(return_value={
        "code": 200,
        "data": {
            "is_default_qr": True,
            "qrs": [
                {"qr_id": "QR9001", "title": "Admin Generated QR", "qr_image_base64": "AAAA"}
            ],
        },
        "msg": "QR fetched",
    })
    monkeypatch.setattr(UnisusPayService, "_make_api_request", mock_qr)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for expected_used in (1, 2, 3):
            res = await client.post("/api/v1/unisus/sync-qrs", headers=adm_headers)
            assert res.status_code == 200
            assert res.json()["sync_status"]["used_today"] == expected_used
            assert res.json()["sync_status"]["remaining_today"] == 3 - expected_used

        # 4th call same day is blocked with HTTP 429
        res4 = await client.post("/api/v1/unisus/sync-qrs", headers=adm_headers)
        assert res4.status_code == 429

        # Retailer reads stored QR from DB without hitting external API again
        calls_before = mock_qr.call_count
        ret_res = await client.get("/api/v1/unisus/qrs", headers=r1_headers)
        assert ret_res.status_code == 200
        assert ret_res.json()["data"]["qrs"][0]["qr_id"] == "QR9001"
        assert mock_qr.call_count == calls_before


def test_qr_receipt_ocr_parser_extracts_and_marks_missing_not_detected():
    sample_text = """
    PhonePe Payment Successful
    ₹ 2,500.00
    To: SATHUS TECHNOLOGY PRIVATE LIMITED
    From: Sathiyamurthy R
    UPI ID: sathiya@okicici
    Transaction ID: T2411292105123456
    UTR: 433412345678
    29 Nov 2026 09:05 PM
    HDFC Bank
    """
    parsed = QrReceiptOcrService.parse_receipt_text(sample_text, [("433412345678", 92.0)], "pytesseract")
    d = parsed["ocr_data"]
    assert d["amount"] == "2500.00"
    assert d["transaction_id"] == "T2411292105123456"
    assert d["utr_number"] == "433412345678"
    assert d["upi_id"] == "sathiya@okicici"
    assert d["payer_name"] == "Sathiyamurthy R"
    assert d["payee_name"] == "SATHUS TECHNOLOGY PRIVATE LIMITED"
    assert d["payment_status"] == "Success"
    assert d["bank_name"] == "HDFC Bank"
    assert d["remarks"] == NOT_DETECTED

    # Also verify standalone / misread currency symbol amount (common on GPay/PhonePe screenshots)
    standalone_text = """
    Paid to Near4You
    500
    Completed
    29 Nov 2026, 10:15 PM
    UPI transaction ID
    433499887766
    """
    parsed2 = QrReceiptOcrService.parse_receipt_text(standalone_text, [("500", 90.0)], "pytesseract")
    assert parsed2["ocr_data"]["amount"] == "500.00"

    gpay_misread_glyph = """
    To VINOTHINI V
    Z100
    Completed
    26 Aug 2026, 9:01am
    UPI transaction ID
    660444470300
    """
    parsed3 = QrReceiptOcrService.parse_receipt_text(gpay_misread_glyph, [("Z100", 88.0)], "pytesseract")
    assert parsed3["ocr_data"]["amount"] == "100.00"

    gpay_rupee_as_2 = """
    To VINOTHINI V
    2100
    Completed
    26 Aug 2026, 9:01am
    """
    parsed4 = QrReceiptOcrService.parse_receipt_text(gpay_rupee_as_2, [("2100", 90.0)], "pytesseract")
    assert parsed4["ocr_data"]["amount"] == "100.00"


@pytest.mark.asyncio
async def test_receipt_ocr_upload_confirm_duplicate_isolation_and_admin_verify(near4you_qr_db, tmp_path, monkeypatch):
    import json
    from app.application import qr_receipt_ocr_service as mod

    monkeypatch.setattr(mod, "STORAGE_ROOT", tmp_path)
    _, ids = near4you_qr_db
    c1 = "c1111111-1111-1111-1111-111111111111"
    c2 = "b1e02b56-7742-4549-a4ef-31f5378f00a8"
    adm_headers = _auth_header(ids["adm1"], "ADMIN", 1, c1)
    r1_headers = _auth_header(ids["r1"], "RETAILER", 1, c1, 101, "N4Y-101")
    r1b_headers = _auth_header(ids["r1b"], "RETAILER", 1, c1, 102, "N4Y-102")
    sms_headers = _auth_header(ids["r2"], "RETAILER", 2, c2, 201, "SMS-201")

    fake_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    monkeypatch.setattr(
        QrReceiptOcrService,
        "extract_receipt_data",
        classmethod(lambda cls, raw_bytes, ext: {
            "ocr_data": {
                "transaction_id": "TXN-OCR-111",
                "utr_number": "433400001111",
                "amount": "1500.00",
                "upi_id": "ret1@okaxis",
                "payer_name": "Retailer One",
                "payee_name": "Near4You",
                "payment_date": "29/11/2026",
                "payment_time": "09:10 PM",
                "payment_status": "Success",
                "bank_name": "Axis Bank",
                "payment_method": "UPI",
                "remarks": "Not Detected",
            },
            "confidence_scores": {"utr_number": 94.0, "amount": 96.0, "overall": 95.0},
            "ocr_engine": "pytesseract",
        }),
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Invalid extension rejected
        bad = await client.post(
            "/api/v1/unisus/receipts/ocr-extract",
            headers=r1_headers,
            files={"file": ("hack.exe", b"MZ123", "application/octet-stream")},
        )
        assert bad.status_code == 422

        # 2. SMSPAY retailer blocked (403)
        blocked = await client.post(
            "/api/v1/unisus/receipts/ocr-extract",
            headers=sms_headers,
            files={"file": ("rcpt.png", fake_png, "image/png")},
        )
        assert blocked.status_code == 403

        # 3. Near4You retailer extracts OCR
        ext_res = await client.post(
            "/api/v1/unisus/receipts/ocr-extract",
            headers=r1_headers,
            files={"file": ("rcpt.png", fake_png, "image/png")},
        )
        assert ext_res.status_code == 200
        ocr_data = ext_res.json()["ocr_data"]
        scores = ext_res.json()["confidence_scores"]
        confirmed = {**ocr_data, "amount": "1500.00", "remarks": "Confirmed by retailer"}

        # 4. Submit receipt -> status must be PENDING_VERIFICATION (never auto-verified)
        sub_res = await client.post(
            "/api/v1/unisus/receipts/submit",
            headers=r1_headers,
            files={"file": ("rcpt.png", fake_png, "image/png")},
            data={
                "ocr_data_json": json.dumps(ocr_data),
                "confidence_scores_json": json.dumps(scores),
                "confirmed_data_json": json.dumps(confirmed),
            },
        )
        assert sub_res.status_code == 200
        sub = sub_res.json()["submission"]
        assert sub["verification_status"] == "PENDING_VERIFICATION"
        sub_ref = sub["submission_ref"]

        # 5. Duplicate UTR blocked (422)
        dup_res = await client.post(
            "/api/v1/unisus/receipts/submit",
            headers=r1_headers,
            files={"file": ("rcpt.png", fake_png, "image/png")},
            data={
                "ocr_data_json": json.dumps(ocr_data),
                "confidence_scores_json": json.dumps(scores),
                "confirmed_data_json": json.dumps(confirmed),
            },
        )
        assert dup_res.status_code == 422

        # 6. Retailer 2 cannot list or view Retailer 1's receipt file
        r2_list = await client.get("/api/v1/unisus/receipts", headers=r1b_headers)
        assert r2_list.status_code == 200
        assert len(r2_list.json()["items"]) == 0
        assert (await client.get(f"/api/v1/unisus/receipts/{sub_ref}/file", headers=r1b_headers)).status_code == 403

        # 7. Retailer 1 & Admin can view original receipt file & data_url preview
        assert (await client.get(f"/api/v1/unisus/receipts/{sub_ref}/file", headers=r1_headers)).status_code == 200
        assert (await client.get(f"/api/v1/unisus/receipts/{sub_ref}/file", headers=adm_headers)).status_code == 200
        prev_file = await client.get(f"/api/v1/unisus/receipts/{sub_ref}/preview", headers=r1_headers)
        assert prev_file.status_code == 200
        assert prev_file.json()["data_url"].startswith("data:image/png;base64,")

        # 8. Admin searches & verifies submission
        adm_list = await client.get("/api/v1/unisus/admin/receipts?search=433400001111", headers=adm_headers)
        assert adm_list.status_code == 200
        assert len(adm_list.json()["items"]) == 1

        ver_res = await client.post(
            f"/api/v1/unisus/admin/receipts/{sub_ref}/verify",
            headers=adm_headers,
            json={"action": "VERIFIED", "admin_remarks": "Verified against bank statement"},
        )
        assert ver_res.status_code == 200
        assert ver_res.json()["submission"]["verification_status"] == "VERIFIED"


@pytest.mark.asyncio
async def test_qr_down_handling_non_png_formats_quota_and_balance_fallback(near4you_qr_db, monkeypatch):
    _, ids = near4you_qr_db
    c1 = "c1111111-1111-1111-1111-111111111111"
    adm_headers = _auth_header(ids["adm1"], "ADMIN", 1, c1)
    r1_headers = _auth_header(ids["r1"], "RETAILER", 1, c1, 101, "N4Y-101")

    # 1. Partner returns QR DOWN (exact production case: 6abd00ba95dc2b4e7e01b04c)
    mock_down = AsyncMock(return_value={
        "code": 200,
        "data": {
            "is_default_qr": False,
            "qrs": [
                {"qr_id": "6abd00ba95dc2b4e7e01b04c", "title": "QR DOWN", "qr_image_base64": ""}
            ],
        },
        "msg": "QR fetched",
    })
    monkeypatch.setattr(UnisusPayService, "_make_api_request", mock_down)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        sync_res = await client.post("/api/v1/unisus/sync-qrs", headers=adm_headers)
        assert sync_res.status_code == 200
        body = sync_res.json()
        assert body["partner_qr_down"] is True
        assert body["active_count"] == 0
        assert body["down_count"] == 1
        # Quota must NOT be burned when partner returns QR DOWN
        assert body["sync_status"]["used_today"] == 0
        assert body["sync_status"]["remaining_today"] == 3

        # Admin sees terminal marked DOWN with diagnostic info and empty qr_data_url
        adm_qrs = await client.get("/api/v1/unisus/qrs", headers=adm_headers)
        assert adm_qrs.status_code == 200
        adm_body = adm_qrs.json()
        assert adm_body["partner_qr_down"] is True
        assert adm_body["data"]["qrs"][0]["qr_id"] == "6abd00ba95dc2b4e7e01b04c"
        assert adm_body["data"]["qrs"][0]["status"] == "DOWN"
        assert adm_body["data"]["qrs"][0]["is_available"] is False
        assert adm_body["data"]["qrs"][0]["qr_data_url"] == ""

        # Retailer gets 0 active QRs + partner_qr_down=True (no broken image)
        ret_qrs = await client.get("/api/v1/unisus/qrs", headers=r1_headers)
        assert ret_qrs.status_code == 200
        assert ret_qrs.json()["data"]["qrs"] == []
        assert ret_qrs.json()["partner_qr_down"] is True

        # Submitting payment against a DOWN terminal is blocked cleanly
        bad_sub = await client.post(
            "/api/v1/unisus/submit-payment-request",
            headers=r1_headers,
            json={
                "amount": 500,
                "reference_no": "UTR6ABD00001",
                "qr_id": "6abd00ba95dc2b4e7e01b04c",
                "receipt_image": "data:image/png;base64,AAAA",
            },
        )
        assert bad_sub.status_code == 422

        # 2. Balance failure (e.g. 403 User Not Whitelisted) falls back gracefully without 500
        monkeypatch.setattr(
            UnisusPayService,
            "_make_api_request",
            AsyncMock(return_value={"code": 403, "data": None, "msg": "User Not Whitelisted."}),
        )
        bal_res = await client.get("/api/v1/unisus/balance", headers=adm_headers)
        assert bal_res.status_code == 200
        bal_json = bal_res.json()
        assert bal_json["partner_available"] is False
        assert "User Not Whitelisted" in (bal_json["partner_error"] or "")

        # 3. Non-PNG formats (SVG, JPEG, HTTPS URL) preserve proper MIME / URL
        svg_payload = "<svg xmlns='http://www.w3.org/2000/svg' width='10' height='10'></svg>"
        wh_res = await client.post(
            "/api/v1/unisus/webhook",
            json={
                "event": "QR_CALLBACK",
                "is_default_qr": True,
                "qrs": [
                    {"qr_id": "QR_SVG", "title": "SVG QR", "qr_image_base64": svg_payload},
                    {"qr_id": "QR_URL", "title": "CDN QR", "qr_image_base64": "https://cdn.example.com/qr.png"},
                ],
            },
        )
        assert wh_res.status_code == 200
        qrs_ok = (await client.get("/api/v1/unisus/qrs", headers=r1_headers)).json()["data"]["qrs"]
        by_id = {q["qr_id"]: q for q in qrs_ok}
        assert by_id["QR_SVG"]["qr_data_url"].startswith("data:image/svg+xml;base64,")
        assert by_id["QR_SVG"]["is_available"] is True
        assert by_id["QR_URL"]["qr_data_url"] == "https://cdn.example.com/qr.png"
        assert by_id["QR_URL"]["is_available"] is True

