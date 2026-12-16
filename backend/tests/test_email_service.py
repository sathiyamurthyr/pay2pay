import pytest
from app.infrastructure.adapters.email_service import EmailService, email_service

def test_email_service_initialization():
    service = EmailService()
    assert service.smtp_server is not None
    assert service.smtp_port is not None

def test_email_service_otp_html_building():
    service = EmailService()
    html = service._build_otp_html("556677", "test@pay2pay.in")
    assert "556677" in html
    assert "test@pay2pay.in" in html
    assert "Sathus Technology" in html
    assert "#A20A3A" in html
    assert "#FF9933" in html
    assert "#2563EB" not in html.upper()
    assert "#0F172A" not in html.upper()

def test_email_service_invalid_recipient():
    service = EmailService()
    res = service.send_otp_sync("invalid_email", "556677")
    assert res["status"] == "ERROR"
    assert "Invalid recipient" in res["message"]

def test_email_service_simulated_mode():
    service = EmailService(smtp_username="", smtp_password="")
    res = service.send_otp_sync("retailer@pay2pay.in", "556677")
    assert res["status"] == "SIMULATED"
    assert res["otp_code"] == "556677"
    assert res["recipient"] == "retailer@pay2pay.in"

@pytest.mark.asyncio
async def test_email_service_async_send_otp():
    res = await email_service.send_otp("retailer@pay2pay.in", "556677")
    assert res["status"] in ["SIMULATED", "SUCCESS", "FAILED"]
    assert res["recipient"] == "retailer@pay2pay.in"


import logging
import smtplib
from unittest.mock import MagicMock, patch

import pytest

from app.infrastructure.adapters.email_service import EmailService
from app.infrastructure.adapters.global_notification_platform_client import (
    COMPANY_CONFIGS,
    global_notification_platform_client,
)
from app.infrastructure.adapters.sathus_email_template import (
    OFFICIAL_CID_LOGO,
    OFFICIAL_SENDER_EMAIL,
    OFFICIAL_SENDER_NAME,
    enforce_non_gmail_transport,
    is_gmail_address_or_host,
    render_sathus_email,
)


def _fake_smtp_capture():
    sent_calls = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            pass

        def starttls(self, context=None):
            pass

        def login(self, user, pwd):
            pass

        def send_message(self, msg, from_addr=None, to_addrs=None):
            sent_calls.append({"msg": msg, "from_addr": from_addr, "to_addrs": to_addrs})

    return sent_calls, FakeSMTP


def test_gmail_transport_and_senders_strictly_blocked():
    assert is_gmail_address_or_host("smtp.gmail.com") is True
    assert is_gmail_address_or_host("paymebalu@gmail.com") is True
    assert is_gmail_address_or_host("mail.sathus.in") is False
    assert is_gmail_address_or_host("noreply@sathus.in") is False

    ok, err = enforce_non_gmail_transport(smtp_server="smtp.gmail.com", from_email="noreply@sathus.in")
    assert ok is False and err

    gmail_srv = EmailService(
        smtp_server="smtp.gmail.com",
        smtp_port=587,
        smtp_username="Paymebalu@gmail.com",
        smtp_password="dummy",
        from_email="Paymebalu@gmail.com",
    )
    res = gmail_srv.send_otp_sync("retailer@near4you.store", "123456")
    assert res["status"] == "BLOCKED"
    assert res["delivered"] is False
    assert res["error_code"] == "GMAIL_POLICY_VIOLATION"


def test_official_sender_headers_cid_logo_and_no_secret_logs(caplog):
    sent_calls, FakeSMTP = _fake_smtp_capture()
    srv = EmailService(
        smtp_server="mail.sathus.in",
        smtp_port=587,
        smtp_username="noreply@sathus.in",
        smtp_password="test-smtp-password",
        from_email="Pay2Pay@example.com",
        from_name="Legacy Name",
    )

    with (
        patch("app.core.config.settings.NOTIFICATION_PLATFORM_API_KEY", ""),
        patch.object(smtplib, "SMTP", FakeSMTP),
        caplog.at_level(logging.INFO),
    ):
        res = srv.send_otp_sync("retailer@near4you.store", "948271", recipient_name="Sathya", company_context=1)
        reset_res = srv.send_password_reset_email_sync(
            "retailer@near4you.store",
            "https://login.near4you.store/reset-password?token=SECRET_RESET_TOK_99",
            recipient_name="Sathya",
            company_context=1,
        )

    assert res["status"] == "SUCCESS"
    assert reset_res["status"] == "SUCCESS"
    assert len(sent_calls) == 2

    msg = sent_calls[0]["msg"]
    assert sent_calls[0]["from_addr"] == OFFICIAL_SENDER_EMAIL
    assert msg["From"] == f"{OFFICIAL_SENDER_NAME} <{OFFICIAL_SENDER_EMAIL}>"
    assert msg["Sender"] == f"{OFFICIAL_SENDER_NAME} <{OFFICIAL_SENDER_EMAIL}>"
    assert msg["Reply-To"] == "support@near4you.store"
    assert msg["Return-Path"] == f"<{OFFICIAL_SENDER_EMAIL}>"
    assert "@sathus.in" in msg["Message-ID"]

    # Confirm plain text, HTML, and CID inline logo attachment are present
    part_types = [p.get_content_type() for p in msg.walk()]
    assert "text/plain" in part_types
    assert "text/html" in part_types
    assert "image/png" in part_types

    # OTP code & reset token must NEVER appear in application logs
    combined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "948271" not in combined_logs
    assert "SECRET_RESET_TOK_99" not in combined_logs


def test_company_configs_standardized_to_sathus_and_zero_gmail():
    for code, cfg in COMPANY_CONFIGS.items():
        assert cfg["sender_email"] == OFFICIAL_SENDER_EMAIL, code
        assert cfg["sender_name"] == OFFICIAL_SENDER_NAME, code
        assert cfg["primary_color"] == "#A20A3A", code
        assert "gmail" not in cfg["sender_email"].lower()


def test_all_standardized_email_templates_render_with_sathus_branding():
    sent_calls, FakeSMTP = _fake_smtp_capture()
    srv = EmailService(
        smtp_server="mail.sathus.in",
        smtp_port=587,
        smtp_username="noreply@sathus.in",
        smtp_password="test-smtp-password",
    )

    events = [
        ("WALLET_CREDIT", "TXN_WC_01", 5000.0, "SUCCESS"),
        ("WALLET_DEBIT", "TXN_WD_01", 1250.0, "SUCCESS"),
        ("RECHARGE_SUCCESS", "TXN_RC_01", 299.0, "SUCCESS"),
        ("RECHARGE_FAILURE", "TXN_RF_01", 299.0, "FAILED"),
        ("UTILITY_BILL_PAYMENT", "TXN_BBPS_01", 1840.5, "SUCCESS"),
        ("DMT_TRANSACTION", "TXN_DMT_01", 4000.0, "SUCCESS"),
        ("REFUND_NOTIFICATION", "TXN_REF_01", 299.0, "SUCCESS"),
        ("SETTLEMENT_NOTIFICATION", "TXN_SET_01", 15000.0, "SUCCESS"),
        ("VENDOR_NOTIFICATION", "TXN_VND_01", 0.0, "INFO"),
        ("ADMIN_ALERT", "TXN_ADM_01", 50000.0, "PENDING"),
    ]

    with (
        patch("app.core.config.settings.NOTIFICATION_PLATFORM_API_KEY", ""),
        patch.object(smtplib, "SMTP", FakeSMTP),
    ):
        for ev_type, tid, amt, st in events:
            r = srv.send_transaction_notification_email_sync(
                recipient_email="retailer@near4you.store",
                recipient_name="Arun Kumar",
                event_type=ev_type,
                transaction_id=tid,
                amount=amt,
                status=st,
                wallet_balance_after=24500.0,
                company_context=47,
            )
            assert r["status"] == "SUCCESS", ev_type

        w_res = srv.send_welcome_email_sync(
            recipient_email="retailer@near4you.store",
            recipient_name="Arun Kumar",
            user_ref_id="N4U-102",
            company_context=47,
        )
        s_res = srv.send_account_status_email_sync(
            recipient_email="retailer@near4you.store",
            recipient_name="Arun Kumar",
            user_ref_id="N4U-102",
            new_status="SUSPENDED",
            reason="Compliance review",
            company_context=47,
        )
        reg_res = srv.send_customer_registration_email_sync(
            recipient_email="cust@near4you.store",
            customer_name="Meena Devi",
            masked_mobile="98******21",
            customer_number="CUST-7788",
        )
        payin_res = srv.send_payin_notification_email_sync(
            recipient_email="retailer@near4you.store",
            recipient_name="Arun Kumar",
            transaction_id="PAYIN-901",
            amount=2500.0,
            net_credit=2485.0,
            payment_mode="UPI",
            payment_date="16 Dec 2026",
            status="SUCCESS",
            receipt_token="RCPT901",
            company_context=47,
        )

    assert w_res["status"] == "SUCCESS"
    assert s_res["status"] == "SUCCESS"
    assert reg_res["status"] == "SUCCESS"
    assert payin_res["status"] == "SUCCESS"
    assert len(sent_calls) == len(events) + 4

    for call in sent_calls:
        html_part = next(p.get_payload(decode=True).decode("utf-8") for p in call["msg"].walk() if p.get_content_type() == "text/html")
        assert OFFICIAL_SENDER_NAME in html_part
        assert "#A20A3A" in html_part
        assert "#2563EB" not in html_part.upper()


def test_bounce_handling_retry_and_idempotency():
    srv = EmailService(
        smtp_server="mail.sathus.in",
        smtp_port=587,
        smtp_username="noreply@sathus.in",
        smtp_password="test-smtp-password",
    )

    # 1. Invalid recipient blocked safely without SMTP connection
    inv = srv.send_otp_sync("invalid\r\nheader@near4you.store", "123456")
    assert inv["delivered"] is False

    # 2. Permanent 550 bounce stops without retrying
    bounce_calls = 0

    class BounceSMTP:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def ehlo(self):
            pass

        def starttls(self, context=None):
            pass

        def login(self, u, p):
            pass

        def send_message(self, *a, **kw):
            nonlocal bounce_calls
            bounce_calls += 1
            raise smtplib.SMTPRecipientsRefused({"bad@invalid.tld": (550, b"5.1.1 User unknown")})

    with patch("app.core.config.settings.NOTIFICATION_PLATFORM_API_KEY", ""), patch.object(smtplib, "SMTP", BounceSMTP):
        b_res = srv.send_login_notification_email_sync(
            recipient_email="bad@invalid.tld",
            subject="New Login Detected",
            html_body=render_sathus_email(
                title="Login",
                category="SECURITY",
                greeting_name="User",
                intro_html="Test",
                intro_text="Test",
            )["html_body"],
            plain_text="Test",
            max_attempts=3,
        )
    assert b_res["status"] == "BOUNCED"
    assert b_res["bounced"] is True
    assert bounce_calls == 1

    # 3. Idempotency key deduplicates duplicate send requests
    sent_calls, FakeSMTP = _fake_smtp_capture()
    with patch("app.core.config.settings.NOTIFICATION_PLATFORM_API_KEY", ""), patch.object(smtplib, "SMTP", FakeSMTP):
        first = srv.send_welcome_email_sync(
            recipient_email="ret@near4you.store",
            recipient_name="Partner",
            user_ref_id="DEDUP-999",
        )
        second = srv.send_welcome_email_sync(
            recipient_email="ret@near4you.store",
            recipient_name="Partner",
            user_ref_id="DEDUP-999",
        )
    assert first["delivered"] is True
    assert second["delivered"] is True
    assert second.get("deduplicated") is True
    assert len(sent_calls) == 1

    metrics = EmailService.get_delivery_metrics()
    assert metrics["metrics"]["bounced"] >= 1
    assert metrics["metrics"]["deduplicated"] >= 1


def test_login_notification_template_consent_and_region():
    coarse = global_notification_platform_client.build_retailer_login_notification_email_content(
        retailer_name="Kavin Traders",
        retailer_id="N4U-305",
        device_type="desktop",
        os_name="Windows",
        os_version="11",
        browser_name="Chrome",
        browser_version="131",
        ip_address="203.0.113.10",
        permission_status="UNAVAILABLE",
        city="Coimbatore",
        state="Tamil Nadu",
        country="India",
        company_context=47,
    )
    assert "Coimbatore, Tamil Nadu, India" in coarse["html_body"]
    assert "Latitude &amp; Longitude" not in coarse["html_body"]
    assert f"cid:{OFFICIAL_CID_LOGO}" in coarse["html_body"]
    assert "#A20A3A" in coarse["html_body"]
