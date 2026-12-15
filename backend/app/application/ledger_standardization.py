"""
Centralized Ledger & Transaction Presentation Standardization Utilities.

Reuses the existing `public.transactions`, `public.wallet_ledger`, and
`GET /api/v1/transactions/*` reporting contracts to guarantee:
1. Original Transaction ID (TID) consistency across debits, reversals, GST/TDS credits.
2. Standardized human-readable service display names without breaking raw codes.
3. Clear, complete ledger descriptions replacing vague labels like "Adjustment" or "Transaction".
"""

import re
from typing import Any, Dict, Optional, Tuple


_PREFIX_RE = re.compile(
    r"^(?:REV-COMM|REV-GST|REV|REFUND|COMM|GST|TDS|MOCK-DR|MOCK-COMM|MOCK-GST|TPAY-PRIN|TPAY-CHG|TPAY-GST|TPAY|TREV-PRIN|TREV-CHG|TREV-GST|TREV|TCCB|TCC)-(.+)$",
    re.IGNORECASE,
)
_TID_IN_TEXT_RE = re.compile(
    r"(?:Original\s*TID|Ref|TID)\s*[:#]\s*([A-Za-z0-9_-]{4,})",
    re.IGNORECASE,
)

SERVICE_DISPLAY_MAP: Dict[str, str] = {
    "MOBILE_PREPAID_RECHARGE": "Mobile Prepaid Recharge",
    "MOBILE_PREPAID": "Mobile Prepaid Recharge",
    "PREPAID": "Mobile Prepaid Recharge",
    "MOBILE_POSTPAID_BILL": "Mobile Postpaid Payment",
    "MOBILE_POSTPAID_PAYMENT": "Mobile Postpaid Payment",
    "MOBILE_POSTPAID": "Mobile Postpaid Payment",
    "POSTPAID": "Mobile Postpaid Payment",
    "RECHARGE": "Mobile Recharge",
    "PAYOUT": "Payout",
    "PAYOUT_TEST": "Payout (Test)",
    "PAYOUT_TEST_CHARGE": "Payout Service Charges (Test)",
    "PAYOUT_TEST_GST": "GST on Payout Service Charges (Test)",
    "PAYOUT_TEST_REVERSAL": "Payout Reversal (Test)",
    "PAYOUT_TEST_CHARGE_REVERSAL": "Payout Charges Reversal (Test)",
    "PAYOUT_TEST_GST_REVERSAL": "Payout GST Reversal (Test)",
    "MOCK_PAYOUT": "Payout (Test)",
    "MOCK_PAYOUT_REVERSAL": "Payout Reversal (Test)",
    "PAYOUT_REVERSAL": "Payout Reversal",
    "PAYOUT_REVERSAL_TEST": "Payout Reversal (Test)",
    "DMT": "DMT Transfer",
    "AEPS": "AEPS",
    "UPI": "UPI",
    "QR_CODE": "QR Code Payment",
    "QR_PAYIN": "QR Code Payment",
    "QR_PAYMENT": "QR Code Payment",
    "QR_TEST": "QR Code Payment (Test)",
    "BBPS": "BBPS Bill Payment",
    "BBPS_BILL": "BBPS Bill Payment",
    "CREDIT_CARD": "Credit Card Payment",
    "CREDIT_CARD_PAYMENT": "Credit Card Payment",
    "CC_BILL_PAY": "Credit Card Payment",
    "CC_BILL_PAY_TEST": "Credit Card Payment (Test)",
    "CC_BILL_PAY_BULK_TEST": "Credit Card Bulk Payment (Test)",
    "CARD_TO_CASH": "Card-to-Cash",
    "SETTLEMENT": "Settlement",
    "PAYIN_TOPUP": "PayIn Top-Up",
    "PAYIN": "PayIn Top-Up",
    "PAYIN_TEST": "PayIn Top-Up (Test)",
    "PAYIN_CHARGE_TEST": "PayIn Charges (Test)",
    "TOPUP": "Wallet Top-Up",
    "MANUAL_TOPUP": "Wallet Top-Up",
    "WALLET_CREDIT": "Wallet Credit",
    "WALLET_DEBIT": "Wallet Debit",
    "MANUAL_DEBIT": "Wallet Debit",
    "BENE_VERIFY": "Beneficiary Verification",
    "BENE_VERIFICATION": "Beneficiary Verification",
    "BENEFICIARY_VERIFICATION": "Beneficiary Verification",
    "PAN_VERIFICATION": "PAN Verification",
    "AADHAAR_VERIFICATION": "Aadhaar Verification",
    "AADHAAR_EKYC": "Aadhaar Verification",
    "COMMISSION": "Commission Credit",
    "MOCK_COMMISSION": "Commission Credit (Test)",
    "GST": "GST Adjustment",
    "MOCK_GST": "GST Charge (Test)",
    "GST_CREDIT": "GST Credit",
    "TDS": "TDS Adjustment",
    "TDS_CREDIT": "TDS Credit",
}

VAGUE_DESCRIPTIONS = {
    "",
    "adjustment",
    "transaction",
    "payout",
    "payout amount",
    "payout charge",
    "payout amount reversal",
    "payout charge reversal",
    "gst",
    "gst reversal",
    "tds",
    "tds reversal",
    "refund",
    "wallet credit",
    "wallet debit",
}


def strip_ledger_prefix(identifier: Optional[str]) -> str:
    """Strip ledger adjustment prefixes (REV-, COMM-, GST-, TDS-, REFUND-) to obtain base TID."""
    raw = (identifier or "").strip()
    if not raw:
        return ""
    m = _PREFIX_RE.match(raw)
    if m:
        return m.group(1).strip()
    return raw


def detect_is_reversal(
    *,
    txn_id: Optional[str] = None,
    ref_id: Optional[str] = None,
    raw_service: Optional[str] = None,
    entry_type: Optional[str] = None,
    status: Optional[str] = None,
    narration: Optional[str] = None,
) -> bool:
    """Detect whether a ledger movement represents a reversal/refund of a transaction."""
    t_up = (txn_id or "").strip().upper()
    r_up = (ref_id or "").strip().upper()
    s_up = (raw_service or "").strip().upper()
    e_up = (entry_type or "").strip().upper()
    st_up = (status or "").strip().upper()
    n_low = (narration or "").strip().lower()

    if st_up in {"REVERSED", "REFUNDED"}:
        return True
    if s_up in {"REFUND", "PAYOUT_REVERSAL", "PAYOUT_TEST_REVERSAL", "PAYOUT_TEST_CHARGE_REVERSAL", "PAYOUT_TEST_GST_REVERSAL", "MOCK_PAYOUT_REVERSAL"}:
        return True
    if t_up.startswith("REV-") or t_up.startswith("REFUND-") or t_up.startswith("TREV-"):
        return True
    if r_up.startswith("REV-") or r_up.startswith("REFUND-") or r_up.startswith("TREV-"):
        return True
    if "reversal" in n_low or "refund" in n_low:
        return True
    if s_up.startswith("PAYOUT") and e_up in {"CREDIT", "CR"}:
        return True
    return False


def resolve_original_txn_id(
    txn_id: Optional[str],
    ref_id: Optional[str] = None,
    narration: Optional[str] = None,
    entry_type: Optional[str] = None,
    raw_service: Optional[str] = None,
    status: Optional[str] = None,
) -> Tuple[str, bool, Optional[str]]:
    """
    Resolve the canonical Original Transaction ID across debits, reversals, GST/TDS credits,
    and commission entries.

    Returns:
        (original_txn_id, is_reversal, reversal_reference)
    """
    raw_txn = (txn_id or "").strip()
    raw_ref = (ref_id or "").strip()
    is_rev = detect_is_reversal(
        txn_id=raw_txn,
        ref_id=raw_ref,
        raw_service=raw_service,
        entry_type=entry_type,
        status=status,
        narration=narration,
    )

    t_up = raw_txn.upper()
    r_up = raw_ref.upper()

    if t_up.startswith(("REV-COMM-", "REV-GST-", "REV-", "REFUND-", "COMM-", "GST-", "TDS-", "MOCK-DR-", "MOCK-COMM-", "MOCK-GST-", "TPAY-", "TCCB-", "TCC-")):
        stripped_txn = strip_ledger_prefix(raw_txn)
        if raw_ref and not r_up.startswith(("REV-", "REFUND-", "COMM-", "GST-", "TDS-")):
            orig = raw_ref
        else:
            m = _TID_IN_TEXT_RE.search(narration or "")
            orig = m.group(1).strip() if m else stripped_txn
        rev_ref = raw_txn if is_rev else (raw_ref or None)
        return orig, is_rev, rev_ref

    if raw_ref and t_up.startswith("TCC") and r_up.startswith("MOCKCC"):
        return raw_ref, is_rev, (raw_txn if is_rev else None)

    rev_ref = raw_ref if (is_rev and r_up.startswith(("REV-", "REFUND-"))) else (f"REV-{raw_txn}" if is_rev and raw_txn else None)
    return raw_txn, is_rev, rev_ref


def standardize_service_name(
    raw_service: Optional[str],
    *,
    entry_type: Optional[str] = None,
    narration: Optional[str] = None,
    status: Optional[str] = None,
    txn_id: Optional[str] = None,
    ref_id: Optional[str] = None,
) -> str:
    """
    Map raw backend service enums/variations into standardized display names
    while accounting accurately for reversals, GST/TDS credits, and wallet credits/debits.
    """
    s_clean = (raw_service or "").strip()
    s_norm = s_clean.upper().replace(" ", "_")
    e_up = (entry_type or "").strip().upper()
    is_credit = e_up in {"CREDIT", "CR"}
    n_low = (narration or "").strip().lower()
    t_up = (txn_id or "").strip().upper()
    r_up = (ref_id or "").strip().upper()
    is_rev = detect_is_reversal(
        txn_id=txn_id,
        ref_id=ref_id,
        raw_service=s_norm,
        entry_type=e_up,
        status=status,
        narration=narration,
    )

    if "gst" in n_low and ("credit" in n_low or is_credit) and not is_rev:
        return "GST Credit"
    if "tds" in n_low and ("credit" in n_low or is_credit) and not is_rev:
        return "TDS Credit"

    if s_norm in {"MOBILE_PREPAID_RECHARGE", "MOBILE_PREPAID", "PREPAID"}:
        return "Mobile Prepaid Reversal" if is_rev else "Mobile Prepaid Recharge"
    if s_norm in {"MOBILE_POSTPAID_BILL", "MOBILE_POSTPAID_PAYMENT", "MOBILE_POSTPAID", "POSTPAID"}:
        return "Mobile Postpaid Reversal" if is_rev else "Mobile Postpaid Payment"
    if s_norm == "RECHARGE":
        if "postpaid" in n_low:
            return "Mobile Postpaid Reversal" if is_rev else "Mobile Postpaid Payment"
        if "prepaid" in n_low:
            return "Mobile Prepaid Reversal" if is_rev else "Mobile Prepaid Recharge"
        return "Mobile Recharge Reversal" if is_rev else "Mobile Recharge"

    if s_norm in {"PAYOUT", "PAYOUT_REVERSAL"}:
        return "Payout Reversal" if (is_rev or s_norm == "PAYOUT_REVERSAL") else "Payout"
    if s_norm in {"PAYOUT_TEST", "PAYOUT_REVERSAL_TEST"}:
        return "Payout Reversal (Test)" if (is_rev or s_norm == "PAYOUT_REVERSAL_TEST") else "Payout (Test)"
    if s_norm in {"CREDIT_CARD", "CREDIT_CARD_PAYMENT", "CC_BILL_PAY"}:
        return "Credit Card Payment Reversal" if is_rev else "Credit Card Payment"
    if s_norm in {"CC_BILL_PAY_TEST", "CC_BILL_PAY_BULK_TEST"}:
        return "Credit Card Payment Reversal (Test)" if is_rev else SERVICE_DISPLAY_MAP.get(s_norm, "Credit Card Payment (Test)")
    if s_norm in {"PAYIN_TEST"}:
        return "PayIn Top-Up (Test)"
    if s_norm in {"QR_CODE", "QR_PAYIN", "QR_PAYMENT"}:
        return "QR Code Payment"
    if s_norm in {"QR_TEST"}:
        return "QR Code Payment (Test)"
    if s_norm in {"MOCK_COMMISSION"}:
        return "Commission Reversal (Test)" if is_rev else "Commission Credit (Test)"
    if s_norm in {"MOCK_GST"}:
        return "GST Reversal (Test)" if is_rev else "GST Charge (Test)"

    if s_norm == "DMT":
        return "DMT Reversal" if is_rev else "DMT Transfer"
    if s_norm in {"BBPS", "BBPS_BILL"}:
        return "BBPS Bill Reversal" if is_rev else "BBPS Bill Payment"
    if s_norm in {"BENE_VERIFY", "BENE_VERIFICATION", "BENEFICIARY_VERIFICATION"}:
        return "Beneficiary Verification Reversal" if is_rev else "Beneficiary Verification"
    if s_norm in {"PAN_VERIFICATION"} or "pan" in s_norm.lower():
        return "PAN Verification Reversal" if is_rev else "PAN Verification"
    if s_norm in {"AADHAAR_VERIFICATION", "AADHAAR_EKYC"}:
        return "Aadhaar Verification Reversal" if is_rev else "Aadhaar Verification"

    if s_norm == "MANUAL_ADJUSTMENT":
        if is_rev:
            return "Wallet Credit" if is_credit else "Wallet Debit"
        return "Wallet Credit" if is_credit else "Wallet Debit"

    if s_norm == "GST":
        return "GST Credit" if is_credit else "GST Charge"
    if s_norm == "TDS":
        return "TDS Credit" if is_credit else "TDS Deduction"

    if s_norm == "REFUND":
        combined = f"{n_low} {t_up} {r_up}".lower()
        if "postpaid" in combined:
            return "Mobile Postpaid Reversal"
        if "prepaid" in combined or "mr20" in combined or "recharge" in combined:
            return "Mobile Prepaid Reversal"
        if "bbps" in combined:
            return "BBPS Bill Reversal"
        if "payout" in combined or "cpay" in combined or "pay2" in combined:
            return "Payout Reversal"
        if "pan" in combined:
            return "PAN Verification Reversal"
        if "aadhaar" in combined:
            return "Aadhaar Verification Reversal"
        return "Transaction Reversal"

    if s_norm in SERVICE_DISPLAY_MAP:
        return SERVICE_DISPLAY_MAP[s_norm]

    if s_clean:
        return s_clean.replace("_", " ").title()
    return "Wallet Credit" if is_credit else "Wallet Debit"


def classify_ledger_component(
    narration: Optional[str],
    entry_type: Optional[str] = None,
    raw_service: Optional[str] = None,
    is_reversal: bool = False,
) -> str:
    """Classify a ledger row component type (Principal, Service Charge, GST, TDS, Commission, Reversal)."""
    n_low = (narration or "").strip().lower()
    s_up = (raw_service or "").strip().upper()
    if "gst" in n_low or s_up in {"GST", "GST_CREDIT"}:
        return "GST"
    if "tds" in n_low or s_up in {"TDS", "TDS_CREDIT"}:
        return "TDS"
    if "commission" in n_low or s_up == "COMMISSION":
        return "Commission"
    if re.search(r"\b(service\s+charge|payout\s+charge|charges?|service\s+fee|fees?)\b", n_low):
        return "Service Charge"
    if is_reversal or "reversal" in n_low or "refund" in n_low:
        return "Reversal"
    return "Principal"


def enrich_ledger_description(
    raw_desc: Optional[str],
    *,
    raw_service: Optional[str],
    service_display: str,
    entry_type: Optional[str],
    orig_txn_id: str,
    ref_id: Optional[str] = None,
    is_reversal: bool = False,
) -> str:
    """
    Produce a complete, clear transaction/ledger description without vague placeholders
    and with explicit Original TID traceability for reversals and tax adjustments.
    """
    desc = (raw_desc or "").strip()
    desc_low = desc.lower()
    e_up = (entry_type or "DEBIT").strip().upper()
    is_credit = e_up in {"CREDIT", "CR"}
    action_label = "Credit" if is_credit else "Debit"

    # Normalize vague or generic system placeholders
    if (
        desc_low in VAGUE_DESCRIPTIONS
        or desc_low.startswith("wallet credit (")
        or desc_low.startswith("wallet debit (")
    ):
        if desc_low == "payout amount":
            return f"Payout Transfer – Principal Debit (TID: {orig_txn_id})"
        if desc_low == "payout charge":
            return f"Payout Transfer – Service Charge Debit (TID: {orig_txn_id})"
        if desc_low == "payout amount reversal":
            return f"Payout Reversal – Principal Credit (Original TID: {orig_txn_id})"
        if desc_low == "payout charge reversal":
            return f"Payout Reversal – Service Charge Credit (Original TID: {orig_txn_id})"
        if desc_low == "gst":
            return f"{service_display} – GST Debit (TID: {orig_txn_id})"
        if desc_low == "gst reversal":
            return f"{service_display} – GST Credit Reversal (Original TID: {orig_txn_id})"
        if desc_low == "tds":
            return f"{service_display} – TDS {action_label} (TID: {orig_txn_id})"
        if desc_low == "tds reversal":
            return f"{service_display} – TDS Credit Reversal (Original TID: {orig_txn_id})"
        if is_reversal:
            return f"{service_display} – Full Reversal Credit (Original TID: {orig_txn_id})"
        return f"{service_display} – {action_label} Entry (TID: {orig_txn_id})"

    # Ensure reversals explicitly reference Original TID
    if is_reversal and orig_txn_id and orig_txn_id not in desc:
        return f"{desc} (Original TID: {orig_txn_id})"
    if not is_reversal and orig_txn_id and orig_txn_id not in desc and len(desc) < 42:
        return f"{desc} (TID: {orig_txn_id})"
    return desc


_VENDOR_INTERNAL_MARKERS = (
    "insufficient balance",
    "insufficient fund",
    "low balance",
    "wallet balance",
    "vendor balance",
    "merchant balance",
    "agent balance",
    "operator balance",
    "float balance",
    "credit limit",
    "quota exceeded",
    "earthlypath",
    "provider",
    "gateway",
    "unauthorized",
    "unauthorised",
    "invalid token",
    "invalid key",
    "authorisedkey",
    "secret",
    "whitelist",
    "ip not allowed",
    "timeout",
    "timed out",
    "unreachable",
    "connection refused",
    "traceback",
    "http 5",
    "status 5",
)


def is_vendor_internal_error(raw_message: Optional[str]) -> bool:
    """Return True if raw provider error reveals internal balance, credentials, gateway, or stack details."""
    msg_low = (raw_message or "").strip().lower()
    if not msg_low:
        return False
    return any(marker in msg_low for marker in _VENDOR_INTERNAL_MARKERS)


def sanitize_customer_recharge_message(
    raw_message: Optional[str],
    *,
    status: Optional[str] = None,
    reversal_status: Optional[str] = None,
    reversal_confirmed: Optional[bool] = None,
) -> Dict[str, str]:
    """
    Separate internal vendor errors (e.g. 'Insufficient Balance...!') from
    customer-friendly Retailer Portal messages.

    Never claims reversal success unless wallet reversal is actually confirmed.
    """
    st_up = (status or "").strip().upper()
    rev_up = (reversal_status or "").strip().upper()
    confirmed = (
        bool(reversal_confirmed)
        if reversal_confirmed is not None
        else (rev_up == "REVERSED" and st_up == "REVERSED")
    )
    raw_clean = (raw_message or "").strip()
    internal_err = is_vendor_internal_error(raw_clean)

    if st_up == "SUCCESS":
        return {
            "title": "Recharge Successful",
            "message": raw_clean if (raw_clean and not internal_err) else "Recharge processed successfully.",
            "summary": "Recharge processed successfully.",
        }

    if st_up == "PENDING":
        return {
            "title": "Transaction Pending",
            "message": (
                raw_clean
                if (raw_clean and not internal_err)
                else "Awaiting operator confirmation. Please use Status Check shortly."
            ),
            "summary": "Awaiting operator confirmation.",
        }

    if confirmed:
        if internal_err or not raw_clean:
            return {
                "title": "Service Temporary Down",
                "message": "Service Temporarily Unavailable. Your amount has been reversed to your wallet.",
                "summary": "Service Temporarily Unavailable",
            }
        return {
            "title": "Transaction Failed & Reversed",
            "message": f"{raw_clean} Your amount has been reversed to your wallet.",
            "summary": raw_clean,
        }

    if internal_err or not raw_clean:
        return {
            "title": "Service Temporary Down",
            "message": "Service Temporarily Unavailable. Wallet reversal is being verified.",
            "summary": "Service Temporarily Unavailable",
        }

    return {
        "title": "Transaction Failed",
        "message": raw_clean,
        "summary": raw_clean,
    }


def sanitize_vendor_text_for_retailer(text_val: Optional[str]) -> str:
    """Redact vendor-internal balance/gateway phrases from retailer-facing descriptions and comments."""
    val = (text_val or "").strip()
    if not val:
        return ""
    if is_vendor_internal_error(val):
        if ":" in val:
            head, tail = val.rsplit(":", 1)
            if is_vendor_internal_error(tail):
                return f"{head.strip()}: Service Temporarily Unavailable"
        return "Service Temporarily Unavailable"
    return val


def build_payout_ledger_components(
    *,
    tx_number: str,
    opening_balance: float,
    principal_amount: float,
    charge_amount: float,
    gst_amount: float,
    entry_type: str = "DEBIT",
) -> list:
    """
    Build sequential 3-component Payout ledger entries (Principal, Service Charges, GST)
    using Decimal rounding so opening/closing balances reconcile step-by-step.
    """
    from decimal import Decimal, ROUND_HALF_UP

    def _d2(v: Any) -> Decimal:
        return Decimal(str(v or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    is_credit = str(entry_type or "").strip().upper() == "CREDIT"
    running = _d2(opening_balance)
    prefix = "REV-" if is_credit else ""

    raw_items = [
        (
            f"{prefix}PRIN",
            "Payout Principal Amount",
            _d2(principal_amount),
            f"{'Reversal – ' if is_credit else ''}Payout Principal Amount ({'Original ' if is_credit else ''}TID: {tx_number})",
        ),
        (
            f"{prefix}CHG",
            "Payout Service Charges",
            _d2(charge_amount),
            f"{'Reversal – ' if is_credit else ''}Payout Service Charges ({'Original ' if is_credit else ''}TID: {tx_number})",
        ),
        (
            f"{prefix}GST",
            "GST on Payout Service Charges",
            _d2(gst_amount),
            f"{'Reversal – ' if is_credit else ''}GST on Payout Service Charges ({'Original ' if is_credit else ''}TID: {tx_number})",
        ),
    ]

    result = []
    for suffix, label, amt_d, narration in raw_items:
        if amt_d <= Decimal("0.00"):
            continue
        before = running
        after = _d2(running + amt_d) if is_credit else _d2(running - amt_d)
        result.append({
            "ref_id": f"{tx_number}-{suffix}",
            "label": label,
            "narration": narration,
            "amount": float(amt_d),
            "balance_before": float(before),
            "balance_after": float(after),
        })
        running = after
    return result
