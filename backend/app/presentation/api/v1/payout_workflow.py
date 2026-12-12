"""
EPIC — Enterprise Move To Bank (Payout Workflow) REST API Router
"""
import uuid
from typing import Optional, Dict, Any, List
from fastapi import APIRouter, Depends, Query, Request, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, Field
from app.core.database import get_db
from app.application.dependencies import (
    get_current_user,
    get_current_tenant_id,
    get_optional_current_user,
    get_optional_tenant_id,
)
from app.infrastructure.db.models import AdminUserModel
from app.application.payout_workflow_service import PayoutWorkflowService

router = APIRouter(prefix="/payout-workflow", tags=["Enterprise Move To Bank Payout Workflow"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class CustomerSearchReq(BaseModel):
    query: str = Field(..., min_length=1, description="Mobile number, Customer ID, or Name")

class CustomerRegisterReq(BaseModel):
    first_name: str
    last_name: str
    mobile_number: str
    email: Optional[str] = None
    gender: Optional[str] = "MALE"

class MobileOtpGenReq(BaseModel):
    mobile_number: str
    channel: Optional[str] = "SMS"  # SMS, WHATSAPP, ANDROID_AUTO

class MobileOtpVerifyReq(BaseModel):
    mobile_number: str
    otp_code: str

class AadhaarOtpGenReq(BaseModel):
    aadhaar_number: str
    customer_id: Optional[str] = None
    mobile_number: Optional[str] = None
    retailer_id: Optional[str] = None
    verification_context: Optional[str] = "CUSTOMER_VERIFICATION"  # ONBOARDING | CUSTOMER_VERIFICATION

class AadhaarOtpVerifyReq(BaseModel):
    customer_id: Optional[Any] = None
    mobile_number: Optional[str] = None
    ref_number: Optional[str] = None
    ref_id: Optional[str] = None
    otp_code: str
    masked_aadhaar: Optional[str] = None
    aadhaar_number: Optional[str] = None
    retailer_id: Optional[str] = None
    verification_context: Optional[str] = "CUSTOMER_VERIFICATION"  # ONBOARDING | CUSTOMER_VERIFICATION

class CustomerFinalizeOnboardingReq(BaseModel):
    ref_id: Optional[str] = None
    ref_number: Optional[str] = None
    mobile_number: Optional[str] = None
    mpin: Optional[str] = None
    pin: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    retailer_id: Optional[str] = None

class AddBeneficiaryReq(BaseModel):
    customer_id: str
    account_number: str
    confirm_account_number: str
    ifsc_code: str
    bank_name: str
    account_holder_name: Optional[str] = None

class CheckDuplicateAccountReq(BaseModel):
    customer_id: Any
    account_number: str
    ifsc_code: Optional[str] = None

class PrecheckReq(BaseModel):
    customer_id: str
    amount: float
    wallet_balance: float

class PinVerifyReq(BaseModel):
    customer_id: str
    pin: str

class PayoutExecuteReq(BaseModel):
    customer_id: str
    beneficiary_id: str
    amount: float
    mode: Optional[str] = "IMPS"
    wallet_balance: float


import logging
from datetime import datetime
from sqlalchemy import text

logger = logging.getLogger(__name__)

# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/health")
async def payout_workflow_health(
    db: AsyncSession = Depends(get_db)
):
    try:
        from sqlalchemy import text
        await db.execute(text("SELECT 1"))
        return {
            "status": "HEALTHY",
            "api_status": "ONLINE",
            "db_status": "CONNECTED",
            "message": "Payout workflow services operational"
        }
    except Exception as e:
        return {
            "status": "DEGRADED",
            "api_status": "ONLINE",
            "db_status": "DISCONNECTED",
            "message": f"Database check failed: {str(e)}"
        }


@router.get("/generate-txn-id")
async def generate_workflow_txn_id(
    vendor_name: Optional[str] = Query("UTKALDIGITAL"),
    db: AsyncSession = Depends(get_db)
):
    """Generates the next unique authoritative payout transaction ID via PostgreSQL stored procedure."""
    from app.core.transaction_id_generator import generate_payout_txn_id_via_sp
    txn_id = await generate_payout_txn_id_via_sp(db, vendor_name=vendor_name)
    return {
        "status": "SUCCESS",
        "txn_id": txn_id,
        "vendor_name": vendor_name
    }



@router.get("/customers/search")
@router.post("/customers/search")
async def search_customers(
    req: Optional[CustomerSearchReq] = None,
    query: Optional[str] = Query(default=None),
    tenant_id: uuid.UUID = Depends(get_optional_tenant_id),
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    search_q = query or (req.query if req else "")
    try:
        results = await PayoutWorkflowService.search_customer(db, tenant_id, search_q)
        logger.info(f"[CustomerSearch] Successfully queried '{search_q}' for tenant '{tenant_id}'. Returned {len(results)} matches.")
        return {"status": "SUCCESS", "data": results}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[CustomerSearch Exception] Query '{search_q}' failed: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail="Customer lookup failed.")


@router.post("/customers/register")
async def register_customer(
    req: CustomerRegisterReq,
    tenant_id: uuid.UUID = Depends(get_optional_tenant_id),
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await PayoutWorkflowService.register_customer(db, tenant_id, None, req.model_dump())
    return {"status": "SUCCESS", "data": res}


@router.post("/mobile-otp/generate")
async def generate_mobile_otp(
    req: MobileOtpGenReq,
    tenant_id: uuid.UUID = Depends(get_optional_tenant_id),
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await PayoutWorkflowService.generate_mobile_otp(db, tenant_id, req.mobile_number, req.channel or "SMS")
    return {"status": "SUCCESS", "data": res}


@router.post("/mobile-otp/verify")
async def verify_mobile_otp(
    req: MobileOtpVerifyReq,
    tenant_id: uuid.UUID = Depends(get_optional_tenant_id),
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await PayoutWorkflowService.verify_mobile_otp(db, tenant_id, req.mobile_number, req.otp_code)
    return {"status": "SUCCESS", "data": res}


class PanVerifyReq(BaseModel):
    pan_number: str = Field(..., min_length=10, max_length=10)
    mobile_number: str = Field(..., min_length=10, max_length=15)
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    retailer_id: Optional[str] = None
    idempotency_key: Optional[str] = None
    create_customer: bool = True
    require_mobile_otp: bool = False


class CompletePanRegistrationReq(BaseModel):
    mobile_number: str = Field(..., min_length=10, max_length=15)
    idempotency_key: str = Field(..., min_length=4)
    email: Optional[str] = None


class PanReconcileReq(BaseModel):
    idempotency_key: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None


def _resolve_portal_company_ref(request: Request, current_user: Optional[AdminUserModel], payload: Optional[dict]) -> int:
    from app.core.company_resolver import resolve_request_company_ref
    if current_user and getattr(current_user, "company_ref_id", None):
        return int(current_user.company_ref_id)
    if payload and payload.get("company_ref_id"):
        try:
            return int(payload["company_ref_id"])
        except (ValueError, TypeError):
            pass
    return resolve_request_company_ref(request) or 1


@router.get("/customer-verification/config")
async def get_customer_verification_portal_config(
    request: Request,
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns the authenticated company's configured customer identity verification method & charge."""
    from app.application.customer_identity_verification_service import CustomerIdentityVerificationService
    from app.core.security import decode_access_token

    token = None
    auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
    if not token:
        token = (
            request.cookies.get("p2p_access_token")
            or request.cookies.get("pay2pay_access_token")
            or request.cookies.get("pay2pay_auth_token")
            or request.cookies.get("access_token")
        )
    payload = decode_access_token(token) if token else None
    comp_ref = _resolve_portal_company_ref(request, current_user, payload)
    cfg = await CustomerIdentityVerificationService.get_company_verification_config(db, comp_ref)
    return {
        "status": "SUCCESS",
        "data": {
            "verification_method": cfg["verification_method"],
            "verification_charge": cfg["verification_charge"],
            "is_enabled": cfg["is_enabled"],
            "currency": cfg["currency"],
        },
    }


@router.post("/pan/verify")
async def verify_customer_pan(
    req: PanVerifyReq,
    request: Request,
    tenant_id: uuid.UUID = Depends(get_optional_tenant_id),
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Verify customer PAN via Cashfree PAN API when company is configured for PAN verification."""
    from app.application.customer_identity_verification_service import CustomerIdentityVerificationService
    from app.core.security import decode_access_token
    from fastapi import status

    token = None
    auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
    if not token:
        token = (
            request.cookies.get("p2p_access_token")
            or request.cookies.get("pay2pay_access_token")
            or request.cookies.get("pay2pay_auth_token")
            or request.cookies.get("access_token")
        )
    payload = decode_access_token(token) if token else None
    if payload:
        roles = payload.get("roles") or []
        if isinstance(roles, str):
            roles = [roles]
        role_claim = str(payload.get("role") or "").upper()
        all_roles = [str(r).upper() for r in roles]
        if role_claim and role_claim not in all_roles:
            all_roles.append(role_claim)
        disallowed = {"ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "DISTRIBUTOR", "SUPER_DISTRIBUTOR", "SD"}
        if any(r in disallowed for r in all_roles) and not any(r == "RETAILER" for r in all_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Paid PAN verification service is strictly restricted to Retailer accounts.",
            )

    comp_ref = _resolve_portal_company_ref(request, current_user, payload)
    ret_identifier = (
        req.retailer_id
        or request.headers.get("x-retailer-code")
        or request.headers.get("x-retailer-id")
        or (payload.get("retailer_code") if payload else None)
        or (payload.get("retailer_id") if payload else None)
    )
    res = await CustomerIdentityVerificationService.verify_customer_pan(
        db=db,
        company_ref_id=comp_ref,
        tenant_id=tenant_id,
        retailer_identifier=ret_identifier,
        pan_number=req.pan_number,
        mobile_number=req.mobile_number,
        first_name=req.first_name,
        last_name=req.last_name,
        email=req.email,
        idempotency_key=req.idempotency_key,
        create_customer=req.create_customer,
        require_mobile_otp=req.require_mobile_otp,
    )
    return {"status": "SUCCESS", "data": res}


@router.post("/customer/complete-pan-registration")
async def complete_pan_registration(
    req: CompletePanRegistrationReq,
    request: Request,
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Step 3: Complete customer registration after WhatsApp OTP + Cashfree PAN verification + Email entry."""
    from app.application.customer_identity_verification_service import CustomerIdentityVerificationService
    from app.core.security import decode_access_token

    token = None
    auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
    if not token:
        token = (
            request.cookies.get("p2p_access_token")
            or request.cookies.get("pay2pay_access_token")
            or request.cookies.get("pay2pay_auth_token")
            or request.cookies.get("access_token")
        )
    payload = decode_access_token(token) if token else None
    comp_ref = _resolve_portal_company_ref(request, current_user, payload)
    res = await CustomerIdentityVerificationService.complete_pan_registration(
        db=db,
        company_ref_id=comp_ref,
        mobile_number=req.mobile_number,
        idempotency_key=req.idempotency_key,
        email=req.email,
    )
    return {"status": "SUCCESS", "data": res}


@router.post("/pan/reconcile")
async def reconcile_customer_pan(
    req: PanReconcileReq,
    request: Request,
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Reconcile a timed-out PAN verification before retaining or refunding the charge."""
    from app.application.customer_identity_verification_service import CustomerIdentityVerificationService
    from app.core.security import decode_access_token

    token = None
    auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
    payload = decode_access_token(token) if token else None
    comp_ref = _resolve_portal_company_ref(request, current_user, payload)
    res = await CustomerIdentityVerificationService.reconcile_pan_verification(
        db=db,
        company_ref_id=comp_ref,
        idempotency_key=req.idempotency_key,
        first_name=req.first_name,
        last_name=req.last_name,
        email=req.email,
    )
    return {"status": "SUCCESS", "data": res}


@router.get("/aadhaar/charge-preview")
async def get_aadhaar_charge_preview(
    verification_context: str = Query(default="CUSTOMER_VERIFICATION", description="ONBOARDING or CUSTOMER_VERIFICATION"),
    db: AsyncSession = Depends(get_db)
):
    """Returns the dynamic Aadhaar verification charge breakdown for the given context.
    Frontend must display ONLY these values — never hardcode charges.
    """
    from app.application.aadhaar_ekyc_workflow import AadhaarEkycWorkflowService
    preview = await AadhaarEkycWorkflowService.get_charge_preview(db=db, verification_context=verification_context)
    return {"status": "SUCCESS", "data": preview}


@router.post("/aadhaar-otp/generate")
async def generate_aadhaar_otp(
    req: AadhaarOtpGenReq,
    request: Request,
    tenant_id: uuid.UUID = Depends(get_optional_tenant_id),
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    from app.application.aadhaar_ekyc_workflow import AadhaarEkycWorkflowService
    from app.core.security import decode_access_token
    from fastapi import status

    ctx = (req.verification_context or "CUSTOMER_VERIFICATION").strip().upper()

    # Requirement 22: Retailer-only access enforcement for paid verification
    if ctx not in ("ONBOARDING", "ONBOARDING_VERIFICATION"):
        token = None
        auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
        if not token:
            token = (
                request.cookies.get("p2p_access_token") or
                request.cookies.get("pay2pay_access_token") or
                request.cookies.get("pay2pay_auth_token") or
                request.cookies.get("access_token")
            )
        if token:
            payload = decode_access_token(token)
            if payload:
                roles = payload.get("roles") or []
                if isinstance(roles, str):
                    roles = [roles]
                role_claim = str(payload.get("role") or "").upper()
                all_roles = [str(r).upper() for r in roles]
                if role_claim and role_claim not in all_roles:
                    all_roles.append(role_claim)
                disallowed = {"ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "DISTRIBUTOR", "SUPER_DISTRIBUTOR", "SD"}
                if any(r in disallowed for r in all_roles) and not any(r == "RETAILER" for r in all_roles):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Paid Aadhaar verification service is strictly restricted to Retailer accounts."
                    )

    override_charge = None
    if ctx not in ("ONBOARDING", "ONBOARDING_VERIFICATION"):
        from app.application.customer_identity_verification_service import CustomerIdentityVerificationService
        comp_ref = _resolve_portal_company_ref(request, current_user, payload if token else None)
        cfg = await CustomerIdentityVerificationService.get_company_verification_config(db, comp_ref)
        if not cfg["is_enabled"]:
            raise HTTPException(status_code=400, detail="Customer identity verification is disabled for this company.")
        if cfg["verification_method"] != "AADHAAR":
            raise HTTPException(
                status_code=400,
                detail="Aadhaar verification is not active for this company. PAN verification is configured.",
            )
        override_charge = float(cfg["verification_charge"])

    ret_identifier = (
        req.retailer_id
        or request.headers.get("x-retailer-code")
        or request.headers.get("x-retailer-id")
        or (payload.get("retailer_code") if token and payload else None)
        or (payload.get("retailer_id") if token and payload else None)
    )
    res = await AadhaarEkycWorkflowService.generate_otp(
        db, tenant_id, ret_identifier, req.customer_id, req.aadhaar_number,
        verification_context=ctx,
        mobile_number=req.mobile_number,
        override_total_charge=override_charge,
    )
    return {"status": "SUCCESS", "data": res}


@router.post("/aadhaar-otp/verify")
async def verify_aadhaar_otp(
    req: AadhaarOtpVerifyReq,
    request: Request,
    tenant_id: uuid.UUID = Depends(get_optional_tenant_id),
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    from app.application.aadhaar_ekyc_workflow import AadhaarEkycWorkflowService
    from app.core.security import decode_access_token
    ref = req.ref_id or req.ref_number or ""
    cust_id = str(req.customer_id) if req.customer_id else None

    token = None
    auth_header = request.headers.get("authorization") or request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
    if not token:
        token = (
            request.cookies.get("p2p_access_token") or
            request.cookies.get("pay2pay_access_token") or
            request.cookies.get("pay2pay_auth_token") or
            request.cookies.get("access_token")
        )
    payload = decode_access_token(token) if token else None
    ctx = (req.verification_context or "CUSTOMER_VERIFICATION").strip().upper()
    if ctx not in ("ONBOARDING", "ONBOARDING_VERIFICATION"):
        from app.application.customer_identity_verification_service import CustomerIdentityVerificationService
        comp_ref = _resolve_portal_company_ref(request, current_user, payload)
        cfg = await CustomerIdentityVerificationService.get_company_verification_config(db, comp_ref)
        if not cfg["is_enabled"] or cfg["verification_method"] != "AADHAAR":
            raise HTTPException(
                status_code=400,
                detail="Aadhaar verification is not active for this company. PAN verification is configured.",
            )

    ret_identifier = (
        req.retailer_id
        or request.headers.get("x-retailer-code")
        or request.headers.get("x-retailer-id")
        or (payload.get("retailer_code") if payload else None)
        or (payload.get("retailer_id") if payload else None)
    )
    res = await AadhaarEkycWorkflowService.verify_otp(
        db, tenant_id, ret_identifier, cust_id, ref, req.otp_code, req.aadhaar_number,
        verification_context=req.verification_context,
        mobile_number=req.mobile_number
    )
    return {"status": "SUCCESS", "data": res}


@router.post("/customer/finalize-onboarding")
async def finalize_customer_onboarding(
    req: CustomerFinalizeOnboardingReq,
    tenant_id: uuid.UUID = Depends(get_optional_tenant_id),
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    import time
    from app.application.aadhaar_ekyc_workflow import AadhaarEkycWorkflowService
    ref_val = req.ref_id or req.ref_number or f"CF-AADHAAR-{int(time.time())}"
    mpin_val = req.mpin or req.pin
    if not mpin_val:
        raise HTTPException(status_code=400, detail="MPIN is required to finalize customer onboarding.")
    mobile_val = req.mobile_number
    if not mobile_val:
        raise HTTPException(status_code=400, detail="Mobile number is required to finalize customer onboarding.")
    res = await AadhaarEkycWorkflowService.finalize_customer_onboarding(
        db=db,
        tenant_id=tenant_id,
        retailer_id=req.retailer_id or "RET-001",
        ref_id=ref_val,
        mpin=mpin_val,
        mobile_number=mobile_val,
        first_name=req.first_name,
        last_name=req.last_name
    )
    return {"status": "SUCCESS", "data": res}


@router.get("/beneficiaries/{customer_id}")
async def list_beneficiaries(
    customer_id: str,
    tenant_id: uuid.UUID = Depends(get_optional_tenant_id),
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await PayoutWorkflowService.list_beneficiaries(db, tenant_id, customer_id)
    return {"status": "SUCCESS", "data": res}


@router.post("/beneficiaries/add")
async def add_beneficiary(
    req: AddBeneficiaryReq,
    tenant_id: uuid.UUID = Depends(get_optional_tenant_id),
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await PayoutWorkflowService.add_beneficiary(db, tenant_id, req.customer_id, req.model_dump())
    return {"status": "SUCCESS", "data": res}


@router.post("/precheck")
async def payout_precheck(
    req: PrecheckReq,
    tenant_id: uuid.UUID = Depends(get_optional_tenant_id),
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await PayoutWorkflowService.validate_payout_precheck(
        db, tenant_id, req.customer_id, req.amount, req.wallet_balance
    )
    return {"status": "SUCCESS", "data": res}


@router.post("/pin/verify")
async def verify_pin(
    req: PinVerifyReq,
    tenant_id: uuid.UUID = Depends(get_optional_tenant_id),
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await PayoutWorkflowService.verify_transaction_pin(db, tenant_id, req.customer_id, req.pin)
    return {"status": "SUCCESS", "data": res}


@router.get("/bank-health/{ifsc_code}")
async def check_bank_health(
    ifsc_code: str,
    tenant_id: uuid.UUID = Depends(get_optional_tenant_id),
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    res = await PayoutWorkflowService.get_bank_health(db, ifsc_code)
    return {"status": "SUCCESS", "data": res}


@router.get("/banks/master")
async def get_bank_master_list(
    query: Optional[str] = Query(None),
    is_credit_card: bool = Query(False),
    limit: int = Query(1000),
    db: AsyncSession = Depends(get_db)
):
    res = await PayoutWorkflowService.get_bank_list(db, query=query, is_credit_card=is_credit_card, limit=limit)
    return {"status": "SUCCESS", "data": res}


@router.post("/execute")
async def execute_payout(
    req: PayoutExecuteReq,
    request: Request,
    tenant_id: uuid.UUID = Depends(get_optional_tenant_id),
    current_user: Optional[AdminUserModel] = Depends(get_optional_current_user),
    db: AsyncSession = Depends(get_db)
):
    retailer_uuid = getattr(current_user, "public_id", None) or tenant_id
    res = await PayoutWorkflowService.execute_payout(
        db,
        tenant_id=tenant_id,
        retailer_id=retailer_uuid,
        customer_id=req.customer_id,
        beneficiary_id=req.beneficiary_id,
        amount=req.amount,
        mode=req.mode or "IMPS",
        wallet_balance=req.wallet_balance,
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else "127.0.0.1"
    )
    return {"status": "SUCCESS", "data": res}


class AddAndVerifyBeneficiaryReq(BaseModel):
    customer_id: str
    account_number: str = Field(..., min_length=9, max_length=18)
    confirm_account_number: str = Field(..., min_length=9, max_length=18)
    ifsc_code: str = Field(..., min_length=11, max_length=11)
    bank_name: str
    account_holder_name: Optional[str] = None
    nickname: Optional[str] = None
    current_wallet_balance: Optional[float] = 5000.0


@router.post("/epic014/add-and-verify")
async def add_and_verify_epic014_beneficiary(
    req: AddAndVerifyBeneficiaryReq,
    tenant_id: uuid.UUID = Depends(get_current_tenant_id),
    current_user: AdminUserModel = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    from app.application.epic014_beneficiary_service import Epic014BeneficiaryService
    from app.infrastructure.db.customer_models import CustomerModel
    from sqlalchemy import select, or_

    cust_uuid = None
    if isinstance(req.customer_id, str):
        try:
            cust_uuid = uuid.UUID(req.customer_id)
        except Exception:
            pass

        if not cust_uuid:
            clean_str = req.customer_id.replace("CUST-", "").replace("cust-", "").strip()
            stmt = select(CustomerModel).where(
                or_(
                    CustomerModel.mobile_number == clean_str,
                    CustomerModel.customer_number == clean_str,
                )
            )
            found_cust = (await db.execute(stmt)).scalars().first()
            if found_cust:
                cust_uuid = found_cust.public_id

    if not cust_uuid:
        raise HTTPException(
            status_code=400,
            detail="A valid customer ID or registered mobile number is required to add a beneficiary."
        )

    stmt_c = select(CustomerModel).where(CustomerModel.public_id == cust_uuid)
    cust_obj = (await db.execute(stmt_c)).scalars().first()
    if not cust_obj:
        raise HTTPException(status_code=404, detail="Customer not found in system.")

    if cust_obj.kyc_status not in ("APPROVED", "VERIFIED") or cust_obj.customer_status != "ACTIVE":
        raise HTTPException(
            status_code=400,
            detail="Beneficiary can only be added for a verified customer (KYC Approved). Please complete Aadhaar eKYC verification first."
        )

    res = await Epic014BeneficiaryService.register_and_verify_beneficiary(
        db=db,
        tenant_id=tenant_id,
        company_id=getattr(current_user, "company_id", None),
        customer_id=cust_uuid,
        account_number=req.account_number,
        confirm_account_number=req.confirm_account_number,
        ifsc_code=req.ifsc_code,
        bank_name=req.bank_name,
        account_holder_name=req.account_holder_name,
        nickname=req.nickname,
        retailer_id=getattr(current_user, "public_id", None),
        current_wallet_balance=req.current_wallet_balance or 5000.0,
    )
    if isinstance(res, dict) and res.get("status") == "SUCCESS" and not res.get("is_reused"):
        try:
            from app.presentation.api.v1.retailer_services import debit_retailer_wallet
            new_bal = debit_retailer_wallet(3.54)
            res["wallet_balance_after"] = new_bal
        except Exception:
            pass
    return res


@router.get("/epic014/bank-master/search")
async def search_epic014_bank_master(
    query: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db)
):
    sample_banks = [
        {"bank_name": "HDFC Bank", "ifsc_prefix": "HDFC", "ifsc_code": "HDFC0000123", "branch": "Fort Main Branch", "state": "Maharashtra", "neft": True, "imps": True, "upi": True},
        {"bank_name": "State Bank of India", "ifsc_prefix": "SBIN", "ifsc_code": "SBIN0000300", "branch": "Main Branch", "state": "Maharashtra", "neft": True, "imps": True, "upi": True},
        {"bank_name": "ICICI Bank", "ifsc_prefix": "ICIC", "ifsc_code": "ICIC0000001", "branch": "Bandra Kurla Branch", "state": "Maharashtra", "neft": True, "imps": True, "upi": True},
        {"bank_name": "Axis Bank", "ifsc_prefix": "UTIB", "ifsc_code": "UTIB0000005", "branch": "Worli Branch", "state": "Maharashtra", "neft": True, "imps": True, "upi": True},
        {"bank_name": "Kotak Mahindra Bank", "ifsc_prefix": "KKBK", "ifsc_code": "KKBK0000958", "branch": "Nariman Point Branch", "state": "Maharashtra", "neft": True, "imps": True, "upi": True},
        {"bank_name": "Punjab National Bank", "ifsc_prefix": "PUNB", "ifsc_code": "PUNB0000100", "branch": "Connaught Place Branch", "state": "Delhi", "neft": True, "imps": True, "upi": True},
        {"bank_name": "Bank of Baroda", "ifsc_prefix": "BARB", "ifsc_code": "BARB0MUMBAI", "branch": "Main Branch", "state": "Maharashtra", "neft": True, "imps": True, "upi": True},
        {"bank_name": "Canara Bank", "ifsc_prefix": "CNRB", "ifsc_code": "CNRB0000001", "branch": "MG Road Branch", "state": "Karnataka", "neft": True, "imps": True, "upi": True},
        {"bank_name": "IndusInd Bank", "ifsc_prefix": "INDB", "ifsc_code": "INDB0000001", "branch": "Cyber City Branch", "state": "Haryana", "neft": True, "imps": True, "upi": True},
        {"bank_name": "Union Bank of India", "ifsc_prefix": "UBIN", "ifsc_code": "UBIN0530001", "branch": "Fort Branch", "state": "Maharashtra", "neft": True, "imps": True, "upi": True},
    ]
    if query and query.strip():
        q_clean = query.strip().upper()
        sample_banks = [b for b in sample_banks if q_clean in b["bank_name"].upper() or q_clean in b["ifsc_prefix"].upper() or q_clean in b["ifsc_code"].upper()]
    return {"status": "SUCCESS", "data": sample_banks}


class SoftDeleteBeneficiaryReq(BaseModel):
    beneficiary_id: str
    customer_id: Optional[str] = None
    reason: Optional[str] = "User requested soft delete"

@router.post("/epic014/check-duplicate-account")
async def check_duplicate_account_endpoint(
    req: CheckDuplicateAccountReq,
    db: AsyncSession = Depends(get_db)
):
    from app.application.epic014_beneficiary_service import Epic014BeneficiaryService
    from app.infrastructure.db.customer_models import CustomerModel
    from sqlalchemy import select, or_

    cust_uuid = None
    if isinstance(req.customer_id, uuid.UUID):
        cust_uuid = req.customer_id
    elif isinstance(req.customer_id, str):
        try:
            cust_uuid = uuid.UUID(req.customer_id)
        except Exception:
            pass
        if not cust_uuid:
            clean_str = req.customer_id.replace("CUST-", "").replace("cust-", "").strip()
            stmt = select(CustomerModel).where(
                or_(
                    CustomerModel.mobile_number == clean_str,
                    CustomerModel.customer_number == clean_str,
                )
            )
            found_cust = (await db.execute(stmt)).scalars().first()
            if found_cust:
                cust_uuid = found_cust.public_id

    if not cust_uuid:
        return {"is_duplicate": False}

    res = await Epic014BeneficiaryService.check_existing_account_for_customer(
        db=db,
        customer_id=cust_uuid,
        account_number=req.account_number,
        ifsc_code=req.ifsc_code,
    )
    return res

@router.post("/epic014/soft-delete-beneficiary")
async def soft_delete_beneficiary_endpoint(
    req: SoftDeleteBeneficiaryReq,
    db: AsyncSession = Depends(get_db)
):
    from app.application.epic014_beneficiary_service import Epic014BeneficiaryService
    res = await Epic014BeneficiaryService.soft_delete_beneficiary(
        db=db,
        beneficiary_id=req.beneficiary_id,
        customer_id=req.customer_id,
        reason=req.reason,
    )
    return res


def _build_verify_url(request: Request, token: str) -> str:
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "login.near4you.store").split(",")[0].strip()
    scheme = (request.headers.get("x-forwarded-proto") or request.url.scheme or "https").split(",")[0].strip()
    if "localhost" not in host and "127.0.0.1" not in host:
        scheme = "https"
    return f"{scheme}://{host}/verify-customer/{token}"


@router.get("/customer-card/verify/{token}")
async def verify_customer_card_public(
    token: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Public rate-limited QR lookup endpoint. Returns only permitted non-sensitive fields."""
    from app.application.customer_identity_card_service import CustomerIdentityCardService
    from app.core.company_resolver import resolve_request_company_ref

    raw_host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").lower()
    comp_ref = resolve_request_company_ref(request) if ("localhost" not in raw_host and "127.0.0.1" not in raw_host) else None
    data = await CustomerIdentityCardService.resolve_public_qr_token(
        db=db,
        token=token,
        request_company_ref=comp_ref,
        ip_address=request.client.host if request.client else "127.0.0.1",
        user_agent=request.headers.get("user-agent"),
    )
    return {"status": "SUCCESS", "data": data}


@router.get("/customer-card/qr/{token}")
async def get_customer_card_qr_png(
    token: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Returns scannable PNG QR code for a verified customer identity card."""
    from fastapi.responses import Response
    from app.application.customer_identity_card_service import CustomerIdentityCardService

    await CustomerIdentityCardService.resolve_public_qr_token(
        db=db,
        token=token,
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
    verify_url = _build_verify_url(request, token)
    png_bytes = CustomerIdentityCardService.build_qr_png_bytes(verify_url)
    return Response(content=png_bytes, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})


@router.get("/customer-card/download/png/{token}")
async def download_customer_card_png(
    token: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Downloads high-resolution branded Digital Customer Identity Card as PNG."""
    from fastapi.responses import Response
    from app.application.customer_identity_card_service import CustomerIdentityCardService

    card = await CustomerIdentityCardService.resolve_public_qr_token(
        db=db,
        token=token,
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
    verify_url = _build_verify_url(request, token)
    png_bytes = CustomerIdentityCardService.build_card_png_bytes(card, verify_url)
    filename = f"Customer_Card_{card['customer_number']}.png"
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/customer-card/download/pdf/{token}")
async def download_customer_card_pdf(
    token: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """Downloads branded Digital Customer Identity Card as PDF."""
    from fastapi.responses import Response
    from app.application.customer_identity_card_service import CustomerIdentityCardService

    card = await CustomerIdentityCardService.resolve_public_qr_token(
        db=db,
        token=token,
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
    verify_url = _build_verify_url(request, token)
    pdf_bytes = CustomerIdentityCardService.build_card_pdf_bytes(card, verify_url)
    filename = f"Customer_Card_{card['customer_number']}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/customer-card/revoke/{token}")
async def revoke_customer_card_token(
    token: str,
    request: Request,
    current_user: AdminUserModel = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Revokes an issued customer QR verification token (company-isolated)."""
    from app.application.customer_identity_card_service import CustomerIdentityCardService

    comp_ref = _resolve_portal_company_ref(request, current_user, None)
    return await CustomerIdentityCardService.revoke_qr_token(db, comp_ref, token)
