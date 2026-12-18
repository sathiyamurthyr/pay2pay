"""
Enterprise Observability, Rolling Latency SLOs (P50/P95/P99), Rate Limiting & Health Probes.
Zero sensitive credentials, tokens, OTPs, or PAN values are ever recorded.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
import logging
import re
from typing import Any, Deque, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.middleware.base import BaseHTTPMiddleware

from app.application.dependencies import get_current_token_payload
from app.core.config import settings
from app.core.database import get_db, get_db_pool_stats
from app.core.redis_cache import CentralizedCacheManager
from app.core.security import decode_access_token

logger = logging.getLogger("sathus.observability")

_SENSITIVE_SCRUB_RE = re.compile(
    r"(?i)(password|mpin|pin|token|authorization|bearer|secret|otp|aadhaar|pan|account_number)\s*[:=]\s*[^\s,;\"'}]+"
)


def _sanitize_telemetry_text(value: Optional[str], max_len: int = 120) -> str:
    if not value:
        return ""
    cleaned = _SENSITIVE_SCRUB_RE.sub(r"\1=[REDACTED]", str(value))
    cleaned = cleaned.split("?")[0].replace("\r", " ").replace("\n", " ").strip()
    return cleaned[:max_len]


def _inspect_session_health(request: Request) -> str:
    """Safely checks whether caller holds a structurally valid non-expired session JWT without logging secrets."""
    auth_h = request.headers.get("authorization") or request.headers.get("Authorization") or ""
    token = ""
    if auth_h.startswith("Bearer "):
        token = auth_h.split(" ", 1)[1].strip()
    if not token:
        for cookie_name in (
            "p2p_retailer_token",
            "p2p_admin_token",
            "p2p_super_admin_token",
            "p2p_access_token",
            "pay2pay_access_token",
            "pay2pay_auth_token",
            "access_token",
            "token",
        ):
            val = request.cookies.get(cookie_name)
            if val and len(val.strip()) > 10:
                token = val.strip()
                break
    if not token:
        return "UNAUTHENTICATED"
    try:
        claims = decode_access_token(token)
        if not claims:
            return "INVALID"
        if claims.get("is_expired"):
            return "EXPIRED"
        return "CONNECTED"
    except Exception:
        return "INVALID"


class MetricsCollector:
    _latencies_ms: Deque[float] = deque(maxlen=2000)
    _timestamps: Deque[float] = deque(maxlen=5000)
    total_requests: int = 0
    in_flight: int = 0
    status_4xx: int = 0
    status_5xx: int = 0
    rate_limited: int = 0
    recovery_events_logged: int = 0
    recovery_successes: int = 0
    recovery_failures: int = 0

    @classmethod
    def record_recovery_event(cls, outcome: str) -> None:
        cls.recovery_events_logged += 1
        up = (outcome or "").strip().upper()
        if up in ("RECOVERED", "SUCCESS"):
            cls.recovery_successes += 1
        elif up in ("FAILED", "EXHAUSTED"):
            cls.recovery_failures += 1

    @classmethod
    def record(cls, latency_ms: float, status_code: int) -> None:
        now = time.monotonic()
        cls.total_requests += 1
        cls._latencies_ms.append(latency_ms)
        cls._timestamps.append(now)
        if 400 <= status_code < 500:
            cls.status_4xx += 1
        elif status_code >= 500:
            cls.status_5xx += 1
        if status_code == 429:
            cls.rate_limited += 1

    @classmethod
    def snapshot(cls) -> Dict[str, Any]:
        now = time.monotonic()
        recent_60s = sum(1 for t in cls._timestamps if now - t <= 60.0)
        rps = round(recent_60s / 60.0, 2)
        lats = sorted(cls._latencies_ms)
        n = len(lats)

        def _pct(p: float) -> float:
            if n == 0:
                return 0.0
            idx = min(n - 1, max(0, int((p / 100.0) * (n - 1))))
            return round(lats[idx], 2)

        error_rate = round(((cls.status_5xx / cls.total_requests) * 100.0), 3) if cls.total_requests else 0.0
        return {
            "total_requests": cls.total_requests,
            "in_flight": cls.in_flight,
            "rps_1m_avg": rps,
            "latency_ms": {"p50": _pct(50), "p95": _pct(95), "p99": _pct(99), "samples": n},
            "errors": {"status_4xx": cls.status_4xx, "status_5xx": cls.status_5xx, "rate_limited_429": cls.rate_limited, "server_error_rate_pct": error_rate},
            "client_recovery": {
                "events_logged": cls.recovery_events_logged,
                "recovered": cls.recovery_successes,
                "failed": cls.recovery_failures,
            },
            "cache": CentralizedCacheManager.stats(),
        }


class ScalabilityAndRateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path or ""
        if path.startswith("/health") or path.startswith("/api/v1/health"):
            return await call_next(request)

        # Reject new traffic cleanly during graceful shutdown so LB drains node
        if getattr(request.app.state, "is_shutting_down", False):
            return JSONResponse(status_code=503, content={"detail": "Instance draining for deployment."})

        # Rate limit per IP + path bucket
        client_ip = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip() or (
            request.client.host if request.client else "unknown"
        )
        is_financial = any(seg in path for seg in ("/dmt/", "/payout", "/wallet", "/topup", "/security/enterprise/authorizations"))
        limit = settings.RATE_LIMIT_FINANCIAL_PER_MIN if is_financial else settings.RATE_LIMIT_DEFAULT_PER_MIN
        bucket = "fin" if is_financial else "gen"
        allowed, _ = await CentralizedCacheManager.check_rate_limit(f"{bucket}:{client_ip}", limit=limit, window_sec=60)
        if not allowed:
            MetricsCollector.record(0.5, 429)
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": "60"},
                content={"detail": "Rate limit exceeded. Please retry after 60 seconds."},
            )

        t0 = time.perf_counter()
        MetricsCollector.in_flight += 1
        try:
            response = await call_next(request)
            lat_ms = (time.perf_counter() - t0) * 1000.0
            MetricsCollector.record(lat_ms, response.status_code)
            response.headers["X-Response-Time-Ms"] = f"{lat_ms:.1f}"
            return response
        except Exception:
            lat_ms = (time.perf_counter() - t0) * 1000.0
            MetricsCollector.record(lat_ms, 500)
            raise
        finally:
            MetricsCollector.in_flight = max(0, MetricsCollector.in_flight - 1)


observability_router = APIRouter(tags=["Observability & Health"])


class ClientRecoveryEventPayload(BaseModel):
    error_reference: str = Field(..., min_length=3, max_length=64)
    error_category: str = Field(..., min_length=2, max_length=32)
    correlation_id: Optional[str] = Field(None, max_length=64)
    module: Optional[str] = Field(None, max_length=80)
    http_status: Optional[int] = Field(None, ge=0, le=599)
    recovery_attempts: int = Field(0, ge=0, le=500)
    recovery_outcome: str = Field("DETECTED", max_length=32)


async def _collect_safe_health_snapshot(request: Request, db: AsyncSession) -> Dict[str, Any]:
    draining = bool(getattr(request.app.state, "is_shutting_down", False))
    maintenance = bool(getattr(settings, "MAINTENANCE_MODE", False))
    try:
        await asyncio.wait_for(db.execute(text("SELECT 1")), timeout=2.0)
        db_ok = True
    except Exception:
        db_ok = False

    try:
        redis_info = await asyncio.wait_for(CentralizedCacheManager.health(), timeout=1.5)
        redis_ok = bool(redis_info.get("available", True) if isinstance(redis_info, dict) else False)
    except Exception:
        redis_info = {"available": False, "status": "UNAVAILABLE"}
        redis_ok = False

    session_state = _inspect_session_health(request)

    if maintenance or draining:
        overall = "MAINTENANCE"
        app_availability = "MAINTENANCE"
    elif db_ok:
        overall = "READY"
        app_availability = "CONNECTED"
    else:
        overall = "DEGRADED"
        app_availability = "RECOVERING"

    return {
        "status": overall,
        "maintenance_mode": maintenance or draining,
        "db": db_ok,
        "redis": {"available": redis_ok, "status": "CONNECTED" if redis_ok else "DISCONNECTED"},
        "services": {
            "application_server": "MAINTENANCE" if (maintenance or draining) else "CONNECTED",
            "database": "CONNECTED" if db_ok else "DISCONNECTED",
            "redis": "CONNECTED" if redis_ok else "DISCONNECTED",
            "authentication_session": session_state,
            "application_availability": app_availability,
        },
        "version": settings.VERSION,
    }


@observability_router.get("/health/live")
@observability_router.get("/api/v1/health/live")
async def liveness_probe():
    return {"status": "ALIVE", "version": settings.VERSION}


@observability_router.get("/health/ready")
@observability_router.get("/api/v1/health/ready")
async def readiness_probe(request: Request, db: AsyncSession = Depends(get_db)):
    snap = await _collect_safe_health_snapshot(request, db)
    if snap["maintenance_mode"] or not snap["db"]:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "status": "UNHEALTHY",
                "maintenance_mode": snap["maintenance_mode"],
                "db": snap["db"],
                "redis": snap["redis"],
                "services": snap["services"],
            },
        )
    return {
        "status": "READY",
        "db": True,
        "redis": snap["redis"],
        "services": snap["services"],
        "pool": get_db_pool_stats(),
    }


@observability_router.get("/health/status")
@observability_router.get("/api/v1/health/status")
async def recovery_status_probe(request: Request, db: AsyncSession = Depends(get_db)):
    """Safe, sanitized infrastructure readiness snapshot for global connectivity recovery."""
    return await _collect_safe_health_snapshot(request, db)


@observability_router.post("/api/v1/observability/client-events")
async def log_client_recovery_event(
    payload: ClientRecoveryEventPayload,
    request: Request,
):
    """Records sanitized client error & recovery telemetry without storing secrets, MPINs, or PII."""
    allowed_cats = {"NETWORK", "SERVER", "APPLICATION", "SECURITY", "INFRASTRUCTURE", "MAINTENANCE"}
    cat = (payload.error_category or "APPLICATION").strip().upper()
    if cat not in allowed_cats:
        cat = "APPLICATION"

    err_ref = _sanitize_telemetry_text(payload.error_reference, 64)
    corr_id = _sanitize_telemetry_text(
        payload.correlation_id or request.headers.get("x-correlation-id") or request.headers.get("x-request-id"),
        64,
    )
    mod = _sanitize_telemetry_text(payload.module, 80) or "portal"
    outcome = _sanitize_telemetry_text(payload.recovery_outcome, 32).upper() or "DETECTED"

    MetricsCollector.record_recovery_event(outcome)
    logger.warning(
        "CLIENT_RECOVERY_EVENT ref=%s category=%s outcome=%s attempts=%d status=%s module=%s corr_id=%s",
        err_ref,
        cat,
        outcome,
        int(payload.recovery_attempts or 0),
        payload.http_status if payload.http_status is not None else "NONE",
        mod,
        corr_id or "NONE",
    )
    return {"success": True, "recorded": True, "error_reference": err_ref}


@observability_router.get("/api/v1/observability/metrics")
async def get_observability_metrics(payload: dict = Depends(get_current_token_payload)):
    roles = {str(r).upper() for r in (payload.get("roles") or [])}
    role_str = str(payload.get("role") or payload.get("user_type") or "").upper()
    if not (roles.intersection({"ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "OPERATIONS_ADMIN"}) or role_str in ("ADMIN", "SUPER_ADMIN")):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required.")
    from app.application.utility_bbps_service import UtilityBbpsService

    return {
        "metrics": MetricsCollector.snapshot(),
        "bbps_catalog": UtilityBbpsService.get_telemetry(),
        "db_pool": get_db_pool_stats(),
        "redis": await CentralizedCacheManager.health(),
    }
