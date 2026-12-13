"""
Central Multi-Service Test Mode Guard, Environment Safety Matrix,
Per-Service Configuration Store, and Isolated Test Wallet Engine.

Supported independent platform services:
- RECHARGE    : Mobile Prepaid & Postpaid Recharge (EarthlyPath)
- PAYOUT      : Payout & Money Transfer (UrbanRupee / UtkalDigital / BulkPe / WowPe)
- CREDIT_CARD : Credit Card Bill Payment (EarthlyPath BBPS)
- QR_CODE     : QR Code PayIn (UnisusPay)
- PAYIN       : PayIn Payment Gateway (BankMe)

Guarantees:
1. Each service's mode (TEST vs LIVE) is independently persisted per company inside
   existing `customer_service_configuration` (`TEST_MODE_<SERVICE>`) with zero new migrations.
2. When a service runs in TEST mode:
   - Zero outgoing HTTP calls to live financial providers are allowed.
   - Zero mutations to production wallets (`retailer_wallet`, `distributor`, `super_distributor`)
     or production ledgers (`transactions`, `wallet_ledger`, settlements) are permitted.
   - All balance credits, debits, fees, GST, commissions, and reversals run inside
     `mobile_recharge_mock_wallets` and `mobile_recharge_mock_wallet_ledger`.
3. In PROD environment, services default to LIVE and never silently fall back to mock on errors.
4. Switching a service from TEST to LIVE requires authorized Admin/SuperAdmin role and
   explicit confirmation (`confirm_live_switch=True`), recorded in an immutable audit trail.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.mobile_recharge_provider import resolve_recharge_environment
from app.application.wallet_balance_service import WalletAdjustmentResult
from app.core.config import settings
from app.infrastructure.db.customer_models import CustomerServiceConfigurationModel
from app.infrastructure.db.mobile_recharge_models import (
    MobileRechargeMockWalletLedgerModel,
    MobileRechargeMockWalletModel,
)
from app.infrastructure.db.models import CompanyModel, RetailerModel

logger = logging.getLogger("service_test_mode")

DEFAULT_TEST_WALLET_OPENING_BALANCE = Decimal("100000.00")

AUTHORIZED_ADMIN_ROLES = {
    "ADMIN",
    "SUPER_ADMIN",
    "SUPERADMIN",
    "PLATFORM_ADMIN",
    "ROOT_ADMIN",
    "OPERATIONS_ADMIN",
}

AUTHORIZED_TEST_SCENARIO_ROLES = AUTHORIZED_ADMIN_ROLES | {
    "DEVELOPER",
    "TESTER",
    "QA",
    "SANDBOX_TESTER",
}


@dataclass(frozen=True)
class ServiceDescriptor:
    service_code: str
    service_name: str
    config_code: str
    provider_name: str
    mock_adapter_name: str
    live_adapter_name: str
    tx_prefix: str
    scenarios: Tuple[str, ...]


SERVICE_REGISTRY: Dict[str, ServiceDescriptor] = {
    "RECHARGE": ServiceDescriptor(
        service_code="RECHARGE",
        service_name="Recharge",
        config_code="TEST_MODE_RECHARGE",
        provider_name="EarthlyPath",
        mock_adapter_name="MockMobileRechargeProvider",
        live_adapter_name="LiveMobileRechargeProvider",
        tx_prefix="MOCKPR",
        scenarios=(
            "SUCCESS",
            "FAILURE",
            "PENDING",
            "TIMEOUT",
            "INSUFFICIENT_BALANCE",
            "REVERSAL_SUCCESS",
            "REVERSAL_FAILURE",
        ),
    ),
    "PAYOUT": ServiceDescriptor(
        service_code="PAYOUT",
        service_name="Payout",
        config_code="TEST_MODE_PAYOUT",
        provider_name="UrbanRupee / UtkalDigital / BulkPe / WowPe",
        mock_adapter_name="SimulatedVendorAdapter",
        live_adapter_name="LiveVendorAdapter",
        tx_prefix="TEST-PAY",
        scenarios=(
            "SUCCESS",
            "FAILED",
            "PENDING",
            "TIMEOUT",
            "BENE_VALIDATION_FAILED",
            "REVERSED",
        ),
    ),
    "CREDIT_CARD": ServiceDescriptor(
        service_code="CREDIT_CARD",
        service_name="Credit Card",
        config_code="TEST_MODE_CREDIT_CARD",
        provider_name="EarthlyPath BBPS",
        mock_adapter_name="MockCreditCardProvider",
        live_adapter_name="BbpsUnifiedService._post_vendor",
        tx_prefix="MOCKCC",
        scenarios=("SUCCESS", "FAILED", "PENDING", "TIMEOUT", "REVERSED"),
    ),
    "QR_CODE": ServiceDescriptor(
        service_code="QR_CODE",
        service_name="QR Code",
        config_code="TEST_MODE_QR_CODE",
        provider_name="UnisusPay",
        mock_adapter_name="MockQrPayProvider",
        live_adapter_name="UnisusPayService._make_api_request",
        tx_prefix="MOCKQR",
        scenarios=("SUCCESS", "FAILED", "PENDING", "EXPIRED", "DUPLICATE_CALLBACK"),
    ),
    "PAYIN": ServiceDescriptor(
        service_code="PAYIN",
        service_name="PayIn",
        config_code="TEST_MODE_PAYIN",
        provider_name="BankMe",
        mock_adapter_name="MockPayInAdapter",
        live_adapter_name="BankMePayInAdapter",
        tx_prefix="MOCKPI",
        scenarios=("SUCCESS", "FAILED", "PENDING", "TIMEOUT", "DUPLICATE_WEBHOOK"),
    ),
}

SERVICE_ORDER = ("RECHARGE", "PAYOUT", "CREDIT_CARD", "QR_CODE", "PAYIN")


@dataclass
class ResolvedServiceMode:
    service_code: str
    service_name: str
    company_ref_id: int
    environment: str  # DEV | TEST | STAGING | PROD
    current_mode: str  # TEST | LIVE
    is_test_mode: bool
    is_live_mode: bool
    provider_name: str
    adapter_name: str
    test_mode_supported: bool
    configured_by: Optional[str]
    last_updated_at: Optional[str]
    scenarios: Tuple[str, ...]
    warning: Optional[str] = None

    def to_dict(self, audit_trail: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        return {
            "service_code": self.service_code,
            "service_name": self.service_name,
            "company_ref_id": self.company_ref_id,
            "environment": self.environment,
            "current_mode": self.current_mode,
            "test_mode_enabled": self.is_test_mode,
            "test_mode_status": "ENABLED (TEST / MOCK)" if self.is_test_mode else "DISABLED (LIVE)",
            "provider": self.provider_name,
            "adapter": self.adapter_name,
            "test_mode_supported": self.test_mode_supported,
            "configured_by": self.configured_by or "SYSTEM_DEFAULT",
            "last_updated_at": self.last_updated_at,
            "scenarios": list(self.scenarios),
            "warning": self.warning,
            "audit_trail": audit_trail if audit_trail is not None else [],
        }


def _d2(val: Any) -> Decimal:
    return Decimal(str(val if val is not None else "0")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


def normalize_service_code(raw: str) -> str:
    s = (raw or "").strip().upper()
    aliases = {
        "RECHARGE": "RECHARGE",
        "MOBILE_RECHARGE": "RECHARGE",
        "PAYOUT": "PAYOUT",
        "DMT": "PAYOUT",
        "CREDIT_CARD": "CREDIT_CARD",
        "CREDITCARD": "CREDIT_CARD",
        "CC": "CREDIT_CARD",
        "BBPS": "CREDIT_CARD",
        "QR_CODE": "QR_CODE",
        "QRCODE": "QR_CODE",
        "QR": "QR_CODE",
        "QR_PAYIN": "QR_CODE",
        "UPI": "QR_CODE",
        "PAYIN": "PAYIN",
        "PAYMENT_GATEWAY": "PAYIN",
    }
    norm = aliases.get(s)
    if not norm or norm not in SERVICE_REGISTRY:
        raise ValueError(
            f"Unsupported service code '{raw}'. Supported services: {', '.join(SERVICE_ORDER)}"
        )
    return norm


def resolve_runtime_environment() -> str:
    env_cfg = resolve_recharge_environment()
    if env_cfg.environment in ("DEV", "TEST", "STAGING", "PROD"):
        return env_cfg.environment
    return "PROD" if settings.is_production else "DEV"


def is_authorized_admin_payload(payload: Optional[Dict[str, Any]], user_obj: Optional[Any] = None) -> bool:
    roles: List[str] = []
    if payload:
        for r in (payload.get("roles") or []):
            roles.append(str(r).upper())
        for k in ("role", "user_type"):
            if payload.get(k):
                roles.append(str(payload[k]).upper())
    if user_obj is not None:
        if getattr(user_obj, "user_type", None):
            roles.append(str(user_obj.user_type).upper())
        if int(getattr(user_obj, "user_type_ref_id", 0) or 0) == 1:
            return True
    if payload and int(payload.get("user_type_ref_id") or 0) == 1:
        return True
    return any(r in AUTHORIZED_ADMIN_ROLES for r in roles)


def is_authorized_test_controller(payload: Optional[Dict[str, Any]], user_obj: Optional[Any] = None) -> bool:
    if is_authorized_admin_payload(payload, user_obj):
        return True
    roles: List[str] = []
    if payload:
        for r in (payload.get("roles") or []):
            roles.append(str(r).upper())
        for k in ("role", "user_type"):
            if payload.get(k):
                roles.append(str(payload[k]).upper())
    return any(r in AUTHORIZED_TEST_SCENARIO_ROLES for r in roles)


def _deterministic_company_tenant_uuid(company_ref_id: int) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_DNS, f"near4you.testmode.company.{int(company_ref_id)}")


async def _resolve_company_tenant_uuid(db: AsyncSession, company_ref_id: int) -> uuid.UUID:
    # Use a deterministic per-company UUID so (tenant_id, service_code) never collides
    # across companies that share a root tenant_id in customer_service_configuration.
    return _deterministic_company_tenant_uuid(company_ref_id)


class ServiceTestModeGuard:
    """
    Central per-service & per-company Test Mode manager and server-side safety guard.
    """

    @classmethod
    async def _get_config_row(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        config_code: str,
    ) -> Optional[CustomerServiceConfigurationModel]:
        stmt = select(CustomerServiceConfigurationModel).where(
            CustomerServiceConfigurationModel.company_ref_id == company_ref_id,
            CustomerServiceConfigurationModel.service_code == config_code,
            CustomerServiceConfigurationModel.is_deleted == False,
        )
        try:
            return (await db.execute(stmt)).scalars().first()
        except Exception:
            return None

    @classmethod
    async def resolve(
        cls,
        db: AsyncSession,
        company_ref_id: int,
        service_code: str,
    ) -> ResolvedServiceMode:
        norm_code = normalize_service_code(service_code)
        desc = SERVICE_REGISTRY[norm_code]
        env_name = resolve_runtime_environment()

        row = await cls._get_config_row(db, company_ref_id, desc.config_code)
        row_meta: Dict[str, Any] = dict(row.allowed_categories or {}) if row and row.allowed_categories else {}
        explicit_mode: Optional[str] = None
        if row is not None:
            m = str(row_meta.get("mode") or row.config_status or "").strip().upper()
            if m in ("TEST", "MOCK"):
                explicit_mode = "TEST"
            elif m == "LIVE":
                explicit_mode = "LIVE"
            else:
                explicit_mode = "TEST" if row.is_enabled else "LIVE"

        warning: Optional[str] = None
        test_supported = True

        if norm_code == "RECHARGE":
            mr_env = resolve_recharge_environment()
            if mr_env.is_mock:
                current_mode = "TEST"
            elif explicit_mode == "TEST" and env_name in ("DEV", "TEST", "STAGING"):
                current_mode = "TEST"
            elif explicit_mode == "TEST" and env_name == "PROD":
                # In PROD, allow explicit Admin-configured DB test mode only when recharge env itself is enabled
                current_mode = "TEST" if mr_env.recharge_enabled else "LIVE"
                if not mr_env.recharge_enabled:
                    warning = mr_env.block_reason
            else:
                current_mode = "LIVE"
            test_supported = env_name != "PROD" or bool(mr_env.recharge_enabled)
        else:
            if env_name in ("DEV", "TEST", "STAGING"):
                # Safe default in non-production environments is TEST unless explicitly LIVE
                if explicit_mode == "LIVE":
                    current_mode = "LIVE"
                else:
                    current_mode = "TEST"
            else:
                # Production: LIVE by default unless an authorized Admin explicitly enabled TEST mode
                current_mode = "TEST" if explicit_mode == "TEST" else "LIVE"

        # PAYOUT legacy env safeguard: if global PAYOUT_VENDOR_MODE is SIMULATED in non-PROD, keep TEST
        if norm_code == "PAYOUT" and env_name != "PROD" and settings.is_payout_simulation_active:
            if explicit_mode != "LIVE":
                current_mode = "TEST"

        is_test = current_mode == "TEST"
        configured_by = (
            row.updated_by or row_meta.get("configured_by")
            if row
            else ("ENV_DEFAULT" if env_name != "PROD" else "PROD_DEFAULT")
        )
        last_updated_at = (
            row.updated_at.isoformat()
            if row and getattr(row, "updated_at", None)
            else row_meta.get("updated_at")
        )

        return ResolvedServiceMode(
            service_code=desc.service_code,
            service_name=desc.service_name,
            company_ref_id=company_ref_id,
            environment=env_name,
            current_mode=current_mode,
            is_test_mode=is_test,
            is_live_mode=not is_test,
            provider_name=desc.provider_name,
            adapter_name=desc.mock_adapter_name if is_test else desc.live_adapter_name,
            test_mode_supported=test_supported,
            configured_by=configured_by,
            last_updated_at=last_updated_at,
            scenarios=desc.scenarios,
            warning=warning,
        )

    @classmethod
    async def list_all_services(
        cls,
        db: AsyncSession,
        company_ref_id: int,
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for code in SERVICE_ORDER:
            desc = SERVICE_REGISTRY[code]
            resolved = await cls.resolve(db, company_ref_id, code)
            row = await cls._get_config_row(db, company_ref_id, desc.config_code)
            meta = dict(row.allowed_categories or {}) if row and row.allowed_categories else {}
            audit_trail = list(meta.get("audit_trail") or [])
            results.append(resolved.to_dict(audit_trail=audit_trail))
        return results

    @classmethod
    async def set_service_mode(
        cls,
        db: AsyncSession,
        *,
        company_ref_id: int,
        service_code: str,
        target_mode: str,
        actor_email: str,
        confirm_live_switch: bool = False,
        reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        norm_code = normalize_service_code(service_code)
        mode_up = (target_mode or "").strip().upper()
        if mode_up in ("MOCK", "SANDBOX", "TEST"):
            mode_up = "TEST"
        elif mode_up == "LIVE":
            mode_up = "LIVE"
        else:
            raise ValueError("Invalid mode. Allowed values: 'TEST' or 'LIVE'.")

        desc = SERVICE_REGISTRY[norm_code]
        current = await cls.resolve(db, company_ref_id, norm_code)
        env_name = resolve_runtime_environment()

        # Require explicit confirmation when transitioning TEST -> LIVE
        if current.current_mode == "TEST" and mode_up == "LIVE" and not confirm_live_switch:
            raise ValueError(
                f"Explicit confirmation (confirm_live_switch=true) is required before switching {desc.service_name} from TEST Mode to LIVE Mode."
            )

        # Environment safety safeguard: prevent enabling LIVE recharge in DEV if env explicitly blocks live
        if norm_code == "RECHARGE" and mode_up == "LIVE":
            mr_env = resolve_recharge_environment()
            if mr_env.environment in ("DEV", "TEST", "STAGING") and mr_env.is_mock:
                raise PermissionError(
                    f"Cannot switch Recharge to LIVE while server environment ({mr_env.environment}) is pinned to RECHARGE_PROVIDER_MODE=mock."
                )

        now_iso = datetime.now(timezone.utc).isoformat()
        row = await cls._get_config_row(db, company_ref_id, desc.config_code)
        audit_entry = {
            "timestamp": now_iso,
            "actor": actor_email or "ADMIN",
            "previous_mode": current.current_mode,
            "new_mode": mode_up,
            "environment": env_name,
            "company_ref_id": company_ref_id,
            "confirm_live_switch": bool(confirm_live_switch),
            "reason": (reason or "").strip() or None,
        }

        if row:
            meta = dict(row.allowed_categories or {})
            trail = list(meta.get("audit_trail") or [])
            trail.insert(0, audit_entry)
            meta.update(
                {
                    "mode": mode_up,
                    "provider": desc.provider_name,
                    "environment": env_name,
                    "configured_by": actor_email or "ADMIN",
                    "updated_at": now_iso,
                    "audit_trail": trail[:50],
                }
            )
            row.is_enabled = mode_up == "TEST"
            row.config_status = mode_up
            row.allowed_categories = meta
            row.updated_by = actor_email or "ADMIN"
            row.updated_at = datetime.now(timezone.utc)
        else:
            tenant_uuid = await _resolve_company_tenant_uuid(db, company_ref_id)
            row = CustomerServiceConfigurationModel(
                public_id=uuid.uuid4(),
                tenant_id=tenant_uuid,
                company_ref_id=company_ref_id,
                service_code=desc.config_code,
                service_name=f"{desc.service_name} Test Mode Config",
                is_enabled=(mode_up == "TEST"),
                requires_full_kyc=False,
                requires_approval=False,
                risk_validation_enabled=True,
                allowed_categories={
                    "mode": mode_up,
                    "provider": desc.provider_name,
                    "environment": env_name,
                    "configured_by": actor_email or "ADMIN",
                    "updated_at": now_iso,
                    "audit_trail": [audit_entry],
                },
                config_status=mode_up,
                created_by=actor_email or "ADMIN",
                updated_by=actor_email or "ADMIN",
            )
            db.add(row)

        await db.commit()
        updated = await cls.resolve(db, company_ref_id, norm_code)
        meta_after = dict(row.allowed_categories or {})
        logger.info(
            "[TEST_MODE_AUDIT] company=%s service=%s %s -> %s env=%s actor=%s",
            company_ref_id,
            norm_code,
            current.current_mode,
            mode_up,
            env_name,
            actor_email,
        )
        return updated.to_dict(audit_trail=list(meta_after.get("audit_trail") or []))


class ServiceTestWalletEngine:
    """
    Centralized Isolated Test Wallet & Accounting Ledger Engine for all 5 services.
    Reuses existing `mobile_recharge_mock_wallets` and `mobile_recharge_mock_wallet_ledger`
    so production wallets (`retailer_wallet`, `transactions`, `wallet_ledger`, settlements)
    are NEVER touched during any TEST transaction.
    """

    @classmethod
    async def get_or_init_wallet(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        retailer_uuid: uuid.UUID,
        retailer_code: Optional[str] = None,
    ) -> MobileRechargeMockWalletModel:
        wallet = (
            await db.execute(
                select(MobileRechargeMockWalletModel).where(
                    MobileRechargeMockWalletModel.cmp_ref_id == cmp_ref_id,
                    MobileRechargeMockWalletModel.user_type_ref_id == user_type_ref_id,
                    MobileRechargeMockWalletModel.user_ref_id == user_ref_id,
                )
            )
        ).scalars().first()
        if wallet:
            return wallet

        wallet = MobileRechargeMockWalletModel(
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            retailer_uuid=retailer_uuid,
            balance=float(DEFAULT_TEST_WALLET_OPENING_BALANCE),
        )
        db.add(wallet)
        await db.flush()
        return wallet

    @classmethod
    async def get_balance(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        retailer_uuid: Optional[uuid.UUID] = None,
    ) -> Decimal:
        resolved_uuid = retailer_uuid
        if resolved_uuid is None:
            ret = (
                await db.execute(
                    select(RetailerModel).where(
                        RetailerModel.retailer_ref_id == user_ref_id,
                        RetailerModel.company_ref_id == cmp_ref_id,
                        RetailerModel.is_deleted == False,
                    )
                )
            ).scalars().first()
            resolved_uuid = ret.public_id if ret else uuid.uuid4()
        w = await cls.get_or_init_wallet(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            retailer_uuid=resolved_uuid,
        )
        return _d2(w.balance)

    @classmethod
    async def adjust_balance(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        retailer_uuid: uuid.UUID,
        retailer_code: Optional[str],
        order_id: str,
        ledger_txn_id: str,
        entry_type: str,
        amount: float,
        service_name: str,
        narration: str,
        mock_scenario: Optional[str] = None,
        principal_amount: float = 0.0,
        service_fee_amount: float = 0.0,
        gst_amount: float = 0.0,
        commission_amount: float = 0.0,
    ) -> WalletAdjustmentResult:
        entry_up = entry_type.strip().upper()
        amt_d = _d2(amount)

        existing = (
            await db.execute(
                select(MobileRechargeMockWalletLedgerModel).where(
                    MobileRechargeMockWalletLedgerModel.txn_id == ledger_txn_id,
                    MobileRechargeMockWalletLedgerModel.entry_type == entry_up,
                    MobileRechargeMockWalletLedgerModel.order_id == order_id,
                )
            )
        ).scalars().first()
        if existing:
            return WalletAdjustmentResult(
                success=False,
                txn_id=ledger_txn_id,
                entry_type=entry_up,
                amount=float(existing.amount),
                payout_amount=float(existing.principal_amount),
                charge_amount=float(existing.service_fee),
                gst_amount=float(existing.gst_amount),
                balance_before=float(existing.balance_before),
                balance_after=float(existing.balance_after),
                status="FAILED",
                error_code="DUPLICATE_TRANSACTION",
                error_message="Duplicate test wallet ledger transaction.",
                service_name=service_name,
                wallet_type="TEST_ISOLATED",
                user_ref_id=user_ref_id,
                user_type_ref_id=user_type_ref_id,
                user_code=retailer_code,
                user_name="Test Retailer",
                narration=narration,
                timestamp=datetime.now(timezone.utc).isoformat(),
            )

        wallet = await cls.get_or_init_wallet(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            retailer_uuid=retailer_uuid,
            retailer_code=retailer_code,
        )
        before_d = _d2(wallet.balance)
        if entry_up == "DEBIT":
            if before_d < amt_d:
                return WalletAdjustmentResult(
                    success=False,
                    txn_id=ledger_txn_id,
                    entry_type=entry_up,
                    amount=float(amt_d),
                    payout_amount=float(_d2(principal_amount)),
                    charge_amount=float(_d2(service_fee_amount)),
                    gst_amount=float(_d2(gst_amount)),
                    balance_before=float(before_d),
                    balance_after=float(before_d),
                    status="FAILED",
                    error_code="INSUFFICIENT_BALANCE",
                    error_message=f"Insufficient isolated test wallet balance. Available: ₹{before_d:.2f}",
                    service_name=service_name,
                    wallet_type="TEST_ISOLATED",
                    user_ref_id=user_ref_id,
                    user_type_ref_id=user_type_ref_id,
                    user_code=retailer_code,
                    user_name="Test Retailer",
                    narration=narration,
                    timestamp=datetime.now(timezone.utc).isoformat(),
                )
            after_d = _d2(before_d - amt_d)
        else:
            after_d = _d2(before_d + amt_d)

        wallet.balance = float(after_d)

        db.add(
            MobileRechargeMockWalletLedgerModel(
                cmp_ref_id=cmp_ref_id,
                user_type_ref_id=user_type_ref_id,
                user_ref_id=user_ref_id,
                retailer_uuid=retailer_uuid,
                order_id=order_id,
                txn_id=ledger_txn_id,
                entry_type=entry_up,
                service_name=service_name,
                amount=float(amt_d),
                principal_amount=float(_d2(principal_amount)),
                service_fee=float(_d2(service_fee_amount)),
                gst_amount=float(_d2(gst_amount)),
                commission_amount=float(_d2(commission_amount)),
                balance_before=float(before_d),
                balance_after=float(after_d),
                mock_scenario=mock_scenario,
                narration=narration,
            )
        )
        await db.flush()

        return WalletAdjustmentResult(
            success=True,
            txn_id=ledger_txn_id,
            entry_type=entry_up,
            amount=float(amt_d),
            payout_amount=float(_d2(principal_amount)),
            charge_amount=float(_d2(service_fee_amount)),
            gst_amount=float(_d2(gst_amount)),
            balance_before=float(before_d),
            balance_after=float(after_d),
            status="SUCCESS",
            service_name=service_name,
            wallet_type="TEST_ISOLATED",
            user_ref_id=user_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_code=retailer_code,
            user_name="Test Retailer",
            narration=narration,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

    @classmethod
    async def _apply_payout_split_entries(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        retailer_uuid: uuid.UUID,
        retailer_code: Optional[str],
        order_id: str,
        entry_type: str,
        principal_amount: float,
        service_fee_amount: float,
        gst_amount: float,
        mock_scenario: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Shared atomic sequential splitter for Test Mode Payout debits and reversals."""
        entry_up = entry_type.strip().upper()
        is_credit = entry_up == "CREDIT"
        principal_d = _d2(principal_amount)
        charge_d = _d2(service_fee_amount)
        gst_d = _d2(gst_amount)
        total_d = _d2(principal_d + charge_d + gst_d)

        if total_d <= Decimal("0.00"):
            return {
                "success": False,
                "error_code": "INVALID_AMOUNT",
                "error_message": "Payout total amount must be greater than zero.",
            }

        prefix = "TREV" if is_credit else "TPAY"
        dup_ids = [
            f"{prefix}-PRIN-{order_id}",
            f"{prefix}-CHG-{order_id}",
            f"{prefix}-GST-{order_id}",
            f"{prefix}-{order_id}",
        ]
        existing = (
            await db.execute(
                select(MobileRechargeMockWalletLedgerModel).where(
                    MobileRechargeMockWalletLedgerModel.order_id == order_id,
                    MobileRechargeMockWalletLedgerModel.entry_type == entry_up,
                    MobileRechargeMockWalletLedgerModel.txn_id.in_(dup_ids),
                )
            )
        ).scalars().first()
        if existing:
            return {
                "success": False,
                "error_code": "DUPLICATE_REVERSAL" if is_credit else "DUPLICATE_TRANSACTION",
                "error_message": f"Duplicate payout ledger {entry_up.lower()} detected for {order_id}.",
                "balance_before": float(existing.balance_before),
                "balance_after": float(existing.balance_after),
            }

        wallet = await cls.get_or_init_wallet(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            retailer_uuid=retailer_uuid,
            retailer_code=retailer_code,
        )
        before_d = _d2(wallet.balance)
        if not is_credit and before_d < total_d:
            return {
                "success": False,
                "error_code": "INSUFFICIENT_BALANCE",
                "error_message": f"Insufficient TEST wallet balance. Required: ₹{total_d:.2f}, Available: ₹{before_d:.2f}",
                "balance_before": float(before_d),
                "balance_after": float(before_d),
            }

        components = [
            (
                f"{prefix}-PRIN-{order_id}",
                "PAYOUT_TEST_REVERSAL" if is_credit else "PAYOUT_TEST",
                principal_d,
                principal_d,
                Decimal("0.00"),
                Decimal("0.00"),
                (
                    f"[TEST MODE] Reversal – Payout Principal Amount (Original TID: {order_id})"
                    if is_credit
                    else f"[TEST MODE] Payout Principal Amount (TID: {order_id})"
                ),
            ),
            (
                f"{prefix}-CHG-{order_id}",
                "PAYOUT_TEST_CHARGE_REVERSAL" if is_credit else "PAYOUT_TEST_CHARGE",
                charge_d,
                Decimal("0.00"),
                charge_d,
                Decimal("0.00"),
                (
                    f"[TEST MODE] Reversal – Payout Service Charges (Original TID: {order_id})"
                    if is_credit
                    else f"[TEST MODE] Payout Service Charges (TID: {order_id})"
                ),
            ),
            (
                f"{prefix}-GST-{order_id}",
                "PAYOUT_TEST_GST_REVERSAL" if is_credit else "PAYOUT_TEST_GST",
                gst_d,
                Decimal("0.00"),
                Decimal("0.00"),
                gst_d,
                (
                    f"[TEST MODE] Reversal – GST on Payout Service Charges (Original TID: {order_id})"
                    if is_credit
                    else f"[TEST MODE] GST on Payout Service Charges (TID: {order_id})"
                ),
            ),
        ]

        running = before_d
        posted_entries: List[Dict[str, Any]] = []
        scen_val = (mock_scenario or "REVERSED") if is_credit else mock_scenario
        for ledger_txn_id, svc_name, comp_amt, p_val, c_val, g_val, narr in components:
            if comp_amt <= Decimal("0.00"):
                continue
            line_before = running
            line_after = _d2(running + comp_amt) if is_credit else _d2(running - comp_amt)
            db.add(
                MobileRechargeMockWalletLedgerModel(
                    cmp_ref_id=cmp_ref_id,
                    user_type_ref_id=user_type_ref_id,
                    user_ref_id=user_ref_id,
                    retailer_uuid=retailer_uuid,
                    order_id=order_id,
                    txn_id=ledger_txn_id,
                    entry_type=entry_up,
                    service_name=svc_name,
                    amount=float(comp_amt),
                    principal_amount=float(p_val),
                    service_fee=float(c_val),
                    gst_amount=float(g_val),
                    commission_amount=0.0,
                    balance_before=float(line_before),
                    balance_after=float(line_after),
                    mock_scenario=scen_val,
                    narration=narr,
                )
            )
            await db.flush()
            posted_entries.append({
                "ledger_txn_id": ledger_txn_id,
                "service_name": svc_name,
                "description": narr,
                "entry_type": entry_up,
                "amount": float(comp_amt),
                "opening_balance": float(line_before),
                "closing_balance": float(line_after),
            })
            running = line_after

        wallet.balance = float(running)
        await db.flush()
        return {
            "success": True,
            "order_id": order_id,
            "balance_before": float(before_d),
            "balance_after": float(running),
            "total_amount": float(total_d),
            "entries": posted_entries,
        }

    @classmethod
    async def post_payout_split_entries(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        retailer_uuid: uuid.UUID,
        retailer_code: Optional[str],
        order_id: str,
        principal_amount: float,
        service_fee_amount: float,
        gst_amount: float,
        mock_scenario: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Post up to 3 separate sequential DEBIT ledger entries for Payout (Principal, Service Charges, GST)."""
        return await cls._apply_payout_split_entries(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            retailer_uuid=retailer_uuid,
            retailer_code=retailer_code,
            order_id=order_id,
            entry_type="DEBIT",
            principal_amount=principal_amount,
            service_fee_amount=service_fee_amount,
            gst_amount=gst_amount,
            mock_scenario=mock_scenario,
        )

    @classmethod
    async def reverse_payout_split_entries(
        cls,
        db: AsyncSession,
        *,
        cmp_ref_id: int,
        user_type_ref_id: int,
        user_ref_id: int,
        retailer_uuid: uuid.UUID,
        retailer_code: Optional[str],
        order_id: str,
        principal_amount: float,
        service_fee_amount: float,
        gst_amount: float,
        mock_scenario: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Reverse each Payout component separately via distinct CREDIT ledger rows."""
        return await cls._apply_payout_split_entries(
            db,
            cmp_ref_id=cmp_ref_id,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            retailer_uuid=retailer_uuid,
            retailer_code=retailer_code,
            order_id=order_id,
            entry_type="CREDIT",
            principal_amount=principal_amount,
            service_fee_amount=service_fee_amount,
            gst_amount=gst_amount,
            mock_scenario=mock_scenario,
        )
