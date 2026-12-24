"""
Unit & contract tests for Sathus Enterprise PayIn Integration (Near4You - Company Ref ID 1).
Uses mocked HTTP responses with synthetic test secrets (no real credentials in source).
"""

import hashlib
import hmac
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.application.payin_config_service import PayInConfigService
from app.application.payin_routing_service import PayInProvider, PayInRoutingService
from app.application.sathus_payin_adapter import SathusPayInAdapter
from app.application.sathus_payin_client import (
    NEAR4YOU_COMPANY_REF_ID,
    SathusPayInClient,
    _compute_hmac_signature,
)


def test_routing_and_company_isolation():
    assert PayInRoutingService.resolve_provider(1) == PayInProvider.SATHUS
    assert PayInRoutingService.resolve_provider(2) == PayInProvider.BANKME

    with patch("app.application.payin_config_service.settings") as mock_settings:
        mock_settings.SATHUS_PAYIN_CLIENT_ID = "scid_test"
        mock_settings.SATHUS_PAYIN_CLIENT_SECRET = "sec_test"
        assert PayInConfigService.is_vendor_operational_for_company(1, "SATHUS") is True
        assert PayInConfigService.is_vendor_operational_for_company(2, "SATHUS") is False

    with pytest.raises(ValueError):
        SathusPayInClient.get_credentials(company_ref_id=2)


@pytest.mark.asyncio
async def test_oauth_token_caching_create_order_and_status_sync():
    SathusPayInClient.clear_token_cache()

    token_resp = MagicMock()
    token_resp.status_code = 200
    token_resp.json.return_value = {"access_token": "sat_test_token", "expires_in": 3600}

    create_resp = MagicMock()
    create_resp.status_code = 201
    create_resp.content = b"{}"
    create_resp.json.return_value = {
        "public_id": "pin_test123",
        "payin_reference": "PIN-20261224-TEST",
        "merchant_txn_id": "N4Y_TEST_001",
        "status": "PENDING",
        "payment_url": "https://checkout.example.invalid/pay/123",
        "qr_intent": "upi://pay?pa=test@bank&am=100.00",
        "fee_amount": "1.1000",
        "tax_amount": "0.1980",
        "net_credit_amount": "98.7020",
    }

    status_resp = MagicMock()
    status_resp.status_code = 200
    status_resp.content = b"{}"
    status_resp.json.return_value = {
        "public_id": "pin_test123",
        "payin_reference": "PIN-20261224-TEST",
        "status": "CAPTURED",
        "amount": "100.0000",
        "net_credit_amount": "98.7020",
        "updated_at": "2026-12-24T12:00:00Z",
    }

    mock_http = AsyncMock()
    mock_http.__aenter__.return_value = mock_http
    mock_http.__aexit__.return_value = None
    mock_http.post.side_effect = [token_resp, create_resp]
    mock_http.get.return_value = status_resp

    with patch("app.application.sathus_payin_client.settings") as mock_settings, patch(
        "app.application.sathus_payin_client.httpx.AsyncClient", return_value=mock_http
    ):
        mock_settings.SATHUS_PAYIN_CLIENT_ID = "scid_test"
        mock_settings.SATHUS_PAYIN_CLIENT_SECRET = "sec_test"
        mock_settings.SATHUS_PAYIN_SIGNING_SECRET = "ssig_test"
        mock_settings.SATHUS_PAYIN_BASE_URL = "https://payout.sathus.in"

        adapter = SathusPayInAdapter()
        res = await adapter.initiate_payin(
            tid="N4Y_TEST_001",
            amount=100.0,
            customer_name="Demo Customer",
            customer_mobile="9876543210",
            customer_email="demo@example.com",
            payment_mode="UPI",
            company_ref_id=NEAR4YOU_COMPANY_REF_ID,
        )
        assert res["success"] is True
        assert res["order_id"] == "pin_test123"
        assert res["status"] == "PENDING"
        assert res["payment_url"].startswith("https://")

        st = await adapter.check_status(
            tid="N4Y_TEST_001",
            provider_ref="pin_test123",
            company_ref_id=NEAR4YOU_COMPANY_REF_ID,
        )
        assert st["success"] is True
        assert st["status"] == "SUCCESS"
        assert st["provider_reference"] == "pin_test123"


def test_webhook_hmac_verification_and_canonical_signature():
    raw_body = json.dumps({"event": "payin.success", "public_id": "pin_test123", "status": "SUCCESS"})
    secret = "ssig_test_secret"
    valid_sig = hmac.new(secret.encode(), raw_body.encode(), hashlib.sha256).hexdigest()

    canonical = _compute_hmac_signature(secret, "POST", "/api/v1/ext/payin", "1700000000", "req-1", raw_body.encode())
    assert len(canonical) == 64

    with patch("app.application.sathus_payin_client.settings") as mock_settings:
        mock_settings.SATHUS_PAYIN_CLIENT_ID = "scid_test"
        mock_settings.SATHUS_PAYIN_CLIENT_SECRET = "sec_test"
        mock_settings.SATHUS_PAYIN_SIGNING_SECRET = secret
        mock_settings.SATHUS_PAYIN_BASE_URL = "https://payout.sathus.in"

        adapter = SathusPayInAdapter()
        assert adapter.verify_webhook({}, headers={"X-Signature": valid_sig}, raw_body=raw_body) is True
        assert adapter.verify_webhook({}, headers={"X-Signature": f"sha256={valid_sig}"}, raw_body=raw_body) is True
        assert adapter.verify_webhook({}, headers={"X-Signature": "invalid"}, raw_body=raw_body) is False


@pytest.mark.asyncio
async def test_error_envelope_parsing_ip_not_whitelisted():
    SathusPayInClient.clear_token_cache()
    token_resp = MagicMock(status_code=200)
    token_resp.json.return_value = {"access_token": "sat_test_token", "expires_in": 3600}

    err_resp = MagicMock(status_code=403, content=b'{"error":{"code":"IP_NOT_WHITELISTED"}}')
    err_resp.json.return_value = {
        "error": {"code": "IP_NOT_WHITELISTED", "message": "API access is not permitted from this IP address."}
    }
    err_resp.text = ""

    mock_http = AsyncMock()
    mock_http.__aenter__.return_value = mock_http
    mock_http.__aexit__.return_value = None
    mock_http.post.side_effect = [token_resp, err_resp]

    with patch("app.application.sathus_payin_client.settings") as mock_settings, patch(
        "app.application.sathus_payin_client.httpx.AsyncClient", return_value=mock_http
    ):
        mock_settings.SATHUS_PAYIN_CLIENT_ID = "scid_test"
        mock_settings.SATHUS_PAYIN_CLIENT_SECRET = "sec_test"
        mock_settings.SATHUS_PAYIN_SIGNING_SECRET = "ssig_test"
        mock_settings.SATHUS_PAYIN_BASE_URL = "https://payout.sathus.in"

        res = await SathusPayInClient.create_payin_order(
            tid="N4Y_ERR_001",
            amount=100.0,
            customer_name="Demo Customer",
            customer_mobile="9876543210",
            customer_email="demo@example.com",
        )
        assert res["success"] is False
        assert res["error_code"] == "IP_NOT_WHITELISTED"
