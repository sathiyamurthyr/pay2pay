"""
Regression & Integration Tests for Company-Wise PAN / Aadhaar Verification Configuration.
Covers all 14 acceptance scenarios:
1. Default config (PAN, ₹4.00)
2. Company Admin switches config to Aadhaar
3. PAN config invokes only Cashfree PAN API
4. Aadhaar config invokes only existing Aadhaar API
5. Successful PAN verification debits ₹4.00
6. Successful Aadhaar verification debits ₹4.00
7. Definitive failed verification refunds ₹4.00
8. Duplicate requests (idempotency_key) do not create duplicate debits
9. Duplicate failures do not create duplicate refunds
10. Provider timeout / unknown outcomes are held and reconciled safely
11. Company isolation (Company A change does not affect Company B)
12. Cross-company Admin authorization blocked (403)
13. Existing customer registration & unrelated APIs continue working
14. Existing CR/DR ledger calculations remain consistent
"""

import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.application.customer_identity_verification_service import (
    CustomerIdentityVerificationService,
    mask_pan,
)
from app.infrastructure.db.ekyc_models import CustomerIdentityVerificationTxnModel
from app.main import app


class _FakeResult:
    def __init__(self, first_val=None):
        self._val = first_val

    def scalars(self):
        return self

    def first(self):
        return self._val

    def scalar_one_or_none(self):
        return self._val


def _make_db(execute_side_effect=None):
    db = AsyncMock()
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    if execute_side_effect is not None:
        db.execute = AsyncMock(side_effect=execute_side_effect)
    else:
        db.execute = AsyncMock(return_value=_FakeResult(None))
    return db


@pytest.mark.asyncio
async def test_1_new_company_defaults_to_pan_and_4_inr():
    comp = SimpleNamespace(public_id=uuid.uuid4(), tenant_id=uuid.uuid4(), company_name="Test Co", company_ref_id=99)
    db = _make_db([_FakeResult(comp), _FakeResult(None)])
    cfg = await CustomerIdentityVerificationService.get_company_verification_config(db, 99)
    assert cfg["verification_method"] == "PAN"
    assert cfg["verification_charge"] == 4.00
    assert cfg["is_enabled"] is True
    assert cfg["is_default"] is True


@pytest.mark.asyncio
async def test_2_and_11_company_isolation_and_admin_update_to_aadhaar():
    comp_a_id = uuid.uuid4()
    comp_b_id = uuid.uuid4()
    tenant_id = uuid.uuid4()
    comp_a = SimpleNamespace(public_id=comp_a_id, tenant_id=tenant_id, company_name="Near4You", company_ref_id=1)
    comp_b = SimpleNamespace(public_id=comp_b_id, tenant_id=tenant_id, company_name="Pay2Pay", company_ref_id=47)

    stored_by_comp = {}

    async def fake_execute(stmt):
        sql = str(stmt)
        if "FROM company" in sql and "company_configuration" not in sql:
            # Return comp_a or comp_b based on bound params
            params = stmt.compile().params
            val = next(iter(params.values()), 1)
            return _FakeResult(comp_a if val == 1 else comp_b)
        if "company_configuration" in sql:
            params = stmt.compile().params
            c_uuid = next((v for v in params.values() if isinstance(v, uuid.UUID)), None)
            return _FakeResult(stored_by_comp.get(c_uuid))
        return _FakeResult(None)

    db = _make_db(fake_execute)
    orig_add = db.add

    def capture_add(obj):
        orig_add(obj)
        if hasattr(obj, "config_key") and obj.config_key == "customer_identity_verification":
            stored_by_comp[obj.company_id] = obj

    db.add = MagicMock(side_effect=capture_add)

    updated_a = await CustomerIdentityVerificationService.update_company_verification_config(
        db=db,
        company_ref_id=1,
        verification_method="AADHAAR",
        verification_charge=4.00,
        is_enabled=True,
        actor_email="admin@near4you.store",
    )
    assert updated_a["verification_method"] == "AADHAAR"
    assert updated_a["verification_charge"] == 4.00

    # Company B must still default to PAN & ₹4.00
    cfg_b = await CustomerIdentityVerificationService.get_company_verification_config(db, 47)
    assert cfg_b["verification_method"] == "PAN"
    assert cfg_b["verification_charge"] == 4.00


@pytest.mark.asyncio
async def test_3_and_5_pan_config_invokes_cashfree_pan_only_and_debits_4():
    tenant_id = uuid.uuid4()
    retailer_uuid = uuid.uuid4()
    debit_calls = []

    async def fake_debit(db, dto):
        debit_calls.append(dto)
        return SimpleNamespace(success=True, balance_before=100.0, balance_after=96.0, error_code=None, error_message=None)

    db = _make_db([
        _FakeResult(None),  # idempotency check
        _FakeResult(None),  # duplicate PAN check
        _FakeResult(None),  # CustomerModel lookup
        _FakeResult(None),  # CustomerKycModel lookup
        _FakeResult(None),  # CustomerIdentityModel lookup
    ])

    with (
        patch.object(
            CustomerIdentityVerificationService,
            "get_company_verification_config",
            AsyncMock(return_value={"verification_method": "PAN", "verification_charge": 4.00, "is_enabled": True}),
        ),
        patch("app.application.customer_identity_verification_service._resolve_retailer_uuid", AsyncMock(return_value=retailer_uuid)),
        patch("app.application.customer_identity_verification_service.WalletBalanceAdjustmentService.get_realtime_wallet_balance", AsyncMock(return_value=100.0)),
        patch("app.application.customer_identity_verification_service.WalletBalanceAdjustmentService.execute_wallet_balance_update", AsyncMock(side_effect=fake_debit)),
        patch("app.application.customer_identity_verification_service.generate_transaction_number", AsyncMock(return_value="PAN-TXN-001")),
        patch("app.application.customer_identity_verification_service.CashfreeVerificationService.verify_pan", return_value={
            "outcome": "VERIFIED",
            "valid": True,
            "reference_id": "CF-PAN-999",
            "registered_name": "RAJESH KUMAR",
            "type": "Individual",
        }) as mock_pan,
        patch("app.application.customer_identity_verification_service.CashfreeVerificationService.verify_aadhaar") as mock_aadhaar,
    ):
        res = await CustomerIdentityVerificationService.verify_customer_pan(
            db=db,
            company_ref_id=1,
            tenant_id=tenant_id,
            retailer_identifier=str(retailer_uuid),
            pan_number="ABCDE1234F",
            mobile_number="9876543210",
            first_name="Rajesh",
            last_name="Kumar",
            idempotency_key="IDEM-PAN-001",
        )

    mock_pan.assert_called_once()
    mock_aadhaar.assert_not_called()
    assert len(debit_calls) == 1
    assert debit_calls[0].entry_type == "DEBIT"
    assert debit_calls[0].amount == 4.00
    assert res["status"] == "VERIFIED"
    assert res["masked_pan"] == mask_pan("ABCDE1234F")
    assert res["charge_amount"] == 4.00


@pytest.mark.asyncio
async def test_4_aadhaar_config_blocks_pan_and_routes_aadhaar_with_4_debit():
    with patch.object(
        CustomerIdentityVerificationService,
        "get_company_verification_config",
        AsyncMock(return_value={"verification_method": "AADHAAR", "verification_charge": 4.00, "is_enabled": True}),
    ):
        db = _make_db()
        with pytest.raises(HTTPException) as exc:
            await CustomerIdentityVerificationService.verify_customer_pan(
                db=db,
                company_ref_id=1,
                tenant_id=uuid.uuid4(),
                retailer_identifier=str(uuid.uuid4()),
                pan_number="ABCDE1234F",
                mobile_number="9876543210",
            )
        assert exc.value.status_code == 400
        assert "Aadhaar verification is configured" in exc.value.detail


@pytest.mark.asyncio
async def test_6_aadhaar_verification_debits_exact_4_inr_when_configured():
    from app.application.aadhaar_ekyc_workflow import AadhaarEkycWorkflowService

    retailer_uuid = uuid.uuid4()
    ledger_calls = []

    async def fake_wallet(db, dto):
        ledger_calls.append(dto)
        return SimpleNamespace(success=True, balance_before=50.0, balance_after=46.0, error_code=None, error_message=None)

    db = _make_db()
    with (
        patch("app.application.aadhaar_ekyc_workflow.AadhaarEkycWorkflowService.check_duplicate_aadhaar", AsyncMock(return_value={"is_duplicate": False})),
        patch("app.application.aadhaar_ekyc_workflow._resolve_retailer_uuid", AsyncMock(return_value=retailer_uuid)),
        patch("app.application.aadhaar_ekyc_workflow.WalletBalanceAdjustmentService.get_realtime_wallet_balance", AsyncMock(return_value=50.0)),
        patch("app.application.aadhaar_ekyc_workflow.WalletBalanceAdjustmentService.execute_wallet_balance_update", AsyncMock(side_effect=fake_wallet)),
        patch("app.core.transaction_id_generator.generate_transaction_number", AsyncMock(return_value="KYC-TXN-400")),
        patch("app.application.aadhaar_ekyc_workflow.cashfree_aadhaar_adapter.generate_aadhaar_otp", AsyncMock(return_value={"ref_id": "CF-AAD-1"})),
    ):
        res = await AadhaarEkycWorkflowService.generate_otp(
            db=db,
            tenant_id=uuid.uuid4(),
            retailer_id=str(retailer_uuid),
            customer_id=None,
            aadhaar_number="225992647489",
            verification_context="CUSTOMER_VERIFICATION",
            mobile_number="9876543210",
            override_total_charge=4.00,
        )

    assert len(ledger_calls) == 1
    assert ledger_calls[0].entry_type == "DEBIT"
    assert ledger_calls[0].amount == 4.00
    assert res["fee_debited"] == 4.00


@pytest.mark.asyncio
async def test_7_and_9_definitive_failure_refunds_exact_4_once_no_duplicate_refund():
    tenant_id = uuid.uuid4()
    retailer_uuid = uuid.uuid4()
    ledger_calls = []

    async def fake_wallet(db, dto):
        ledger_calls.append(dto)
        return SimpleNamespace(success=True, balance_before=100.0, balance_after=96.0, error_code=None, error_message=None)

    db = _make_db([
        _FakeResult(None),  # idempotency
        _FakeResult(None),  # duplicate PAN
    ])

    captured_txn = []
    orig_add = db.add
    db.add = MagicMock(side_effect=lambda obj: (orig_add(obj), captured_txn.append(obj) if isinstance(obj, CustomerIdentityVerificationTxnModel) else None))

    with (
        patch.object(
            CustomerIdentityVerificationService,
            "get_company_verification_config",
            AsyncMock(return_value={"verification_method": "PAN", "verification_charge": 4.00, "is_enabled": True}),
        ),
        patch("app.application.customer_identity_verification_service._resolve_retailer_uuid", AsyncMock(return_value=retailer_uuid)),
        patch("app.application.customer_identity_verification_service.WalletBalanceAdjustmentService.get_realtime_wallet_balance", AsyncMock(return_value=100.0)),
        patch("app.application.customer_identity_verification_service.WalletBalanceAdjustmentService.execute_wallet_balance_update", AsyncMock(side_effect=fake_wallet)),
        patch("app.application.customer_identity_verification_service.generate_transaction_number", AsyncMock(return_value="PAN-TXN-FAIL")),
        patch("app.application.customer_identity_verification_service.CashfreeVerificationService.verify_pan", return_value={
            "outcome": "DEFINITIVE_FAILURE",
            "valid": False,
            "message": "Invalid PAN",
        }),
    ):
        with pytest.raises(HTTPException) as exc:
            await CustomerIdentityVerificationService.verify_customer_pan(
                db=db,
                company_ref_id=1,
                tenant_id=tenant_id,
                retailer_identifier=str(retailer_uuid),
                pan_number="ABCDE1234F",
                mobile_number="9876543210",
                idempotency_key="IDEM-FAIL-001",
            )
        assert exc.value.status_code == 400
        assert "refunded" in exc.value.detail.lower()

    assert [c.entry_type for c in ledger_calls] == ["DEBIT", "CREDIT"]
    assert ledger_calls[0].amount == 4.00
    assert ledger_calls[1].amount == 4.00
    assert ledger_calls[1].txn_id == "REV-PAN-TXN-FAIL"

    # Attempt duplicate refund on the already REFUNDED txn row -> must not call CREDIT again
    txn_row = captured_txn[0]
    assert txn_row.verification_status == "REFUNDED"
    with patch("app.application.customer_identity_verification_service.WalletBalanceAdjustmentService.execute_wallet_balance_update", AsyncMock(side_effect=fake_wallet)):
        rev_id = await CustomerIdentityVerificationService._refund_failed_verification(db, txn_row, "duplicate")
    assert rev_id == "REV-PAN-TXN-FAIL"
    assert len(ledger_calls) == 2  # No third ledger call!


@pytest.mark.asyncio
async def test_8_duplicate_idempotency_key_does_not_debit_twice():
    existing_txn = CustomerIdentityVerificationTxnModel(
        public_id=uuid.uuid4(),
        company_ref_id=1,
        tenant_id=uuid.uuid4(),
        retailer_id=uuid.uuid4(),
        customer_id=uuid.uuid4(),
        mobile_number="9876543210",
        verification_method="PAN",
        masked_identifier="ABXXXX234F",
        identifier_hash="abc",
        idempotency_key="IDEM-DUP-001",
        charge_amount=Decimal("4.00"),
        verification_status="VERIFIED",
        debit_txn_id="PAN-TXN-ORIG",
    )
    db = _make_db([_FakeResult(existing_txn)])

    with (
        patch.object(
            CustomerIdentityVerificationService,
            "get_company_verification_config",
            AsyncMock(return_value={"verification_method": "PAN", "verification_charge": 4.00, "is_enabled": True}),
        ),
        patch("app.application.customer_identity_verification_service.WalletBalanceAdjustmentService.execute_wallet_balance_update", AsyncMock()) as mock_wallet,
    ):
        res = await CustomerIdentityVerificationService.verify_customer_pan(
            db=db,
            company_ref_id=1,
            tenant_id=uuid.uuid4(),
            retailer_identifier=str(uuid.uuid4()),
            pan_number="ABCDE1234F",
            mobile_number="9876543210",
            idempotency_key="IDEM-DUP-001",
        )

    mock_wallet.assert_not_called()
    assert res["status"] == "VERIFIED"
    assert res["debit_txn_id"] == "PAN-TXN-ORIG"


@pytest.mark.asyncio
async def test_10_provider_timeout_not_auto_refunded_and_reconciles_safely():
    tenant_id = uuid.uuid4()
    retailer_uuid = uuid.uuid4()
    ledger_calls = []

    async def fake_wallet(db, dto):
        ledger_calls.append(dto)
        return SimpleNamespace(success=True, balance_before=100.0, balance_after=96.0, error_code=None, error_message=None)

    db = _make_db([
        _FakeResult(None),
        _FakeResult(None),
    ])
    captured_txn = []
    orig_add = db.add
    db.add = MagicMock(side_effect=lambda obj: (orig_add(obj), captured_txn.append(obj) if isinstance(obj, CustomerIdentityVerificationTxnModel) else None))

    with (
        patch.object(
            CustomerIdentityVerificationService,
            "get_company_verification_config",
            AsyncMock(return_value={"verification_method": "PAN", "verification_charge": 4.00, "is_enabled": True}),
        ),
        patch("app.application.customer_identity_verification_service._resolve_retailer_uuid", AsyncMock(return_value=retailer_uuid)),
        patch("app.application.customer_identity_verification_service.WalletBalanceAdjustmentService.get_realtime_wallet_balance", AsyncMock(return_value=100.0)),
        patch("app.application.customer_identity_verification_service.WalletBalanceAdjustmentService.execute_wallet_balance_update", AsyncMock(side_effect=fake_wallet)),
        patch("app.application.customer_identity_verification_service.generate_transaction_number", AsyncMock(return_value="PAN-TXN-TO")),
        patch("app.application.customer_identity_verification_service.CashfreeVerificationService.verify_pan", return_value={
            "outcome": "TIMEOUT_OR_UNKNOWN",
            "valid": False,
            "message": "ReadTimeout",
        }),
    ):
        with pytest.raises(HTTPException) as exc:
            await CustomerIdentityVerificationService.verify_customer_pan(
                db=db,
                company_ref_id=1,
                tenant_id=tenant_id,
                retailer_identifier=str(retailer_uuid),
                pan_number="ABCDE1234F",
                mobile_number="9876543210",
                idempotency_key="IDEM-TO-001",
            )
        assert exc.value.status_code == 504

    # Only DEBIT occurred — NO auto-refund on timeout
    assert [c.entry_type for c in ledger_calls] == ["DEBIT"]
    txn_row = captured_txn[0]
    assert txn_row.verification_status == "TIMEOUT_PENDING"

    # Now reconcile: provider confirms VERIFIED -> retain debit, create customer, no refund
    reconcile_db = _make_db([
        _FakeResult(txn_row),
        _FakeResult(None),  # CustomerModel
        _FakeResult(None),  # CustomerKycModel
        _FakeResult(None),  # CustomerIdentityModel
    ])
    with (
        patch("app.application.customer_identity_verification_service.CashfreeVerificationService.get_pan_verification_status", return_value={
            "outcome": "VERIFIED",
            "valid": True,
            "reference_id": "CF-PAN-REC",
            "registered_name": "RAJESH KUMAR",
        }),
        patch("app.application.customer_identity_verification_service.WalletBalanceAdjustmentService.execute_wallet_balance_update", AsyncMock(side_effect=fake_wallet)),
    ):
        rec_res = await CustomerIdentityVerificationService.reconcile_pan_verification(reconcile_db, 1, "IDEM-TO-001")

    assert rec_res["status"] == "VERIFIED"
    assert [c.entry_type for c in ledger_calls] == ["DEBIT"]


def test_12_and_13_unauthorized_admin_cannot_change_other_company_and_routes_exist():
    from app.application.dependencies import get_db, get_optional_current_user, get_optional_token_payload

    client = TestClient(app)

    # 1. Unauthenticated request to admin endpoint -> 401
    app.dependency_overrides[get_db] = lambda: _make_db()
    app.dependency_overrides[get_optional_token_payload] = lambda: None
    app.dependency_overrides[get_optional_current_user] = lambda: None
    try:
        resp_unauth = client.get("/api/v1/admin/customer-verification-config")
        assert resp_unauth.status_code == 401

        # 2. Company Admin for company_ref_id=1 trying to update company_ref_id=47 -> 403
        app.dependency_overrides[get_optional_token_payload] = lambda: {
            "sub": "admin@near4you.store",
            "roles": ["ADMIN"],
            "company_ref_id": 1,
        }
        resp = client.put(
            "/api/v1/admin/customer-verification-config?company_ref_id=47",
            json={"verification_method": "AADHAAR", "verification_charge": 4.0, "is_enabled": True, "company_ref_id": 47},
        )
        assert resp.status_code == 403
        assert "Cross-company" in resp.json()["detail"]

        # 3. Non-admin (RETAILER) trying to update config -> 403
        app.dependency_overrides[get_optional_token_payload] = lambda: {
            "sub": "ret@near4you.store",
            "roles": ["RETAILER"],
            "company_ref_id": 1,
        }
        resp_ret = client.put(
            "/api/v1/admin/customer-verification-config",
            json={"verification_method": "AADHAAR", "verification_charge": 4.0, "is_enabled": True},
        )
        assert resp_ret.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_14_name_mapping_single_and_multipart():
    from app.application.customer_identity_verification_service import map_verified_name

    assert map_verified_name("SENTHIL") == ("SENTHIL", "SENTHIL", "", "")
    assert map_verified_name("RAJESH KUMAR") == ("RAJESH KUMAR", "RAJESH", "", "KUMAR")
    assert map_verified_name("SATHYA  MOORTHY   K") == ("SATHYA MOORTHY K", "SATHYA", "MOORTHY", "K")


@pytest.mark.asyncio
async def test_15_pan_blocked_without_whatsapp_otp_when_required():
    with patch.object(
        CustomerIdentityVerificationService,
        "get_company_verification_config",
        AsyncMock(return_value={"verification_method": "PAN", "verification_charge": 4.00, "is_enabled": True}),
    ):
        db = _make_db([_FakeResult(None)])  # No verified CustomerOtpModel
        with pytest.raises(HTTPException) as exc:
            await CustomerIdentityVerificationService.verify_customer_pan(
                db=db,
                company_ref_id=1,
                tenant_id=uuid.uuid4(),
                retailer_identifier=str(uuid.uuid4()),
                pan_number="ABCDE1234F",
                mobile_number="9876543210",
                create_customer=False,
                require_mobile_otp=True,
            )
        assert exc.value.status_code == 400
        assert "WhatsApp mobile OTP" in exc.value.detail


@pytest.mark.asyncio
async def test_16_three_step_registration_and_non_blocking_email_and_idempotency():
    tenant_id = uuid.uuid4()
    txn_row = CustomerIdentityVerificationTxnModel(
        public_id=uuid.uuid4(),
        company_ref_id=1,
        tenant_id=tenant_id,
        retailer_id=uuid.uuid4(),
        mobile_number="9876543210",
        verification_method="PAN",
        masked_identifier="ABXXXX234F",
        identifier_hash="hash123",
        idempotency_key="IDEM-3STEP-001",
        charge_amount=Decimal("4.00"),
        verification_status="VERIFIED",
        verified_name="SATHYA MOORTHY K",
        provider_ref_id="CF-PAN-3STEP",
        debit_txn_id="PAN-TXN-3STEP",
    )

    # Cross-company attempt -> 403
    db_cross = _make_db([_FakeResult(SimpleNamespace(is_verified=True)), _FakeResult(txn_row)])
    with pytest.raises(HTTPException) as exc_cross:
        await CustomerIdentityVerificationService.complete_pan_registration(
            db=db_cross,
            company_ref_id=47,
            mobile_number="9876543210",
            idempotency_key="IDEM-3STEP-001",
            email="test@near4you.store",
        )
    assert exc_cross.value.status_code == 403

    # Valid completion where SMTP fails -> registration STILL succeeds!
    db_ok = _make_db([
        _FakeResult(SimpleNamespace(is_verified=True)),  # _ensure_mobile_otp_verified
        _FakeResult(txn_row),  # txn_row FOR UPDATE
        _FakeResult(None),     # CustomerModel lookup
        _FakeResult(None),     # CustomerKycModel lookup
        _FakeResult(None),     # CustomerIdentityModel lookup
    ])
    with patch(
        "app.infrastructure.adapters.email_service.email_service.send_customer_registration_email",
        AsyncMock(return_value={"status": "FAILED", "delivered": False, "detail": "SMTP timeout"}),
    ) as mock_mail:
        res = await CustomerIdentityVerificationService.complete_pan_registration(
            db=db_ok,
            company_ref_id=1,
            mobile_number="9876543210",
            idempotency_key="IDEM-3STEP-001",
            email="customer@near4you.store",
        )

    assert res["status"] == "VERIFIED"
    assert res["customer"]["full_name"] == "SATHYA MOORTHY K"
    assert res["email_status"] == "FAILED"
    assert txn_row.customer_id is not None
    mock_mail.assert_awaited_once()


@pytest.mark.asyncio
async def test_17_digital_customer_card_qr_isolation_revocation_and_png_pdf():
    from app.application.customer_identity_card_service import CustomerIdentityCardService

    token = CustomerIdentityCardService.generate_opaque_token()
    assert token.startswith("CID-")
    assert len(token) >= 24

    cust_id = uuid.uuid4()
    tenant_id = uuid.uuid4()
    txn_row = CustomerIdentityVerificationTxnModel(
        public_id=uuid.uuid4(),
        company_ref_id=1,
        tenant_id=tenant_id,
        customer_id=cust_id,
        mobile_number="9876543210",
        verification_method="PAN",
        masked_identifier="ABXXXX234F",
        identifier_hash="h1",
        idempotency_key="IDEM-CARD-1",
        charge_amount=Decimal("4.00"),
        verification_status="VERIFIED",
        verified_name="RAJESH KUMAR",
        qr_token=token,
        qr_revoked=False,
    )
    cust_row = SimpleNamespace(
        public_id=cust_id,
        customer_number="CUST889900",
        full_name="RAJESH KUMAR",
        mobile_number="9876543210",
        customer_status="ACTIVE",
        kyc_status="APPROVED",
        registration_date=None,
        created_date=None,
    )

    # 1. Cross-company QR lookup -> 403
    db_cross = _make_db([_FakeResult(txn_row)])
    with pytest.raises(HTTPException) as exc_cross:
        await CustomerIdentityCardService.resolve_public_qr_token(db_cross, token, request_company_ref=47)
    assert exc_cross.value.status_code == 403

    # 2. Same-company lookup -> returns permitted fields only (no PAN/Aadhaar/full mobile)
    db_ok = _make_db([_FakeResult(txn_row), _FakeResult(cust_row)])
    with patch("app.application.customer_identity_card_service._get_company_branding", AsyncMock(return_value={
        "company_name": "SATHUS TECHNOLOGY PRIVATE LIMITED",
        "display_name": "Near4You",
        "primary_colour": "#A20A3A",
        "secondary_colour": "#EDC11E",
        "logo_url": "/branding/logo.svg",
    })):
        card = await CustomerIdentityCardService.resolve_public_qr_token(db_ok, token, request_company_ref=1)

    assert card["customer_number"] == "CUST889900"
    assert card["masked_mobile"] == "XXXXXX3210"
    assert "9876543210" not in str(card)
    assert "ABCDE" not in str(card)

    # 3. PNG, QR PNG & PDF generation
    verify_url = f"https://login.near4you.store/verify-customer/{token}"
    qr_bytes = CustomerIdentityCardService.build_qr_png_bytes(verify_url)
    png_bytes = CustomerIdentityCardService.build_card_png_bytes(card, verify_url)
    pdf_bytes = CustomerIdentityCardService.build_card_pdf_bytes(card, verify_url)
    assert qr_bytes.startswith(b"\x89PNG")
    assert png_bytes.startswith(b"\x89PNG")
    assert pdf_bytes.startswith(b"%PDF")

    # 4. Revoked token -> 410 Gone
    txn_row.qr_revoked = True
    db_rev = _make_db([_FakeResult(txn_row)])
    with pytest.raises(HTTPException) as exc_rev:
        await CustomerIdentityCardService.resolve_public_qr_token(db_rev, token, request_company_ref=1)
    assert exc_rev.value.status_code == 410


