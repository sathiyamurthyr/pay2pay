"""
Automated Test Suite — Cashfree Secure ID Penny-less Bank Account Verification
Covers all 14 required unit, security, webhook, and DB resilience scenarios
using mocked provider responses and synthetic sandbox test fixtures.
"""

import base64
import hashlib
import hmac
import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.application.bank_verification_service import (
    BankVerificationService,
    decrypt_account_number,
    encrypt_account_number,
    mask_account_number,
)
from app.application.cashfree_service import CashfreeVerificationService


SANDBOX_ACCOUNT = "026291800001191"
SANDBOX_IFSC = "HDFC0000262"


def _make_mock_db(existing_row=None):
    db = AsyncMock()
    db.added = []

    def _add(obj):
        db.added.append(obj)

    db.add = MagicMock(side_effect=_add)
    result = MagicMock()
    scalars = MagicMock()
    scalars.first.return_value = existing_row
    scalars.all.return_value = [existing_row] if existing_row else []
    result.scalars.return_value = scalars
    db.execute = AsyncMock(return_value=result)
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    db.refresh = AsyncMock()
    return db


def test_encryption_and_masking():
    enc = encrypt_account_number(SANDBOX_ACCOUNT)
    assert SANDBOX_ACCOUNT not in enc
    assert decrypt_account_number(enc) == SANDBOX_ACCOUNT
    assert mask_account_number(SANDBOX_ACCOUNT) == "XXXX-XXXX-1191"


@pytest.mark.asyncio
async def test_1_successful_pennyless_verification():
    db = _make_mock_db()
    tenant_id = uuid.uuid4()
    cf_mock = {
        "outcome": "VERIFIED",
        "account_existence_status": "VALID",
        "is_valid": True,
        "bank_account_masked": "XXXX-XXXX-1191",
        "ifsc": SANDBOX_IFSC,
        "name_at_bank": "SANDBOX HOLDER",
        "name_match_result": "DIRECT_MATCH",
        "name_match_score": 100.0,
        "ref_id": "CF-SBX-1001",
        "provider_error_code": None,
        "message": "Bank account verified (Penny-less).",
        "raw_summary": {"account_status": "VALID"},
    }
    with patch.object(CashfreeVerificationService, "verify_bank_account_pennyless_v2", return_value=cf_mock) as m_cf, \
         patch("app.application.bank_verification_service.CentralizedCacheManager.check_rate_limit", new=AsyncMock(return_value=(True, 1))):
        res = await BankVerificationService.initiate_and_verify(
            db,
            tenant_id=tenant_id,
            company_id=uuid.uuid4(),
            company_ref_id=1,
            actor_id="user-1",
            account_number=SANDBOX_ACCOUNT,
            ifsc_code=SANDBOX_IFSC,
            expected_name="SANDBOX HOLDER",
            idempotency_key="IDEM-001",
        )
    assert res["verification_status"] == "VERIFIED"
    assert res["account_existence_status"] == "VALID"
    assert res["bank_returned_name"] == "SANDBOX HOLDER"
    assert res["account_number_masked"] == "XXXX-XXXX-1191"
    m_cf.assert_called_once()


@pytest.mark.asyncio
async def test_2_invalid_account_number():
    db = _make_mock_db()
    with pytest.raises(HTTPException) as exc:
        await BankVerificationService.initiate_and_verify(
            db, tenant_id=uuid.uuid4(), company_id=None, company_ref_id=1, actor_id="u1",
            account_number="123", ifsc_code=SANDBOX_IFSC,
        )
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_3_invalid_ifsc():
    db = _make_mock_db()
    with pytest.raises(HTTPException) as exc:
        await BankVerificationService.initiate_and_verify(
            db, tenant_id=uuid.uuid4(), company_id=None, company_ref_id=1, actor_id="u1",
            account_number=SANDBOX_ACCOUNT, ifsc_code="INVALID1234",
        )
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_4_account_not_found():
    db = _make_mock_db()
    cf_mock = {
        "outcome": "DEFINITIVE_FAILURE",
        "account_existence_status": "INVALID",
        "is_valid": False,
        "name_at_bank": "",
        "ref_id": "CF-SBX-1002",
        "provider_error_code": "INVALID_ACCOUNT_FAIL",
        "message": "Account does not exist",
        "raw_summary": {"account_status": "INVALID"},
    }
    with patch.object(CashfreeVerificationService, "verify_bank_account_pennyless_v2", return_value=cf_mock), \
         patch("app.application.bank_verification_service.CentralizedCacheManager.check_rate_limit", new=AsyncMock(return_value=(True, 1))):
        res = await BankVerificationService.initiate_and_verify(
            db, tenant_id=uuid.uuid4(), company_id=None, company_ref_id=1, actor_id="u1",
            account_number=SANDBOX_ACCOUNT, ifsc_code=SANDBOX_IFSC, idempotency_key="IDEM-004",
        )
    assert res["verification_status"] == "FAILED"
    assert res["provider_error_code"] == "INVALID_ACCOUNT_FAIL"


@pytest.mark.asyncio
async def test_5_name_mismatch():
    db = _make_mock_db()
    cf_mock = {
        "outcome": "VERIFIED",
        "account_existence_status": "VALID",
        "is_valid": True,
        "name_at_bank": "COMPLETELY DIFFERENT NAME",
        "name_match_result": "NO_MATCH",
        "name_match_score": 12.0,
        "ref_id": "CF-SBX-1003",
        "provider_error_code": None,
        "message": "Verified",
        "raw_summary": {"account_status": "VALID"},
    }
    with patch.object(CashfreeVerificationService, "verify_bank_account_pennyless_v2", return_value=cf_mock), \
         patch("app.application.bank_verification_service.CentralizedCacheManager.check_rate_limit", new=AsyncMock(return_value=(True, 1))):
        res = await BankVerificationService.initiate_and_verify(
            db, tenant_id=uuid.uuid4(), company_id=None, company_ref_id=1, actor_id="u1",
            account_number=SANDBOX_ACCOUNT, ifsc_code=SANDBOX_IFSC,
            expected_name="JOHN DOE", idempotency_key="IDEM-005",
        )
    assert res["verification_status"] == "NAME_MISMATCH"


def test_6_provider_timeout():
    with patch("app.application.cashfree_service.httpx.post", side_effect=httpx.ReadTimeout("timeout")):
        res = CashfreeVerificationService.verify_bank_account_pennyless_v2(SANDBOX_ACCOUNT, SANDBOX_IFSC)
    assert res["outcome"] == "TIMEOUT_OR_UNKNOWN"
    assert res["provider_error_code"] == "PROVIDER_TIMEOUT"


def test_7_authentication_failure():
    resp = MagicMock(status_code=401)
    resp.json.return_value = {"message": "Authentication Failed"}
    with patch("app.application.cashfree_service.httpx.post", return_value=resp):
        res = CashfreeVerificationService.verify_bank_account_pennyless_v2(SANDBOX_ACCOUNT, SANDBOX_IFSC)
    assert res["outcome"] == "DEFINITIVE_FAILURE"
    assert res["provider_error_code"] == "PROVIDER_AUTH_FAILED"


def test_8_provider_rate_limiting():
    resp = MagicMock(status_code=429)
    resp.json.return_value = {"message": "Rate limit exceeded"}
    with patch("app.application.cashfree_service.httpx.post", return_value=resp):
        res = CashfreeVerificationService.verify_bank_account_pennyless_v2(SANDBOX_ACCOUNT, SANDBOX_IFSC)
    assert res["outcome"] == "TIMEOUT_OR_UNKNOWN"
    assert res["provider_error_code"] == "PROVIDER_RATE_LIMITED"


@pytest.mark.asyncio
async def test_9_duplicate_idempotent_request():
    existing = MagicMock()
    existing.verification_id = "BVRF-EXISTING123"
    existing.beneficiary_id = None
    existing.provider = "CASHFREE_BAV_V2_PENNYLESS"
    existing.provider_ref_id = "CF-123"
    existing.verification_status = "VERIFIED"
    existing.account_existence_status = "VALID"
    existing.account_number_masked = "XXXX-XXXX-1191"
    existing.ifsc_code = SANDBOX_IFSC
    existing.bank_returned_name = "SANDBOX HOLDER"
    existing.name_match_result = "DIRECT_MATCH"
    existing.name_match_score = 100.0
    existing.provider_error_code = None
    existing.provider_message = "Verified"
    existing.idempotency_key = "IDEM-DUP"
    existing.verified_at = None
    existing.created_date = None

    db = _make_mock_db(existing_row=existing)
    with patch.object(CashfreeVerificationService, "verify_bank_account_pennyless_v2") as m_cf:
        res = await BankVerificationService.initiate_and_verify(
            db, tenant_id=uuid.uuid4(), company_id=None, company_ref_id=1, actor_id="u1",
            account_number=SANDBOX_ACCOUNT, ifsc_code=SANDBOX_IFSC, idempotency_key="IDEM-DUP",
        )
    assert res["verification_id"] == "BVRF-EXISTING123"
    m_cf.assert_not_called()


def test_10_network_failure():
    with patch("app.application.cashfree_service.httpx.post", side_effect=httpx.ConnectError("conn refused")):
        res = CashfreeVerificationService.verify_bank_account_pennyless_v2(SANDBOX_ACCOUNT, SANDBOX_IFSC)
    assert res["outcome"] == "TIMEOUT_OR_UNKNOWN"
    assert res["provider_error_code"] == "NETWORK_ERROR"


@pytest.mark.asyncio
async def test_11_unknown_outcome_and_reconcile():
    row = MagicMock()
    row.verification_id = "BVRF-UNK1"
    row.beneficiary_id = None
    row.provider = "CASHFREE_BAV_V2_PENNYLESS"
    row.provider_ref_id = "CF-REF-UNK"
    row.verification_status = "UNKNOWN"
    row.account_existence_status = "UNKNOWN"
    row.account_number_masked = "XXXX-XXXX-1191"
    row.ifsc_code = SANDBOX_IFSC
    row.expected_name = "SANDBOX HOLDER"
    row.bank_returned_name = None
    row.name_match_result = None
    row.name_match_score = None
    row.provider_error_code = "PROVIDER_TIMEOUT"
    row.provider_message = "Pending"
    row.idempotency_key = "IDEM-UNK"
    row.verified_at = None
    row.created_date = None

    db = _make_mock_db(existing_row=row)
    rec_mock = {
        "outcome": "VERIFIED",
        "is_valid": True,
        "name_at_bank": "SANDBOX HOLDER",
        "name_match_result": "DIRECT_MATCH",
        "name_match_score": 100.0,
        "message": "Reconciled OK",
    }
    with patch.object(CashfreeVerificationService, "get_bank_verification_status_v2", return_value=rec_mock):
        res = await BankVerificationService.get_verification(
            db, tenant_id=uuid.uuid4(), verification_id="BVRF-UNK1", reconcile=True
        )
    assert res["verification_status"] == "VERIFIED"
    assert res["bank_returned_name"] == "SANDBOX HOLDER"


@pytest.mark.asyncio
async def test_12_invalid_webhook_signature():
    db = _make_mock_db()
    with patch("app.application.cashfree_service.settings") as s:
        s.CASHFREE_CLIENT_SECRET = "test_secret_123"
        with pytest.raises(HTTPException) as exc:
            await BankVerificationService.process_webhook(
                db,
                raw_body=b'{"type":"BANK_ACCOUNT_VERIFICATION"}',
                timestamp_header="1700000000",
                signature_header="invalid_sig==",
            )
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_13_duplicate_webhook_delivery():
    db = _make_mock_db()
    db.flush = AsyncMock(side_effect=IntegrityError("stmt", {}, Exception("dup")))
    raw = json.dumps({"type": "BANK_ACCOUNT_VERIFICATION", "data": {"reference_id": "CF-1", "status": "VALID"}}).encode()
    ts = "1700000000"
    secret = "test_secret_123"
    sig = base64.b64encode(hmac.new(secret.encode(), ts.encode() + raw, hashlib.sha256).digest()).decode()

    with patch("app.application.cashfree_service.settings") as s:
        s.CASHFREE_CLIENT_SECRET = secret
        res = await BankVerificationService.process_webhook(
            db, raw_body=raw, timestamp_header=ts, signature_header=sig
        )
    assert res["status"] == "DUPLICATE_IGNORED"
    db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_14_database_transaction_rollback_on_flush_race():
    existing = MagicMock()
    existing.verification_id = "BVRF-RACE"
    existing.beneficiary_id = None
    existing.provider = "CASHFREE_BAV_V2_PENNYLESS"
    existing.provider_ref_id = "CF-RACE"
    existing.verification_status = "PROCESSING"
    existing.account_existence_status = None
    existing.account_number_masked = "XXXX-XXXX-1191"
    existing.ifsc_code = SANDBOX_IFSC
    existing.bank_returned_name = None
    existing.name_match_result = None
    existing.name_match_score = None
    existing.provider_error_code = None
    existing.provider_message = None
    existing.idempotency_key = "IDEM-RACE"
    existing.verified_at = None
    existing.created_date = None

    db = _make_mock_db()
    # First select returns None, flush raises IntegrityError, second select returns existing
    r1 = MagicMock()
    r1.scalars.return_value.first.return_value = None
    r2 = MagicMock()
    r2.scalars.return_value.first.return_value = existing
    db.execute = AsyncMock(side_effect=[r1, r2])
    db.flush = AsyncMock(side_effect=IntegrityError("stmt", {}, Exception("unique")))

    with patch("app.application.bank_verification_service.CentralizedCacheManager.check_rate_limit", new=AsyncMock(return_value=(True, 1))):
        res = await BankVerificationService.initiate_and_verify(
            db, tenant_id=uuid.uuid4(), company_id=None, company_ref_id=1, actor_id="u1",
            account_number=SANDBOX_ACCOUNT, ifsc_code=SANDBOX_IFSC, idempotency_key="IDEM-RACE",
        )
    assert res["verification_id"] == "BVRF-RACE"
    db.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_15_bank_verification_config_default_and_validation():
    from app.application.bank_verification_service import BankVerificationConfigService
    db = _make_mock_db()
    cfg = await BankVerificationConfigService.get_company_config(db, 1)
    assert cfg["verification_method"] == "PENNY_LESS"
    assert cfg["is_enabled"] is True

    with pytest.raises(HTTPException) as exc:
        await BankVerificationConfigService.update_company_config(
            db, company_ref_id=1, verification_method="INVALID_MODE", verification_charge=3.54, is_enabled=True
        )
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_16_epic014_pennyless_delegation_signature():
    from app.application.epic014_beneficiary_service import Epic014BeneficiaryService

    db = _make_mock_db()
    # db.begin_nested() is used as an async context manager for nextval
    nested_cm = MagicMock()
    nested_cm.__aenter__ = AsyncMock(return_value=None)
    nested_cm.__aexit__ = AsyncMock(return_value=False)
    db.begin_nested = MagicMock(return_value=nested_cm)

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.text = '{"status":"SUCCESS"}'
    mock_resp.json.return_value = {
        "reference_id": 987654321,
        "account_status": "VALID",
        "account_status_code": "ACCOUNT_IS_VALID",
        "name_at_bank": "SANDBOX HOLDER",
    }

    with (
        patch("app.core.transaction_id_generator.generate_transaction_number", new=AsyncMock(return_value="BPL-TEST-001")),
        patch.object(Epic014BeneficiaryService, "_sync_legacy_beneficiary_records", new=AsyncMock(return_value=None)),
        patch("app.application.cashfree_service.httpx.post", return_value=mock_resp) as m_post,
    ):
        res = await Epic014BeneficiaryService.register_and_verify_beneficiary(
            db=db,
            tenant_id=uuid.uuid4(),
            company_id=None,
            customer_id=uuid.uuid4(),
            account_number=SANDBOX_ACCOUNT,
            confirm_account_number=SANDBOX_ACCOUNT,
            ifsc_code=SANDBOX_IFSC,
            bank_name="STATE BANK OF INDIA",
            account_holder_name="SANDBOX HOLDER",
            verification_method="PENNY_LESS",
            configured_charge=0.0,
        )

    assert res["status"] == "SUCCESS"
    assert res["verification_status"] == "VERIFIED"
    assert res["beneficiary"]["registered_name_in_bank"] == "SANDBOX HOLDER"
    m_post.assert_called_once()
    sent_payload = m_post.call_args.kwargs["json"]
    assert sent_payload["bank_account"] == SANDBOX_ACCOUNT
    assert sent_payload["ifsc"] == SANDBOX_IFSC
    assert sent_payload["name"] == "SANDBOX HOLDER"

