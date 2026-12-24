"""
Enterprise PayIn Presentation API Router.
Exposes:
1. POST /api/v1/payin/collect: Common PayIn API endpoint for all companies.
2. GET  /api/v1/payin/options: Eligible services, payment modes, card types, and vendors for authenticated company.
3. POST /api/v1/payin/mdr/preview: Live dynamic MDR calculation and financial preview for retailer top-up.
4. GET  /api/v1/payin/{tid}/status: Transaction status inquiry with company data isolation.
5. POST /api/v1/payin/webhook/bankme: Inbound webhook receiver for BankMe notifications.
6. POST /api/v1/payin/callback: Universal webhook callback alias.

Enterprise Rules:
- All companies call the same common PayIn API endpoint.
- Company identity is strictly resolved from authenticated server-side context.
- Never trust client-supplied Company Ref ID.
"""

import uuid
import logging
from datetime import datetime, timezone
from typing import Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Header, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.infrastructure.db.payin_models import PayinTransactionModel
from app.infrastructure.db.models import RetailerModel
from app.application.dependencies import (
    get_current_token_payload, get_optional_token_payload, get_current_tenant_id, get_optional_current_user
)
from app.application.service_test_mode import is_authorized_test_controller
from app.application.payin_dtos import (
    CommonPayInRequest, CommonPayInResponse, PayInStatusResponse,
    MdrPreviewRequest, MdrPreviewResponse, PayInOptionsResponse,
    BankMeWebhookPayload, CardSchemeMdrItem
)
from app.application.payin_service import PayInService
from app.application.payin_config_service import PayInConfigService
from app.application.payin_routing_service import SMSPAY_COMPANY_REF_ID
from app.application.bankme_payin_client import BankMePayInClient
from app.application.payment_method_normalizer import PaymentMethodNormalizer
from app.application.wallet_balance_service import WalletBalanceAdjustmentService, WalletAdjustmentDTO
from app.core.company_resolver import (
    resolve_return_base_url,
    resolve_receipt_base_url,
    resolve_request_company_ref,
    get_company_preset,
)
from app.core.security import GlobalReceiptSecurity

logger = logging.getLogger("payin_router")

router = APIRouter(prefix="/payin", tags=["Common PayIn Gateway & BankMe Integration"])


def extract_auth_context(payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    """
    Extracts server-side verified company and user identity from JWT payload.
    Standardises transaction ownership to:
    1. company_ref_id (BIGINT)
    2. user_type_ref_id (BIGINT)
    3. user_ref_id (BIGINT)
    Never trusts client payload or query parameters for company authorization.
    """
    comp_ref = payload.get("company_ref_id")
    tenant_ref = payload.get("tenant_ref_id")
    comp_id = payload.get("company_id")
    tenant_id = payload.get("tenant_id")
    roles = [str(r).upper() for r in (payload.get("roles") or [])]
    user_type_claim = str(payload.get("user_type") or "").upper().strip()

    # Determine user type code and user reference ID
    target_code = "RETAILER"
    user_ref: Optional[int] = None

    if any(r in ("SUPER_ADMIN", "ADMIN", "PLATFORM_ADMIN", "FINANCE", "OPERATIONS") for r in roles) or user_type_claim == "ADMIN":
        target_code = "ADMIN"
        user_ref = payload.get("admin_user_ref_id") or payload.get("user_ref_id")
    elif any(r in ("SUPER_DISTRIBUTOR", "SD", "MASTER_DISTRIBUTOR") for r in roles) or user_type_claim == "SD":
        target_code = "SD"
        user_ref = payload.get("super_distributor_ref_id") or payload.get("user_ref_id")
    elif any(r in ("DISTRIBUTOR", "DIST") for r in roles) or user_type_claim == "DISTRIBUTOR":
        target_code = "DISTRIBUTOR"
        user_ref = payload.get("distributor_ref_id") or payload.get("user_ref_id")
    else:
        target_code = "RETAILER"
        user_ref = payload.get("retailer_ref_id") or payload.get("user_ref_id")

    if user_ref is None:
        user_ref = payload.get("user_ref_id") or payload.get("retailer_ref_id")

    ret_id = payload.get("retailer_id") or payload.get("sub")
    ret_ref = payload.get("retailer_ref_id") or user_ref

    # Enforce authoritative domain-to-token company isolation
    dom_comp = resolve_request_company_ref(request) if request else None
    if dom_comp is not None:
        if comp_ref is not None and int(comp_ref) != int(dom_comp):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: Authenticated company does not match active domain."
            )
        comp_ref = dom_comp

    if comp_ref is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unable to resolve authorized company context for PayIn."
        )

    raw_user_type_ref = payload.get("user_type_ref_id")

    return {
        "company_ref_id": int(comp_ref) if comp_ref is not None else None,
        "tenant_ref_id": int(tenant_ref) if tenant_ref is not None else 1,
        "company_id": comp_id,
        "tenant_id": tenant_id,
        "user_ref_id": int(user_ref) if user_ref is not None else None,
        "user_type_code": target_code,
        "user_type_ref_id": int(raw_user_type_ref) if raw_user_type_ref is not None else None,
        "retailer_id": ret_id,
        "retailer_ref_id": int(ret_ref) if ret_ref is not None else None,
        "roles": roles,
        "sub": payload.get("sub")
    }


@router.get(
    "/options",
    response_model=PayInOptionsResponse,
    summary="Get Enabled PayIn Services, Modes, Cards & Vendors for Retailer"
)
async def get_payin_options(
    request: Request,
    payload: Dict[str, Any] = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db)
):
    """
    Retrieves all enabled PayIn services, payment modes, card types, and vendors
    configured specifically for the authenticated retailer's company.
    """
    auth_ctx = extract_auth_context(payload, request)
    c_ref = auth_ctx["company_ref_id"]
    role = (auth_ctx.get("roles") or ["RETAILER"])[0] if auth_ctx.get("roles") else "RETAILER"
    return await PayInConfigService.get_retailer_payin_options(db=db, company_ref_id=c_ref, role=role)


@router.get(
    "/gateways",
    summary="Get Active Payment Gateways for Retailer Checkout"
)
async def get_payin_gateways(
    request: Request,
    payload: Optional[Dict[str, Any]] = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db)
):
    """
    Retrieves dynamically configured active payment gateways for the authenticated company.
    Vendor names are strictly masked to generic gateway identifiers (e.g. Gateway G-1, Gateway G-2).
    """
    auth_ctx = extract_auth_context(payload, request)
    c_ref = auth_ctx["company_ref_id"]
    role = (auth_ctx.get("roles") or ["RETAILER"])[0] if auth_ctx.get("roles") else "RETAILER"
    options = await PayInConfigService.get_retailer_payin_options(db=db, company_ref_id=c_ref, role=role)
    service_down = len(options.vendors) == 0
    return {
        "success": not service_down,
        "service_down": service_down,
        "message": "Service is down: No active PayIn API is configured for your company." if service_down else "OK",
        "company_ref_id": c_ref,
        "company_name": options.company_name,
        "gateways": [
            {
                "id": f"gateway-{(v.gateway_code or 'g1').lower()}",
                "code": v.gateway_code or "G-1",
                "name": v.display_name or f"Gateway {v.gateway_code}",
                "subtitle": v.subtitle or v.description,
                "vendorCode": v.gateway_code or "G-1",
                "badge": v.badge or "Active",
                "badgeColor": v.badge_color or "#10B981",
                "iconText": v.gateway_code or "G-1",
                "isActive": v.is_active,
                "isRecommended": v.is_default,
                "displayOrder": v.display_order or 1,
                "description": v.description or v.subtitle,
                "supportedMethods": v.supported_methods
            } for v in options.vendors
        ]
    }


@router.get(
    "/card-schemes",
    summary="Get Admin-Configured MDR for Supported Card Schemes (Display Only)"
)
async def get_payin_card_schemes(
    request: Request,
    vendor_code: Optional[str] = Query(None, description="Optional vendor override"),
    active_only: bool = Query(True, description="Filter only active card schemes"),
    payload: Dict[str, Any] = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db)
):
    """
    Retrieves the standard card schemes and their Admin-configured MDR rates
    strictly isolated by the authenticated retailer's Company Ref ID.
    Returns only active, enabled card types when active_only=True.
    """
    auth_ctx = extract_auth_context(payload, request)
    c_ref = auth_ctx["company_ref_id"]
    try:
        return await PayInConfigService.get_card_schemes_mdr(
            db=db,
            company_ref_id=c_ref,
            vendor_code=vendor_code,
            active_only=active_only
        )
    except HTTPException as exc:
        if exc.status_code == status.HTTP_503_SERVICE_UNAVAILABLE:
            return []
        raise


@router.post(
    "/mdr/preview",
    response_model=MdrPreviewResponse,
    summary="Live Dynamic MDR Calculation & Financial Preview"
)
async def preview_mdr_charges(
    request: Request,
    preview_req: MdrPreviewRequest,
    payload: Dict[str, Any] = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db)
):
    """
    Calculates live MDR fee, GST, total charges, customer payable amount,
    retailer credit, and company liability based on the active dynamic MDR rules.
    """
    auth_ctx = extract_auth_context(payload, request)
    c_ref = auth_ctx["company_ref_id"]
    role = (auth_ctx.get("roles") or ["RETAILER"])[0] if auth_ctx.get("roles") else "RETAILER"
    return await PayInService.calculate_preview(
        db=db,
        company_ref_id=c_ref,
        preview_req=preview_req,
        role=role
    )


@router.post(
    "/collect",
    response_model=CommonPayInResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Initiate Common PayIn Collection (All Companies)"
)
@router.post(
    "/initiate",
    response_model=CommonPayInResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Initiate PayIn Collection Alias"
)
async def initiate_common_payin(
    request: Request,
    req_dto: CommonPayInRequest,
    payload: Dict[str, Any] = Depends(get_current_token_payload),
    current_user: Optional[Any] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    """
    Common PayIn API Endpoint.
    - Preserves existing request DTO.
    - Resolves Company Ref ID strictly from authenticated context.
    - Generates TID FIRST via authoritative sequence generator.
    - Automatically routes SMSPay (company_ref_id=2) to BankMe and other companies to Existing processing.
    """
    auth_ctx = extract_auth_context(payload, request)
    auth_ctx["request"] = request
    auth_ctx["allow_mock_scenario_control"] = is_authorized_test_controller(payload, current_user)
    return await PayInService.initiate_payin(
        db=db,
        request_dto=req_dto,
        auth_context=auth_ctx
    )


@router.get(
    "/{tid}/status",
    response_model=PayInStatusResponse,
    summary="Inquire PayIn Transaction Status"
)
async def get_payin_status(
    tid: str,
    request: Request,
    payload: Dict[str, Any] = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db)
):
    """
    Retrieves status of a PayIn transaction.
    Enforces strict company data isolation: A company cannot access another company's transaction.
    """
    auth_ctx = extract_auth_context(payload, request)
    return await PayInService.get_payin_status(
        db=db,
        tid=tid,
        auth_context=auth_ctx
    )


@router.get(
    "/{tid}/audit",
    summary="Get Complete Request/Response API Audit Trail for PayIn Transaction"
)
async def get_payin_audit(
    tid: str,
    request: Request,
    payload: Dict[str, Any] = Depends(get_current_token_payload),
    db: AsyncSession = Depends(get_db)
):
    """
    Retrieves full request and response audit logs for a transaction.
    Enforces strict company data isolation: A retailer or admin can only view
    the audit trail for transactions belonging to their authenticated company.
    """
    auth_ctx = extract_auth_context(payload, request)
    return await PayInService.get_transaction_audit(
        db=db,
        tid=tid,
        auth_context=auth_ctx
    )


@router.post(
    "/webhook/sathus",
    summary="Authoritative Sathus PayIn Webhook Receiver (Near4You)"
)
async def sathus_webhook_handler(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """
    Sathus Enterprise PayIn Inbound Webhook Endpoint (Near4You, company_ref_id == 1).
    Verifies HMAC-SHA256 signature and processes payment idempotently.
    """
    headers = dict(request.headers)
    raw_body_bytes = await request.body()
    raw_body = raw_body_bytes.decode("utf-8", errors="ignore")
    try:
        import json as _json
        payload = _json.loads(raw_body) if raw_body else {}
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON webhook payload")

    res = await PayInService.process_sathus_webhook(
        db=db,
        payload=payload,
        headers=headers,
        raw_body=raw_body,
    )
    return {
        "status": "SUCCESS",
        "processed": True,
        "tid": res.get("tid"),
        "txn_status": res.get("txn_status"),
        "message": res.get("message", "Sathus webhook processed successfully"),
    }


@router.post(
    "/webhook/bankme",
    summary="Authoritative BankMe Webhook Receiver (SMSPay)"
)
async def bankme_webhook_handler(
    request: Request,
    payload: BankMeWebhookPayload,
    db: AsyncSession = Depends(get_db)
):
    """
    BankMe Inbound Webhook Callback Endpoint.
    - Verifies webhook HMAC-SHA256 signature / authorization.
    - Enforces SMSPay company ownership.
    - Ensures idempotency (duplicate webhook calls are ignored without error).
    - Credits retailer wallet via public.wallet_balance_update stored procedure on SUCCESS.
    """
    headers = dict(request.headers)
    try:
        raw_body_bytes = await request.body()
        raw_body = raw_body_bytes.decode("utf-8", errors="ignore")
    except Exception:
        raw_body = None

    res = await PayInService.process_bankme_webhook(
        db=db,
        payload=payload,
        headers=headers,
        raw_body=raw_body
    )
    return {
        "status": "SUCCESS",
        "processed": True,
        "tid": res.get("tid"),
        "txn_status": res.get("txn_status", "SUCCESS"),
        "message": res.get("message", "Webhook processed successfully")
    }


@router.post(
    "/callback",
    summary="Universal PayIn Callback Alias"
)
async def universal_payin_callback(
    request: Request,
    payload: BankMeWebhookPayload,
    db: AsyncSession = Depends(get_db)
):
    """Universal webhook alias routing to provider callback processor."""
    headers = dict(request.headers)
    try:
        raw_body_bytes = await request.body()
        raw_body = raw_body_bytes.decode("utf-8", errors="ignore")
    except Exception:
        raw_body = None

    res = await PayInService.process_bankme_webhook(
        db=db,
        payload=payload,
        headers=headers,
        raw_body=raw_body
    )
    return {
        "status": "SUCCESS",
        "processed": True,
        "tid": res.get("tid"),
        "txn_status": res.get("txn_status", "SUCCESS"),
        "message": res.get("message", "Webhook processed successfully")
    }


@router.get(
    "/callback",
    summary="Universal PayIn Browser Return / Callback Redirect"
)
async def universal_payin_browser_callback(
    request: Request,
    referenceId: Optional[str] = Query(None, description="Transaction Reference ID / TID"),
    reference_id: Optional[str] = Query(None, description="Alias for referenceId"),
    tid: Optional[str] = Query(None, description="Alias for referenceId"),
    status: Optional[str] = Query("success", description="Payment status: success | failed | pending"),
    orderId: Optional[str] = Query(None, description="Gateway order ID"),
    utr: Optional[str] = Query(None, description="Bank UTR"),
    db: AsyncSession = Depends(get_db)
):
    """
    Browser Return / Callback Handler.
    When a payment gateway (e.g. BankMe) redirects the customer's browser via HTTP GET to
    /api/v1/payin/callback?referenceId=...&status=..., this endpoint captures it, updates the
    transaction status if appropriate, and performs an HTTP 302 Redirect to the frontend
    receipt & landing page (/retailer/payin/status?referenceId=...&status=...).
    """
    resolved_ref = referenceId or reference_id or tid or ""
    resolved_status = (status or "success").strip().lower()

    target_company_ref_id = None
    # Reconcile if transaction exists and incoming status indicates success
    if resolved_ref:
        try:
            stmt = select(PayinTransactionModel).where(
                or_(
                    PayinTransactionModel.tid == resolved_ref,
                    PayinTransactionModel.merchant_ref_id == resolved_ref,
                    PayinTransactionModel.provider_ref_id == resolved_ref
                )
            )
            res = await db.execute(stmt)
            txn = res.scalars().first()
            if txn:
                target_company_ref_id = txn.company_ref_id
                if resolved_status == "success" and txn.txn_status != "SUCCESS":
                    wh_payload = BankMeWebhookPayload(
                        event="payin.success",
                        status="SUCCESS",
                        referenceId=resolved_ref,
                        tid=resolved_ref,
                        orderId=orderId or txn.provider_ref_id or txn.tid,
                        utr=utr or txn.provider_ref_id or f"UTR-{resolved_ref[-8:]}",
                        amount=float(txn.txn_amount),
                        signature="browser_return_sync"
                    )
                    await PayInService.process_bankme_webhook(
                        db=db,
                        payload=wh_payload,
                        headers=dict(request.headers)
                    )
                elif resolved_status in ("failed", "failure", "cancelled") and txn.txn_status == "PENDING":
                    wh_payload = BankMeWebhookPayload(
                        event="payin.failed",
                        status="FAILED",
                        referenceId=resolved_ref,
                        tid=resolved_ref,
                        orderId=orderId or txn.provider_ref_id or txn.tid,
                        utr=utr or txn.provider_ref_id or f"UTR-{resolved_ref[-8:]}",
                        amount=float(txn.txn_amount),
                        signature="browser_return_sync"
                    )
                    await PayInService.process_bankme_webhook(
                        db=db,
                        payload=wh_payload,
                        headers=dict(request.headers)
                    )
        except Exception as e:
            logger.warning("Browser return sync notice for %s: %s", resolved_ref, e)

    # Dynamically resolve receipt base domain using the verified company context
    receipt_base = resolve_receipt_base_url(
        company_ref_id=target_company_ref_id,
        request=request
    )

    from app.application.receipt_short_link_service import ReceiptShortLinkService
    short_code = None
    if resolved_ref:
        try:
            short_code = getattr(txn, "receipt_short_code", None) if txn else None
            if not short_code and txn:
                short_code = await ReceiptShortLinkService.generate_or_get_short_code(
                    db=db,
                    tid=txn.tid,
                    company_ref_id=txn.company_ref_id,
                    user_type_ref_id=txn.user_type_ref_id,
                    user_ref_id=txn.user_ref_id,
                    payin_txn_id=txn.payin_transactions_ref_id
                )
            elif not short_code and resolved_ref:
                short_code = await ReceiptShortLinkService.generate_or_get_short_code(
                    db=db,
                    tid=resolved_ref,
                    company_ref_id=target_company_ref_id or 2
                )
        except Exception as sc_err:
            logger.warning("Short link generation error during browser return: %s", sc_err)

    if short_code:
        redirect_target = f"{receipt_base}/r/{short_code}"
    else:
        receipt_payload = {
            "tid": resolved_ref,
            "company_ref_id": target_company_ref_id,
            "status": resolved_status,
            "orderId": orderId,
            "utr": utr,
            "ts": int(datetime.now(timezone.utc).timestamp())
        }
        encrypted_token = GlobalReceiptSecurity.encrypt_receipt_token(receipt_payload)
        redirect_target = f"{receipt_base}/r/{encrypted_token}"

    return RedirectResponse(url=redirect_target, status_code=302)


@router.get(
    "/receipt/{reference_id}",
    summary="Get Public PayIn Receipt Details"
)
async def get_payin_receipt(
    reference_id: str,
    db: AsyncSession = Depends(get_db)
):
    """
    Public receipt endpoint for sharing, downloading, and verifying PayIn transactions.
    Provides verified transaction details without requiring user authentication.
    Supports authenticated AES-256-GCM encrypted tokens for tenant isolation and security.
    """
    clean_ref = reference_id.strip()
    decrypted = GlobalReceiptSecurity.decrypt_receipt_token(clean_ref)
    target_ref = (decrypted.get("tid") if decrypted else None) or clean_ref

    stmt = select(PayinTransactionModel).where(
        or_(
            PayinTransactionModel.tid == target_ref,
            PayinTransactionModel.merchant_ref_id == target_ref,
            PayinTransactionModel.provider_ref_id == target_ref,
            PayinTransactionModel.tid == clean_ref
        )
    )
    res = await db.execute(stmt)
    txn = res.scalars().first()
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction receipt not found")

    if decrypted and decrypted.get("company_ref_id") and txn.company_ref_id != decrypted["company_ref_id"]:
        logger.warning(
            "[PAYIN_RECEIPT] Cross-company access rejected: token company %s vs txn company %s",
            decrypted["company_ref_id"], txn.company_ref_id
        )
        raise HTTPException(status_code=403, detail="Cross-company receipt access prohibited")

    # Capture all fields eagerly to prevent MissingGreenlet on expired model after commit
    final_tid = txn.tid
    final_company_ref_id = txn.company_ref_id
    final_retailer_ref_id = txn.retailer_ref_id
    final_merchant_ref = txn.merchant_ref_id or ""
    final_provider_ref = txn.provider_ref_id
    final_status = txn.txn_status
    final_amount = float(txn.txn_amount)
    final_customer_payable = float(txn.customer_payable or txn.txn_amount)
    final_retailer_credit = float(txn.retailer_credit or txn.txn_amount)
    final_mdr_amount = float(txn.mdr_amount or 0)
    final_tax_amount = float(txn.tax_amount or 0)
    final_total_charges = float(txn.total_charges or 0)
    final_cust_name = txn.cust_name or "Retailer Partner"
    final_cust_mobile = txn.cust_mobile or ""
    final_card_network = txn.card_network or "Card / Net Banking / UPI"
    final_ledger_txn_id = txn.ledger_txn_id
    final_created_at = txn.created_at.isoformat() if txn.created_at else None
    final_completed_at = txn.completed_at.isoformat() if txn.completed_at else None
    final_failure_reason = txn.failure_reason
    final_response_ref = txn.response_ref

    # If status is pending/initiated and BankMe, check live gateway status
    if final_status in ("PENDING", "INITIATED") and final_company_ref_id == SMSPAY_COMPANY_REF_ID:
        try:
            live_check = await BankMePayInClient.check_order_status(
                tid=final_tid,
                bankme_ref=final_provider_ref,
                company_ref_id=final_company_ref_id,
                retailer_ref_id=final_retailer_ref_id
            )
            if live_check.get("success") and live_check.get("status") in ("SUCCESS", "FAILED"):
                recon_res = await PayInService.reconcile_and_finalize_transaction(
                    db=db,
                    txn=txn,
                    raw_gateway_payload=live_check,
                    provider_status=live_check.get("status"),
                    provider_ref_id=live_check.get("utr"),
                    source="RECEIPT_STATUS_SYNC"
                )
                final_status = recon_res["status"]
                final_mdr_amount = recon_res["mdr_amount"]
                final_tax_amount = recon_res["tax_amount"]
                final_total_charges = recon_res["total_charges"]
                final_customer_payable = recon_res["customer_payable"]
                final_retailer_credit = recon_res["retailer_credit"]
                final_card_network = recon_res["card_network"]
                final_ledger_txn_id = recon_res["ledger_txn_id"]
                if live_check.get("utr"):
                    final_provider_ref = live_check.get("utr")
                if final_status == "SUCCESS":
                    final_completed_at = datetime.now(timezone.utc).isoformat()
        except Exception as sync_err:
            logger.warning("Receipt sync warning for TID %s: %s", final_tid, sync_err)

    preset = get_company_preset(final_company_ref_id) or {}
    domain = (preset.get("domains") or ["smspay.store"])[0]
    support_phone = preset.get("support_phone") or "+91 98765 43210"
    support_email = preset.get("support_email") or ("support@smspay.store" if final_company_ref_id == 2 else "support@pay2pay.in")

    formatted_mob = f"+91 {final_cust_mobile[-10:]}" if len(final_cust_mobile) >= 10 else final_cust_mobile

    # Resolve retailer name & ID strictly (No company names)
    ret_name = "Retailer Partner"
    ret_code = "RET12345"
    if final_retailer_ref_id:
        try:
            from app.infrastructure.db.models import RetailerModel
            ret_stmt = select(RetailerModel).where(RetailerModel.retailer_ref_id == final_retailer_ref_id)
            ret_res = await db.execute(ret_stmt)
            ret_obj = ret_res.scalars().first()
            if ret_obj:
                ret_name = ret_obj.store_name or ret_obj.owner_name or ret_obj.legal_name or "Retailer Partner"
                ret_code = ret_obj.retailer_code or str(ret_obj.public_id)
        except Exception as r_err:
            logger.warning(f"Error fetching retailer details for receipt: {r_err}")

    # Determine accurate normalized payment method (Never default to UPI)
    pay_mode_code = None
    if hasattr(txn, "pay_mode_ref_id") and txn.pay_mode_ref_id:
        try:
            from app.infrastructure.db.payin_models import PayinPaymentModeModel
            pm_stmt = select(PayinPaymentModeModel.pay_mode_code).where(PayinPaymentModeModel.payin_payment_mode_ref_id == txn.pay_mode_ref_id)
            pm_res = await db.execute(pm_stmt)
            pay_mode_code = pm_res.scalar()
        except Exception as pm_err:
            logger.warning(f"Error fetching pay mode code for receipt: {pm_err}")

    pay_mode_val = PaymentMethodNormalizer.get_clean_method_display(
        card_network=txn.card_network,
        pay_mode_code=pay_mode_code
    )

    # Determine customer-facing gateway label (G-1 or G-2 only)
    gw_label = "G-1" if (txn.payin_vendor_ref_id == 1 or final_company_ref_id == 2) else "G-2"
    order_id_val = None
    if isinstance(final_response_ref, dict):
        order_id_val = final_response_ref.get("order_id") or final_response_ref.get("orderId")
    if not order_id_val:
        order_id_val = final_merchant_ref or final_tid

    calc_charges = final_mdr_amount or round(max(0.0, final_total_charges - final_tax_amount), 2)
    calc_total_debited = final_customer_payable if final_customer_payable > 0 else round(final_amount + final_total_charges, 2)
    receipt_base = resolve_receipt_base_url(final_company_ref_id)
    short_code = getattr(txn, "receipt_short_code", None)
    if not short_code:
        try:
            short_code = await ReceiptShortLinkService.generate_or_get_short_code(
                db=db,
                tid=final_tid,
                company_ref_id=final_company_ref_id,
                user_type_ref_id=getattr(txn, "user_type_ref_id", None),
                user_ref_id=getattr(txn, "user_ref_id", None),
                payin_txn_id=txn.payin_transactions_ref_id
            )
        except Exception as sc_err:
            logger.warning("Short link generation error in get_payin_receipt: %s", sc_err)

    if short_code:
        receipt_link = f"{receipt_base}/r/{short_code}"
    else:
        receipt_payload = {
            "tid": final_tid,
            "company_ref_id": final_company_ref_id,
            "status": final_status,
            "orderId": order_id_val,
            "utr": final_provider_ref or final_tid,
            "ts": int(datetime.now(timezone.utc).timestamp())
        }
        encrypted_token = clean_ref if decrypted else GlobalReceiptSecurity.encrypt_receipt_token(receipt_payload)
        receipt_link = f"{receipt_base}/r/{encrypted_token}"

    return {
        "success": True,
        "data": {
            "tid": final_tid,
            "reference_id": final_tid,
            "merchant_ref_id": final_merchant_ref,
            "provider_ref_id": final_provider_ref,
            "order_id": order_id_val,
            "status": final_status,
            "amount": final_amount,
            "gst": final_tax_amount,
            "tax_amount": final_tax_amount,
            "charges": calc_charges,
            "total_charges": final_total_charges,
            "total_debited": calc_total_debited,
            "customer_payable": calc_total_debited,
            "retailer_credit": final_retailer_credit,
            "retailer_name": ret_name,
            "retailer_id": ret_code,
            "customer_name": final_cust_name,
            "customer_mobile": formatted_mob,
            "gateway": gw_label,
            "gateway_ref": final_provider_ref or final_tid,
            "rrn": final_provider_ref or final_tid,
            "provider": f"Gateway {gw_label}",
            "card_network": final_card_network,
            "payment_mode": pay_mode_val,
            "payment_method": pay_mode_val,
            "domain": domain,
            "support_phone": support_phone,
            "support_email": support_email,
            "terms_url": f"https://{domain}/terms",
            "privacy_url": f"https://{domain}/privacy",
            "created_at": final_created_at,
            "completed_at": final_completed_at,
            "utr": final_provider_ref or final_tid,
            "download_url": receipt_link,
            "receipt_url": receipt_link,
            "failure_reason": final_failure_reason
        }
    }


@router.get(
    "/receipt-token",
    summary="Get Encrypted Receipt Token for Transaction"
)
async def get_payin_receipt_token(
    reference_id: str = Query(..., description="Transaction Reference ID / TID"),
    request: Request = None,
    db: AsyncSession = Depends(get_db)
):
    """
    Returns the secure, tamper-proof AES-256-GCM encrypted receipt capability token
    and isolated receipt URL for a transaction.
    """
    clean_ref = reference_id.strip()
    stmt = select(PayinTransactionModel).where(
        or_(
            PayinTransactionModel.tid == clean_ref,
            PayinTransactionModel.merchant_ref_id == clean_ref,
            PayinTransactionModel.provider_ref_id == clean_ref
        )
    )
    res = await db.execute(stmt)
    txn = res.scalars().first()
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction not found")

    from app.application.receipt_short_link_service import ReceiptShortLinkService
    short_code = getattr(txn, "receipt_short_code", None)
    if not short_code:
        short_code = await ReceiptShortLinkService.generate_or_get_short_code(
            db=db,
            tid=txn.tid,
            company_ref_id=txn.company_ref_id,
            user_type_ref_id=txn.user_type_ref_id,
            user_ref_id=txn.user_ref_id,
            payin_txn_id=txn.payin_transactions_ref_id
        )

    receipt_base = resolve_receipt_base_url(txn.company_ref_id, request)
    short_url = f"{receipt_base}/r/{short_code}"

    preset = get_company_preset(txn.company_ref_id) or {}
    return {
        "success": True,
        "tid": txn.tid,
        "receipt_token": short_code,
        "short_code": short_code,
        "short_url": short_url,
        "receipt_url": short_url,
        "company_code": preset.get("company_code") or ""
    }


@router.post(
    "/{tid}/send-notifications",
    summary="Dispatch PayIn Wallet Top-Up WhatsApp and Email Notifications"
)
async def dispatch_payin_notifications_endpoint(
    tid: str,
    db: AsyncSession = Depends(get_db)
):
    """
    Triggers or resends PayIn success notifications (WhatsApp & Email) for a transaction.
    Uses official WhatsApp template payin_wallet_topup_notification (2039975033358041)
    and receipt verification link https://receipt.sathus.in/r/{tid}.
    """
    stmt = select(PayinTransactionModel).where(
        or_(
            PayinTransactionModel.tid == tid,
            PayinTransactionModel.merchant_ref_id == tid,
            PayinTransactionModel.provider_ref_id == tid
        )
    )
    res = await db.execute(stmt)
    txn = res.scalars().first()
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction not found")

    ret_obj = None
    if txn.retailer_ref_id:
        from app.infrastructure.db.models import RetailerModel
        ret_stmt = select(RetailerModel).where(RetailerModel.retailer_ref_id == txn.retailer_ref_id)
        ret_obj = (await db.execute(ret_stmt)).scalars().first()

    results = await PayInService.dispatch_payin_success_notifications(
        db=db,
        txn=txn,
        ret_obj=ret_obj
    )
    return {
        "success": True,
        "tid": txn.tid,
        "results": results
    }

