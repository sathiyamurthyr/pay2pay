from datetime import datetime, timezone
import uuid
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.database import get_db
from app.application.dependencies import get_current_token_payload
from app.infrastructure.db.models import UserNotificationAlertModel
from app.main import app


USER_A = uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
USER_B = uuid.UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
TENANT_A = uuid.UUID("11111111-1111-1111-1111-111111111111")
TENANT_B = uuid.UUID("22222222-2222-2222-2222-222222222222")


def _make_alert(
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    title: str,
    message: str,
    notif_type: str,
    service_type: str,
    event_status: str,
    is_read: bool,
    is_deleted: bool = False,
    amount: float | None = None,
    ref: str | None = None,
):
    now = datetime.now(timezone.utc)
    return UserNotificationAlertModel(
        public_id=uuid.uuid4(),
        user_id=user_id,
        tenant_id=tenant_id,
        notification_type=notif_type,
        service_type=service_type,
        event_type="COMPLETED" if notif_type in ("UTILITY", "RECHARGE") else "ALERT",
        event_status=event_status,
        title=title,
        message=message,
        amount=amount,
        currency="INR",
        reference_number=ref,
        reference_ref_id=ref,
        status="READ" if is_read else "UNREAD",
        is_read=is_read,
        is_deleted=is_deleted,
        created_date=now,
        updated_date=now,
        metadata_json={"mobile_number": "9876543210"} if notif_type == "RECHARGE" else {},
    )


class InMemoryNotifDb:
    """Minimal deterministic mock session for notifications router unit verification."""

    def __init__(self, rows: list[UserNotificationAlertModel]):
        self.rows = rows

    def _scope_filter(self, user_id: uuid.UUID, tenant_id: uuid.UUID):
        return [
            r
            for r in self.rows
            if r.user_id == user_id and r.tenant_id == tenant_id and not r.is_deleted
        ]


@pytest.fixture(autouse=True)
def cleanup_overrides():
    yield
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_notification_endpoints_require_authentication():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://login.near4you.store") as client:
        res_recent = await client.get("/api/v1/notifications/recent")
        res_stream = await client.get("/api/v1/notifications/stream")
        assert res_recent.status_code == 401
        assert res_stream.status_code == 401


@pytest.mark.asyncio
async def test_cross_user_and_cross_tenant_params_rejected():
    async def override_auth():
        return {
            "sub": str(USER_A),
            "tenant_id": str(TENANT_A),
            "role": "RETAILER",
            "user_type": "RETAILER",
        }

    class DummyDb:
        async def execute(self, *args, **kwargs):
            class _R:
                def first(self):
                    return None
                def scalar(self):
                    return 0
                def scalars(self):
                    return self
                def all(self):
                    return []
                def scalar_one_or_none(self):
                    return None
            return _R()

    async def override_db():
        yield DummyDb()

    app.dependency_overrides[get_current_token_payload] = override_auth
    app.dependency_overrides[get_db] = override_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://login.near4you.store") as client:
        res_u = await client.get(f"/api/v1/notifications/recent?user_id={USER_B}")
        res_t = await client.get(f"/api/v1/notifications/recent?tenant_id={TENANT_B}")
        assert res_u.status_code == 403
        assert res_t.status_code == 403


def test_masking_and_category_classification_and_serialization():
    from app.presentation.api.v1.notifications import (
        _classify_category,
        _mask_sensitive_numbers,
        _serialize_notification,
    )

    masked = _mask_sensitive_numbers("Recharge for customer 9876543210 failed")
    assert "9876543210" not in masked
    assert "******3210" in masked

    assert _classify_category("UTILITY", "UTILITY", "COMPLETED", "Utility Bill") == "FINANCIAL"
    assert _classify_category("RECHARGE", "RECHARGE", "COMPLETED", "Recharge") == "FINANCIAL"
    assert _classify_category("SECURITY", "SECURITY", "ALERT", "New Login Detected") == "SECURITY"
    assert _classify_category("SYSTEM", "SYSTEM", "STATUS_CHANGED", "Scheduled Maintenance") == "SYSTEM"

    alert = _make_alert(
        user_id=USER_A,
        tenant_id=TENANT_A,
        title="Recharge Completed",
        message="Airtel recharge for 9876543210 successful",
        notif_type="RECHARGE",
        service_type="RECHARGE",
        event_status="SUCCESS",
        is_read=False,
        amount=239.0,
        ref="RC2026121712456698",
    )
    ser = _serialize_notification(alert, "RETAILER")
    assert ser["category"] == "FINANCIAL"
    assert ser["status_badge"] == "Success"
    assert ser["target_url"] == "/retailer/reports/recharge"
    assert "9876543210" not in ser["message"]
    assert "9876543210" not in str(ser["metadata"])
    assert ser["metadata"].get("masked_mobile") == "******3210"


def test_recharge_payout_and_security_event_factories():
    from app.application.notification_event_service import (
        payout_notification_event,
        recharge_notification_event,
        security_notification_event,
    )

    rc_ev = recharge_notification_event(
        user_id=USER_A,
        tenant_id=TENANT_A,
        txn_id="RC-TEST-01",
        event_status="SUCCESS",
        amount=239.0,
        operator="Airtel",
        mobile_number="9876543210",
    )
    assert rc_ev.service_type.value == "RECHARGE"
    assert rc_ev.event_status == "SUCCESS"
    assert "3210" in rc_ev.message and "9876543210" not in rc_ev.message

    dmt_ev = payout_notification_event(
        user_id=USER_A,
        tenant_id=TENANT_A,
        txn_id="DMT-TEST-01",
        event_status="REVERSED",
        amount=2500.0,
        beneficiary_name="Ravi",
        account_number="123456789012",
    )
    assert dmt_ev.service_type.value == "PAYOUT"
    assert dmt_ev.event_status == "REVERSED"
    assert "DMT-TEST-01" in dmt_ev.message and "123456789012" not in dmt_ev.message

    dmt_ok = payout_notification_event(
        user_id=USER_A,
        tenant_id=TENANT_A,
        txn_id="DMT-TEST-02",
        event_status="SUCCESS",
        amount=2500.0,
        beneficiary_name="Ravi",
        account_number="123456789012",
    )
    assert "**9012" in dmt_ok.message and "123456789012" not in dmt_ok.message

    sec_ev = security_notification_event(
        user_id=USER_A,
        tenant_id=TENANT_A,
        event_ref="MPIN-TEST-01",
        title="Security PIN / MPIN Updated",
        message="Updated MPIN",
        security_action="MPIN_UPDATED",
    )
    assert sec_ev.service_type.value == "SECURITY"
    assert sec_ev.notification_type == "SECURITY"
