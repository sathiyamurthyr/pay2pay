"""
Environment-Based Provider Architecture for Mobile Prepaid & Postpaid Recharge.

Implements:
1. Backend Environment Configuration & Safety Guard (DEV / TEST / STAGING / PROD)
2. Provider Mode Resolver (`MOCK` vs `LIVE` vs `BLOCKED`)
3. MockMobileRechargeProvider (zero vendor API calls, zero vendor credentials, deterministic scenarios)
4. LiveMobileRechargeProvider (delegates exclusively to EarthlyPathRechargeClient)
"""

from __future__ import annotations

import logging
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.application.earthlypath_recharge_client import (
    EarthlyPathCredentials,
    EarthlyPathNormalizedStatus,
    EarthlyPathRechargeClient,
    classify_earthlypath_response,
)
from app.core.config import settings

logger = logging.getLogger("mobile_recharge_provider")

# Normalized environment aliases
_ENV_MAP: Dict[str, str] = {
    "dev": "DEV",
    "development": "DEV",
    "local": "DEV",
    "test": "TEST",
    "testing": "TEST",
    "stage": "STAGING",
    "staging": "STAGING",
    "uat": "STAGING",
    "prod": "PROD",
    "production": "PROD",
    "live": "PROD",
}

MOCK_SCENARIO_DEFINITIONS: List[Dict[str, str]] = [
    {
        "code": "SUCCESS",
        "label": "Success",
        "description": "Simulate successful prepaid recharge or postpaid bill payment.",
    },
    {
        "code": "FAILURE",
        "label": "Failure",
        "description": "Simulate provider decline and automatic wallet reversal.",
    },
    {
        "code": "PENDING",
        "label": "Pending",
        "description": "Simulate pending operator confirmation (wallet stays debited until status sync).",
    },
    {
        "code": "TIMEOUT",
        "label": "Timeout",
        "description": "Simulate provider read timeout (marked PENDING for reconciliation).",
    },
    {
        "code": "INSUFFICIENT_BALANCE",
        "label": "Insufficient Balance",
        "description": "Simulate vendor insufficient float error with customer-safe mapping & reversal.",
    },
    {
        "code": "REVERSAL_SUCCESS",
        "label": "Reversal Success",
        "description": "Simulate provider failure followed by confirmed wallet credit reversal.",
    },
    {
        "code": "REVERSAL_FAILURE",
        "label": "Reversal Failure",
        "description": "Simulate provider failure where wallet reversal fails (REVERSAL_PENDING).",
    },
]

VALID_MOCK_SCENARIOS = {item["code"] for item in MOCK_SCENARIO_DEFINITIONS}

_SCENARIO_ALIASES: Dict[str, str] = {
    "FAILED": "FAILURE",
    "FAIL": "FAILURE",
    "ERROR": "FAILURE",
    "INSUFFICIENT_VENDOR_BALANCE": "INSUFFICIENT_BALANCE",
    "VENDOR_TIMEOUT": "TIMEOUT",
    "PROVIDER_TIMEOUT": "TIMEOUT",
}


def normalize_mock_scenario(raw_scenario: Optional[str]) -> Optional[str]:
    """Normalizes and validates a requested mock testing scenario."""
    if raw_scenario is None:
        return None
    cleaned = str(raw_scenario).strip().upper().replace("-", "_").replace(" ", "_")
    if not cleaned:
        return None
    cleaned = _SCENARIO_ALIASES.get(cleaned, cleaned)
    if cleaned not in VALID_MOCK_SCENARIOS:
        raise ValueError(
            f"Unsupported mock scenario '{raw_scenario}'. "
            f"Allowed scenarios: {', '.join(sorted(VALID_MOCK_SCENARIOS))}."
        )
    return cleaned


@dataclass(frozen=True)
class RechargeEnvironmentConfig:
    """Resolved backend environment and recharge provider execution guard state."""

    app_env_raw: str
    environment: str  # DEV | TEST | STAGING | PROD | INVALID
    provider_mode_raw: str
    execution_mode: str  # MOCK | LIVE | BLOCKED
    recharge_enabled: bool
    is_mock: bool
    is_live: bool
    warning_message: Optional[str] = None
    block_reason: Optional[str] = None

    def to_admin_dict(self) -> Dict[str, Any]:
        """Non-secret status summary for admin diagnostics."""
        return {
            "environment": self.environment,
            "execution_mode": self.execution_mode,
            "recharge_enabled": self.recharge_enabled,
            "is_mock": self.is_mock,
            "is_live": self.is_live,
            "warning_message": self.warning_message,
            "block_reason": self.block_reason,
        }


def resolve_recharge_environment() -> RechargeEnvironmentConfig:
    """
    Resolves and validates APP_ENV / ENVIRONMENT and RECHARGE_PROVIDER_MODE.

    Guard matrix:
    - DEV / TEST / STAGING + missing/invalid/mock -> MOCK (simulated, zero vendor calls)
    - DEV / TEST / STAGING + live                 -> BLOCKED (prevent accidental live calls)
    - PROD + live                                 -> LIVE (actual vendor API)
    - PROD + mock / missing / invalid             -> BLOCKED (disable recharge with explicit warning)
    """
    raw_env_val = (
        os.getenv("APP_ENV")
        or os.getenv("ENVIRONMENT")
        or settings.APP_ENV
        or settings.ENVIRONMENT
        or ""
    ).strip()
    env_norm = _ENV_MAP.get(raw_env_val.lower(), "INVALID")

    env_mode_override = os.getenv("RECHARGE_PROVIDER_MODE")
    if env_mode_override is not None:
        raw_mode_val = env_mode_override.strip()
    elif settings.RECHARGE_PROVIDER_MODE is not None:
        raw_mode_val = str(settings.RECHARGE_PROVIDER_MODE).strip()
    else:
        raw_mode_val = ""

    mode_lower = raw_mode_val.lower()

    if env_norm == "INVALID":
        reason = (
            f"Invalid application environment '{raw_env_val or 'UNSET'}'. "
            "Mobile recharge operations are blocked until APP_ENV is validly configured."
        )
        return RechargeEnvironmentConfig(
            app_env_raw=raw_env_val,
            environment="INVALID",
            provider_mode_raw=raw_mode_val,
            execution_mode="BLOCKED",
            recharge_enabled=False,
            is_mock=False,
            is_live=False,
            warning_message=reason,
            block_reason=reason,
        )

    if env_norm == "PROD":
        if mode_lower == "live":
            return RechargeEnvironmentConfig(
                app_env_raw=raw_env_val,
                environment="PROD",
                provider_mode_raw=raw_mode_val,
                execution_mode="LIVE",
                recharge_enabled=True,
                is_mock=False,
                is_live=True,
            )
        if mode_lower == "mock":
            reason = (
                "RECHARGE_PROVIDER_MODE=mock is prohibited in production (APP_ENV=production). "
                "Mobile recharge operations are disabled."
            )
        elif not raw_mode_val:
            reason = (
                "Production requires explicit RECHARGE_PROVIDER_MODE=live configuration. "
                "Mobile recharge operations are disabled."
            )
        else:
            reason = (
                f"Invalid RECHARGE_PROVIDER_MODE='{raw_mode_val}' in production. "
                "Production explicitly requires RECHARGE_PROVIDER_MODE=live."
            )
        return RechargeEnvironmentConfig(
            app_env_raw=raw_env_val,
            environment="PROD",
            provider_mode_raw=raw_mode_val,
            execution_mode="BLOCKED",
            recharge_enabled=False,
            is_mock=False,
            is_live=False,
            warning_message=reason,
            block_reason=reason,
        )

    # Non-production environments: DEV, TEST, STAGING
    if mode_lower == "live":
        reason = (
            f"Live recharge provider execution (RECHARGE_PROVIDER_MODE=live) is blocked in {env_norm} "
            "to prevent accidental real vendor transactions. Set RECHARGE_PROVIDER_MODE=mock."
        )
        return RechargeEnvironmentConfig(
            app_env_raw=raw_env_val,
            environment=env_norm,
            provider_mode_raw=raw_mode_val,
            execution_mode="BLOCKED",
            recharge_enabled=False,
            is_mock=False,
            is_live=False,
            warning_message=reason,
            block_reason=reason,
        )

    warning: Optional[str] = None
    if not raw_mode_val:
        warning = f"RECHARGE_PROVIDER_MODE not set in {env_norm}; safely defaulted to MOCK mode."
    elif mode_lower != "mock":
        warning = (
            f"Unrecognized RECHARGE_PROVIDER_MODE='{raw_mode_val}' in {env_norm}; "
            "safely defaulted to MOCK mode."
        )

    return RechargeEnvironmentConfig(
        app_env_raw=raw_env_val,
        environment=env_norm,
        provider_mode_raw=raw_mode_val or "mock",
        execution_mode="MOCK",
        recharge_enabled=True,
        is_mock=True,
        is_live=False,
        warning_message=warning,
    )


def validate_recharge_startup_config() -> RechargeEnvironmentConfig:
    """Validates mobile recharge environment configuration on backend startup."""
    cfg = resolve_recharge_environment()
    if not cfg.recharge_enabled:
        logger.error(
            "[RECHARGE ENV GUARD] Env=%s | Mode=%s | Status=DISABLED | Reason=%s",
            cfg.environment,
            cfg.execution_mode,
            cfg.block_reason,
        )
    elif cfg.warning_message:
        logger.warning(
            "[RECHARGE ENV GUARD] Env=%s | Mode=%s | Status=ENABLED | Notice=%s",
            cfg.environment,
            cfg.execution_mode,
            cfg.warning_message,
        )
    else:
        logger.info(
            "[RECHARGE ENV GUARD] Env=%s | Mode=%s | Status=ENABLED",
            cfg.environment,
            cfg.execution_mode,
        )
    return cfg


def assert_recharge_execution_allowed() -> RechargeEnvironmentConfig:
    """Independent per-operation backend environment guard."""
    cfg = resolve_recharge_environment()
    if not cfg.recharge_enabled or cfg.execution_mode == "BLOCKED":
        raise PermissionError(
            cfg.block_reason
            or "Mobile recharge operations are blocked due to invalid environment configuration."
        )
    return cfg


class BaseMobileRechargeProvider(ABC):
    """Provider abstraction separating transaction orchestration from mock/live execution."""

    mode: str = "BASE"

    @abstractmethod
    async def fetch_plans(
        self,
        *,
        operator_code: str,
        earthlypath_op_code: str,
        circle_id: str,
        creds: Optional[EarthlyPathCredentials] = None,
    ) -> Dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    async def do_prepaid_recharge(
        self,
        *,
        order_id: str,
        mobile_number: str,
        amount_str: str,
        earthlypath_op_code: str,
        creds: Optional[EarthlyPathCredentials] = None,
        mock_scenario: Optional[str] = None,
    ) -> EarthlyPathNormalizedStatus:
        raise NotImplementedError

    @abstractmethod
    async def do_postpaid_bill_fetch(
        self,
        *,
        consumer_no: str,
        operator_code: str,
        earthlypath_op_code: str,
        creds: Optional[EarthlyPathCredentials] = None,
    ) -> Dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    async def do_postpaid_bill_payment(
        self,
        *,
        order_id: str,
        consumer_no: str,
        consumer_name: str,
        bill_due_date: str,
        bill_amount_str: str,
        earthlypath_op_code: str,
        bill_validation_id: str,
        consumer_mobile_no: str,
        creds: Optional[EarthlyPathCredentials] = None,
        mock_scenario: Optional[str] = None,
    ) -> EarthlyPathNormalizedStatus:
        raise NotImplementedError

    @abstractmethod
    async def check_status(
        self,
        *,
        order_id: str,
        creds: Optional[EarthlyPathCredentials] = None,
        mock_scenario: Optional[str] = None,
    ) -> EarthlyPathNormalizedStatus:
        raise NotImplementedError

    @abstractmethod
    async def check_balance(
        self,
        *,
        creds: Optional[EarthlyPathCredentials] = None,
    ) -> Dict[str, Any]:
        raise NotImplementedError


class MockMobileRechargeProvider(BaseMobileRechargeProvider):
    """
    Deterministic DEV/TEST/STAGING Mock Provider.

    Guarantees:
    - Zero HTTP or external vendor calls.
    - Never reads or uses vendor credentials.
    - Produces normalized payloads compatible with the existing transaction pipeline.
    """

    mode: str = "MOCK"

    def __init__(self, env_cfg: RechargeEnvironmentConfig) -> None:
        self.env_cfg = env_cfg

    async def fetch_plans(
        self,
        *,
        operator_code: str,
        earthlypath_op_code: str,
        circle_id: str,
        creds: Optional[EarthlyPathCredentials] = None,
    ) -> Dict[str, Any]:
        op_up = operator_code.strip().upper()
        return {
            "statusCode": "TXN",
            "statusMsg": f"[DEV MOCK] Plans loaded for {op_up} (Circle {circle_id})",
            "dataContent": {
                "records": {
                    "Popular": [
                        {
                            "Rs": "199",
                            "Validity": "18 Days",
                            "Desc": f"[DEV MOCK] {op_up} 1.5GB/Day Unlimited Calls + 100 SMS/Day",
                            "LastUpdate": "MOCK-CATALOG",
                        },
                        {
                            "Rs": "299",
                            "Validity": "28 Days",
                            "Desc": f"[DEV MOCK] {op_up} 2GB/Day Unlimited 5G + Calls",
                            "LastUpdate": "MOCK-CATALOG",
                        },
                        {
                            "Rs": "666",
                            "Validity": "84 Days",
                            "Desc": f"[DEV MOCK] {op_up} 1.5GB/Day Long Validity Pack",
                            "LastUpdate": "MOCK-CATALOG",
                        },
                    ],
                    "Data": [
                        {
                            "Rs": "49",
                            "Validity": "1 Day",
                            "Desc": f"[DEV MOCK] {op_up} Unlimited Data Pack (20GB FUP)",
                            "LastUpdate": "MOCK-CATALOG",
                        }
                    ],
                }
            },
        }

    def _simulate_transaction(
        self,
        *,
        order_id: str,
        service_label: str,
        mock_scenario: Optional[str],
    ) -> EarthlyPathNormalizedStatus:
        scenario = normalize_mock_scenario(mock_scenario) or "SUCCESS"
        short_id = order_id[-8:] if len(order_id) >= 8 else order_id
        vtxn_id = f"MOCK-VTXN-{short_id}"
        op_ref = f"MOCK-OP-{short_id}"

        if scenario == "TIMEOUT":
            raise TimeoutError(
                f"[DEV MOCK] Simulated provider read timeout during {service_label} ({self.env_cfg.environment})."
            )

        if scenario == "PENDING":
            raw = {
                "mock": True,
                "environment": self.env_cfg.environment,
                "scenario": scenario,
                "statusCode": "TUP",
                "statusMsg": f"[DEV MOCK] {service_label} pending operator confirmation.",
                "dataContent": {
                    "OrderId": order_id,
                    "TransactionId": vtxn_id,
                    "Status": "Pending",
                },
            }
            return classify_earthlypath_response(raw, fallback_order_id=order_id)

        if scenario == "INSUFFICIENT_BALANCE":
            raw = {
                "mock": True,
                "environment": self.env_cfg.environment,
                "scenario": scenario,
                "statusCode": "ERR",
                "statusMsg": "Insufficient Balance...! [DEV MOCK]",
                "dataContent": {
                    "OrderId": order_id,
                    "TransactionId": vtxn_id,
                    "Status": "Failed",
                    "Msg": "Insufficient Balance...! [DEV MOCK]",
                },
            }
            return classify_earthlypath_response(raw, fallback_order_id=order_id)

        if scenario in ("FAILURE", "REVERSAL_SUCCESS", "REVERSAL_FAILURE"):
            msg_map = {
                "FAILURE": f"[DEV MOCK] Simulated {service_label} decline by operator.",
                "REVERSAL_SUCCESS": f"[DEV MOCK] Simulated {service_label} failure triggering confirmed reversal.",
                "REVERSAL_FAILURE": f"[DEV MOCK] Simulated {service_label} failure with simulated reversal failure.",
            }
            raw = {
                "mock": True,
                "environment": self.env_cfg.environment,
                "scenario": scenario,
                "statusCode": "ERR",
                "statusMsg": msg_map[scenario],
                "dataContent": {
                    "OrderId": order_id,
                    "TransactionId": vtxn_id,
                    "Status": "Failed",
                },
            }
            return classify_earthlypath_response(raw, fallback_order_id=order_id)

        # Default deterministic SUCCESS
        raw = {
            "mock": True,
            "environment": self.env_cfg.environment,
            "scenario": "SUCCESS",
            "statusCode": "TXN",
            "statusMsg": f"[DEV MOCK] Simulated {service_label} successful.",
            "dataContent": {
                "OrderId": order_id,
                "TransactionId": vtxn_id,
                "OperatorId": op_ref,
                "Status": "Success",
            },
        }
        return classify_earthlypath_response(raw, fallback_order_id=order_id)

    async def do_prepaid_recharge(
        self,
        *,
        order_id: str,
        mobile_number: str,
        amount_str: str,
        earthlypath_op_code: str,
        creds: Optional[EarthlyPathCredentials] = None,
        mock_scenario: Optional[str] = None,
    ) -> EarthlyPathNormalizedStatus:
        return self._simulate_transaction(
            order_id=order_id,
            service_label="prepaid recharge",
            mock_scenario=mock_scenario,
        )

    async def do_postpaid_bill_fetch(
        self,
        *,
        consumer_no: str,
        operator_code: str,
        earthlypath_op_code: str,
        creds: Optional[EarthlyPathCredentials] = None,
    ) -> Dict[str, Any]:
        last4 = consumer_no[-4:] if len(consumer_no) >= 4 else consumer_no
        return {
            "mock": True,
            "environment": self.env_cfg.environment,
            "statusCode": "TXN",
            "statusMsg": "[DEV MOCK] Postpaid bill fetched",
            "dataContent": {
                "billValidationId": f"MOCK-VAL-{operator_code.strip().upper()}-{last4}",
                "consumerNo": consumer_no,
                "consumerName": f"DEV MOCK SUBSCRIBER ({last4})",
                "billDate": "2026-12-01",
                "dueDate": "2026-12-25",
                "billAmount": "599.00",
            },
        }

    async def do_postpaid_bill_payment(
        self,
        *,
        order_id: str,
        consumer_no: str,
        consumer_name: str,
        bill_due_date: str,
        bill_amount_str: str,
        earthlypath_op_code: str,
        bill_validation_id: str,
        consumer_mobile_no: str,
        creds: Optional[EarthlyPathCredentials] = None,
        mock_scenario: Optional[str] = None,
    ) -> EarthlyPathNormalizedStatus:
        return self._simulate_transaction(
            order_id=order_id,
            service_label="postpaid bill payment",
            mock_scenario=mock_scenario,
        )

    async def check_status(
        self,
        *,
        order_id: str,
        creds: Optional[EarthlyPathCredentials] = None,
        mock_scenario: Optional[str] = None,
    ) -> EarthlyPathNormalizedStatus:
        effective = normalize_mock_scenario(mock_scenario) or "SUCCESS"
        return self._simulate_transaction(
            order_id=order_id,
            service_label="status check",
            mock_scenario=effective,
        )

    async def check_balance(
        self,
        *,
        creds: Optional[EarthlyPathCredentials] = None,
    ) -> Dict[str, Any]:
        return {
            "vendor_code": "EARTHLYPATH_MOCK",
            "balance": 1000000.00,
            "status_code": "TXN",
            "message": f"[DEV MOCK] Simulated provider float balance ({self.env_cfg.environment})",
            "execution_mode": "MOCK",
            "environment": self.env_cfg.environment,
            "is_mock": True,
        }


class LiveMobileRechargeProvider(BaseMobileRechargeProvider):
    """
    Live Production Provider.

    Strictly requires APP_ENV=production and RECHARGE_PROVIDER_MODE=live.
    Never simulates outcomes; all calls go to the real EarthlyPath API.
    """

    mode: str = "LIVE"

    def __init__(self, env_cfg: RechargeEnvironmentConfig) -> None:
        if env_cfg.environment != "PROD" or not env_cfg.is_live:
            raise PermissionError(
                "LiveMobileRechargeProvider can only be instantiated in explicit production live mode."
            )
        self.env_cfg = env_cfg

    @staticmethod
    def _require_creds(creds: Optional[EarthlyPathCredentials]) -> EarthlyPathCredentials:
        if creds is None or not creds.authorised_key or not creds.token_key:
            raise ValueError(
                "EarthlyPath API credentials (AuthorisedKey and tokenKey) are required for live production mode."
            )
        return creds

    async def fetch_plans(
        self,
        *,
        operator_code: str,
        earthlypath_op_code: str,
        circle_id: str,
        creds: Optional[EarthlyPathCredentials] = None,
    ) -> Dict[str, Any]:
        c = self._require_creds(creds)
        return await EarthlyPathRechargeClient.fetch_plans(
            c, operator_id=earthlypath_op_code, circle_id=circle_id
        )

    async def do_prepaid_recharge(
        self,
        *,
        order_id: str,
        mobile_number: str,
        amount_str: str,
        earthlypath_op_code: str,
        creds: Optional[EarthlyPathCredentials] = None,
        mock_scenario: Optional[str] = None,
    ) -> EarthlyPathNormalizedStatus:
        if mock_scenario is not None:
            raise PermissionError("Mock scenarios are strictly prohibited in live production mode.")
        c = self._require_creds(creds)
        raw_res = await EarthlyPathRechargeClient.do_prepaid_recharge(
            c,
            order_id=order_id,
            mobile_no=mobile_number,
            amount=amount_str,
            op_code=earthlypath_op_code,
        )
        return classify_earthlypath_response(raw_res, fallback_order_id=order_id)

    async def do_postpaid_bill_fetch(
        self,
        *,
        consumer_no: str,
        operator_code: str,
        earthlypath_op_code: str,
        creds: Optional[EarthlyPathCredentials] = None,
    ) -> Dict[str, Any]:
        c = self._require_creds(creds)
        return await EarthlyPathRechargeClient.do_postpaid_bill_fetch(
            c, consumer_no=consumer_no, operator_code=earthlypath_op_code
        )

    async def do_postpaid_bill_payment(
        self,
        *,
        order_id: str,
        consumer_no: str,
        consumer_name: str,
        bill_due_date: str,
        bill_amount_str: str,
        earthlypath_op_code: str,
        bill_validation_id: str,
        consumer_mobile_no: str,
        creds: Optional[EarthlyPathCredentials] = None,
        mock_scenario: Optional[str] = None,
    ) -> EarthlyPathNormalizedStatus:
        if mock_scenario is not None:
            raise PermissionError("Mock scenarios are strictly prohibited in live production mode.")
        c = self._require_creds(creds)
        raw_res = await EarthlyPathRechargeClient.do_postpaid_bill_payment(
            c,
            order_id=order_id,
            consumer_no=consumer_no,
            consumer_name=consumer_name,
            bill_due_date=bill_due_date,
            bill_amount=bill_amount_str,
            operator_code=earthlypath_op_code,
            bill_validation_id=bill_validation_id,
            consumer_mobile_no=consumer_mobile_no,
        )
        return classify_earthlypath_response(raw_res, fallback_order_id=order_id)

    async def check_status(
        self,
        *,
        order_id: str,
        creds: Optional[EarthlyPathCredentials] = None,
        mock_scenario: Optional[str] = None,
    ) -> EarthlyPathNormalizedStatus:
        if mock_scenario is not None:
            raise PermissionError("Mock scenarios are strictly prohibited in live production mode.")
        c = self._require_creds(creds)
        raw = await EarthlyPathRechargeClient.check_status(c, order_id=order_id)
        return classify_earthlypath_response(raw, fallback_order_id=order_id)

    async def check_balance(
        self,
        *,
        creds: Optional[EarthlyPathCredentials] = None,
    ) -> Dict[str, Any]:
        c = self._require_creds(creds)
        raw = await EarthlyPathRechargeClient.check_balance(c)
        dc = raw.get("dataContent") or {}
        bal = dc.get("Balance") if isinstance(dc, dict) else 0
        return {
            "vendor_code": "EARTHLYPATH",
            "balance": float(bal or 0),
            "status_code": raw.get("statusCode"),
            "message": raw.get("statusMsg"),
            "execution_mode": "LIVE",
            "environment": self.env_cfg.environment,
            "is_mock": False,
        }


class MobileRechargeProviderResolver:
    """Resolves the active Mobile Recharge Provider under strict backend environment guards."""

    @classmethod
    def resolve(
        cls,
        force_mock: bool = False,
    ) -> tuple[RechargeEnvironmentConfig, BaseMobileRechargeProvider]:
        env_cfg = assert_recharge_execution_allowed()
        if force_mock:
            sim_cfg = RechargeEnvironmentConfig(
                app_env_raw=env_cfg.app_env_raw,
                environment=env_cfg.environment,
                provider_mode_raw="mock",
                execution_mode="MOCK",
                recharge_enabled=True,
                is_mock=True,
                is_live=False,
                warning_message="Service Test Mode enabled for Mobile Recharge.",
            )
            return sim_cfg, MockMobileRechargeProvider(sim_cfg)
        if env_cfg.is_mock:
            return env_cfg, MockMobileRechargeProvider(env_cfg)
        if env_cfg.is_live and env_cfg.environment == "PROD":
            return env_cfg, LiveMobileRechargeProvider(env_cfg)
        raise PermissionError(
            "Unable to resolve a safe mobile recharge provider for the current environment."
        )
