"""
Isolated EarthlyPath HTTP Client for Mobile Prepaid & Postpaid Recharge.

Implements strictly the documented EarthlyPath endpoints:
- POST /BalanceCheck
- POST /PlanFetchApi
- POST /DoRecharge
- POST /DoPostpaidBillFetch
- POST /DoPostpaidBillPayment
- POST /BbpsCheckStatus

Never logs secrets (AuthorisedKey / tokenKey) and never invents undocumented endpoints.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, Optional

import httpx

logger = logging.getLogger("earthlypath_recharge_client")


@dataclass
class EarthlyPathCredentials:
    base_url: str
    authorised_key: str
    token_key: str
    timeout_seconds: int = 30


@dataclass
class EarthlyPathNormalizedStatus:
    state: str  # SUCCESS | PENDING | FAILED
    status_code: str
    inner_status: str
    message: str
    order_id: str
    vendor_txn_id: str
    operator_ref: str
    voucher_code: str
    raw_response: Dict[str, Any]


def classify_earthlypath_response(
    raw: Dict[str, Any],
    fallback_order_id: str = "",
) -> EarthlyPathNormalizedStatus:
    """
    Normalizes EarthlyPath response payloads across DoRecharge, DoPostpaidBillPayment,
    and BbpsCheckStatus.

    EarthlyPath docs define:
    - statusCode: "TXN" (Success), "ERR" (Failed), "TUP" (Pending)
    - Bill/Postpaid payment responses can still return statusCode="TXN" with
      dataContent.Status="Pending" or statusMsg="PENDING"; inspect inner status first.
    """
    status_code = str(raw.get("statusCode") or "").strip().upper()
    status_msg = str(raw.get("statusMsg") or raw.get("message") or "").strip()
    top_status = str(raw.get("status") or "").strip().upper()

    dc = raw.get("dataContent")
    dc_dict = dc if isinstance(dc, dict) else {}

    inner_status = str(
        dc_dict.get("Status")
        or dc_dict.get("status")
        or top_status
        or ""
    ).strip().upper()

    order_id = str(
        dc_dict.get("OrderId")
        or dc_dict.get("orderId")
        or dc_dict.get("agentId")
        or fallback_order_id
    ).strip()
    vendor_txn_id = str(
        dc_dict.get("TransactionId")
        or dc_dict.get("transactionId")
        or dc_dict.get("OrderId")
        or ""
    ).strip()
    operator_ref = str(
        dc_dict.get("OperatorId")
        or dc_dict.get("operatorId")
        or ""
    ).strip()
    voucher_code = str(dc_dict.get("VoucherCode") or "").strip()

    if status_code == "TUP" or inner_status in ("PENDING", "TUP", "IN_PROGRESS", "PROCESSING"):
        state = "PENDING"
    elif status_code in ("ERR", "FAIL", "FAILED") or inner_status in ("FAILED", "FAILURE", "ERR", "ERROR"):
        state = "FAILED"
    elif status_code in ("TXN", "1") and inner_status in ("SUCCESS", "COMPLETED", "TXN", ""):
        if status_msg.upper() == "PENDING":
            state = "PENDING"
        else:
            state = "SUCCESS"
    elif inner_status in ("SUCCESS", "COMPLETED"):
        state = "SUCCESS"
    else:
        state = "FAILED"

    default_msg = {
        "SUCCESS": "Transaction Successful",
        "PENDING": "Transaction is pending operator confirmation.",
        "FAILED": "Provider declined the request.",
    }[state]

    return EarthlyPathNormalizedStatus(
        state=state,
        status_code=status_code,
        inner_status=inner_status,
        message=status_msg or default_msg,
        order_id=order_id,
        vendor_txn_id=vendor_txn_id,
        operator_ref=operator_ref,
        voucher_code=voucher_code,
        raw_response=raw,
    )


class EarthlyPathRechargeClient:
    """Async HTTP client wrapping documented EarthlyPath endpoints."""

    @classmethod
    async def post(
        cls,
        creds: EarthlyPathCredentials,
        endpoint: str,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        if not creds.authorised_key or not creds.token_key:
            raise ValueError("EarthlyPath credentials are not configured for this company.")

        url = f"{creds.base_url.rstrip('/')}/{endpoint.lstrip('/')}"
        headers = {
            "AuthorisedKey": creds.authorised_key,
            "Content-Type": "application/json",
        }
        body = {"tokenKey": creds.token_key, **payload}

        async with httpx.AsyncClient(timeout=float(creds.timeout_seconds or 30)) as client:
            resp = await client.post(url, json=body, headers=headers)

        try:
            data = resp.json()
        except Exception as exc:
            raise RuntimeError(
                f"EarthlyPath non-JSON response ({resp.status_code}) on {endpoint}"
            ) from exc

        if not isinstance(data, dict):
            raise RuntimeError(f"Unexpected EarthlyPath response shape on {endpoint}")
        return data

    @classmethod
    async def check_balance(cls, creds: EarthlyPathCredentials) -> Dict[str, Any]:
        return await cls.post(creds, "/BalanceCheck", {})

    @classmethod
    async def fetch_plans(
        cls,
        creds: EarthlyPathCredentials,
        *,
        operator_id: str,
        circle_id: str,
    ) -> Dict[str, Any]:
        return await cls.post(
            creds,
            "/PlanFetchApi",
            {
                "OperatorId": str(operator_id).strip(),
                "CircleId": str(circle_id).strip(),
            },
        )

    @classmethod
    async def do_prepaid_recharge(
        cls,
        creds: EarthlyPathCredentials,
        *,
        order_id: str,
        mobile_no: str,
        amount: str,
        op_code: str,
        param1: str = "",
        param2: str = "",
    ) -> Dict[str, Any]:
        return await cls.post(
            creds,
            "/DoRecharge",
            {
                "orderId": order_id,
                "MobileNo": mobile_no,
                "Amount": amount,
                "OpCode": str(op_code).strip(),
                "ServiceType": "Mobile",
                "Param1": param1,
                "Param2": param2,
            },
        )

    @classmethod
    async def do_postpaid_bill_fetch(
        cls,
        creds: EarthlyPathCredentials,
        *,
        consumer_no: str,
        operator_code: str,
        param1: str = "",
        param2: str = "",
    ) -> Dict[str, Any]:
        return await cls.post(
            creds,
            "/DoPostpaidBillFetch",
            {
                "consumerNo": consumer_no,
                "operatorCode": str(operator_code).strip(),
                "Param1": param1,
                "Param2": param2,
            },
        )

    @classmethod
    async def do_postpaid_bill_payment(
        cls,
        creds: EarthlyPathCredentials,
        *,
        order_id: str,
        consumer_no: str,
        consumer_name: str,
        bill_due_date: str,
        bill_amount: str,
        operator_code: str,
        bill_validation_id: str,
        consumer_mobile_no: str,
        param1: str = "",
        param2: str = "",
    ) -> Dict[str, Any]:
        return await cls.post(
            creds,
            "/DoPostpaidBillPayment",
            {
                "orderId": order_id,
                "consumerNo": consumer_no,
                "consumerName": consumer_name,
                "billDueDate": bill_due_date,
                "billAmount": bill_amount,
                "operatorCode": str(operator_code).strip(),
                "billValidationId": bill_validation_id,
                "consumerMobileNo": consumer_mobile_no,
                "Param1": param1,
                "Param2": param2,
            },
        )

    @classmethod
    async def check_status(
        cls,
        creds: EarthlyPathCredentials,
        *,
        order_id: str,
    ) -> Dict[str, Any]:
        return await cls.post(
            creds,
            "/BbpsCheckStatus",
            {"OrderId": order_id},
        )

    @classmethod
    async def do_dth_recharge(
        cls,
        creds: EarthlyPathCredentials,
        *,
        order_id: str,
        subscriber_id: str,
        amount: str,
        op_code: str,
        param1: str = "",
        param2: str = "",
    ) -> Dict[str, Any]:
        return await cls.post(
            creds,
            "/DoRecharge",
            {
                "orderId": order_id,
                "MobileNo": subscriber_id,
                "Amount": amount,
                "OpCode": str(op_code).strip(),
                "ServiceType": "DTH",
                "Param1": param1,
                "Param2": param2,
            },
        )

    @classmethod
    async def bbps_bill_fetch(
        cls,
        creds: EarthlyPathCredentials,
        *,
        endpoint: str,
        consumer_no: str,
        operator_code: str,
        param1: str = "",
        param2: str = "",
        mobile_no: str = "",
        dob: str = "",
    ) -> Dict[str, Any]:
        clean_ep = "/" + endpoint.lstrip("/")
        if clean_ep == "/InsuranceBillFetch":
            body: Dict[str, Any] = {
                "consumerNo": consumer_no,
                "operatorCode": str(operator_code).strip(),
                "MobileNo": mobile_no,
                "dob": dob,
                "Param1": param1,
            }
        else:
            body = {
                "consumerNo": consumer_no,
                "operatorCode": str(operator_code).strip(),
                "Param1": param1,
                "Param2": param2,
            }
        return await cls.post(creds, clean_ep, body)

    @classmethod
    async def bbps_bill_payment(
        cls,
        creds: EarthlyPathCredentials,
        *,
        endpoint: str,
        order_id: str,
        consumer_no: str,
        consumer_name: str,
        bill_due_date: str,
        bill_amount: str,
        operator_code: str,
        bill_validation_id: str = "",
        consumer_mobile_no: str = "",
        param1: str = "",
        param2: str = "",
    ) -> Dict[str, Any]:
        clean_ep = "/" + endpoint.lstrip("/")
        if clean_ep in ("/BbpsDirectPay", "/OfflineBbpsDirectPay", "/GasBillDirectPay", "/DoPostpaidDirectPay", "/FastagBillPayment"):
            body: Dict[str, Any] = {
                "orderId": order_id,
                "consumerNo": consumer_no,
                "billAmount": bill_amount,
                "operatorCode": str(operator_code).strip(),
                "Param1": param1,
                "Param2": param2,
            }
            if clean_ep != "/GasBillDirectPay":
                body["billDueDate"] = bill_due_date
            return await cls.post(creds, clean_ep, body)

        if clean_ep == "/InsuranceDirectPay":
            return await cls.post(
                creds,
                clean_ep,
                {
                    "orderId": order_id,
                    "consumerNo": consumer_no,
                    "billAmount": bill_amount,
                    "operatorCode": str(operator_code).strip(),
                    "consumerMobileNo": consumer_mobile_no,
                    "billDueDate": bill_due_date,
                    "Param1": param1,
                    "Param2": param2,
                },
            )

        return await cls.post(
            creds,
            clean_ep,
            {
                "orderId": order_id,
                "consumerNo": consumer_no,
                "consumerName": consumer_name or "Customer",
                "billDueDate": bill_due_date or "",
                "billAmount": bill_amount,
                "operatorCode": str(operator_code).strip(),
                "billValidationId": bill_validation_id,
                "consumerMobileNo": consumer_mobile_no,
                "Param1": param1,
                "Param2": param2,
            },
        )
