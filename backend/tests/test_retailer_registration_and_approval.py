import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from starlette.requests import Request

from app.application.progressive_onboarding_service import (
    DEFAULT_TENANT_ID,
    ProgressiveOnboardingService,
)
from app.application.verification_service import VerificationService


def _make_request(host: str = "login.near4you.store") -> Request:
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/onboarding/validate-mobile",
        "headers": [(b"host", host.encode("latin-1"))],
    }
    return Request(scope)


def _scalar_res(val=None, all_vals=None, first_row=None):
    res = MagicMock()
    res.scalar.return_value = val
    res.scalar_one_or_none.return_value = val
    res.scalars.return_value.first.return_value = val
    res.scalars.return_value.all.return_value = all_vals if all_vals is not None else ([] if val is None else [val])
    res.first.return_value = first_row
    res.all.return_value = []
    return res


@pytest.mark.asyncio
async def test_validate_mobile_survives_missing_sp_and_validates_indian_mobile():
    """
    Regression test for Step 1 500 Internal Server Error:
    When public.sp_check_entity_uniqueness does not exist in PostgreSQL, the
    savepoint must roll back only the SP call without aborting subsequent queries.
    """
    db = AsyncMock()
    db.add = MagicMock()
    nested_calls = {"entered": 0, "rolled_back": 0}

    @asynccontextmanager
    async def fake_nested():
        nested_calls["entered"] += 1
        try:
            yield
        except Exception:
            nested_calls["rolled_back"] += 1
            raise

    db.begin_nested = fake_nested

    async def execute_side_effect(stmt, params=None):
        sql = str(stmt)
        if "sp_check_entity_uniqueness" in sql:
            raise RuntimeError('function public.sp_check_entity_uniqueness does not exist')
        if "super_distributor" in sql or "distributor" in sql:
            return _scalar_res(None)
        if "retailer_contact" in sql:
            return _scalar_res(None, first_row=None)
        return _scalar_res(None)

    db.execute.side_effect = execute_side_effect

    # 1. Invalid non-Indian number rejected cleanly (400 ERROR, never 500)
    bad_res = await ProgressiveOnboardingService.validate_mobile(db, "1234567890")
    assert bad_res["status"] == "ERROR"
    assert "Indian mobile number" in bad_res["message"]

    # 2. Valid Indian number succeeds even when sp_check_entity_uniqueness is absent
    comp_id = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    ten_id = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    ok_res = await ProgressiveOnboardingService.validate_mobile(
        db,
        "9876543210",
        tenant_id=str(ten_id),
        company_id=comp_id,
        company_ref_id=1,
    )
    assert ok_res["status"] == "SUCCESS"
    assert ok_res["state"] == "NEW_USER"
    assert ok_res["can_register"] is True
    assert ok_res["validation_token"]
    assert nested_calls["entered"] >= 2
    assert nested_calls["rolled_back"] >= 1


@pytest.mark.asyncio
async def test_cross_entity_uniqueness_fallback_blocks_existing_distributor():
    """Verify fallback rejects a mobile already registered as Distributor when registering Retailer."""
    db = AsyncMock()

    @asynccontextmanager
    async def fake_nested():
        yield

    db.begin_nested = fake_nested

    dist_obj = SimpleNamespace(
        status="ACTIVE",
        owner_name="Existing Dist",
        business_name="Dist Traders",
    )

    async def execute_side_effect(stmt, params=None):
        sql = str(stmt)
        if "sp_check_entity_uniqueness" in sql:
            raise RuntimeError("SP missing")
        if "FROM distributor" in sql or "distributor." in sql and "super_distributor" not in sql:
            return _scalar_res(dist_obj)
        return _scalar_res(None)

    db.execute.side_effect = execute_side_effect

    res = await ProgressiveOnboardingService.validate_mobile(db, "9876501234", user_type_ref_id=2)
    assert res["status"] == "ERROR"
    assert res["mobile_conflict"] is True
    assert res["existing_entity_type"] == "Distributor"


@pytest.mark.asyncio
async def test_send_otp_and_verify_mobile_otp_enforces_real_otp_and_attempt_limits():
    """Verify Step 1->2 generates per-session OTP (never hardcoded 778899) and enforces company context."""
    db = AsyncMock()
    db.add = MagicMock()
    added_objs = []
    db.add.side_effect = lambda o: added_objs.append(o)

    @asynccontextmanager
    async def fake_nested():
        yield

    db.begin_nested = fake_nested

    comp_id = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    ten_id = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")

    async def execute_side_effect(stmt, params=None):
        sql = str(stmt)
        if "sp_check_entity_uniqueness" in sql:
            raise RuntimeError("SP missing")
        return _scalar_res(None)

    db.execute.side_effect = execute_side_effect

    with patch(
        "app.application.progressive_onboarding_service.whatsapp_service.send_otp",
        new_callable=AsyncMock,
        return_value={"status": "DISABLED", "disabled": True, "delivered": False},
    ), patch("app.application.progressive_onboarding_service.settings.ENVIRONMENT", "test"), patch(
        "app.application.progressive_onboarding_service.settings.APP_ENV", "test"
    ):
        val = await ProgressiveOnboardingService.validate_mobile(
            db, "9876543211", tenant_id=str(ten_id), company_id=comp_id, company_ref_id=1
        )
        otp_res = await ProgressiveOnboardingService.send_otp(
            db,
            "9876543211",
            val["validation_token"],
            tenant_id=str(ten_id),
            company_id=comp_id,
            company_ref_id=1,
        )

    assert otp_res["status"] == "SUCCESS"
    assert otp_res["whatsapp_status"] == "DISABLED"
    assert otp_res["otp_delivery_mode"] == "IN_APP_FALLBACK"
    real_otp = otp_res["otp_fallback_code"]
    assert len(real_otp) == 6
    assert real_otp != "778899"

    draft_obj = next(o for o in added_objs if hasattr(o, "registration_id") and hasattr(o, "draft_data"))
    assert draft_obj.company_id == comp_id
    assert draft_obj.tenant_id == ten_id
    assert draft_obj.draft_data["company_ref_id"] == 1

    # Now verify OTP rejects hardcoded 778899 and accepts real OTP
    db2 = AsyncMock()
    db2.add = MagicMock()

    @asynccontextmanager
    async def fake_nested2():
        yield

    db2.begin_nested = fake_nested2

    async def exec2(stmt, params=None):
        sql = str(stmt)
        if "sp_check_entity_uniqueness" in sql:
            raise RuntimeError("SP missing")
        if "FROM registration_drafts" in sql:
            return _scalar_res(draft_obj)
        return _scalar_res(None)

    db2.execute.side_effect = exec2

    bad_otp = await ProgressiveOnboardingService.verify_mobile_otp(db2, draft_obj.registration_id, "778899")
    assert bad_otp["status"] == "ERROR"
    assert "4 attempt(s)" in bad_otp["message"]

    good_otp = await ProgressiveOnboardingService.verify_mobile_otp(db2, draft_obj.registration_id, real_otp)
    assert good_otp["status"] == "SUCCESS"
    assert good_otp["next_step"] == 3
    assert "otp_code" not in draft_obj.draft_data


@pytest.mark.asyncio
async def test_admin_verification_company_isolation_and_duplicate_approval_guard():
    """
    Verify:
    - Company 2 admin cannot approve/reject Company 1 verification record.
    - Company 1 admin approves once -> ACTIVE.
    - Second approve click returns duplicate approval error.
    """
    comp_near4you = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    comp_smspay = uuid.UUID("b1e02b56-7742-4549-a4ef-31f5378f00a8")
    verif_pub = uuid.uuid4()

    verif_obj = SimpleNamespace(
        id=42,
        public_id=verif_pub,
        registration_id="REG-N4U0001",
        retailer_id="N4U-R543211",
        mobile_number="9876543211",
        email="retailer@near4you.store",
        retailer_name="Near4You Test",
        verification_status="PENDING",
        account_status="ONBOARDING",
        retailer_status="UNDER_REVIEW",
        tenant_id=uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68"),
        company_id=comp_near4you,
        is_active=True,
        assigned_admin_id=None,
        last_reviewed_at=None,
    )

    db = AsyncMock()
    db.add = MagicMock()

    async def exec_isolation(stmt, params=None):
        sql = str(stmt)
        if "FROM retailer_verifications" in sql:
            return _scalar_res(verif_obj)
        if "FROM company" in sql:
            # Calling as company_ref_id=2 (SMSPay)
            return _scalar_res(None, first_row=(comp_smspay,))
        return _scalar_res(None)

    db.execute.side_effect = exec_isolation

    cross_comp = await VerificationService.perform_verification_action(
        db,
        verification_id=str(verif_pub),
        action="APPROVE",
        admin_id="smspay-admin",
        remarks="Cross company attempt",
        company_ref_id=2,
    )
    assert cross_comp["status"] == "ERROR"
    assert "another company" in cross_comp["message"].lower()

    # Now approve as company_ref_id=1 (Near4You)
    async def exec_approve(stmt, params=None):
        sql = str(stmt)
        if "FROM retailer_verifications" in sql:
            return _scalar_res(verif_obj)
        if "FROM company" in sql:
            return _scalar_res(None, first_row=(comp_near4you,))
        return _scalar_res(None)

    db.execute.side_effect = exec_approve

    approved = await VerificationService.perform_verification_action(
        db,
        verification_id=str(verif_pub),
        action="APPROVE",
        admin_id="near4you-admin",
        remarks="All KYC documents verified cleanly.",
        company_ref_id=1,
    )
    assert approved["status"] == "SUCCESS"
    assert approved["verification_status"] == "APPROVED"
    assert approved["account_status"] == "ACTIVE"

    # Duplicate approval must be rejected cleanly
    dup = await VerificationService.perform_verification_action(
        db,
        verification_id=str(verif_pub),
        action="APPROVE",
        admin_id="near4you-admin",
        remarks="Clicking approve again.",
        company_ref_id=1,
    )
    assert dup["status"] == "ERROR"
    assert "already been approved" in dup["message"].lower()
