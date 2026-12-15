"""
Enterprise Audit Management & Tax Compliance Service.

Architecture Guarantees:
- Strictly READ-ONLY against all operational financial transaction & ledger tables.
- Enforces multi-tenant company_ref_id & domain isolation across all queries.
- Computes 3-state compliance status: RECONCILED, PENDING, or MISMATCH.
  Never defaults to compliant merely because a transaction exists.
- Enforces maker-checker separation on audit observation approvals/closures.
- Handles refunds, reversals, failed/cancelled transactions, ITC, and adjustments accurately.
"""

import asyncio
import hashlib
import json
import os
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, desc, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.gst_reporting_service import IST, parse_financial_month, split_gst_place_of_supply
from app.infrastructure.db.aeps_models import AepsTransactionModel
from app.infrastructure.db.audit_compliance_models import (
    AuditEvidenceModel,
    AuditExportLogModel,
    AuditObservationHistoryModel,
    AuditObservationModel,
    AuditPeriodLockModel,
    AuditPortalActivityLogModel,
    AuditReconciliationItemModel,
    AuditSnapshotModel,
    AuditUserAssignmentModel,
    GstReturnFilingModel,
    OtherTaxObligationModel,
    TaxRuleConfigModel,
    TdsChallanDepositModel,
    TdsDeductionRegisterModel,
)
from app.infrastructure.db.bank_deposit_models import BankDepositSlipModel
from app.infrastructure.db.bbps_models import BbpsServiceModel, BbpsTransactionModel
from app.infrastructure.db.commercial_charges_models import CommercialTransactionSnapshotModel
from app.infrastructure.db.customer_models import CustomerServiceConfigurationModel
from app.infrastructure.db.dmt_models import DmtTransactionModel
from app.infrastructure.db.enterprise_payout_models import EnterprisePayoutTransactionModel
from app.infrastructure.db.mobile_recharge_models import MobileRechargeTransactionModel
from app.infrastructure.db.models import (
    AdminUserModel,
    CompanyAddressModel,
    CompanyModel,
    PayoutTransactionModel,
    RetailerModel,
    RoleModel,
    UserRoleModel,
    UserTypeModel,
)
from app.infrastructure.db.payin_models import PayinServiceTypeModel, PayinTransactionModel
from app.infrastructure.db.payout_workflow_models import PayoutWorkflowTransactionModel
from app.infrastructure.db.recharge_models import RechargeTransactionModel
from app.infrastructure.db.swipe_settlement_models import SwipeMachineSettlementModel
from app.infrastructure.db.topup_request_model import TopupRequestModel
from app.infrastructure.db.unisus_pay_models import UnisusPayPaymentRequestModel

AUDIT_EVIDENCE_DIR = Path("uploads") / "audit_evidences"
AUDIT_EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
ALLOWED_EVIDENCE_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".csv", ".xlsx", ".xls", ".txt", ".json"}
MAX_EVIDENCE_BYTES = 10 * 1024 * 1024  # 10 MB

# Core Fintech Services (merged dynamically with DB service configurations)
CORE_SERVICE_CATALOG: List[Dict[str, Any]] = [
    {"service_code": "DMT", "service_name": "Domestic Money Transfer (DMT)", "sac_code": "997159", "gst_rate": 18.0},
    {"service_code": "AEPS", "service_name": "Aadhaar Enabled Payment System (AEPS)", "sac_code": "997159", "gst_rate": 18.0},
    {"service_code": "BBPS", "service_name": "BBPS Utility Bill Payments", "sac_code": "997159", "gst_rate": 18.0},
    {"service_code": "CC_BILL_PAY", "service_name": "Credit Card Bill Pay (BBPS)", "sac_code": "997159", "gst_rate": 18.0},
    {"service_code": "RECHARGE", "service_name": "Mobile & DTH Recharge", "sac_code": "998413", "gst_rate": 18.0},
    {"service_code": "QR_PAYIN", "service_name": "UPI QR PayIn Collections", "sac_code": "997159", "gst_rate": 18.0},
    {"service_code": "BANK_DEPOSIT", "service_name": "Bank Deposit Slip & Topup", "sac_code": "997159", "gst_rate": 18.0},
    {"service_code": "PAYIN", "service_name": "Payment Gateway PayIn", "sac_code": "997159", "gst_rate": 18.0},
    {"service_code": "PAYOUT", "service_name": "Bank Payout & IMPS/NEFT/RTGS", "sac_code": "997159", "gst_rate": 18.0},
    {"service_code": "POS_SWIPE", "service_name": "POS Swipe Machine Settlement", "sac_code": "997159", "gst_rate": 18.0},
]

SUCCESS_STATUSES = {"SUCCESS", "SETTLED", "COMPLETED", "APPROVED", "CREDITED"}
REVERSED_STATUSES = {"REVERSED", "REFUNDED", "PARTIALLY_REVERSED", "CHARGEBACK", "CANCELLED"}
FAILED_STATUSES = {"FAILED", "FAIL", "REJECTED", "EXPIRED", "TIMEOUT"}


def _r2(val: Any) -> float:
    if val is None:
        return 0.0
    try:
        return float(Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    except Exception:
        return 0.0


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _derive_fy_and_quarter(dt: Optional[datetime]) -> Tuple[str, str, str]:
    d = (_ensure_utc(dt) or datetime.now(timezone.utc)).astimezone(IST)
    fy_start = d.year if d.month >= 4 else d.year - 1
    fy_label = f"FY {fy_start}-{str(fy_start + 1)[-2:]}"
    if 4 <= d.month <= 6:
        q = "Q1"
    elif 7 <= d.month <= 9:
        q = "Q2"
    elif 10 <= d.month <= 12:
        q = "Q3"
    else:
        q = "Q4"
    return fy_label, q, d.strftime("%Y-%m")


def _parse_period_bounds(
    *,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    financial_year: Optional[str] = None,
    month: Optional[str] = None,
    quarter: Optional[str] = None,
) -> Tuple[datetime, datetime, str, str]:
    start_dt, end_dt, fy_label, period_label = parse_financial_month(financial_year, month)

    if quarter and not month:
        q_up = quarter.strip().upper()
        # Extract start_year from fy_label ("FY 2026-27")
        m_yr = re.search(r"(\d{4})", fy_label)
        yr = int(m_yr.group(1)) if m_yr else datetime.now(IST).year
        q_map = {
            "Q1": (datetime(yr, 4, 1, 0, 0, 0, tzinfo=IST), datetime(yr, 6, 30, 23, 59, 59, tzinfo=IST)),
            "Q2": (datetime(yr, 7, 1, 0, 0, 0, tzinfo=IST), datetime(yr, 9, 30, 23, 59, 59, tzinfo=IST)),
            "Q3": (datetime(yr, 10, 1, 0, 0, 0, tzinfo=IST), datetime(yr, 12, 31, 23, 59, 59, tzinfo=IST)),
            "Q4": (datetime(yr + 1, 1, 1, 0, 0, 0, tzinfo=IST), datetime(yr + 1, 3, 31, 23, 59, 59, tzinfo=IST)),
        }
        if q_up in q_map:
            start_dt = q_map[q_up][0].astimezone(timezone.utc)
            end_dt = q_map[q_up][1].astimezone(timezone.utc)
            period_label = f"{q_up} ({fy_label})"

    if date_from:
        try:
            d1 = date.fromisoformat(date_from.strip()[:10])
            start_dt = datetime(d1.year, d1.month, d1.day, 0, 0, 0, tzinfo=IST).astimezone(timezone.utc)
            period_label = f"{date_from} to {date_to or 'Now'}"
        except ValueError:
            pass
    if date_to:
        try:
            d2 = date.fromisoformat(date_to.strip()[:10])
            end_dt = datetime(d2.year, d2.month, d2.day, 23, 59, 59, 999999, tzinfo=IST).astimezone(timezone.utc)
            period_label = f"{date_from or 'Start'} to {date_to}"
        except ValueError:
            pass

    return start_dt, end_dt, fy_label, period_label


def _normalize_service_code(raw: Optional[str]) -> str:
    s = re.sub(r"[^A-Z0-9]+", "_", str(raw or "").strip().upper()).strip("_")
    aliases = {
        "DOMESTIC_MONEY_TRANSFER": "DMT",
        "MOBILE_RECHARGE": "RECHARGE",
        "MOBILE_PREPAID": "RECHARGE",
        "MOBILE_POSTPAID": "RECHARGE",
        "MOBILE_PREPAID_RECHARGE": "RECHARGE",
        "MOBILE_POSTPAID_BILL": "RECHARGE",
        "CREDIT_CARD_BILL_PAY": "CC_BILL_PAY",
        "BBPS_CC_BILL_PAY": "CC_BILL_PAY",
        "UNISUS_QR": "QR_PAYIN",
        "UNISUSPAY_QR": "QR_PAYIN",
        "POS": "POS_SWIPE",
        "POS_TOPUP": "POS_SWIPE",
        "SWIPE_SETTLEMENT": "POS_SWIPE",
        "DEPOSIT_SLIP": "BANK_DEPOSIT",
        "BANK_DEPOSIT_SLIP": "BANK_DEPOSIT",
    }
    return aliases.get(s, s or "OTHER")


class AuditComplianceService:
    """Core Read-Only Audit, Tax Reconciliation, Observation & Evidence Service."""

    _tables_ready: bool = False
    _tables_lock: Optional[asyncio.Lock] = None

    @classmethod
    async def ensure_tables(cls, db: AsyncSession) -> None:
        if cls._tables_ready:
            return
        if cls._tables_lock is None:
            cls._tables_lock = asyncio.Lock()
        async with cls._tables_lock:
            if cls._tables_ready:
                return
            try:
                conn = await db.connection()
                for model in (
                    AuditUserAssignmentModel,
                    TaxRuleConfigModel,
                    GstReturnFilingModel,
                    TdsChallanDepositModel,
                    TdsDeductionRegisterModel,
                    OtherTaxObligationModel,
                    AuditPeriodLockModel,
                    AuditSnapshotModel,
                    AuditObservationModel,
                    AuditObservationHistoryModel,
                    AuditEvidenceModel,
                    AuditReconciliationItemModel,
                    AuditExportLogModel,
                    AuditPortalActivityLogModel,
                ):
                    await conn.run_sync(lambda sc, m=model: m.__table__.create(sc, checkfirst=True))
                await db.commit()
            except Exception:
                await db.rollback()
            cls._tables_ready = True

    @classmethod
    async def ensure_audit_role_seeded(cls, db: AsyncSession) -> None:
        await cls.ensure_tables(db)
        try:
            ut = (
                await db.execute(select(UserTypeModel).where(UserTypeModel.user_type_ref_id == 5))
            ).scalars().first()
            if not ut:
                db.add(
                    UserTypeModel(
                        user_type_ref_id=5,
                        user_type_code="AUDIT_USER",
                        user_type_name="Audit & Tax Compliance User",
                        code="AUDIT_USER",
                        name="Audit User",
                        description="Isolated Read-Only Financial Audit & Tax Compliance User",
                        is_active=True,
                    )
                )
            role = (await db.execute(select(RoleModel).where(RoleModel.code == "AUDIT_USER"))).scalars().first()
            if not role:
                db.add(
                    RoleModel(
                        tenant_id=uuid.UUID("fa480c2d-2725-43bd-a7ba-6fc60a89a1cb"),
                        name="Audit & Compliance User",
                        code="AUDIT_USER",
                        description="Dedicated read-only audit, GST, TDS, and compliance officer role",
                        is_system=True,
                    )
                )
            await db.commit()
        except Exception:
            await db.rollback()

    @classmethod
    async def resolve_company_meta(cls, db: AsyncSession, company_ref_id: int) -> Dict[str, Any]:
        comp = (
            await db.execute(select(CompanyModel).where(CompanyModel.company_ref_id == company_ref_id))
        ).scalars().first()
        state_code = "33"
        state_name = "Tamil Nadu"
        gstin = getattr(comp, "gst_number", None) if comp else None
        if gstin and len(str(gstin)) >= 2 and str(gstin)[:2].isdigit():
            state_code = str(gstin)[:2]
        if comp:
            addr = (
                await db.execute(
                    select(CompanyAddressModel).where(CompanyAddressModel.company_id == comp.public_id)
                )
            ).scalars().first()
            if addr and getattr(addr, "state", None):
                state_name = addr.state
        return {
            "company_ref_id": company_ref_id,
            "company_id": str(comp.public_id) if comp and comp.public_id else None,
            "tenant_id": str(comp.tenant_id) if comp and comp.tenant_id else None,
            "tenant_ref_id": comp.tenant_ref_id if comp else 1,
            "company_code": comp.company_code if comp else f"CMP-{company_ref_id}",
            "company_name": (comp.legal_name or comp.company_name) if comp else f"Company #{company_ref_id}",
            "display_name": (comp.display_name or comp.company_name) if comp else f"Company #{company_ref_id}",
            "gstin": gstin or "UNREGISTERED",
            "pan": getattr(comp, "pan_number", None) if comp else None,
            "tan": getattr(comp, "tan_number", None) if comp else None,
            "state_code": state_code,
            "state_name": state_name,
        }

    @classmethod
    async def discover_services(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        allowed_services: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """Discovers every configured service for the company without combining them."""
        services_map: Dict[str, Dict[str, Any]] = {
            item["service_code"]: {**item, "is_enabled": True, "source": "CORE_CATALOG"}
            for item in CORE_SERVICE_CATALOG
        }

        try:
            cust_svcs = (
                await db.execute(
                    select(CustomerServiceConfigurationModel).where(
                        CustomerServiceConfigurationModel.company_ref_id == company_ref_id
                    )
                )
            ).scalars().all()
            for s in cust_svcs:
                norm = _normalize_service_code(s.service_code)
                if norm not in services_map:
                    services_map[norm] = {
                        "service_code": norm,
                        "service_name": s.service_name or norm,
                        "sac_code": "997159",
                        "gst_rate": 18.0,
                        "is_enabled": bool(s.is_enabled),
                        "source": "customer_service_configuration",
                    }
        except Exception:
            pass

        try:
            payin_svcs = (await db.execute(select(PayinServiceTypeModel))).scalars().all()
            for p in payin_svcs:
                norm = _normalize_service_code(p.svc_code)
                if norm not in services_map:
                    services_map[norm] = {
                        "service_code": norm,
                        "service_name": p.svc_name or norm,
                        "sac_code": "997159",
                        "gst_rate": 18.0,
                        "is_enabled": bool(p.is_enabled),
                        "source": "payin_service_types",
                    }
        except Exception:
            pass

        try:
            bbps_svcs = (
                await db.execute(select(BbpsServiceModel).where(BbpsServiceModel.is_active == True))
            ).scalars().all()
            for b in bbps_svcs:
                norm = _normalize_service_code(b.service_code)
                if norm not in services_map:
                    services_map[norm] = {
                        "service_code": norm,
                        "service_name": f"BBPS - {b.service_name}",
                        "sac_code": "997159",
                        "gst_rate": 18.0,
                        "is_enabled": True,
                        "source": "bbps_services",
                    }
        except Exception:
            pass

        result = list(services_map.values())
        if allowed_services:
            allowed_up = {_normalize_service_code(x) for x in allowed_services if x}
            if allowed_up and "ALL" not in allowed_up:
                result = [s for s in result if s["service_code"] in allowed_up]
        return result

    @classmethod
    async def _load_reconciliation_map(
        cls, db: AsyncSession, company_ref_id: int
    ) -> Dict[str, AuditReconciliationItemModel]:
        rows = (
            await db.execute(
                select(AuditReconciliationItemModel).where(
                    AuditReconciliationItemModel.company_ref_id == company_ref_id
                )
            )
        ).scalars().all()
        return {f"{r.service_code}:{r.source_txn_ref}": r for r in rows}

    @classmethod
    async def fetch_all_service_transactions(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        *,
        service_code: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        financial_year: Optional[str] = None,
        month: Optional[str] = None,
        quarter: Optional[str] = None,
        vendor: Optional[str] = None,
        gstin: Optional[str] = None,
        invoice_number: Optional[str] = None,
        status_filter: Optional[str] = None,
        gst_rate: Optional[float] = None,
        place_of_supply: Optional[str] = None,
        allowed_services: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Read-only normalized ledger extractor across ALL operational service tables.
        Never mutates source tables and preserves reversal/failure distinctions.
        """
        await cls.ensure_tables(db)
        comp_meta = await cls.resolve_company_meta(db, company_ref_id)
        comp_uuid = uuid.UUID(str(comp_meta["company_id"])) if comp_meta.get("company_id") else None
        start_dt, end_dt, fy_label, period_label = _parse_period_bounds(
            date_from=date_from,
            date_to=date_to,
            financial_year=financial_year,
            month=month,
            quarter=quarter,
        )
        recon_map = await cls._load_reconciliation_map(db, company_ref_id)
        filed_periods = set(
            (
                await db.execute(
                    select(GstReturnFilingModel.tax_period, GstReturnFilingModel.service_code).where(
                        GstReturnFilingModel.company_ref_id == company_ref_id,
                        GstReturnFilingModel.reconciliation_status == "RECONCILED",
                    )
                )
            ).all()
        )
        mismatch_periods = set(
            (
                await db.execute(
                    select(GstReturnFilingModel.tax_period, GstReturnFilingModel.service_code).where(
                        GstReturnFilingModel.company_ref_id == company_ref_id,
                        GstReturnFilingModel.reconciliation_status == "MISMATCH",
                    )
                )
            ).all()
        )

        # Retailer lookup map for Place of Supply + GSTIN
        ret_rows = (
            await db.execute(
                select(RetailerModel.public_id, RetailerModel.retailer_ref_id, RetailerModel.retailer_code, RetailerModel.store_name).where(
                    RetailerModel.company_ref_id == company_ref_id
                )
            )
        ).all()
        ret_by_uuid = {str(r[0]): {"code": r[2], "name": r[3]} for r in ret_rows}
        ret_by_ref = {int(r[1]): {"code": r[2], "name": r[3]} for r in ret_rows if r[1] is not None}

        target_svc = _normalize_service_code(service_code) if service_code and service_code.upper() != "ALL" else None
        allowed_set = (
            {_normalize_service_code(s) for s in allowed_services if s}
            if allowed_services
            else None
        )
        if allowed_set and "ALL" in allowed_set:
            allowed_set = None

        def _want(svc: str) -> bool:
            if allowed_set is not None and svc not in allowed_set:
                return False
            if target_svc is not None and svc != target_svc:
                return False
            return True

        rows: List[Dict[str, Any]] = []
        source_tables_used: List[str] = []

        def _append_row(
            *,
            svc: str,
            src_table: str,
            txn_ref: str,
            txn_date: Optional[datetime],
            gross_amount: float,
            taxable_value: float,
            exempt_value: float,
            gst_amt: float,
            tds_amt: float,
            raw_status: str,
            vendor_name: str,
            party_gstin: Optional[str],
            pos_state_code: Optional[str],
            gst_pct: float = 18.0,
            cess_amt: float = 0.0,
            invoice_no: Optional[str] = None,
            itc_eligible: float = 0.0,
            vendor_pan: Optional[str] = None,
            extra: Optional[Dict[str, Any]] = None,
        ) -> None:
            dt_utc = _ensure_utc(txn_date)
            if dt_utc and (dt_utc < start_dt or dt_utc > end_dt):
                return

            st_up = str(raw_status or "PENDING").strip().upper()
            is_success = st_up in SUCCESS_STATUSES
            is_reversed = st_up in REVERSED_STATUSES
            is_failed = st_up in FAILED_STATUSES

            # Reversed/failed transactions never inflate collected output tax
            eff_taxable = _r2(taxable_value) if is_success else 0.0
            eff_exempt = _r2(exempt_value) if is_success else 0.0
            eff_gst = _r2(gst_amt) if is_success else 0.0
            eff_cess = _r2(cess_amt) if is_success else 0.0
            reversed_gst = _r2(gst_amt) if is_reversed else 0.0

            pos_code = (pos_state_code or comp_meta["state_code"] or "33").strip()[:2]
            cgst, sgst, igst = split_gst_place_of_supply(eff_gst, comp_meta["state_code"], pos_code)

            fy_row, q_row, ym_row = _derive_fy_and_quarter(dt_utc)
            inv_str = invoice_no or f"INV-{svc}-{txn_ref}"
            rec_item = recon_map.get(f"{svc}:{txn_ref}")
            if rec_item:
                rec_status = rec_item.reconciliation_status
            elif (ym_row, svc) in mismatch_periods or (ym_row, "ALL") in mismatch_periods:
                rec_status = "MISMATCH"
            elif (ym_row, svc) in filed_periods or (ym_row, "ALL") in filed_periods:
                rec_status = "RECONCILED"
            else:
                rec_status = "PENDING"

            row_dict = {
                "service_code": svc,
                "source_table": src_table,
                "txn_ref": str(txn_ref),
                "invoice_number": inv_str,
                "txn_date": dt_utc.isoformat() if dt_utc else None,
                "financial_year": fy_row,
                "quarter": q_row,
                "tax_period": ym_row,
                "vendor_name": vendor_name or "Internal Platform",
                "vendor_pan": vendor_pan,
                "gstin": party_gstin or comp_meta["gstin"],
                "place_of_supply": f"State {pos_code}" if pos_code else comp_meta["state_name"],
                "place_of_supply_code": pos_code,
                "status": st_up,
                "is_success": is_success,
                "is_reversed": is_reversed,
                "is_failed": is_failed,
                "gross_amount": _r2(gross_amount),
                "taxable_value": eff_taxable,
                "exempt_value": eff_exempt,
                "gst_rate": float(gst_pct if eff_gst > 0 else 0.0),
                "cgst": _r2(cgst),
                "sgst": _r2(sgst),
                "igst": _r2(igst),
                "cess": _r2(eff_cess),
                "total_gst": _r2(eff_gst + eff_cess),
                "reversed_gst": _r2(reversed_gst),
                "itc_eligible": _r2(itc_eligible if is_success else 0.0),
                "tds_amount": _r2(tds_amt if is_success else 0.0),
                "reconciliation_status": rec_status,
                "extra": extra or {},
            }

            # Apply granular query filters
            if vendor and vendor.strip().lower() not in str(row_dict["vendor_name"]).lower():
                return
            if gstin and gstin.strip().lower() not in str(row_dict["gstin"]).lower():
                return
            if invoice_number and invoice_number.strip().lower() not in str(row_dict["invoice_number"]).lower() and invoice_number.strip().lower() not in str(row_dict["txn_ref"]).lower():
                return
            if status_filter and status_filter.strip().upper() != "ALL" and status_filter.strip().upper() != st_up:
                return
            if gst_rate is not None and abs(float(row_dict["gst_rate"]) - float(gst_rate)) > 0.01:
                return
            if place_of_supply and place_of_supply.strip().lower() not in str(row_dict["place_of_supply"]).lower() and place_of_supply.strip() != pos_code:
                return

            rows.append(row_dict)

        # 1. DMT
        if _want("DMT") and comp_uuid:
            source_tables_used.append("dmt_transaction")
            dmt_q = await db.execute(select(DmtTransactionModel).where(DmtTransactionModel.company_id == comp_uuid))
            for d in dmt_q.scalars().all():
                sc = float(d.service_charge or 0.0)
                ga = float(d.gst_amount or 0.0)
                amt = float(d.transfer_amount or 0.0)
                # Under GST, principal remittances are exempt money transfer; fee is taxable
                _append_row(
                    svc="DMT",
                    src_table="dmt_transaction",
                    txn_ref=d.transaction_number,
                    txn_date=d.initiated_at,
                    gross_amount=amt,
                    taxable_value=sc,
                    exempt_value=amt,
                    gst_amt=ga,
                    tds_amt=0.0,
                    raw_status=d.transaction_status,
                    vendor_name="DMT Switch Partner",
                    party_gstin=None,
                    pos_state_code=comp_meta["state_code"],
                    gst_pct=18.0 if ga > 0 else 0.0,
                    extra={"mode": d.transaction_mode, "rrn": d.rrn, "utr": d.utr},
                )

        # 2. AEPS
        if _want("AEPS") and comp_uuid:
            source_tables_used.append("aeps_transaction")
            aeps_q = await db.execute(select(AepsTransactionModel).where(AepsTransactionModel.company_id == comp_uuid))
            for a in aeps_q.scalars().all():
                sc = float(a.service_charge or 0.0)
                ga = float(a.gst_amount or 0.0)
                amt = float(a.transaction_amount or 0.0)
                _append_row(
                    svc="AEPS",
                    src_table="aeps_transaction",
                    txn_ref=a.transaction_number,
                    txn_date=a.initiated_at,
                    gross_amount=amt,
                    taxable_value=sc,
                    exempt_value=amt,
                    gst_amt=ga,
                    tds_amt=0.0,
                    raw_status=a.transaction_status,
                    vendor_name=a.bank_name or "NPCI AEPS Switch",
                    party_gstin=None,
                    pos_state_code=comp_meta["state_code"],
                    gst_pct=18.0 if ga > 0 else 0.0,
                    extra={"service_type": a.service_type, "rrn": a.rrn},
                )

        # 3 & 4. BBPS & CC_BILL_PAY (from bbps_transactions)
        if _want("BBPS") or _want("CC_BILL_PAY"):
            source_tables_used.append("bbps_transactions")
            bbps_q = await db.execute(
                select(BbpsTransactionModel).where(BbpsTransactionModel.company_ref_id == company_ref_id)
            )
            for b in bbps_q.scalars().all():
                is_cc = "CC" in str(b.service_name or "").upper() or "CREDIT" in str(b.category_name or "").upper()
                svc_name = "CC_BILL_PAY" if is_cc else "BBPS"
                if not _want(svc_name):
                    continue
                sc = float(b.service_charge or 0.0)
                ga = float(b.gst_amount or 0.0)
                bill_amt = float(b.bill_amount or 0.0)
                _append_row(
                    svc=svc_name,
                    src_table="bbps_transactions",
                    txn_ref=b.order_id,
                    txn_date=b.created_at,
                    gross_amount=bill_amt,
                    taxable_value=sc,
                    exempt_value=bill_amt,
                    gst_amt=ga,
                    tds_amt=0.0,
                    raw_status=b.bbps_status if b.reversal_status != "REVERSED" else "REVERSED",
                    vendor_name=b.vendor_code or "BBPS BOU",
                    party_gstin=None,
                    pos_state_code=comp_meta["state_code"],
                    gst_pct=18.0 if ga > 0 else 0.0,
                    extra={"biller_name": b.biller_name, "category": b.category_name},
                )

        # 5. RECHARGE (EarthlyPath + Legacy)
        if _want("RECHARGE"):
            source_tables_used.extend(["mobile_recharge_transactions", "recharge_transactions"])
            mr_q = await db.execute(
                select(MobileRechargeTransactionModel).where(MobileRechargeTransactionModel.cmp_ref_id == company_ref_id)
            )
            for r in mr_q.scalars().all():
                sf = float(r.service_fee or 0.0)
                ga = float(r.gst_amount or 0.0)
                v_gst = float(r.vendor_gst_amount or 0.0)
                amt = float(r.recharge_amount or 0.0)
                _append_row(
                    svc="RECHARGE",
                    src_table="mobile_recharge_transactions",
                    txn_ref=r.order_id,
                    txn_date=r.created_at,
                    gross_amount=amt,
                    taxable_value=sf + float(r.company_commission_amount or 0.0),
                    exempt_value=amt,
                    gst_amt=ga + float(r.company_gst_amount or 0.0),
                    itc_eligible=v_gst,
                    tds_amt=0.0,
                    raw_status="REVERSED" if r.reversal_status == "REVERSED" else r.status,
                    vendor_name=r.vendor_code or "EARTHLYPATH",
                    party_gstin=None,
                    pos_state_code=comp_meta["state_code"],
                    gst_pct=18.0 if (ga + float(r.company_gst_amount or 0.0)) > 0 else 0.0,
                    extra={"operator": r.operator_name, "mode": r.service_mode},
                )
            if comp_uuid:
                leg_q = await db.execute(
                    select(RechargeTransactionModel).where(RechargeTransactionModel.company_id == comp_uuid)
                )
                for lr in leg_q.scalars().all():
                    amt = float(lr.recharge_amount or 0.0)
                    tax = float(lr.tax_amount or 0.0)
                    _append_row(
                        svc="RECHARGE",
                        src_table="recharge_transactions",
                        txn_ref=lr.transaction_id,
                        txn_date=lr.created_date,
                        gross_amount=amt,
                        taxable_value=float(lr.commission_amount or 0.0),
                        exempt_value=amt,
                        gst_amt=tax,
                        tds_amt=0.0,
                        raw_status=lr.status,
                        vendor_name="Recharge Operator",
                        party_gstin=None,
                        pos_state_code=comp_meta["state_code"],
                        gst_pct=18.0 if tax > 0 else 0.0,
                    )

        # 6. QR_PAYIN (UnisusPay)
        if _want("QR_PAYIN"):
            source_tables_used.append("unisus_pay_payment_requests")
            qr_q = await db.execute(
                select(UnisusPayPaymentRequestModel).where(
                    UnisusPayPaymentRequestModel.company_ref_id == company_ref_id
                )
            )
            for qrow in qr_q.scalars().all():
                amt = float(qrow.amount or 0.0)
                mdr = float(qrow.mdr_amount or 0.0)
                ga = float(qrow.gst_amount or 0.0)
                _append_row(
                    svc="QR_PAYIN",
                    src_table="unisus_pay_payment_requests",
                    txn_ref=qrow.reference_no or qrow.topup_request_id,
                    txn_date=qrow.created_date,
                    gross_amount=amt,
                    taxable_value=mdr,
                    exempt_value=max(0.0, amt - mdr),
                    gst_amt=ga,
                    tds_amt=0.0,
                    raw_status=qrow.status,
                    vendor_name="UNISUSPAY",
                    party_gstin=None,
                    pos_state_code=comp_meta["state_code"],
                    gst_pct=float(qrow.gst_percent or (18.0 if ga > 0 else 0.0)),
                    extra={"topup_request_id": qrow.topup_request_id, "qr_id": qrow.qr_id},
                )

        # 7. BANK_DEPOSIT
        if _want("BANK_DEPOSIT"):
            source_tables_used.extend(["bank_deposit_slip", "topup_requests"])
            bd_q = await db.execute(
                select(BankDepositSlipModel).where(
                    BankDepositSlipModel.company_ref_id == company_ref_id,
                    BankDepositSlipModel.is_deleted == False,
                )
            )
            for bd in bd_q.scalars().all():
                amt = float(bd.txn_amount or 0.0)
                chg = float(bd.processing_charge or 0.0)
                ga = float(bd.gst_amount or 0.0)
                _append_row(
                    svc="BANK_DEPOSIT",
                    src_table="bank_deposit_slip",
                    txn_ref=bd.deposit_ref_no,
                    txn_date=bd.created_at,
                    gross_amount=amt,
                    taxable_value=chg,
                    exempt_value=amt,
                    gst_amt=ga,
                    tds_amt=0.0,
                    raw_status=bd.txn_status,
                    vendor_name=bd.dest_bank_name or "Company Bank Account",
                    party_gstin=None,
                    pos_state_code=comp_meta["state_code"],
                    gst_pct=18.0 if ga > 0 else 0.0,
                    extra={"deposit_mode": bd.deposit_mode, "utr": bd.utr_number},
                )
            tu_q = await db.execute(
                select(TopupRequestModel).where(TopupRequestModel.company_ref_id == company_ref_id)
            )
            for tu in tu_q.scalars().all():
                if str(tu.payment_method or "").upper() == "UNISUS_PAY_QR":
                    continue  # already captured cleanly under QR_PAYIN
                amt = float(tu.requested_amount or 0.0)
                mdr = float(tu.mdr_charge or 0.0)
                ga = float(tu.gst_amount or 0.0)
                _append_row(
                    svc="BANK_DEPOSIT",
                    src_table="topup_requests",
                    txn_ref=tu.topup_request_id,
                    txn_date=tu.created_date,
                    gross_amount=amt,
                    taxable_value=mdr,
                    exempt_value=max(0.0, amt - mdr),
                    gst_amt=ga,
                    tds_amt=0.0,
                    raw_status=tu.status,
                    vendor_name=tu.payment_method or "Topup Deposit",
                    party_gstin=None,
                    pos_state_code=comp_meta["state_code"],
                    gst_pct=18.0 if ga > 0 else 0.0,
                )

        # 8. PAYIN
        if _want("PAYIN"):
            source_tables_used.append("payin_transactions")
            pi_q = await db.execute(
                select(PayinTransactionModel).where(PayinTransactionModel.company_ref_id == company_ref_id)
            )
            for pi in pi_q.scalars().all():
                amt = float(pi.txn_amount or 0.0)
                mdr = float(pi.mdr_amount or 0.0)
                ga = float(pi.tax_amount or 0.0)
                _append_row(
                    svc="PAYIN",
                    src_table="payin_transactions",
                    txn_ref=pi.tid,
                    txn_date=pi.initiated_at or pi.created_at,
                    gross_amount=amt,
                    taxable_value=mdr,
                    exempt_value=max(0.0, amt - mdr),
                    gst_amt=ga,
                    tds_amt=0.0,
                    raw_status=pi.txn_status,
                    vendor_name=f"PayIn Vendor #{pi.payin_vendor_ref_id}",
                    party_gstin=None,
                    pos_state_code=comp_meta["state_code"],
                    gst_pct=18.0 if ga > 0 else 0.0,
                    extra={"card_network": pi.card_network, "ledger_txn_id": pi.ledger_txn_id},
                )

        # 9. PAYOUT
        if _want("PAYOUT"):
            source_tables_used.extend(["enterprise_payout_transactions", "payout_workflow_transactions"])
            if comp_uuid:
                ep_q = await db.execute(
                    select(EnterprisePayoutTransactionModel).where(
                        EnterprisePayoutTransactionModel.company_id == comp_uuid
                    )
                )
                for ep in ep_q.scalars().all():
                    amt = float(ep.amount or 0.0)
                    chg = float(ep.charges or 0.0) + float(ep.company_charges or 0.0)
                    ga = float(ep.gst_amount or 0.0) + float(ep.company_gst or 0.0)
                    st_str = ep.status.value if hasattr(ep.status, "value") else str(ep.status)
                    if ep.is_reversed:
                        st_str = "REVERSED"
                    _append_row(
                        svc="PAYOUT",
                        src_table="enterprise_payout_transactions",
                        txn_ref=ep.transaction_number,
                        txn_date=ep.initiated_at or ep.created_date,
                        gross_amount=amt,
                        taxable_value=chg,
                        exempt_value=amt,
                        gst_amt=ga,
                        tds_amt=float(ep.tds_amount or 0.0),
                        raw_status=st_str,
                        vendor_name=ep.vendor_name or "Payout Gateway",
                        party_gstin=None,
                        pos_state_code=comp_meta["state_code"],
                        gst_pct=18.0 if ga > 0 else 0.0,
                        itc_eligible=float(ep.company_gst or 0.0),
                        extra={"mode": ep.mode, "utr": ep.utr_number},
                    )
            pw_q = await db.execute(
                select(PayoutWorkflowTransactionModel).where(
                    PayoutWorkflowTransactionModel.company_ref_id == company_ref_id
                )
            )
            seen_refs = {r["txn_ref"] for r in rows if r["service_code"] == "PAYOUT"}
            for pw in pw_q.scalars().all():
                if pw.transaction_number in seen_refs:
                    continue
                amt = float(pw.amount or 0.0)
                chg = float(pw.charges or 0.0)
                _append_row(
                    svc="PAYOUT",
                    src_table="payout_workflow_transactions",
                    txn_ref=pw.transaction_number,
                    txn_date=getattr(pw, "created_at", None),
                    gross_amount=amt,
                    taxable_value=chg,
                    exempt_value=amt,
                    gst_amt=0.0,
                    tds_amt=0.0,
                    raw_status=pw.status,
                    vendor_name=getattr(pw, "vendor_code", None) or "Payout Switch",
                    party_gstin=None,
                    pos_state_code=comp_meta["state_code"],
                    gst_pct=0.0,
                )

        # 10. POS_SWIPE
        if _want("POS_SWIPE") and comp_uuid:
            source_tables_used.append("swipe_machine_settlement")
            pos_q = await db.execute(
                select(SwipeMachineSettlementModel).where(SwipeMachineSettlementModel.company_id == comp_uuid)
            )
            for ps in pos_q.scalars().all():
                amt = float(ps.transaction_amount or 0.0)
                mdr = float(ps.mdr_charge or 0.0)
                ga = float(ps.gst_amount or 0.0)
                st_str = ps.status.value if hasattr(ps.status, "value") else str(ps.status)
                _append_row(
                    svc="POS_SWIPE",
                    src_table="swipe_machine_settlement",
                    txn_ref=ps.settlement_number,
                    txn_date=ps.settlement_date or ps.transaction_date,
                    gross_amount=amt,
                    taxable_value=mdr,
                    exempt_value=max(0.0, amt - mdr),
                    gst_amt=ga,
                    tds_amt=float(ps.tds_amount or 0.0),
                    raw_status=st_str,
                    vendor_name=ps.bank_name or "POS Acquirer",
                    party_gstin=None,
                    pos_state_code=comp_meta["state_code"],
                    gst_pct=18.0 if ga > 0 else 0.0,
                    extra={"terminal_id": ps.terminal_id, "card_network": ps.card_network},
                )

        # Sort newest first
        rows.sort(key=lambda r: r.get("txn_date") or "", reverse=True)

        return {
            "company": comp_meta,
            "financial_year": fy_label,
            "reporting_period": period_label,
            "start_dt": start_dt.isoformat(),
            "end_dt": end_dt.isoformat(),
            "source_tables": sorted(set(source_tables_used)),
            "rows": rows,
        }

    @classmethod
    def _summarize_service_rows(cls, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        gross = sum(r["gross_amount"] for r in rows)
        taxable = sum(r["taxable_value"] for r in rows)
        exempt = sum(r["exempt_value"] for r in rows)
        cgst = sum(r["cgst"] for r in rows)
        sgst = sum(r["sgst"] for r in rows)
        igst = sum(r["igst"] for r in rows)
        cess = sum(r["cess"] for r in rows)
        total_gst = sum(r["total_gst"] for r in rows)
        reversed_gst = sum(r["reversed_gst"] for r in rows)
        itc_eligible = sum(r["itc_eligible"] for r in rows)
        tds_amt = sum(r["tds_amount"] for r in rows)

        success_cnt = sum(1 for r in rows if r["is_success"])
        reversed_cnt = sum(1 for r in rows if r["is_reversed"])
        failed_cnt = sum(1 for r in rows if r["is_failed"])
        reconciled_cnt = sum(1 for r in rows if r["reconciliation_status"] == "RECONCILED")
        mismatch_cnt = sum(1 for r in rows if r["reconciliation_status"] == "MISMATCH")
        pending_cnt = len(rows) - reconciled_cnt - mismatch_cnt

        if len(rows) == 0:
            recon_status = "PENDING"
        elif mismatch_cnt > 0:
            recon_status = "MISMATCH"
        elif pending_cnt == 0 and reconciled_cnt == len(rows):
            recon_status = "RECONCILED"
        else:
            recon_status = "PENDING"

        return {
            "total_transactions": len(rows),
            "invoice_count": success_cnt,
            "successful_transactions": success_cnt,
            "reversed_transactions": reversed_cnt,
            "failed_transactions": failed_cnt,
            "gross_transaction_value": _r2(gross),
            "taxable_value": _r2(taxable),
            "exempt_value": _r2(exempt),
            "cgst": _r2(cgst),
            "sgst": _r2(sgst),
            "igst": _r2(igst),
            "cess": _r2(cess),
            "total_gst": _r2(total_gst),
            "reversed_gst": _r2(reversed_gst),
            "eligible_itc_from_books": _r2(itc_eligible),
            "tds_amount": _r2(tds_amt),
            "reconciled_count": reconciled_cnt,
            "pending_count": pending_cnt,
            "mismatch_count": mismatch_cnt,
            "reconciliation_status": recon_status,
        }

    @classmethod
    async def get_gst_service_report(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        service_code: str,
        **filters: Any,
    ) -> Dict[str, Any]:
        norm_svc = _normalize_service_code(service_code)
        extracted = await cls.fetch_all_service_transactions(db, company_ref_id, service_code=norm_svc, **filters)
        rows = extracted["rows"]
        summary = cls._summarize_service_rows(rows)
        svc_catalog = await cls.discover_services(db, company_ref_id)
        svc_meta = next((s for s in svc_catalog if s["service_code"] == norm_svc), {
            "service_code": norm_svc,
            "service_name": norm_svc,
            "sac_code": "997159",
            "gst_rate": 18.0,
        })
        return {
            "company": extracted["company"],
            "service": svc_meta,
            "financial_year": extracted["financial_year"],
            "reporting_period": extracted["reporting_period"],
            "source_tables": extracted["source_tables"],
            "summary": summary,
            "items": rows,
            "data_freshness": datetime.now(timezone.utc).isoformat(),
        }

    @classmethod
    async def get_gst_reconciliation(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        *,
        financial_year: Optional[str] = None,
        service_code: Optional[str] = None,
        allowed_services: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Compares Books (Output GST, ITC, Reversals) vs Filed GST Returns (GSTR-1 / GSTR-2B / GSTR-3B)
        vs Tax Payment (Cash/ITC).
        Never equates collected GST to payable without ITC, reversals & adjustments.
        """
        extracted = await cls.fetch_all_service_transactions(
            db,
            company_ref_id,
            financial_year=financial_year,
            service_code=service_code,
            allowed_services=allowed_services,
        )
        rows = extracted["rows"]
        fy = extracted["financial_year"]

        # Group books figures by (tax_period, service_code)
        books_by_key: Dict[Tuple[str, str], Dict[str, float]] = {}
        for r in rows:
            key = (r["tax_period"], r["service_code"])
            bucket = books_by_key.setdefault(
                key,
                {
                    "taxable_value": 0.0,
                    "output_gst": 0.0,
                    "reversed_gst": 0.0,
                    "books_itc": 0.0,
                },
            )
            bucket["taxable_value"] += r["taxable_value"]
            bucket["output_gst"] += r["total_gst"]
            bucket["reversed_gst"] += r["reversed_gst"]
            bucket["books_itc"] += r["itc_eligible"]

        stmt = select(GstReturnFilingModel).where(
            GstReturnFilingModel.company_ref_id == company_ref_id,
            GstReturnFilingModel.financial_year == fy,
        )
        if service_code and service_code.upper() != "ALL":
            stmt = stmt.where(GstReturnFilingModel.service_code == _normalize_service_code(service_code))
        filings = (await db.execute(stmt.order_by(GstReturnFilingModel.tax_period.desc()))).scalars().all()

        reconciliation_rows: List[Dict[str, Any]] = []
        seen_keys = set()

        for f in filings:
            b = books_by_key.get((f.tax_period, f.service_code)) or (
                {
                    "taxable_value": sum(v["taxable_value"] for (tp, _), v in books_by_key.items() if tp == f.tax_period),
                    "output_gst": sum(v["output_gst"] for (tp, _), v in books_by_key.items() if tp == f.tax_period),
                    "reversed_gst": sum(v["reversed_gst"] for (tp, _), v in books_by_key.items() if tp == f.tax_period),
                    "books_itc": sum(v["books_itc"] for (tp, _), v in books_by_key.items() if tp == f.tax_period),
                }
                if f.service_code == "ALL"
                else {"taxable_value": 0.0, "output_gst": 0.0, "reversed_gst": 0.0, "books_itc": 0.0}
            )
            seen_keys.add((f.tax_period, f.service_code))

            books_out = _r2(b["output_gst"] - b["reversed_gst"]) if b["output_gst"] > 0 else _r2(f.books_output_gst)
            books_taxable = _r2(b["taxable_value"]) if b["taxable_value"] > 0 else _r2(f.books_taxable_value)
            books_itc = _r2(b["books_itc"]) if b["books_itc"] > 0 else _r2(f.books_itc_eligible)

            ret_out = float(f.return_output_gst) if f.return_output_gst is not None else None
            ret_itc = float(f.return_itc_claimed) if f.return_itc_claimed is not None else None
            adj = float(f.adjustment_amount or 0.0)
            net_payable_books = _r2(max(0.0, books_out - books_itc - adj))
            tax_paid = _r2(float(f.tax_paid_cash or 0.0) + float(f.tax_paid_itc or 0.0))

            if ret_out is None or f.filing_status in ("PENDING", "NOT_AVAILABLE"):
                status_val = "PENDING"
                variance = 0.0
            else:
                variance = _r2((books_out - ret_out) + (net_payable_books - tax_paid))
                status_val = "RECONCILED" if abs(books_out - ret_out) <= 0.01 and abs(net_payable_books - tax_paid) <= 0.01 else "MISMATCH"

            reconciliation_rows.append(
                {
                    "filing_ref_id": f.gst_return_filings_ref_id,
                    "tax_period": f.tax_period,
                    "service_code": f.service_code,
                    "return_type": f.return_type,
                    "gstin": f.gstin or extracted["company"]["gstin"],
                    "books_taxable_value": books_taxable,
                    "books_output_gst": books_out,
                    "books_itc_eligible": books_itc,
                    "adjustment_amount": _r2(adj),
                    "net_gst_payable_books": net_payable_books,
                    "return_taxable_value": _r2(f.return_taxable_value) if f.return_taxable_value is not None else None,
                    "return_output_gst": _r2(ret_out) if ret_out is not None else None,
                    "return_itc_claimed": _r2(ret_itc) if ret_itc is not None else None,
                    "tax_paid_cash": _r2(f.tax_paid_cash),
                    "tax_paid_itc": _r2(f.tax_paid_itc),
                    "total_tax_paid": tax_paid,
                    "variance_amount": variance,
                    "filing_status": f.filing_status,
                    "reconciliation_status": status_val,
                    "arn_reference": f.arn_reference,
                }
            )

        # Include unfiled periods that have book transactions -> PENDING (Not Available / Pending Verification)
        for (tp, svc), b in sorted(books_by_key.items(), reverse=True):
            if (tp, svc) in seen_keys or (tp, "ALL") in seen_keys:
                continue
            net_out = _r2(max(0.0, b["output_gst"] - b["reversed_gst"]))
            itc_b = _r2(b["books_itc"])
            reconciliation_rows.append(
                {
                    "filing_ref_id": None,
                    "tax_period": tp,
                    "service_code": svc,
                    "return_type": "GSTR3B",
                    "gstin": extracted["company"]["gstin"],
                    "books_taxable_value": _r2(b["taxable_value"]),
                    "books_output_gst": net_out,
                    "books_itc_eligible": itc_b,
                    "adjustment_amount": 0.0,
                    "net_gst_payable_books": _r2(max(0.0, net_out - itc_b)),
                    "return_taxable_value": None,
                    "return_output_gst": None,
                    "return_itc_claimed": None,
                    "tax_paid_cash": 0.0,
                    "tax_paid_itc": 0.0,
                    "total_tax_paid": 0.0,
                    "variance_amount": _r2(max(0.0, net_out - itc_b)),
                    "filing_status": "NOT_AVAILABLE",
                    "reconciliation_status": "PENDING",
                    "arn_reference": None,
                }
            )

        return {
            "company": extracted["company"],
            "financial_year": fy,
            "summary": {
                "total_records": len(reconciliation_rows),
                "reconciled": sum(1 for r in reconciliation_rows if r["reconciliation_status"] == "RECONCILED"),
                "pending": sum(1 for r in reconciliation_rows if r["reconciliation_status"] == "PENDING"),
                "mismatch": sum(1 for r in reconciliation_rows if r["reconciliation_status"] == "MISMATCH"),
                "books_output_gst": _r2(sum(r["books_output_gst"] for r in reconciliation_rows)),
                "eligible_itc": _r2(sum(r["books_itc_eligible"] for r in reconciliation_rows)),
                "net_gst_payable": _r2(sum(r["net_gst_payable_books"] for r in reconciliation_rows)),
                "total_tax_paid": _r2(sum(r["total_tax_paid"] for r in reconciliation_rows)),
            },
            "items": reconciliation_rows,
        }

    @classmethod
    async def get_tds_reports(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        *,
        financial_year: Optional[str] = None,
        quarter: Optional[str] = None,
        service_code: Optional[str] = None,
        section_code: Optional[str] = None,
        vendor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Independent TDS reporting: service-wise, vendor-wise, section-wise, deductions, deposits, quarterly returns."""
        await cls.ensure_tables(db)
        comp_meta = await cls.resolve_company_meta(db, company_ref_id)
        _, _, fy_label, period_label = _parse_period_bounds(financial_year=financial_year, quarter=quarter)

        # Load Challans
        ch_stmt = select(TdsChallanDepositModel).where(
            TdsChallanDepositModel.company_ref_id == company_ref_id,
            TdsChallanDepositModel.financial_year == fy_label,
        )
        if quarter and quarter.upper() != "ALL":
            ch_stmt = ch_stmt.where(TdsChallanDepositModel.quarter == quarter.upper())
        if section_code and section_code.upper() != "ALL":
            ch_stmt = ch_stmt.where(TdsChallanDepositModel.section_code == section_code.upper())
        challans = (await db.execute(ch_stmt.order_by(TdsChallanDepositModel.deposit_date.desc()))).scalars().all()
        challan_by_id = {c.tds_challan_deposits_ref_id: c for c in challans}

        # Load explicit TDS register entries
        reg_stmt = select(TdsDeductionRegisterModel).where(
            TdsDeductionRegisterModel.company_ref_id == company_ref_id,
            TdsDeductionRegisterModel.financial_year == fy_label,
        )
        if quarter and quarter.upper() != "ALL":
            reg_stmt = reg_stmt.where(TdsDeductionRegisterModel.quarter == quarter.upper())
        if service_code and service_code.upper() != "ALL":
            reg_stmt = reg_stmt.where(TdsDeductionRegisterModel.service_code == _normalize_service_code(service_code))
        if section_code and section_code.upper() != "ALL":
            reg_stmt = reg_stmt.where(TdsDeductionRegisterModel.section_code == section_code.upper())
        reg_rows = (await db.execute(reg_stmt.order_by(TdsDeductionRegisterModel.deduction_date.desc()))).scalars().all()

        deduction_items: List[Dict[str, Any]] = []
        seen_source_refs = set()
        for r in reg_rows:
            if vendor and vendor.strip().lower() not in f"{r.vendor_name or ''} {r.vendor_code or ''}".lower():
                continue
            ch = challan_by_id.get(r.challan_deposit_ref_id) if r.challan_deposit_ref_id else None
            ded_amt = _r2(r.tds_deducted_amount)
            dep_amt = _r2(r.tds_deposited_amount)
            outstanding = _r2(max(0.0, ded_amt - dep_amt))
            ret_status = ch.return_status if ch else "NOT_AVAILABLE"
            if ch and abs(ded_amt - dep_amt) <= 0.01 and ret_status == "FILED":
                rec_st = "RECONCILED"
            elif dep_amt > ded_amt + 0.01:
                rec_st = "MISMATCH"
            else:
                rec_st = r.reconciliation_status or ("PENDING" if outstanding > 0 or not ch else "RECONCILED")

            if r.source_txn_ref:
                seen_source_refs.add(r.source_txn_ref)
            deduction_items.append(
                {
                    "register_ref_id": r.tds_deduction_register_ref_id,
                    "source_table": r.source_table or "tds_deduction_register",
                    "source_txn_ref": r.source_txn_ref or f"TDS-{r.tds_deduction_register_ref_id}",
                    "service_code": r.service_code,
                    "vendor_code": r.vendor_code or "N/A",
                    "vendor_name": r.vendor_name or "Vendor",
                    "vendor_pan": r.vendor_pan or "NOT_AVAILABLE",
                    "section_code": r.section_code,
                    "gross_payment_amount": _r2(r.gross_payment_amount),
                    "tds_rate_percent": float(r.tds_rate_percent or 0.0),
                    "tds_deducted": ded_amt,
                    "tds_deposited": dep_amt,
                    "outstanding_tds": outstanding,
                    "challan_reference": ch.challan_no if ch else None,
                    "deduction_date": r.deduction_date.isoformat(),
                    "deposit_date": ch.deposit_date.isoformat() if ch else None,
                    "quarter": r.quarter,
                    "financial_year": r.financial_year,
                    "quarterly_return_status": ret_status,
                    "reconciliation_status": rec_st,
                }
            )

        # Also incorporate persisted source transaction TDS deductions (without duplicating)
        src_data = await cls.fetch_all_service_transactions(
            db,
            company_ref_id,
            financial_year=fy_label,
            quarter=quarter,
            service_code=service_code,
            vendor=vendor,
        )
        for tx in src_data["rows"]:
            if not tx["is_success"] or tx["tds_amount"] <= 0 or tx["txn_ref"] in seen_source_refs:
                continue
            default_sec = "194H" if tx["service_code"] in ("PAYOUT", "RECHARGE", "DMT", "AEPS") else "194C"
            if section_code and section_code.upper() != "ALL" and section_code.upper() != default_sec:
                continue
            ded_amt = _r2(tx["tds_amount"])
            rate_pct = _r2((ded_amt / tx["gross_amount"]) * 100.0) if tx["gross_amount"] > 0 else 0.0
            deduction_items.append(
                {
                    "register_ref_id": None,
                    "source_table": tx["source_table"],
                    "source_txn_ref": tx["txn_ref"],
                    "service_code": tx["service_code"],
                    "vendor_code": tx["vendor_name"],
                    "vendor_name": tx["vendor_name"],
                    "vendor_pan": tx["vendor_pan"] or "NOT_AVAILABLE",
                    "section_code": default_sec,
                    "gross_payment_amount": tx["gross_amount"],
                    "tds_rate_percent": rate_pct,
                    "tds_deducted": ded_amt,
                    "tds_deposited": 0.0,
                    "outstanding_tds": ded_amt,
                    "challan_reference": None,
                    "deduction_date": (tx["txn_date"] or "")[:10],
                    "deposit_date": None,
                    "quarter": tx["quarter"],
                    "financial_year": tx["financial_year"],
                    "quarterly_return_status": "NOT_AVAILABLE",
                    "reconciliation_status": "PENDING",
                }
            )

        # Aggregate Service-wise, Vendor-wise, Section-wise
        by_service: Dict[str, Dict[str, Any]] = {}
        by_vendor: Dict[str, Dict[str, Any]] = {}
        by_section: Dict[str, Dict[str, Any]] = {}
        for item in deduction_items:
            for key, target in (
                (item["service_code"], by_service),
                (item["vendor_name"], by_vendor),
                (item["section_code"], by_section),
            ):
                b = target.setdefault(
                    key,
                    {
                        "key": key,
                        "count": 0,
                        "gross_payment_amount": 0.0,
                        "tds_deducted": 0.0,
                        "tds_deposited": 0.0,
                        "outstanding_tds": 0.0,
                    },
                )
                b["count"] += 1
                b["gross_payment_amount"] = _r2(b["gross_payment_amount"] + item["gross_payment_amount"])
                b["tds_deducted"] = _r2(b["tds_deducted"] + item["tds_deducted"])
                b["tds_deposited"] = _r2(b["tds_deposited"] + item["tds_deposited"])
                b["outstanding_tds"] = _r2(b["outstanding_tds"] + item["outstanding_tds"])

        total_ded = _r2(sum(i["tds_deducted"] for i in deduction_items))
        total_dep_reg = _r2(sum(i["tds_deposited"] for i in deduction_items))
        total_challan_dep = _r2(sum(float(c.total_tds_amount or 0.0) for c in challans))
        effective_dep = max(total_dep_reg, total_challan_dep)
        outstanding_total = _r2(max(0.0, total_ded - effective_dep))

        return {
            "company": comp_meta,
            "financial_year": fy_label,
            "reporting_period": period_label,
            "summary": {
                "total_deductions_count": len(deduction_items),
                "total_gross_payment": _r2(sum(i["gross_payment_amount"] for i in deduction_items)),
                "tds_deducted": total_ded,
                "tds_deposited": effective_dep,
                "outstanding_tds": outstanding_total,
                "challan_count": len(challans),
                "reconciliation_status": (
                    "RECONCILED"
                    if len(deduction_items) > 0 and outstanding_total == 0 and all(c.return_status == "FILED" for c in challans)
                    else ("MISMATCH" if effective_dep > total_ded + 0.01 else "PENDING")
                ),
            },
            "service_wise": list(by_service.values()),
            "vendor_wise": list(by_vendor.values()),
            "section_wise": list(by_section.values()),
            "deduction_register": deduction_items,
            "deposit_register": [
                {
                    "challan_ref_id": c.tds_challan_deposits_ref_id,
                    "challan_no": c.challan_no,
                    "bsr_code": c.bsr_code,
                    "deposit_date": c.deposit_date.isoformat(),
                    "section_code": c.section_code,
                    "financial_year": c.financial_year,
                    "quarter": c.quarter,
                    "total_tds_amount": _r2(c.total_tds_amount),
                    "interest_amount": _r2(c.interest_amount),
                    "penalty_amount": _r2(c.penalty_amount),
                    "return_form": c.return_form,
                    "return_status": c.return_status,
                    "acknowledgement_no": c.acknowledgement_no,
                }
                for c in challans
            ],
        }

    @classmethod
    async def get_other_tax_reports(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        *,
        financial_year: Optional[str] = None,
        tax_category: Optional[str] = None,
    ) -> Dict[str, Any]:
        await cls.ensure_tables(db)
        comp_meta = await cls.resolve_company_meta(db, company_ref_id)
        _, _, fy_label, _ = _parse_period_bounds(financial_year=financial_year)
        stmt = select(OtherTaxObligationModel).where(
            OtherTaxObligationModel.company_ref_id == company_ref_id,
            OtherTaxObligationModel.financial_year == fy_label,
        )
        if tax_category and tax_category.upper() != "ALL":
            stmt = stmt.where(OtherTaxObligationModel.tax_category == tax_category.upper())
        items = (await db.execute(stmt.order_by(OtherTaxObligationModel.tax_period.desc()))).scalars().all()

        serialized = []
        for it in items:
            tax_amt = _r2(it.tax_amount)
            paid_amt = _r2(it.paid_amount)
            bal = _r2(max(0.0, tax_amt - paid_amt))
            st = it.reconciliation_status
            if it.applicability_status == "NOT_APPLICABLE":
                st = "RECONCILED"
            elif paid_amt > tax_amt + 0.01:
                st = "MISMATCH"
            elif bal == 0 and it.filing_status == "FILED" and it.payment_status == "PAID":
                st = "RECONCILED"
            else:
                st = "PENDING"
            serialized.append(
                {
                    "obligation_ref_id": it.other_tax_obligations_ref_id,
                    "tax_category": it.tax_category,
                    "tax_type": it.tax_type,
                    "applicability_status": it.applicability_status,
                    "state_code": it.state_code or comp_meta["state_code"],
                    "financial_year": it.financial_year,
                    "tax_period": it.tax_period,
                    "taxable_base": _r2(it.taxable_base),
                    "tax_rate_percent": float(it.tax_rate_percent or 0.0),
                    "tax_amount": tax_amt,
                    "paid_amount": paid_amt,
                    "outstanding_amount": bal,
                    "challan_reference": it.challan_reference,
                    "payment_status": it.payment_status,
                    "filing_status": it.filing_status,
                    "reconciliation_status": st,
                    "notes": it.notes,
                }
            )

        return {
            "company": comp_meta,
            "financial_year": fy_label,
            "summary": {
                "total_obligations": len(serialized),
                "total_tax_liability": _r2(sum(i["tax_amount"] for i in serialized)),
                "total_tax_paid": _r2(sum(i["paid_amount"] for i in serialized)),
                "outstanding_liability": _r2(sum(i["outstanding_amount"] for i in serialized)),
            },
            "items": serialized,
        }

    @classmethod
    async def get_audit_dashboard(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        *,
        domain: Optional[str] = None,
        financial_year: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        allowed_services: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        extracted = await cls.fetch_all_service_transactions(
            db,
            company_ref_id,
            financial_year=financial_year,
            date_from=date_from,
            date_to=date_to,
            allowed_services=allowed_services,
        )
        rows = extracted["rows"]
        fy_label = extracted["financial_year"]

        # Service-wise comparison
        grouped: Dict[str, List[Dict[str, Any]]] = {}
        for r in rows:
            grouped.setdefault(r["service_code"], []).append(r)

        service_comparison = []
        for svc_info in await cls.discover_services(db, company_ref_id, allowed_services=allowed_services):
            sc = svc_info["service_code"]
            s_rows = grouped.get(sc, [])
            sm = cls._summarize_service_rows(s_rows)
            service_comparison.append(
                {
                    "service_code": sc,
                    "service_name": svc_info["service_name"],
                    "sac_code": svc_info["sac_code"],
                    **sm,
                }
            )

        gst_recon = await cls.get_gst_reconciliation(
            db, company_ref_id, financial_year=fy_label, allowed_services=allowed_services
        )
        tds_rep = await cls.get_tds_reports(db, company_ref_id, financial_year=fy_label)
        other_tax = await cls.get_other_tax_reports(db, company_ref_id, financial_year=fy_label)

        obs_rows = (
            await db.execute(
                select(AuditObservationModel).where(AuditObservationModel.company_ref_id == company_ref_id)
            )
        ).scalars().all()
        recon_items = (
            await db.execute(
                select(AuditReconciliationItemModel).where(AuditReconciliationItemModel.company_ref_id == company_ref_id)
            )
        ).scalars().all()

        all_summary = cls._summarize_service_rows(rows)
        total_eligible_itc = max(all_summary["eligible_itc_from_books"], gst_recon["summary"]["eligible_itc"])
        net_gst_collected = _r2(max(0.0, all_summary["total_gst"] - all_summary["reversed_gst"]))
        net_gst_payable = _r2(max(0.0, net_gst_collected - total_eligible_itc - gst_recon["summary"]["total_tax_paid"]))
        outstanding_total_tax = _r2(
            net_gst_payable
            + tds_rep["summary"]["outstanding_tds"]
            + other_tax["summary"]["outstanding_liability"]
        )

        unreconciled_txns = sum(1 for r in rows if r["reconciliation_status"] != "RECONCILED")
        discrepancy_count = sum(1 for r in rows if r["reconciliation_status"] == "MISMATCH") + sum(
            1 for r in recon_items if r.reconciliation_status == "MISMATCH"
        )
        open_observations = sum(1 for o in obs_rows if o.status in ("OPEN", "IN_REVIEW", "PENDING_APPROVAL"))

        return {
            "company": extracted["company"],
            "domain": domain or "DEFAULT",
            "financial_year": fy_label,
            "reporting_period": extracted["reporting_period"],
            "data_freshness": datetime.now(timezone.utc).isoformat(),
            "kpis": {
                "total_taxable_turnover": all_summary["taxable_value"],
                "total_exempt_turnover": all_summary["exempt_value"],
                "total_gst_collected": net_gst_collected,
                "cgst": all_summary["cgst"],
                "sgst": all_summary["sgst"],
                "igst": all_summary["igst"],
                "cess": all_summary["cess"],
                "total_eligible_itc": _r2(total_eligible_itc),
                "net_gst_payable": net_gst_payable,
                "tds_deducted": tds_rep["summary"]["tds_deducted"],
                "tds_deposited": tds_rep["summary"]["tds_deposited"],
                "tds_outstanding": tds_rep["summary"]["outstanding_tds"],
                "other_tax_liability": other_tax["summary"]["outstanding_liability"],
                "outstanding_tax_liabilities": outstanding_total_tax,
                "unreconciled_transactions": unreconciled_txns,
                "audit_discrepancies": discrepancy_count,
                "open_observations": open_observations,
                "total_transactions": all_summary["total_transactions"],
            },
            "status_indicators": {
                "gst": all_summary["reconciliation_status"],
                "tds": tds_rep["summary"]["reconciliation_status"],
                "other_taxes": "PENDING" if other_tax["summary"]["outstanding_liability"] > 0 or other_tax["summary"]["total_obligations"] == 0 else "RECONCILED",
            },
            "service_wise_comparison": service_comparison,
        }

    @classmethod
    async def get_transaction_traceability(
        cls, db: AsyncSession, company_ref_id: int, service_code: str, txn_ref: str
    ) -> Dict[str, Any]:
        extracted = await cls.fetch_all_service_transactions(
            db, company_ref_id, service_code=service_code, invoice_number=txn_ref
        )
        match = next((r for r in extracted["rows"] if r["txn_ref"] == txn_ref or r["invoice_number"] == txn_ref), None)
        if not match:
            raise HTTPException(status_code=404, detail="Transaction record not found in this company scope.")

        snap = (
            await db.execute(
                select(CommercialTransactionSnapshotModel).where(
                    CommercialTransactionSnapshotModel.txn_reference == match["txn_ref"],
                    CommercialTransactionSnapshotModel.cmp_ref_id == company_ref_id,
                )
            )
        ).scalars().first()
        obs = (
            await db.execute(
                select(AuditObservationModel).where(
                    AuditObservationModel.company_ref_id == company_ref_id,
                    AuditObservationModel.source_txn_ref == match["txn_ref"],
                )
            )
        ).scalars().all()
        filings = (
            await db.execute(
                select(GstReturnFilingModel).where(
                    GstReturnFilingModel.company_ref_id == company_ref_id,
                    GstReturnFilingModel.tax_period == match["tax_period"],
                )
            )
        ).scalars().all()

        return {
            "transaction": match,
            "invoice": {
                "invoice_number": match["invoice_number"],
                "gstin": match["gstin"],
                "place_of_supply": match["place_of_supply"],
                "taxable_value": match["taxable_value"],
                "cgst": match["cgst"],
                "sgst": match["sgst"],
                "igst": match["igst"],
                "total_gst": match["total_gst"],
            },
            "commercial_snapshot": (
                {
                    "vendor_charge": float(snap.vendor_commercial_charge or 0.0),
                    "vendor_gst_internal": float(snap.vendor_gst_internal or 0.0),
                    "company_charge": float(snap.company_commercial_charge or 0.0),
                    "company_gst_internal": float(snap.company_gst_internal or 0.0),
                    "n4y_charge": float(snap.n4y_commercial_charge or 0.0),
                    "n4y_gst_amount": float(snap.n4y_gst_amount or 0.0),
                }
                if snap
                else None
            ),
            "return_filings": [
                {
                    "return_type": f.return_type,
                    "tax_period": f.tax_period,
                    "filing_status": f.filing_status,
                    "reconciliation_status": f.reconciliation_status,
                    "arn_reference": f.arn_reference,
                }
                for f in filings
            ],
            "observations": [
                {
                    "observation_code": o.observation_code,
                    "severity": o.severity,
                    "title": o.title,
                    "status": o.status,
                }
                for o in obs
            ],
        }

    @classmethod
    async def create_observation(
        cls,
        db: AsyncSession,
        *,
        company_ref_id: int,
        tenant_ref_id: int,
        domain_scope: Optional[str],
        actor_user_id: str,
        actor_email: str,
        payload: Dict[str, Any],
    ) -> AuditObservationModel:
        await cls.ensure_tables(db)
        obs = AuditObservationModel(
            observation_code=f"OBS-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}",
            tenant_ref_id=tenant_ref_id,
            company_ref_id=company_ref_id,
            domain_scope=domain_scope,
            severity=str(payload["severity"]).upper(),
            category=str(payload.get("category") or "GENERAL").upper(),
            service_code=payload.get("service_code"),
            source_table=payload.get("source_table"),
            source_txn_ref=payload.get("source_txn_ref"),
            tax_report_ref=payload.get("tax_report_ref"),
            title=payload["title"].strip(),
            finding_details=payload["finding_details"].strip(),
            recommended_action=(payload.get("recommended_action") or "").strip() or None,
            discrepancy_amount=_r2(payload.get("discrepancy_amount", 0.0)),
            status="OPEN",
            created_by_user_id=str(actor_user_id),
            created_by_email=actor_email,
        )
        db.add(obs)
        await db.flush()
        db.add(
            AuditObservationHistoryModel(
                observation_ref_id=obs.audit_observations_ref_id,
                company_ref_id=company_ref_id,
                action="CREATED",
                previous_status=None,
                new_status="OPEN",
                changes_json={"severity": obs.severity, "title": obs.title, "discrepancy_amount": float(obs.discrepancy_amount)},
                actor_user_id=str(actor_user_id),
                actor_email=actor_email,
                comment="Initial audit observation recorded",
            )
        )
        await db.commit()
        await db.refresh(obs)
        return obs

    @classmethod
    async def review_observation(
        cls,
        db: AsyncSession,
        *,
        observation_ref_id: int,
        company_ref_id: int,
        reviewer_user_id: str,
        reviewer_email: str,
        action: str,
        review_notes: str,
    ) -> AuditObservationModel:
        obs = (
            await db.execute(
                select(AuditObservationModel).where(
                    AuditObservationModel.audit_observations_ref_id == observation_ref_id,
                    AuditObservationModel.company_ref_id == company_ref_id,
                )
            )
        ).scalars().first()
        if not obs:
            raise HTTPException(status_code=404, detail="Audit observation not found.")

        action_up = action.strip().upper()
        # Chief Auditor Maker-Checker Control: creator cannot approve/reject/close own finding
        if action_up in ("APPROVE", "RESOLVED", "CLOSED", "REJECT", "REJECTED") and str(obs.created_by_user_id) == str(reviewer_user_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Maker-Checker violation: An auditor cannot approve, reject, or close their own observation.",
            )

        status_map = {
            "SUBMIT_FOR_REVIEW": "PENDING_APPROVAL",
            "IN_REVIEW": "IN_REVIEW",
            "APPROVE": "RESOLVED",
            "RESOLVED": "RESOLVED",
            "CLOSE": "CLOSED",
            "CLOSED": "CLOSED",
            "REJECT": "REJECTED",
            "REJECTED": "REJECTED",
            "REOPEN": "OPEN",
        }
        new_status = status_map.get(action_up, action_up)
        prev_status = obs.status
        obs.status = new_status
        obs.reviewed_by_user_id = str(reviewer_user_id)
        obs.reviewed_by_email = reviewer_email
        obs.reviewed_at = datetime.now(timezone.utc)
        obs.review_notes = review_notes.strip()

        db.add(
            AuditObservationHistoryModel(
                observation_ref_id=obs.audit_observations_ref_id,
                company_ref_id=company_ref_id,
                action=f"STATUS_{action_up}",
                previous_status=prev_status,
                new_status=new_status,
                changes_json={"status": {"from": prev_status, "to": new_status}},
                actor_user_id=str(reviewer_user_id),
                actor_email=reviewer_email,
                comment=review_notes.strip(),
            )
        )
        await db.commit()
        await db.refresh(obs)
        return obs

    @classmethod
    async def save_evidence_file(
        cls,
        db: AsyncSession,
        *,
        company_ref_id: int,
        tenant_ref_id: int,
        filename: str,
        mime_type: str,
        raw_bytes: bytes,
        observation_ref_id: Optional[int],
        source_txn_ref: Optional[str],
        description: Optional[str],
        actor_user_id: str,
        actor_email: str,
    ) -> AuditEvidenceModel:
        await cls.ensure_tables(db)
        ext = Path(filename or "evidence.bin").suffix.lower()
        if ext not in ALLOWED_EVIDENCE_EXTS:
            raise HTTPException(status_code=422, detail=f"Unsupported evidence file type '{ext}'.")
        if len(raw_bytes) == 0 or len(raw_bytes) > MAX_EVIDENCE_BYTES:
            raise HTTPException(status_code=422, detail="Evidence file size must be between 1 byte and 10 MB.")

        if observation_ref_id is not None:
            obs = (
                await db.execute(
                    select(AuditObservationModel).where(
                        AuditObservationModel.audit_observations_ref_id == observation_ref_id,
                        AuditObservationModel.company_ref_id == company_ref_id,
                    )
                )
            ).scalars().first()
            if not obs:
                raise HTTPException(status_code=404, detail="Target observation not found for this company.")

        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        ev_code = f"EVD-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:8].upper()}"
        comp_dir = AUDIT_EVIDENCE_DIR / f"company_{company_ref_id}"
        comp_dir.mkdir(parents=True, exist_ok=True)
        dest_path = comp_dir / f"{ev_code}{ext}"
        dest_path.write_bytes(raw_bytes)

        row = AuditEvidenceModel(
            evidence_code=ev_code,
            tenant_ref_id=tenant_ref_id,
            company_ref_id=company_ref_id,
            observation_ref_id=observation_ref_id,
            source_txn_ref=source_txn_ref,
            file_name=Path(filename).name,
            mime_type=mime_type or "application/octet-stream",
            file_size_bytes=len(raw_bytes),
            storage_path=str(dest_path),
            sha256_hash=sha256,
            description=description,
            uploaded_by_user_id=str(actor_user_id),
            uploaded_by_email=actor_email,
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        return row

    @classmethod
    async def create_snapshot(
        cls,
        db: AsyncSession,
        *,
        company_ref_id: int,
        tenant_ref_id: int,
        domain_scope: Optional[str],
        snapshot_type: str,
        reporting_period: str,
        filters_json: Dict[str, Any],
        metrics_json: Dict[str, Any],
        actor_user_id: str,
        actor_email: str,
    ) -> AuditSnapshotModel:
        await cls.ensure_tables(db)
        safe_filters = json.loads(json.dumps(filters_json or {}, sort_keys=True, default=str))
        safe_metrics = json.loads(json.dumps(metrics_json or {}, sort_keys=True, default=str))
        canonical = json.dumps(safe_metrics, sort_keys=True, default=str).encode("utf-8")
        snap = AuditSnapshotModel(
            snapshot_code=f"SNP-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M')}-{uuid.uuid4().hex[:6].upper()}",
            tenant_ref_id=tenant_ref_id,
            company_ref_id=company_ref_id,
            domain_scope=domain_scope,
            snapshot_type=snapshot_type.upper(),
            reporting_period=reporting_period,
            filters_json=safe_filters,
            metrics_json=safe_metrics,
            data_hash=hashlib.sha256(canonical).hexdigest(),
            created_by_user_id=str(actor_user_id),
            created_by_email=actor_email,
        )
        db.add(snap)
        await db.commit()
        await db.refresh(snap)
        return snap

    @classmethod
    async def log_activity(
        cls,
        db: AsyncSession,
        *,
        company_ref_id: int,
        tenant_ref_id: int = 1,
        domain_scope: Optional[str] = None,
        actor_user_id: str,
        actor_email: str,
        actor_role: str,
        action: str,
        resource_type: str,
        resource_ref: Optional[str] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        try:
            await cls.ensure_tables(db)
            db.add(
                AuditPortalActivityLogModel(
                    tenant_ref_id=tenant_ref_id,
                    company_ref_id=company_ref_id,
                    domain_scope=domain_scope,
                    actor_user_id=str(actor_user_id),
                    actor_email=actor_email,
                    actor_role=actor_role,
                    action=action,
                    resource_type=resource_type,
                    resource_ref=resource_ref,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    details_json=json.loads(json.dumps(details or {}, default=str)),
                )
            )
            await db.commit()
        except Exception:
            await db.rollback()
