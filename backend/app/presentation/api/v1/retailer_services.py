import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException, Depends, Request
from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_
from app.core.database import get_db
from app.infrastructure.db.models import RetailerModel, RetailerWalletModel
from app.infrastructure.db.transaction_engine_models import TransactionLedgerEntryModel
from app.presentation.api.v1.retailer_dashboard_router import resolve_retailer_context
from app.core.company_resolver import resolve_request_company_ref, get_company_preset
from app.application.wallet_balance_service import WalletBalanceAdjustmentService, WalletAdjustmentDTO
import time
import random

router = APIRouter(prefix="/retailer", tags=["Retailer Platform"])


# ── Schemas ──
class WalletDebitRequest(BaseModel):
    amount: float
    retailer_id: Optional[str] = None


class DmtRequest(BaseModel):
    customerMobile: str
    beneficiaryId: str
    accountNumber: str
    ifsc: str
    amount: float
    transferMode: str = "IMPS"
    retailer_id: Optional[str] = None


class AepsRequest(BaseModel):
    aadhaarNumber: str
    bankName: str
    serviceType: str
    amount: Optional[float] = 0.0
    retailer_id: Optional[str] = None


class UpiQrRequest(BaseModel):
    amount: float
    merchantRef: Optional[str] = None
    retailer_id: Optional[str] = None


class RechargeRequest(BaseModel):
    mobileOrConsumerNumber: str
    operatorCode: str
    amount: float
    rechargeType: str = "MOBILE_PREPAID"
    retailer_id: Optional[str] = None


class BbpsRequest(BaseModel):
    billerCategory: str
    billerId: str
    consumerNumber: str
    amount: float
    retailer_id: Optional[str] = None


class SettlementRequest(BaseModel):
    bankAccountId: str
    amount: float
    transferMode: str = "IMPS"
    retailer_id: Optional[str] = None


# ── Endpoints ──
@router.get("/wallet/balance")
async def get_wallet_balance(
    request: Request = None,
    retailer_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    """Returns the authoritative wallet balance directly from the database."""
    ctx = await resolve_retailer_context(request, retailer_id, db=db)
    pub_id = ctx.get("public_id")
    bal = 0.00

    if pub_id:
        try:
            wal_stmt = select(RetailerWalletModel).where(
                RetailerWalletModel.retailer_id == pub_id,
                RetailerWalletModel.is_active == True,
                RetailerWalletModel.is_deleted == False
            ).order_by(RetailerWalletModel.id.asc())
            w_res = (await db.execute(wal_stmt)).scalars().first()
            if w_res is not None:
                bal = float(w_res.wallet_balance)
        except Exception:
            pass

    return {
        "success": True,
        "retailer_id": ctx.get("retailer_id"),
        "mainBalance": round(float(bal), 2),
        "wallet_balance": round(float(bal), 2),
        "available_balance": round(float(bal), 2),
        "commissionBalance": 0.00,
        "todayMargin": 0.00,
        "todayTxnCount": 0,
        "todaySettlement": 0.00,
    }


@router.post("/wallet/debit")
async def debit_wallet_endpoint(
    req: WalletDebitRequest,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Safety endpoint: Direct arbitrary client wallet mutations are forbidden. Returns current authoritative balance."""
    ctx = await resolve_retailer_context(request, req.retailer_id, db=db)
    pub_id = ctx.get("public_id")
    if not pub_id:
        raise HTTPException(status_code=404, detail="Retailer not found.")

    wal_stmt = select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == pub_id)
    wallet = (await db.execute(wal_stmt)).scalars().first()
    bal = float(wallet.wallet_balance) if wallet else 0.00

    return {
        "success": True,
        "mainBalance": bal,
        "wallet_balance": bal,
        "message": "Direct wallet mutation disabled. All financial debits are atomic via stored procedure."
    }


@router.post("/dmt/transfer")
async def execute_dmt(
    req: DmtRequest,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Executes atomic DMT transfer debit and logs double-entry ledger."""
    if req.amount <= 0:
        raise HTTPException(status_code=400, detail="Invalid transfer amount")

    charge = 10.0 if req.transferMode == "IMPS" else 5.0
    total_debit = round(req.amount + charge, 2)

    ctx = await resolve_retailer_context(request, req.retailer_id, db=db)
    pub_id = ctx.get("public_id")

    txn_ref = f"DMT{int(time.time()*1000)}"
    utr_val = f"UTR{random.randint(1000000000, 9999999999)}"

    # Execute atomic debit via Stored Procedure: public.wallet_balance_update
    adj_dto = WalletAdjustmentDTO(
        user_id=str(pub_id),
        entry_type="DEBIT",
        amount=total_debit,
        payout_amount=req.amount,
        charge_amount=charge,
        gst_amount=0.0,
        service_name="DMT",
        wallet_type="MAIN",
        user_type="RETAILER",
        txn_id=txn_ref,
        ref_id=utr_val,
        narration=f"DMT transfer to {req.accountNumber} ({req.ifsc}) - Amount: ₹{req.amount:.2f}, Charge: ₹{charge:.2f}"
    )

    sp_res = await WalletBalanceAdjustmentService.execute_wallet_balance_update(db=db, dto=adj_dto)
    if not sp_res.success:
        err_msg = sp_res.error_message or "Debit failed."
        raise HTTPException(status_code=400, detail=f"Transaction Rejected [{sp_res.error_code}]: {err_msg}")

    bal_before = sp_res.balance_before
    bal_after = sp_res.balance_after

    return {
        "success": True,
        "transactionId": txn_ref,
        "utr": utr_val,
        "status": "SUCCESS",
        "amount": req.amount,
        "charge": charge,
        "margin": round(req.amount * 0.005, 2),
        "walletBalanceAfter": bal_after,
        "timestamp": time.time(),
    }

@router.post("/aeps/transact")
async def execute_aeps(req: AepsRequest):
    return {
        "success": True,
        "transactionId": f"AEPS{int(time.time()*1000)}",
        "rrn": f"RRN{random.randint(100000000000, 999999999999)}",
        "status": "SUCCESS",
        "serviceType": req.serviceType,
        "amount": req.amount,
        "remainingBalance": 14250.00,
        "timestamp": time.time(),
    }

@router.post("/upi/generate-qr")
async def generate_upi_qr(req: UpiQrRequest, request: Request):
    comp_ref = resolve_request_company_ref(request)
    preset = get_company_preset(comp_ref) if comp_ref else {}
    code = (preset.get("company_code") or "PLATFORM").upper()
    brand_slug = code.lower()
    brand_name = (preset.get("display_name") or code).replace(" ", "")
    ref = f"{code}{int(time.time())}"
    vpa = f"{brand_slug}.retailer@icici"
    qr_string = f"upi://pay?pa={vpa}&pn={brand_name}Store&am={req.amount}&tr={ref}&mc=5411&cu=INR"
    return {
        "success": True,
        "qrCodeUrl": f"https://api.qrserver.com/v1/create-qr-code/?size=250x250&data={qr_string}",
        "upiString": qr_string,
        "txnRef": ref,
        "amount": req.amount,
    }

@router.post("/recharge/process")
async def process_recharge(req: RechargeRequest):
    return {
        "success": True,
        "rechargeId": f"REC{int(time.time())}",
        "operatorTxnId": f"OP{random.randint(100000, 999999)}",
        "status": "SUCCESS",
        "amount": req.amount,
        "commission": round(req.amount * 0.025, 2),
    }

class BbpsFetchRequest(BaseModel):
    billerCategory: str
    billerId: str
    consumerNumber: str

@router.post("/bbps/fetch")
async def fetch_bbps_bill(req: BbpsFetchRequest):
    return {
        "success": True,
        "customerName": "Verified Consumer",
        "billAmount": 1450.00,
        "dueDate": (datetime.now(timezone.utc)).strftime("%d %b %Y"),
        "billNumber": f"BILL-{int(time.time())}",
        "billerId": req.billerId,
        "consumerNumber": req.consumerNumber,
    }

@router.post("/bbps/fetch-and-pay")
@router.post("/bbps/pay")
async def pay_bbps(req: BbpsRequest):
    return {
        "success": True,
        "billerName": req.billerId,
        "approvalRefNum": f"BBPS{int(time.time())}",
        "status": "SUCCESS",
        "amountPaid": req.amount,
        "commission": 3.50,
    }

@router.post("/settlement/move-to-bank")
async def move_to_bank(req: SettlementRequest):
    return {
        "success": True,
        "settlementId": f"SETTL{int(time.time())}",
        "utr": f"BANKUTR{random.randint(10000000, 99999999)}",
        "status": "SETTLED",
        "amount": req.amount,
        "charge": 5.0 if req.transferMode == "IMPS" else 0.0,
    }
