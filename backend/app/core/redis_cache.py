"""
Centralized Redis & In-Memory Fallback Layer for Stateless Horizontal Scaling.
Provides:
- Strictly company-scoped caching (cmp:{cmp_ref_id}:{namespace}:{key})
- Shared session revocation store across all API instances (no sticky sessions)
- Sliding-window rate limiting (company + user + IP)
- Distributed replay-nonce protection
- Circuit-breaker fallback to bounded in-memory TTL store if Redis is unreachable
"""

from __future__ import annotations

import json
import time
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple

from app.core.config import settings

try:
    import redis.asyncio as aioredis  # type: ignore
except ImportError:
    aioredis = None


class _LocalTTLCache:
    """Bounded LRU+TTL fallback store when Redis is not configured or temporarily unavailable."""

    def __init__(self, max_items: int = 10000):
        self._max_items = max_items
        self._data: OrderedDict[str, Tuple[float, Any]] = OrderedDict()

    def _evict_expired(self) -> None:
        now = time.monotonic()
        expired = [k for k, (exp, _) in self._data.items() if exp and exp < now]
        for k in expired:
            self._data.pop(k, None)
        while len(self._data) > self._max_items:
            self._data.popitem(last=False)

    def get(self, key: str) -> Optional[Any]:
        item = self._data.get(key)
        if not item:
            return None
        exp, val = item
        if exp and exp < time.monotonic():
            self._data.pop(key, None)
            return None
        self._data.move_to_end(key)
        return val

    def set(self, key: str, val: Any, ttl_sec: int = 300) -> None:
        self._evict_expired()
        exp = time.monotonic() + ttl_sec if ttl_sec > 0 else 0.0
        self._data[key] = (exp, val)
        self._data.move_to_end(key)

    def delete(self, key: str) -> None:
        self._data.pop(key, None)

    def incr_window(self, key: str, window_sec: int) -> int:
        self._evict_expired()
        now = time.monotonic()
        cur = self._data.get(key)
        if not cur or (cur[0] and cur[0] < now):
            self._data[key] = (now + window_sec, 1)
            return 1
        new_cnt = int(cur[1]) + 1
        self._data[key] = (cur[0], new_cnt)
        return new_cnt


class CentralizedCacheManager:
    _client: Optional[Any] = None
    _circuit_open_until: float = 0.0
    _local = _LocalTTLCache(max_items=20000)

    @classmethod
    async def _get_redis(cls) -> Optional[Any]:
        if not settings.REDIS_URL or aioredis is None:
            return None
        if time.monotonic() < cls._circuit_open_until:
            return None
        if cls._client is None:
            try:
                cls._client = aioredis.from_url(
                    settings.REDIS_URL,
                    encoding="utf-8",
                    decode_responses=True,
                    socket_timeout=1.5,
                    socket_connect_timeout=1.5,
                    max_connections=200,
                )
            except Exception:
                cls._circuit_open_until = time.monotonic() + 15.0
                return None
        return cls._client

    @classmethod
    def scoped_key(cls, cmp_ref_id: int, namespace: str, key: str) -> str:
        clean_ns = str(namespace).strip().lower().replace(":", "_")
        clean_k = str(key).strip().replace(" ", "_")
        return f"cmp:{int(cmp_ref_id)}:{clean_ns}:{clean_k}"

    @classmethod
    async def get_json(cls, cmp_ref_id: int, namespace: str, key: str) -> Optional[Any]:
        full_key = cls.scoped_key(cmp_ref_id, namespace, key)
        r = await cls._get_redis()
        if r is not None:
            try:
                raw = await r.get(full_key)
                return json.loads(raw) if raw is not None else None
            except Exception:
                cls._circuit_open_until = time.monotonic() + 15.0
        return cls._local.get(full_key)

    @classmethod
    async def set_json(cls, cmp_ref_id: int, namespace: str, key: str, value: Any, ttl_sec: int = 120) -> None:
        full_key = cls.scoped_key(cmp_ref_id, namespace, key)
        r = await cls._get_redis()
        if r is not None:
            try:
                await r.setex(full_key, ttl_sec, json.dumps(value, default=str))
                return
            except Exception:
                cls._circuit_open_until = time.monotonic() + 15.0
        cls._local.set(full_key, value, ttl_sec=ttl_sec)

    @classmethod
    async def delete(cls, cmp_ref_id: int, namespace: str, key: str) -> None:
        full_key = cls.scoped_key(cmp_ref_id, namespace, key)
        r = await cls._get_redis()
        if r is not None:
            try:
                await r.delete(full_key)
            except Exception:
                cls._circuit_open_until = time.monotonic() + 15.0
        cls._local.delete(full_key)

    @classmethod
    async def mark_session_revoked(cls, cmp_ref_id: int, jti: str, ttl_sec: int = 86400) -> None:
        await cls.set_json(cmp_ref_id, "revoked_session", jti, {"revoked": True}, ttl_sec=ttl_sec)

    @classmethod
    async def is_session_revoked(cls, cmp_ref_id: int, jti: str) -> bool:
        val = await cls.get_json(cmp_ref_id, "revoked_session", jti)
        return bool(val and val.get("revoked"))

    @classmethod
    async def check_rate_limit(cls, scope_key: str, limit: int, window_sec: int = 60) -> Tuple[bool, int]:
        """Returns (allowed, current_count)."""
        full_key = f"rl:{scope_key}"
        r = await cls._get_redis()
        if r is not None:
            try:
                cnt = await r.incr(full_key)
                if cnt == 1:
                    await r.expire(full_key, window_sec)
                return (cnt <= limit, int(cnt))
            except Exception:
                cls._circuit_open_until = time.monotonic() + 15.0
        cnt = cls._local.incr_window(full_key, window_sec)
        return (cnt <= limit, cnt)

    @classmethod
    async def check_and_record_nonce(cls, cmp_ref_id: int, nonce: str, ttl_sec: int = 120) -> bool:
        """Returns True if nonce is fresh, False if replay detected."""
        full_key = cls.scoped_key(cmp_ref_id, "nonce", nonce)
        r = await cls._get_redis()
        if r is not None:
            try:
                created = await r.set(full_key, "1", ex=ttl_sec, nx=True)
                return bool(created)
            except Exception:
                cls._circuit_open_until = time.monotonic() + 15.0
        if cls._local.get(full_key) is not None:
            return False
        cls._local.set(full_key, "1", ttl_sec=ttl_sec)
        return True

    @classmethod
    async def health(cls) -> Dict[str, Any]:
        if not settings.REDIS_URL or aioredis is None:
            return {"mode": "IN_MEMORY_FALLBACK", "configured": False, "healthy": True}
        r = await cls._get_redis()
        if r is None:
            return {"mode": "IN_MEMORY_FALLBACK", "configured": True, "healthy": False, "circuit_open": True}
        try:
            t0 = time.perf_counter()
            await r.ping()
            lat_ms = round((time.perf_counter() - t0) * 1000, 2)
            return {"mode": "REDIS", "configured": True, "healthy": True, "latency_ms": lat_ms}
        except Exception as exc:
            cls._circuit_open_until = time.monotonic() + 15.0
            return {"mode": "IN_MEMORY_FALLBACK", "configured": True, "healthy": False, "error": str(exc)[:120]}
