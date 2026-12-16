"""
Enterprise Observability, Rolling Latency SLOs (P50/P95/P99), Rate Limiting & Health Probes.
Zero sensitive credentials, tokens, OTPs, or PAN values are ever recorded.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Any, Deque, Dict

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.middleware.base import BaseHTTPMiddleware

from app.application.dependencies import get_current_token_payload
from app.core.config import settings
from app.core.database import get_db, get_db_pool_stats
from app.core.redis_cache import CentralizedCacheManager


class MetricsCollector:
    _latencies_ms: Deque[float] = deque(maxlen=2000)
    _timestamps: Deque[float] = deque(maxlen=5000)
    total_requests: int = 0
    in_flight: int = 0
    status_4xx: int = 0
    status_5xx: int = 0
    rate_limited: int = 0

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


@observability_router.get("/health/live")
async def liveness_probe():
    return {"status": "ALIVE", "version": settings.VERSION}


@observability_router.get("/health/ready")
async def readiness_probe(request: Request, db: AsyncSession = Depends(get_db)):
    if getattr(request.app.state, "is_shutting_down", False):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Instance draining")
    try:
        await asyncio.wait_for(db.execute(text("SELECT 1")), timeout=2.0)
        db_ok = True
    except Exception:
        db_ok = False
    redis_info = await CentralizedCacheManager.health()
    if not db_ok:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "UNHEALTHY", "db": False, "redis": redis_info},
        )
    return {"status": "READY", "db": True, "redis": redis_info, "pool": get_db_pool_stats()}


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
