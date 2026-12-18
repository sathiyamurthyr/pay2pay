"""
Server-Side Single Active Browser Tab Lease Manager
===================================================
Enforces one active browser tab per authenticated (Company, User Type, User Ref ID,
User ID, Portal, Session ID) using atomic Redis Lua compare-and-set operations,
with an asyncio-locked in-memory fallback for environments where Redis is unavailable.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import hashlib
import logging
import re
import time
from typing import Any, Dict, Optional, Tuple

from app.core.redis_cache import CentralizedCacheManager

logger = logging.getLogger("pay2pay.single_tab")

DEFAULT_TAB_LEASE_TTL_SECONDS = 35
_TAB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")

# Atomic Lua scripts for Redis multi-worker safety
_LUA_CLAIM = """
local current = redis.call('GET', KEYS[1])
if not current then
  redis.call('SET', KEYS[1], ARGV[1], 'EX', tonumber(ARGV[2]))
  return {1, ARGV[1]}
end
if current == ARGV[1] then
  redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]))
  return {1, current}
end
return {0, current}
"""

_LUA_HEARTBEAT = """
local current = redis.call('GET', KEYS[1])
if not current then
  redis.call('SET', KEYS[1], ARGV[1], 'EX', tonumber(ARGV[2]))
  return {1, ARGV[1]}
end
if current == ARGV[1] then
  redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]))
  return {1, current}
end
return {0, current}
"""

_LUA_RELEASE = """
local current = redis.call('GET', KEYS[1])
if not current then
  return {1, ''}
end
if current == ARGV[1] then
  redis.call('DEL', KEYS[1])
  return {1, ARGV[1]}
end
return {0, current}
"""


@dataclass(frozen=True)
class TabSessionScope:
    company_ref_id: int
    user_type_ref_id: int
    user_ref_id: str
    user_id: str
    portal: str
    session_id: str

    def lease_key(self) -> str:
        safe_portal = re.sub(r"[^A-Z0-9_]", "_", self.portal.upper())[:24] or "PORTAL"
        safe_user = re.sub(r"[^A-Za-z0-9_-]", "", self.user_id)[:64] or "0"
        safe_uref = re.sub(r"[^A-Za-z0-9_-]", "", self.user_ref_id)[:40] or "0"
        sess_hash = hashlib.sha256(self.session_id.encode("utf-8")).hexdigest()[:24]
        return (
            f"single_tab:v1:c{self.company_ref_id}:ut{self.user_type_ref_id}"
            f":ur{safe_uref}:u{safe_user}:p{safe_portal}:s{sess_hash}"
        )


def normalize_portal_name(portal_hint: Optional[str], payload: Optional[Dict[str, Any]] = None) -> str:
    hint = (portal_hint or "").strip().upper()
    if "ADMIN" in hint:
        return "ADMIN"
    if "RETAILER" in hint:
        return "RETAILER"
    if payload:
        roles = {str(r).upper() for r in (payload.get("roles") or [])}
        role_str = str(payload.get("role") or payload.get("user_type") or "").upper()
        utype = payload.get("user_type_ref_id")
        if (
            utype == 1
            or payload.get("is_super_admin") is True
            or role_str in ("ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "OPERATIONS_ADMIN", "COMPANY_ADMIN")
            or bool(roles.intersection({"ADMIN", "SUPER_ADMIN", "PLATFORM_ADMIN", "OPERATIONS_ADMIN", "COMPANY_ADMIN"}))
        ):
            return "ADMIN"
    return "RETAILER"


def resolve_tab_scope(payload: Dict[str, Any], portal_hint: Optional[str] = None) -> TabSessionScope:
    company_ref_id = int(payload.get("company_ref_id") or 0)
    user_type_ref_id = int(payload.get("user_type_ref_id") or 0)
    user_ref_id = str(payload.get("user_ref_id") or payload.get("retailer_ref_id") or payload.get("admin_user_ref_id") or "0")
    user_id = str(payload.get("sub") or payload.get("user_id") or "")
    portal = normalize_portal_name(portal_hint, payload)
    session_id = str(payload.get("jti") or payload.get("session_id") or f"{user_id}:{portal}")
    return TabSessionScope(
        company_ref_id=company_ref_id,
        user_type_ref_id=user_type_ref_id,
        user_ref_id=user_ref_id,
        user_id=user_id,
        portal=portal,
        session_id=session_id,
    )


def is_valid_tab_id(tab_id: Optional[str]) -> bool:
    return bool(tab_id and _TAB_ID_RE.match(tab_id.strip()))


class SingleTabLeaseManager:
    """Atomic Redis-backed lease manager with asyncio-synchronized local fallback."""

    _local_lock: Optional[asyncio.Lock] = None
    _local_leases: Dict[str, Tuple[str, float]] = {}

    @classmethod
    def _get_lock(cls) -> asyncio.Lock:
        if cls._local_lock is None:
            cls._local_lock = asyncio.Lock()
        return cls._local_lock

    @classmethod
    def clear_local_leases(cls) -> None:
        cls._local_leases.clear()

    @classmethod
    def _purge_expired_local(cls, key: str) -> None:
        entry = cls._local_leases.get(key)
        if entry and entry[1] <= time.monotonic():
            cls._local_leases.pop(key, None)

    @classmethod
    async def claim(
        cls,
        scope: TabSessionScope,
        tab_id: str,
        ttl_sec: int = DEFAULT_TAB_LEASE_TTL_SECONDS,
    ) -> Tuple[bool, str]:
        """Attempts to claim or renew ownership for `tab_id`. Returns (allowed, active_owner_tab_id)."""
        key = scope.lease_key()
        r = await CentralizedCacheManager._get_redis()
        if r is not None:
            try:
                res = await r.eval(_LUA_CLAIM, 1, key, tab_id, int(ttl_sec))
                return (bool(int(res[0])), str(res[1]))
            except Exception as exc:
                logger.warning("Redis single-tab claim fallback to in-memory: %s", exc)

        async with cls._get_lock():
            cls._purge_expired_local(key)
            existing = cls._local_leases.get(key)
            if not existing or existing[0] == tab_id:
                cls._local_leases[key] = (tab_id, time.monotonic() + ttl_sec)
                return (True, tab_id)
            return (False, existing[0])

    @classmethod
    async def heartbeat(
        cls,
        scope: TabSessionScope,
        tab_id: str,
        ttl_sec: int = DEFAULT_TAB_LEASE_TTL_SECONDS,
    ) -> Tuple[bool, str]:
        """Refreshes active-tab TTL if `tab_id` owns the lease (or claims if expired after brief drop)."""
        key = scope.lease_key()
        r = await CentralizedCacheManager._get_redis()
        if r is not None:
            try:
                res = await r.eval(_LUA_HEARTBEAT, 1, key, tab_id, int(ttl_sec))
                return (bool(int(res[0])), str(res[1]))
            except Exception as exc:
                logger.warning("Redis single-tab heartbeat fallback: %s", exc)

        async with cls._get_lock():
            cls._purge_expired_local(key)
            existing = cls._local_leases.get(key)
            if not existing or existing[0] == tab_id:
                cls._local_leases[key] = (tab_id, time.monotonic() + ttl_sec)
                return (True, tab_id)
            return (False, existing[0])

    @classmethod
    async def release(cls, scope: TabSessionScope, tab_id: str) -> Tuple[bool, str]:
        """Releases ownership ONLY if `tab_id` is the current owner."""
        key = scope.lease_key()
        r = await CentralizedCacheManager._get_redis()
        if r is not None:
            try:
                res = await r.eval(_LUA_RELEASE, 1, key, tab_id)
                return (bool(int(res[0])), str(res[1] or ""))
            except Exception as exc:
                logger.warning("Redis single-tab release fallback: %s", exc)

        async with cls._get_lock():
            cls._purge_expired_local(key)
            existing = cls._local_leases.get(key)
            if not existing:
                return (True, "")
            if existing[0] == tab_id:
                cls._local_leases.pop(key, None)
                return (True, tab_id)
            return (False, existing[0])

    @classmethod
    async def get_owner(cls, scope: TabSessionScope) -> Optional[str]:
        """Returns active owning tab_id if a non-expired lease exists, else None."""
        key = scope.lease_key()
        r = await CentralizedCacheManager._get_redis()
        if r is not None:
            try:
                owner = await r.get(key)
                return str(owner) if owner else None
            except Exception as exc:
                logger.warning("Redis single-tab get_owner fallback: %s", exc)

        async with cls._get_lock():
            cls._purge_expired_local(key)
            existing = cls._local_leases.get(key)
            return existing[0] if existing else None

    @classmethod
    async def force_clear_scope(cls, scope: TabSessionScope) -> None:
        """Clears active tab lease when a user logs out cleanly."""
        key = scope.lease_key()
        r = await CentralizedCacheManager._get_redis()
        if r is not None:
            try:
                await r.delete(key)
            except Exception:
                pass
        async with cls._get_lock():
            cls._local_leases.pop(key, None)
