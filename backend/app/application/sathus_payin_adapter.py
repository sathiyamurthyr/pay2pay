"""
Sathus Enterprise PayIn Adapter (Strictly invoked for Near4You, Company Ref #1).
"""

from typing import Any, Dict, Optional

from app.application.bankme_payin_adapter import BasePayInProviderAdapter
from app.application.sathus_payin_client import NEAR4YOU_COMPANY_REF_ID, SathusPayInClient


class SathusPayInAdapter(BasePayInProviderAdapter):
    """Adapts Sathus Enterprise PayIn API to BasePayInProviderAdapter."""

    async def initiate_payin(
        self,
        tid: str,
        amount: float,
        customer_name: str,
        customer_mobile: str,
        customer_email: Optional[str] = None,
        reference_id: Optional[str] = None,
        callback_url: Optional[str] = None,
        payment_mode: str = "UPI",
        note: Optional[str] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        return await SathusPayInClient.create_payin_order(
            tid=tid,
            amount=amount,
            customer_name=customer_name,
            customer_mobile=customer_mobile,
            customer_email=customer_email,
            reference_id=reference_id,
            callback_url=callback_url,
            return_url=kwargs.get("return_url"),
            payment_mode=payment_mode,
            note=note,
            company_ref_id=kwargs.get("company_ref_id", NEAR4YOU_COMPANY_REF_ID),
            idempotency_key=kwargs.get("idempotency_key"),
        )

    async def check_status(
        self,
        tid: str,
        provider_ref: Optional[str] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        return await SathusPayInClient.check_order_status(
            payin_public_id=provider_ref or "",
            company_ref_id=kwargs.get("company_ref_id", NEAR4YOU_COMPANY_REF_ID),
        )

    def verify_webhook(
        self,
        payload: Dict[str, Any],
        signature: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        raw_body: Optional[str] = None,
    ) -> bool:
        return SathusPayInClient.verify_webhook_signature(
            raw_body=raw_body or "",
            headers=headers,
            signature=signature,
            company_ref_id=NEAR4YOU_COMPANY_REF_ID,
        )
