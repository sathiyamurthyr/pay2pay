"""
Centralized Server-Side Cache Layer (Worker L1 RAM -> Shared Redis L2 -> PostgreSQL).

Provides:
- Thread-safe bounded Worker L1 In-Memory TTL cache with configurable max items & TTL
- Shared Redis L2 cache across all backend workers and application instances
- Strict lookup order: L1 -> Redis -> PostgreSQL (authoritative source)
- Strictly scoped multi-tenant keys: Company ID, Domain Host, User Type, User Ref ID, Version
- Cross-worker invalidation via Redis namespace versioning + Redis Pub/Sub L1 purge events
- Shared session revocation store & sliding-window rate limiting
- Observability telemetry (L1 hits, Redis hits, misses, hit ratio, evictions, invalidations)
- Automatic circuit-breaker fallback so Redis outage never breaks BBPS or DB flows
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, Iterable, Optional, Tuple

from app.core.config import settings

try:
    import redis.asyncio as aioredis  # type: ignore
except ImportError:
    aioredis = None

INVALIDATION_CHANNEL = "sathus:cache:invalidate"


class _LocalTTLCache:
    """Thread-safe bounded LRU+TTL worker L1 cache."""

    def __init__(self, max_items: int = 20000):
        self._max_items = max(100, int(max_items))
        self._lock = threading.RLock()
        self._data: OrderedDict[str, Tuple[float, Any]] = OrderedDict()
        self._evictions = 0

    def configure(self, max_items: int) -> None:
        with self._lock:
            self._max_items = max(100, int(max_items))
            while len(self._data) > self._max_items:
                self._data.popitem(last=False)
                self._evictions += 1

    def _evict_expired_locked(self) -> None:
        now = time.monotonic()
        expired = [k for k, (exp, _) in self._data.items() if exp and exp < now]
        for k in expired:
            self._data.pop(k, None)
        while len(self._data) > self._max_items:
            self._data.popitem(last=False)
            self._evictions += 1

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            item = self._data.get(key)
            if not item:
                return None
            exp, val = item
            if exp and exp < time.monotonic():
                self._data.pop(key, None)
                return None
            self._data.move_to_end(key)
            return val

    def set(self, key: str, val: Any, ttl_sec: int = 60) -> None:
        with self._lock:
            exp = time.monotonic() + ttl_sec if ttl_sec > 0 else 0.0
            self._data[key] = (exp, val)
            self._data.move_to_end(key)
            self._evict_expired_locked()

    def delete(self, key: str) -> int:
        with self._lock:
            return 1 if self._data.pop(key, None) is not None else 0

    def delete_prefix(self, prefix: str) -> int:
        with self._lock:
            targets = [k for k in self._data.keys() if prefix in k]
            for k in targets:
                self._data.pop(k, None)
            return len(targets)

    def clear(self) -> int:
        with self._lock:
            cnt = len(self._data)
            self._data.clear()
            return cnt

    def size(self) -> int:
        with self._lock:
            return len(self._data)

    def evictions(self) -> int:
        with self._lock:
            return self._evictions

    def incr_window(self, key: str, window_sec: int) -> int:
        with self._lock:
            self._evict_expired_locked()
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
    _local = _LocalTTLCache(max_items=getattr(settings, "BBPS_L1_CACHE_MAX_ITEMS", 20000))
    _pubsub_task: Optional[asyncio.Task] = None
    _pubsub_stop: bool = False
    _telemetry_lock = threading.Lock()
    _telemetry: Dict[str, Any] = {
        "hits": 0,
        "misses": 0,
        "redis_hits": 0,
        "local_hits": 0,
        "writes": 0,
        "invalidations": 0,
        "errors": 0,
        "by_namespace": {},
    }

    @classmethod
    def _l1_ttl(cls, requested_ttl_sec: int, *, redis_available: bool) -> int:
        configured_l1 = max(1, int(getattr(settings, "BBPS_L1_CACHE_TTL_SECONDS", 60)))
        return min(max(1, int(requested_ttl_sec)), configured_l1) if redis_available else max(1, int(requested_ttl_sec))

    @classmethod
    def _track(cls, event: str, namespace: Optional[str] = None) -> None:
        with cls._telemetry_lock:
            cls._telemetry[event] = int(cls._telemetry.get(event, 0)) + 1
            if namespace:
                ns = cls._telemetry["by_namespace"].setdefault(
                    namespace, {"hits": 0, "misses": 0, "writes": 0, "invalidations": 0}
                )
                if event in ("hits", "misses", "writes", "invalidations"):
                    ns[event] = int(ns.get(event, 0)) + 1

    @classmethod
    def stats(cls) -> Dict[str, Any]:
        with cls._telemetry_lock:
            hits = int(cls._telemetry["hits"])
            misses = int(cls._telemetry["misses"])
            total = hits + misses
            hit_ratio = round((hits / total) * 100.0, 2) if total > 0 else 0.0
            return {
                "hits": hits,
                "misses": misses,
                "hit_ratio_pct": hit_ratio,
                "redis_hits": int(cls._telemetry["redis_hits"]),
                "local_hits": int(cls._telemetry["local_hits"]),
                "writes": int(cls._telemetry["writes"]),
                "invalidations": int(cls._telemetry["invalidations"]),
                "errors": int(cls._telemetry["errors"]),
                "local_entries": cls._local.size(),
                "local_evictions": cls._local.evictions(),
                "by_namespace": {k: dict(v) for k, v in cls._telemetry["by_namespace"].items()},
            }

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
    async def _publish_invalidation(cls, payload: Dict[str, Any]) -> None:
        r = await cls._get_redis()
        if r is None:
            return
        try:
            await r.publish(INVALIDATION_CHANNEL, json.dumps(payload))
        except Exception:
            pass

    @classmethod
    def apply_invalidation_event(cls, payload: Dict[str, Any]) -> int:
        removed = 0
        key = payload.get("key")
        prefix = payload.get("prefix")
        if key:
            removed += cls._local.delete(str(key))
        if prefix:
            removed += cls._local.delete_prefix(str(prefix))
        if payload.get("clear_all"):
            removed += cls._local.clear()
        return removed

    @classmethod
    async def start_invalidation_listener(cls) -> None:
        if not settings.REDIS_URL or aioredis is None:
            return
        if cls._pubsub_task is not None and not cls._pubsub_task.done():
            return
        cls._pubsub_stop = False

        async def _listen() -> None:
            while not cls._pubsub_stop:
                pubsub = None
                client = None
                try:
                    client = aioredis.from_url(
                        settings.REDIS_URL,
                        encoding="utf-8",
                        decode_responses=True,
                        socket_timeout=30.0,
                        socket_connect_timeout=2.0,
                    )
                    pubsub = client.pubsub()
                    await pubsub.subscribe(INVALIDATION_CHANNEL)
                    while not cls._pubsub_stop:
                        msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=5.0)
                        if msg and msg.get("data"):
                            try:
                                event = json.loads(msg["data"])
                                if isinstance(event, dict):
                                    cls.apply_invalidation_event(event)
                            except Exception:
                                pass
                        await asyncio.sleep(0.05)
                except asyncio.CancelledError:
                    break
                except Exception:
                    await asyncio.sleep(2.0)
                finally:
                    if pubsub is not None:
                        try:
                            await pubsub.unsubscribe(INVALIDATION_CHANNEL)
                            await pubsub.close()
                        except Exception:
                            pass
                    if client is not None:
                        try:
                            await client.aclose()
                        except Exception:
                            pass

        try:
            cls._pubsub_task = asyncio.create_task(_listen())
        except Exception:
            cls._pubsub_task = None

    @classmethod
    async def stop_invalidation_listener(cls) -> None:
        cls._pubsub_stop = True
        if cls._pubsub_task is not None:
            cls._pubsub_task.cancel()
            try:
                await cls._pubsub_task
            except Exception:
                pass
            cls._pubsub_task = None

    @classmethod
    def scoped_key(
        cls,
        cmp_ref_id: int,
        namespace: str,
        key: str,
        *,
        user_type_ref_id: Optional[int] = None,
        user_ref_id: Optional[int] = None,
        domain_scope: Optional[str] = None,
    ) -> str:
        clean_ns = str(namespace).strip().lower().replace(":", "_")
        clean_k = str(key).strip().replace(" ", "_")
        parts = [f"cmp:{int(cmp_ref_id)}"]
        if domain_scope:
            clean_dom = str(domain_scope).strip().lower().replace(":", "_")
            parts.append(f"dom:{clean_dom}")
        if user_type_ref_id is not None:
            parts.append(f"ut:{int(user_type_ref_id)}")
        if user_ref_id is not None:
            parts.append(f"u:{int(user_ref_id)}")
        parts.extend([clean_ns, clean_k])
        return ":".join(parts)

    @classmethod
    async def get_namespace_version(
        cls,
        cmp_ref_id: int,
        namespace: str,
        scope: str = "v",
    ) -> int:
        """
        Reads version monotonically from Redis when connected (~0.9ms), falling back
        to Worker L1 only when Redis is unavailable. Because version is embedded in
        all versioned keys, workers never read stale L1 entries after invalidation.
        """
        ver_key = cls.scoped_key(cmp_ref_id, f"{namespace}_ver", scope)
        r = await cls._get_redis()
        if r is not None:
            try:
                raw = await r.get(ver_key)
                if raw is not None:
                    if str(raw).isdigit():
                        v = int(raw)
                    else:
                        parsed = json.loads(raw)
                        v = int(parsed.get("v", 1)) if isinstance(parsed, dict) else 1
                    cls._local.set(ver_key, v, ttl_sec=86400)
                    return max(1, v)
                return 1
            except Exception:
                cls._circuit_open_until = time.monotonic() + 15.0
        local_v = cls._local.get(ver_key)
        try:
            return max(1, int(local_v)) if local_v is not None else 1
        except Exception:
            return 1

    @classmethod
    async def bump_namespace_version(
        cls,
        cmp_ref_id: int,
        namespace: str,
        scope: str = "v",
        *,
        purge_prefix: Optional[str] = None,
    ) -> int:
        ver_key = cls.scoped_key(cmp_ref_id, f"{namespace}_ver", scope)
        cur = await cls.get_namespace_version(cmp_ref_id, namespace, scope=scope)
        nxt = cur + 1
        cls._local.set(ver_key, nxt, ttl_sec=86400 * 7)
        if purge_prefix:
            cls._local.delete_prefix(purge_prefix)
        r = await cls._get_redis()
        if r is not None:
            try:
                await r.setex(ver_key, 86400 * 7, json.dumps({"v": nxt}))
            except Exception:
                cls._circuit_open_until = time.monotonic() + 15.0
        if purge_prefix:
            await cls._publish_invalidation({"prefix": purge_prefix})
        cls._track("invalidations", namespace)
        return nxt

    @classmethod
    async def get_json_with_meta(
        cls,
        cmp_ref_id: int,
        namespace: str,
        key: str,
        *,
        user_type_ref_id: Optional[int] = None,
        user_ref_id: Optional[int] = None,
        domain_scope: Optional[str] = None,
        track_stats: bool = True,
        l1_ttl_sec: Optional[int] = None,
    ) -> Tuple[Optional[Any], str]:
        """
        Strict lookup order: L1 Worker RAM ('MEMORY') -> Shared Redis ('REDIS') -> PostgreSQL ('MISS').
        Returns (value_or_none, layer).
        """
        full_key = cls.scoped_key(
            cmp_ref_id,
            namespace,
            key,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            domain_scope=domain_scope,
        )

        # 1. L1 Worker In-Memory Cache FIRST
        local_val = cls._local.get(full_key)
        if local_val is not None:
            if track_stats:
                cls._track("hits", namespace)
                cls._track("local_hits")
            return local_val, "MEMORY"

        # 2. L2 Shared Redis Cache SECOND
        r = await cls._get_redis()
        if r is not None:
            try:
                raw = await r.get(full_key)
                if raw is not None:
                    parsed = json.loads(raw)
                    mirror_ttl = min(
                        int(l1_ttl_sec or settings.BBPS_L1_CACHE_TTL_SECONDS),
                        int(getattr(settings, "BBPS_L1_CACHE_TTL_SECONDS", 60)),
                    )
                    cls._local.set(full_key, parsed, ttl_sec=max(1, mirror_ttl))
                    if track_stats:
                        cls._track("hits", namespace)
                        cls._track("redis_hits")
                    return parsed, "REDIS"
            except Exception:
                cls._circuit_open_until = time.monotonic() + 15.0
                if track_stats:
                    cls._track("errors")

        # 3. Cache MISS -> caller fetches authoritatively from PostgreSQL
        if track_stats:
            cls._track("misses", namespace)
        return None, "MISS"

    @classmethod
    async def get_json(
        cls,
        cmp_ref_id: int,
        namespace: str,
        key: str,
        *,
        user_type_ref_id: Optional[int] = None,
        user_ref_id: Optional[int] = None,
        domain_scope: Optional[str] = None,
        track_stats: bool = True,
        l1_ttl_sec: Optional[int] = None,
    ) -> Optional[Any]:
        val, _ = await cls.get_json_with_meta(
            cmp_ref_id,
            namespace,
            key,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            domain_scope=domain_scope,
            track_stats=track_stats,
            l1_ttl_sec=l1_ttl_sec,
        )
        return val

    @classmethod
    async def set_json(
        cls,
        cmp_ref_id: int,
        namespace: str,
        key: str,
        value: Any,
        ttl_sec: int = 120,
        *,
        user_type_ref_id: Optional[int] = None,
        user_ref_id: Optional[int] = None,
        domain_scope: Optional[str] = None,
        track_stats: bool = True,
        l1_ttl_sec: Optional[int] = None,
    ) -> None:
        full_key = cls.scoped_key(
            cmp_ref_id,
            namespace,
            key,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            domain_scope=domain_scope,
        )
        r = await cls._get_redis()
        has_redis = r is not None
        effective_l1 = (
            min(int(l1_ttl_sec), int(ttl_sec))
            if l1_ttl_sec is not None
            else cls._l1_ttl(ttl_sec, redis_available=has_redis)
        )
        cls._local.set(full_key, value, ttl_sec=max(1, effective_l1))
        if track_stats:
            cls._track("writes", namespace)
        if r is not None:
            try:
                await r.setex(full_key, max(1, int(ttl_sec)), json.dumps(value, default=str))
                return
            except Exception:
                cls._circuit_open_until = time.monotonic() + 15.0
                if track_stats:
                    cls._track("errors")

    @classmethod
    async def delete(
        cls,
        cmp_ref_id: int,
        namespace: str,
        key: str,
        *,
        user_type_ref_id: Optional[int] = None,
        user_ref_id: Optional[int] = None,
        domain_scope: Optional[str] = None,
    ) -> None:
        full_key = cls.scoped_key(
            cmp_ref_id,
            namespace,
            key,
            user_type_ref_id=user_type_ref_id,
            user_ref_id=user_ref_id,
            domain_scope=domain_scope,
        )
        cls._track("invalidations", namespace)
        cls._local.delete(full_key)
        r = await cls._get_redis()
        if r is not None:
            try:
                await r.delete(full_key)
            except Exception:
                cls._circuit_open_until = time.monotonic() + 15.0
        await cls._publish_invalidation({"key": full_key})

    # ── Centralized Cross-Worker Invalidation Policies ────────────────────────
    @classmethod
    async def invalidate_company_bbps(cls, company_ref_id: int) -> int:
        cid = int(company_ref_id or 0)
        await cls.delete(cid, "bbps_ready", "v2")
        return await cls.bump_namespace_version(cid, "bbps_catalog", purge_prefix=f"cmp:{cid}:")

    @classmethod
    async def invalidate_domain(cls, domain_host: Optional[str] = None, company_ref_id: Optional[int] = None) -> None:
        if domain_host:
            clean_dom = str(domain_host).strip().lower()
            await cls.delete(0, "domain", clean_dom)
            await cls.bump_namespace_version(0, "domain_cfg", scope=clean_dom, purge_prefix=f"dom:{clean_dom}:")
        else:
            cls._local.delete_prefix(":domain:")
            await cls._publish_invalidation({"prefix": ":domain:"})
        if company_ref_id:
            await cls.invalidate_company_bbps(int(company_ref_id))

    @classmethod
    async def invalidate_roles_and_permissions(cls, company_ref_id: int = 0) -> None:
        cls._local.delete_prefix(":static_role:")
        cls._local.delete_prefix(":static_user_type:")
        cls._local.delete_prefix(":ret_ident:")
        await cls.bump_namespace_version(0, "role_perm", purge_prefix=":ret_ident:")
        if company_ref_id:
            await cls.invalidate_company_bbps(int(company_ref_id))
        await cls._publish_invalidation({"prefix": ":static_role:"})
        await cls._publish_invalidation({"prefix": ":static_user_type:"})

    @classmethod
    async def invalidate_user_auth(
        cls,
        company_ref_id: int,
        user_uuid: Optional[str] = None,
        jtis: Optional[Iterable[str]] = None,
    ) -> None:
        cid = int(company_ref_id or 0)
        if user_uuid:
            sub_str = str(user_uuid)
            cls._local.delete_prefix(f":ret_ident:{sub_str}")
            await cls.bump_namespace_version(cid, "user_auth", scope=sub_str, purge_prefix=f":ret_ident:{sub_str}")
        else:
            cls._local.delete_prefix(f"cmp:{cid}:")
            await cls._publish_invalidation({"prefix": f"cmp:{cid}:"})
        if jtis:
            for j in jtis:
                if j:
                    await cls.mark_session_revoked(cid, str(j))

    @classmethod
    async def mark_session_revoked(cls, cmp_ref_id: int, jti: str, ttl_sec: int = 86400) -> None:
        await cls.set_json(cmp_ref_id, "revoked_session", jti, {"revoked": True}, ttl_sec=ttl_sec)
        await cls.delete(0, "valid_session", str(jti))

    @classmethod
    async def is_session_revoked(cls, cmp_ref_id: int, jti: str) -> bool:
        val = await cls.get_json(cmp_ref_id, "revoked_session", jti, track_stats=False, l1_ttl_sec=60)
        return bool(val and val.get("revoked"))

    @classmethod
    async def check_rate_limit(cls, scope_key: str, limit: int, window_sec: int = 60) -> Tuple[bool, int]:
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
            return {"mode": "IN_MEMORY_FALLBACK", "configured": False, "healthy": True, "stats": cls.stats()}
        r = await cls._get_redis()
        if r is None:
            return {"mode": "IN_MEMORY_FALLBACK", "configured": True, "healthy": False, "circuit_open": True, "stats": cls.stats()}
        try:
            t0 = time.perf_counter()
            await r.ping()
            lat_ms = round((time.perf_counter() - t0) * 1000, 2)
            return {"mode": "REDIS", "configured": True, "healthy": True, "latency_ms": lat_ms, "stats": cls.stats()}
        except Exception as exc:
            cls._circuit_open_until = time.monotonic() + 15.0
            return {"mode": "IN_MEMORY_FALLBACK", "configured": True, "healthy": False, "error": str(exc)[:120], "stats": cls.stats()}
