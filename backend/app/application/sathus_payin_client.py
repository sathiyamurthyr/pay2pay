"""
Official Sathus Enterprise PayIn API Client (Near4You - Company Ref ID 1).
Implements OAuth2 client_credentials token caching, HMAC-SHA256 request signing,
idempotent PayIn order creation, and status inquiry per https://payout.sathus.in/developer/docs.

Security:
- Credentials are read strictly from environment / Settings (never hardcoded).
- Strictly authorized for Near4You (company_ref_id == 1).
- Never logs secrets, access tokens, or signing keys.
"""

import hashlib
import hmac
import json
import logging
import re
import time
import uuid
from typing import Any, Dict, Optional, Tuple

import httpx

from app.core.config import settings

logger = logging.getLogger("sathus_payin_client")

NEAR4YOU_COMPANY_REF_ID = 1

_ALLOWED_PAYMENT_MODES = {"ALL", "UPI", "CC", "DC", "NB"}
_MODE_MAP = {
    "ALL": "ALL",
    "UPI": "UPI",
    "QR": "UPI",
    "UPI_QR": "UPI",
    "CC": "CC",
    "CREDIT_CARD": "CC",
    "DC": "DC",
    "DEBIT_CARD": "DC",
    "NB": "NB",
    "NET_BANKING": "NB",
    "NETBANKING": "NB",
}

# In-memory OAuth2 token cache keyed by (base_url, client_id)
_token_cache: Dict[Tuple[str, str], Tuple[str, float]] = {}


def _sanitize_mobile(raw_mobile: str) -> str:
    digits = re.sub(r"\D", "", str(raw_mobile or ""))
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def _sanitize_customer_name(raw_name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z .'\-]", " ", str(raw_name or "")).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if len(cleaned) < 2:
        cleaned = "Customer"
    return cleaned[:100]


def _normalize_payment_mode(mode: str) -> str:
    upper = (mode or "UPI").strip().upper()
    return _MODE_MAP.get(upper, "UPI" if "UPI" in upper else ("ALL" if upper not in _ALLOWED_PAYMENT_MODES else upper))


def _normalize_status(raw_status: Optional[str]) -> str:
    st = (raw_status or "").strip().upper()
    if st in ("SUCCESS", "CAPTURED", "PAID", "COMPLETED"):
        return "SUCCESS"
    if st in ("FAILED", "FAILURE", "DECLINED", "REJECTED", "ERROR"):
        return "FAILED"
    if st in ("EXPIRED", "TIMEOUT"):
        return "EXPIRED"
    if st in ("CANCELLED", "CANCELED", "ABORTED"):
        return "CANCELLED"
    if st == "AMOUNT_MISMATCH":
        return "AMOUNT_MISMATCH"
    if st in ("INITIATED", "PENDING", "PROCESSING", "CREATED"):
        return "PENDING"
    return "PENDING"


def _compute_hmac_signature(
    signing_secret: str,
    method: str,
    path: str,
    timestamp: str,
    request_id: str,
    raw_body: bytes,
) -> str:
    body_hash = hashlib.sha256(raw_body).hexdigest()
    canonical = f"{method.upper()}\n{path}\n{timestamp}\n{request_id}\n{body_hash}"
    return hmac.new(
        signing_secret.encode("utf-8"),
        canonical.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


class SathusPayInClient:
    """Official Sathus Enterprise PayIn HTTP Client for Near4You."""

    @classmethod
    def get_credentials(cls, company_ref_id: int = NEAR4YOU_COMPANY_REF_ID) -> Tuple[str, str, str, str]:
        """Returns (client_id, client_secret, signing_secret, base_url)."""
        if int(company_ref_id) != NEAR4YOU_COMPANY_REF_ID:
            raise ValueError(f"Sathus PayIn API is not authorized for company_ref_id={company_ref_id}")

        client_id = (getattr(settings, "SATHUS_PAYIN_CLIENT_ID", "") or "").strip()
        client_secret = (getattr(settings, "SATHUS_PAYIN_CLIENT_SECRET", "") or "").strip()
        signing_secret = (getattr(settings, "SATHUS_PAYIN_SIGNING_SECRET", "") or "").strip()
        base_url = (getattr(settings, "SATHUS_PAYIN_BASE_URL", "https://payout.sathus.in") or "https://payout.sathus.in").rstrip("/")

        if not client_id or not client_secret:
            raise RuntimeError("Sathus PayIn credentials (SATHUS_PAYIN_CLIENT_ID / SATHUS_PAYIN_CLIENT_SECRET) are not configured.")
        return client_id, client_secret, signing_secret, base_url

    @classmethod
    def clear_token_cache(cls) -> None:
        _token_cache.clear()

    @classmethod
    async def get_access_token(
        cls,
        company_ref_id: int = NEAR4YOU_COMPANY_REF_ID,
        force_refresh: bool = False,
    ) -> str:
        """Mints or reuses a cached 1-hour OAuth2 Bearer access token."""
        client_id, client_secret, _, base_url = cls.get_credentials(company_ref_id)
        cache_key = (base_url, client_id)
        now = time.time()

        if not force_refresh and cache_key in _token_cache:
            token, expires_at = _token_cache[cache_key]
            if now < expires_at - 60:
                return token

        url = f"{base_url}/api/v1/oauth/token"
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                url,
                json={
                    "grant_type": "client_credentials",
                    "client_id": client_id,
                    "client_secret": client_secret,
                },
                headers={"Accept": "application/json", "Content-Type": "application/json"},
            )

        if resp.status_code != 200:
            logger.error("Sathus OAuth2 token request failed with HTTP %d", resp.status_code)
            raise RuntimeError(f"Sathus OAuth2 authentication failed (HTTP {resp.status_code}).")

        data = resp.json()
        access_token = data.get("access_token")
        if not access_token:
            raise RuntimeError("Sathus OAuth2 response missing access_token.")

        expires_in = int(data.get("expires_in") or 3600)
        _token_cache[cache_key] = (access_token, now + expires_in)
        return access_token

    @classmethod
    def _build_signed_headers(
        cls,
        method: str,
        path: str,
        raw_body: bytes,
        access_token: str,
        client_id: str,
        signing_secret: str,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, str]:
        ts = str(int(time.time()))
        req_id = f"req-{uuid.uuid4().hex}"
        headers: Dict[str, str] = {
            "Accept": "application/json",
            "Authorization": f"Bearer {access_token}",
            "X-Client-Id": client_id,
            "X-Request-Timestamp": ts,
            "X-Request-Id": req_id,
        }
        if method.upper() in ("POST", "PUT", "PATCH"):
            headers["Content-Type"] = "application/json"
        if signing_secret:
            headers["X-Signature"] = _compute_hmac_signature(
                signing_secret=signing_secret,
                method=method,
                path=path,
                timestamp=ts,
                request_id=req_id,
                raw_body=raw_body,
            )
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    @classmethod
    async def create_payin_order(
        cls,
        tid: str,
        amount: float,
        customer_name: str,
        customer_mobile: str,
        customer_email: Optional[str] = None,
        reference_id: Optional[str] = None,
        callback_url: Optional[str] = None,
        return_url: Optional[str] = None,
        payment_mode: str = "UPI",
        note: Optional[str] = None,
        company_ref_id: int = NEAR4YOU_COMPANY_REF_ID,
        idempotency_key: Optional[str] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        """Creates a PayIn order via POST /api/v1/ext/payin."""
        client_id, _, signing_secret, base_url = cls.get_credentials(company_ref_id)
        access_token = await cls.get_access_token(company_ref_id)

        path = "/api/v1/ext/payin"
        url = f"{base_url}{path}"
        merchant_txn_id = re.sub(r"[^A-Za-z0-9._-]", "", str(reference_id or tid))[:64]
        safe_email = (customer_email or "").strip().lower() or "customer@near4you.store"
        safe_mobile = _sanitize_mobile(customer_mobile)

        payload: Dict[str, Any] = {
            "amount": f"{float(amount):.2f}",
            "payment_mode": _normalize_payment_mode(payment_mode),
            "customer_name": _sanitize_customer_name(customer_name),
            "customer_email": safe_email,
            "customer_mobile": safe_mobile,
            "merchant_txn_id": merchant_txn_id,
            "product_info": (note or f"Near4You PayIn {tid}")[:120],
        }
        if callback_url:
            payload["callback_url"] = callback_url
        if return_url:
            payload["return_url"] = return_url

        raw_body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        headers = cls._build_signed_headers(
            method="POST",
            path=path,
            raw_body=raw_body,
            access_token=access_token,
            client_id=client_id,
            signing_secret=signing_secret,
            idempotency_key=idempotency_key or f"idem-{merchant_txn_id}",
        )

        logger.info("Dispatching Sathus PayIn initiation: TID=%s, Amount=%.2f", tid, float(amount))
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(url, content=raw_body, headers=headers)
            resp_data = resp.json() if resp.content else {}
        except Exception as exc:
            logger.error("Sathus PayIn connection failed for TID=%s: %s", tid, exc)
            return {
                "success": False,
                "status": "FAILED",
                "error_code": "CONNECTION_ERROR",
                "message": f"Sathus PayIn connection failure: {exc}",
            }

        if resp.status_code in (200, 201):
            pub_id = resp_data.get("public_id")
            norm_status = _normalize_status(resp_data.get("status"))
            return {
                "success": True,
                "status": norm_status,
                "order_id": pub_id,
                "provider_reference": pub_id,
                "payin_reference": resp_data.get("payin_reference"),
                "merchant_txn_id": resp_data.get("merchant_txn_id") or merchant_txn_id,
                "payment_url": resp_data.get("payment_url"),
                "qr_intent": resp_data.get("qr_intent"),
                "fee_amount": resp_data.get("fee_amount"),
                "tax_amount": resp_data.get("tax_amount"),
                "net_credit_amount": resp_data.get("net_credit_amount"),
                "raw_response": resp_data,
            }

        err_obj = (
            resp_data.get("error")
            if isinstance(resp_data.get("error"), dict)
            else ((resp_data.get("detail") or {}).get("error") if isinstance(resp_data.get("detail"), dict) else {})
        )
        err_code = err_obj.get("code") or f"HTTP_{resp.status_code}"
        err_msg = err_obj.get("message") or resp.text[:300]
        logger.warning("Sathus PayIn API error HTTP %d (%s): %s", resp.status_code, err_code, err_msg)
        return {
            "success": False,
            "status": "FAILED",
            "error_code": err_code,
            "message": f"Sathus PayIn error ({err_code}): {err_msg}",
            "raw_response": resp_data,
        }

    @classmethod
    async def check_order_status(
        cls,
        payin_public_id: str,
        company_ref_id: int = NEAR4YOU_COMPANY_REF_ID,
    ) -> Dict[str, Any]:
        """Inquires status via GET /api/v1/ext/payin/{payin_public_id}/status."""
        if not payin_public_id:
            return {"success": False, "status": "PENDING", "message": "Missing payin_public_id."}

        client_id, _, signing_secret, base_url = cls.get_credentials(company_ref_id)
        access_token = await cls.get_access_token(company_ref_id)

        path = f"/api/v1/ext/payin/{payin_public_id}/status"
        url = f"{base_url}{path}"
        headers = cls._build_signed_headers(
            method="GET",
            path=path,
            raw_body=b"",
            access_token=access_token,
            client_id=client_id,
            signing_secret=signing_secret,
        )

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, headers=headers)
            resp_data = resp.json() if resp.content else {}
        except Exception as exc:
            logger.warning("Sathus PayIn status inquiry failed for %s: %s", payin_public_id, exc)
            return {
                "success": False,
                "status": "PENDING",
                "message": f"Sathus status check failed: {exc}",
            }

        if resp.status_code == 200:
            norm_status = _normalize_status(resp_data.get("status"))
            return {
                "success": True,
                "status": norm_status,
                "provider_reference": resp_data.get("public_id") or payin_public_id,
                "payin_reference": resp_data.get("payin_reference"),
                "amount": resp_data.get("amount"),
                "net_credit_amount": resp_data.get("net_credit_amount"),
                "updated_at": resp_data.get("updated_at"),
                "raw_response": resp_data,
            }

        err_obj = (
            resp_data.get("error")
            if isinstance(resp_data.get("error"), dict)
            else ((resp_data.get("detail") or {}).get("error") if isinstance(resp_data.get("detail"), dict) else {})
        )
        return {
            "success": False,
            "status": "PENDING",
            "error_code": err_obj.get("code") or f"HTTP_{resp.status_code}",
            "message": err_obj.get("message") or resp.text[:200],
            "raw_response": resp_data,
        }

    @classmethod
    def verify_webhook_signature(
        cls,
        raw_body: str,
        headers: Optional[Dict[str, str]] = None,
        signature: Optional[str] = None,
        company_ref_id: int = NEAR4YOU_COMPANY_REF_ID,
    ) -> bool:
        """Constant-time HMAC-SHA256 verification for inbound Sathus PayIn webhooks."""
        h_lower = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
        sig = (
            signature
            or h_lower.get("x-signature")
            or h_lower.get("x-sathus-signature")
            or h_lower.get("x-webhook-signature")
            or ""
        ).strip()
        if sig.startswith("sha256="):
            sig = sig[7:]
        if not sig:
            return False

        _, _, signing_secret, _ = cls.get_credentials(company_ref_id)
        if not signing_secret:
            return False

        body_bytes = (raw_body or "").encode("utf-8")
        expected = hmac.new(signing_secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected.lower(), sig.lower())
