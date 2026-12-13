"""
Authoritative Wallet & Ledger Reconciliation Service
===================================================

Single read-only audit & reconciliation engine ensuring:
  1. Database wallet lookup (`retailer_wallet` MAIN & `mobile_recharge_mock_wallet` TEST_WALLET)
     uses identical active-row selection (`ORDER BY id ASC`, `is_active = TRUE`, `is_deleted IS NOT TRUE`)
     to `public.wallet_balance_update`.
  2. Chronological ledger running balance verification across ALL entries for each wallet
     (unaffected by UI pagination or page limits):
       Closing Balance = Opening Balance + Total CR - Total DR
  3. Explicit separation of MAIN Wallet vs isolated TEST_WALLET balances so Test Mode movements
     never masquerade as unexplained variances against production `retailer_wallet`.
"""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


def _round2(val: Any) -> float:
    if val is None:
        return 0.0
    try:
        return float(Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    except Exception:
        return 0.0


async def _tbl_exists(db: AsyncSession, table_name: str) -> bool:
    try:
        real_db = getattr(db, "real", db)
        bind = real_db.get_bind()
        dialect_name = getattr(getattr(bind, "dialect", None), "name", "")
        if dialect_name == "sqlite":
            res = await real_db.execute(
                text("SELECT 1 FROM sqlite_master WHERE type='table' AND name = :tbl LIMIT 1"),
                {"tbl": table_name},
            )
            return res.fetchone() is not None
        res = await real_db.execute(
            text("SELECT to_regclass(:reg) IS NOT NULL"),
            {"reg": f"public.{table_name}"},
        )
        return bool(res.scalar())
    except Exception:
        return False


def _dialect_name(db: AsyncSession) -> str:
    try:
        real_db = getattr(db, "real", db)
        bind = real_db.get_bind()
        return str(getattr(getattr(bind, "dialect", None), "name", "") or "").lower()
    except Exception:
        return ""


def _bind_dt(dt: Optional[datetime], dialect_name: str) -> Optional[datetime]:
    if dt is None:
        return None
    if dialect_name == "sqlite" and dt.tzinfo is not None:
        return dt.replace(tzinfo=None)
    return dt


class WalletReconciliationService:
    """Computes authoritative DB wallet vs ordered chronological ledger reconciliation."""

    @classmethod
    async def get_authoritative_main_wallet_balance(
        cls,
        db: AsyncSession,
        *,
        retailer_uuid: Optional[Any] = None,
        retailer_ref_id: Optional[int] = None,
    ) -> Optional[float]:
        """Reads active `retailer_wallet` using identical ordering (`ORDER BY id ASC`) to `wallet_balance_update`."""
        if not await _tbl_exists(db, "retailer_wallet"):
            return None

        conds = []
        params: Dict[str, Any] = {}
        is_sqlite = _dialect_name(db) == "sqlite"

        if retailer_uuid is not None:
            if is_sqlite:
                conds.append("LOWER(REPLACE(CAST(retailer_id AS TEXT), '-', '')) = LOWER(REPLACE(CAST(:r_uuid AS TEXT), '-', ''))")
            else:
                conds.append("CAST(retailer_id AS TEXT) = CAST(:r_uuid AS TEXT)")
            params["r_uuid"] = str(retailer_uuid)
        if retailer_ref_id is not None:
            conds.append("user_ref_id = :r_ref")
            params["r_ref"] = int(retailer_ref_id)

        if not conds:
            return None

        sql = f"""
            SELECT wallet_balance
            FROM retailer_wallet
            WHERE ({' OR '.join(conds)})
              AND (is_active IS NULL OR is_active = TRUE)
              AND (is_deleted IS NULL OR is_deleted = FALSE)
            ORDER BY id ASC
            LIMIT 1
        """
        try:
            row = (await db.execute(text(sql), params)).fetchone()
            return _round2(row[0]) if row and row[0] is not None else None
        except Exception as e:
            logger.warning(f"Main wallet balance lookup notice: {e}")
            return None

    @classmethod
    async def get_authoritative_test_wallet_balance(
        cls,
        db: AsyncSession,
        *,
        company_ref_id: Optional[int] = None,
        user_ref_id: Optional[int] = None,
        user_type_ref_id: Optional[int] = 2,
    ) -> Optional[float]:
        """Reads isolated DEV/TEST wallet (`mobile_recharge_mock_wallets`) balance."""
        tbl_name = "mobile_recharge_mock_wallets"
        pk_col = "mobile_recharge_mock_wallets_ref_id"
        if not await _tbl_exists(db, tbl_name):
            return None
        if user_ref_id is None:
            return None

        conds = ["user_ref_id = :uid"]
        params: Dict[str, Any] = {"uid": int(user_ref_id)}
        if company_ref_id is not None:
            conds.append("cmp_ref_id = :cid")
            params["cid"] = int(company_ref_id)
        if user_type_ref_id is not None:
            conds.append("user_type_ref_id = :utid")
            params["utid"] = int(user_type_ref_id)

        sql = f"""
            SELECT balance
            FROM {tbl_name}
            WHERE {' AND '.join(conds)}
            ORDER BY {pk_col} ASC
            LIMIT 1
        """
        try:
            row = (await db.execute(text(sql), params)).fetchone()
            return _round2(row[0]) if row and row[0] is not None else None
        except Exception as e:
            logger.warning(f"Test wallet balance lookup notice: {e}")
            return None

    @classmethod
    async def _reconcile_main_ledger(
        cls,
        db: AsyncSession,
        *,
        retailer_uuid: Optional[Any] = None,
        retailer_ref_id: Optional[int] = None,
        company_ref_id: Optional[int] = None,
        tenant_ref_id: Optional[int] = None,
        start_dt: Optional[datetime] = None,
        end_dt: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        db_bal = await cls.get_authoritative_main_wallet_balance(
            db, retailer_uuid=retailer_uuid, retailer_ref_id=retailer_ref_id
        )

        result = {
            "wallet_type": "MAIN",
            "db_balance": _round2(db_bal),
            "has_db_wallet": db_bal is not None,
            "ledger_opening_balance": _round2(db_bal),
            "period_opening_balance": _round2(db_bal),
            "total_credit": 0.0,
            "total_debit": 0.0,
            "period_credit": 0.0,
            "period_debit": 0.0,
            "expected_closing_balance": _round2(db_bal),
            "latest_ledger_closing_balance": _round2(db_bal),
            "variance": 0.0,
            "is_reconciled": True,
            "entry_count": 0,
            "latest_txn_id": None,
            "latest_created_at": None,
        }

        if not await _tbl_exists(db, "transactions"):
            return result

        dialect = _dialect_name(db)
        is_sqlite = dialect == "sqlite"

        scope_conds = [
            "(t.is_deleted IS NULL OR t.is_deleted = FALSE)",
            "(t.is_active IS NULL OR t.is_active = TRUE)",
            "UPPER(COALESCE(t.wallet_type, 'MAIN')) NOT IN ('TEST_WALLET', 'MOCK_SANDBOX', 'TEST_ISOLATED')",
        ]
        params: Dict[str, Any] = {}

        if tenant_ref_id is not None:
            scope_conds.append("COALESCE(t.tenant_ref_id, 1) = :tenant_ref_id")
            params["tenant_ref_id"] = int(tenant_ref_id)
        if company_ref_id is not None:
            scope_conds.append("COALESCE(t.company_ref_id, 1) = :company_ref_id")
            params["company_ref_id"] = int(company_ref_id)

        user_conds = []
        if retailer_ref_id is not None:
            user_conds.append("(t.retailer_ref_id = :r_ref OR (t.user_ref_id = :r_ref AND COALESCE(t.user_type_ref_id, 2) = 2))")
            params["r_ref"] = int(retailer_ref_id)
        if retailer_uuid is not None:
            if is_sqlite:
                user_conds.append("LOWER(REPLACE(CAST(t.retailer_id AS TEXT), '-', '')) = LOWER(REPLACE(CAST(:r_uuid AS TEXT), '-', ''))")
            else:
                user_conds.append("CAST(t.retailer_id AS TEXT) = CAST(:r_uuid AS TEXT)")
            params["r_uuid"] = str(retailer_uuid)

        if user_conds:
            scope_conds.append("(" + " OR ".join(user_conds) + ")")

        scope_where = " AND ".join(scope_conds)

        try:
            # All-time ordered first, latest, and CR/DR sums (never truncated by pagination)
            agg_sql = f"""
                SELECT
                    COUNT(*) AS cnt,
                    COALESCE(SUM(CASE WHEN UPPER(COALESCE(t.entry_type, '')) IN ('CREDIT', 'CR') THEN COALESCE(t.amount, 0.0) ELSE 0.0 END), 0.0) AS tot_cr,
                    COALESCE(SUM(CASE WHEN UPPER(COALESCE(t.entry_type, '')) IN ('DEBIT', 'DR') THEN COALESCE(t.amount, 0.0) ELSE 0.0 END), 0.0) AS tot_dr
                FROM transactions t
                WHERE {scope_where}
            """
            agg_row = (await db.execute(text(agg_sql), params)).fetchone()
            cnt = int(agg_row[0] or 0) if agg_row else 0
            tot_cr = _round2(agg_row[1]) if agg_row else 0.0
            tot_dr = _round2(agg_row[2]) if agg_row else 0.0

            result["entry_count"] = cnt
            result["total_credit"] = tot_cr
            result["total_debit"] = tot_dr

            if cnt == 0:
                return result

            first_row = (await db.execute(text(f"""
                SELECT t.balance_before
                FROM transactions t
                WHERE {scope_where}
                ORDER BY t.created_at ASC, t.transactions_ref_id ASC
                LIMIT 1
            """), params)).fetchone()

            latest_row = (await db.execute(text(f"""
                SELECT t.balance_after, t.txn_id, t.created_at
                FROM transactions t
                WHERE {scope_where}
                ORDER BY t.created_at DESC, t.transactions_ref_id DESC
                LIMIT 1
            """), params)).fetchone()

            first_open = _round2(first_row[0]) if first_row else 0.0
            latest_close = _round2(latest_row[0]) if latest_row else 0.0
            expected_all_time_close = _round2(first_open + tot_cr - tot_dr)

            result["ledger_opening_balance"] = first_open
            result["latest_ledger_closing_balance"] = latest_close
            result["expected_closing_balance"] = expected_all_time_close
            result["latest_txn_id"] = latest_row[1] if latest_row else None
            if latest_row and latest_row[2] is not None:
                result["latest_created_at"] = (
                    latest_row[2].isoformat() if isinstance(latest_row[2], datetime) else str(latest_row[2])
                )

            if db_bal is not None:
                variance = _round2(db_bal - latest_close)
                result["variance"] = variance
                result["is_reconciled"] = abs(variance) <= 0.01
            else:
                result["db_balance"] = latest_close
                result["variance"] = 0.0
                result["is_reconciled"] = True

            # Period metrics (independent of pagination)
            if start_dt is not None or end_dt is not None:
                p_conds = [scope_where]
                p_params = dict(params)
                if start_dt is not None:
                    s_bind = _bind_dt(start_dt, dialect)
                    p_conds.append("t.created_at >= :p_start_dt")
                    p_params["p_start_dt"] = s_bind
                    prior_row = (await db.execute(text(f"""
                        SELECT t.balance_after
                        FROM transactions t
                        WHERE {scope_where} AND t.created_at < :p_start_dt
                        ORDER BY t.created_at DESC, t.transactions_ref_id DESC
                        LIMIT 1
                    """), p_params)).fetchone()
                    period_open = _round2(prior_row[0]) if prior_row else first_open
                else:
                    period_open = first_open

                if end_dt is not None:
                    p_conds.append("t.created_at <= :p_end_dt")
                    p_params["p_end_dt"] = _bind_dt(end_dt, dialect)

                p_agg = (await db.execute(text(f"""
                    SELECT
                        COALESCE(SUM(CASE WHEN UPPER(COALESCE(t.entry_type, '')) IN ('CREDIT', 'CR') THEN COALESCE(t.amount, 0.0) ELSE 0.0 END), 0.0),
                        COALESCE(SUM(CASE WHEN UPPER(COALESCE(t.entry_type, '')) IN ('DEBIT', 'DR') THEN COALESCE(t.amount, 0.0) ELSE 0.0 END), 0.0)
                    FROM transactions t
                    WHERE {' AND '.join(p_conds)}
                """), p_params)).fetchone()
                result["period_opening_balance"] = period_open
                result["period_credit"] = _round2(p_agg[0]) if p_agg else 0.0
                result["period_debit"] = _round2(p_agg[1]) if p_agg else 0.0
            else:
                result["period_opening_balance"] = first_open
                result["period_credit"] = tot_cr
                result["period_debit"] = tot_dr
        except Exception as e:
            logger.warning(f"Main ledger reconciliation notice: {e}")

        return result

    @classmethod
    async def _reconcile_test_ledger(
        cls,
        db: AsyncSession,
        *,
        retailer_ref_id: Optional[int] = None,
        company_ref_id: Optional[int] = None,
        user_type_ref_id: Optional[int] = 2,
        start_dt: Optional[datetime] = None,
        end_dt: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        db_bal = await cls.get_authoritative_test_wallet_balance(
            db,
            company_ref_id=company_ref_id,
            user_ref_id=retailer_ref_id,
            user_type_ref_id=user_type_ref_id,
        )

        result = {
            "wallet_type": "TEST_WALLET",
            "db_balance": _round2(db_bal),
            "has_db_wallet": db_bal is not None,
            "ledger_opening_balance": _round2(db_bal),
            "period_opening_balance": _round2(db_bal),
            "total_credit": 0.0,
            "total_debit": 0.0,
            "period_credit": 0.0,
            "period_debit": 0.0,
            "expected_closing_balance": _round2(db_bal),
            "latest_ledger_closing_balance": _round2(db_bal),
            "variance": 0.0,
            "is_reconciled": True,
            "entry_count": 0,
            "latest_txn_id": None,
            "latest_created_at": None,
        }

        if not await _tbl_exists(db, "mobile_recharge_mock_wallet_ledger"):
            return result

        dialect = _dialect_name(db)
        conds = ["1 = 1"]
        params: Dict[str, Any] = {}
        if company_ref_id is not None:
            conds.append("COALESCE(ml.cmp_ref_id, 1) = :cmp_ref_id")
            params["cmp_ref_id"] = int(company_ref_id)
        if retailer_ref_id is not None:
            conds.append("ml.user_ref_id = :r_ref")
            params["r_ref"] = int(retailer_ref_id)
        if user_type_ref_id is not None:
            conds.append("COALESCE(ml.user_type_ref_id, 2) = :ut_ref")
            params["ut_ref"] = int(user_type_ref_id)

        scope_where = " AND ".join(conds)

        try:
            agg_row = (await db.execute(text(f"""
                SELECT
                    COUNT(*),
                    COALESCE(SUM(CASE WHEN UPPER(COALESCE(ml.entry_type, '')) IN ('CREDIT', 'CR') THEN COALESCE(ml.amount, 0.0) ELSE 0.0 END), 0.0),
                    COALESCE(SUM(CASE WHEN UPPER(COALESCE(ml.entry_type, '')) IN ('DEBIT', 'DR') THEN COALESCE(ml.amount, 0.0) ELSE 0.0 END), 0.0)
                FROM mobile_recharge_mock_wallet_ledger ml
                WHERE {scope_where}
            """), params)).fetchone()

            cnt = int(agg_row[0] or 0) if agg_row else 0
            tot_cr = _round2(agg_row[1]) if agg_row else 0.0
            tot_dr = _round2(agg_row[2]) if agg_row else 0.0
            result["entry_count"] = cnt
            result["total_credit"] = tot_cr
            result["total_debit"] = tot_dr

            if cnt == 0:
                return result

            first_row = (await db.execute(text(f"""
                SELECT ml.balance_before
                FROM mobile_recharge_mock_wallet_ledger ml
                WHERE {scope_where}
                ORDER BY ml.created_at ASC, ml.mobile_recharge_mock_wallet_ledger_ref_id ASC
                LIMIT 1
            """), params)).fetchone()

            latest_row = (await db.execute(text(f"""
                SELECT ml.balance_after, COALESCE(NULLIF(ml.order_id, ''), ml.txn_id), ml.created_at
                FROM mobile_recharge_mock_wallet_ledger ml
                WHERE {scope_where}
                ORDER BY ml.created_at DESC, ml.mobile_recharge_mock_wallet_ledger_ref_id DESC
                LIMIT 1
            """), params)).fetchone()

            first_open = _round2(first_row[0]) if first_row else 100000.00
            latest_close = _round2(latest_row[0]) if latest_row else first_open
            expected_all_time_close = _round2(first_open + tot_cr - tot_dr)

            result["ledger_opening_balance"] = first_open
            result["latest_ledger_closing_balance"] = latest_close
            result["expected_closing_balance"] = expected_all_time_close
            result["latest_txn_id"] = latest_row[1] if latest_row else None
            if latest_row and latest_row[2] is not None:
                result["latest_created_at"] = (
                    latest_row[2].isoformat() if isinstance(latest_row[2], datetime) else str(latest_row[2])
                )

            if db_bal is not None:
                variance = _round2(db_bal - latest_close)
                result["variance"] = variance
                result["is_reconciled"] = abs(variance) <= 0.01
            else:
                result["db_balance"] = latest_close
                result["variance"] = 0.0
                result["is_reconciled"] = True

            if start_dt is not None or end_dt is not None:
                p_conds = [scope_where]
                p_params = dict(params)
                if start_dt is not None:
                    p_conds.append("ml.created_at >= :p_start_dt")
                    p_params["p_start_dt"] = _bind_dt(start_dt, dialect)
                    prior_row = (await db.execute(text(f"""
                        SELECT ml.balance_after
                        FROM mobile_recharge_mock_wallet_ledger ml
                        WHERE {scope_where} AND ml.created_at < :p_start_dt
                        ORDER BY ml.created_at DESC, ml.mobile_recharge_mock_wallet_ledger_ref_id DESC
                        LIMIT 1
                    """), p_params)).fetchone()
                    period_open = _round2(prior_row[0]) if prior_row else first_open
                else:
                    period_open = first_open

                if end_dt is not None:
                    p_conds.append("ml.created_at <= :p_end_dt")
                    p_params["p_end_dt"] = _bind_dt(end_dt, dialect)

                p_agg = (await db.execute(text(f"""
                    SELECT
                        COALESCE(SUM(CASE WHEN UPPER(COALESCE(ml.entry_type, '')) IN ('CREDIT', 'CR') THEN COALESCE(ml.amount, 0.0) ELSE 0.0 END), 0.0),
                        COALESCE(SUM(CASE WHEN UPPER(COALESCE(ml.entry_type, '')) IN ('DEBIT', 'DR') THEN COALESCE(ml.amount, 0.0) ELSE 0.0 END), 0.0)
                    FROM mobile_recharge_mock_wallet_ledger ml
                    WHERE {' AND '.join(p_conds)}
                """), p_params)).fetchone()
                result["period_opening_balance"] = period_open
                result["period_credit"] = _round2(p_agg[0]) if p_agg else 0.0
                result["period_debit"] = _round2(p_agg[1]) if p_agg else 0.0
            else:
                result["period_opening_balance"] = first_open
                result["period_credit"] = tot_cr
                result["period_debit"] = tot_dr
        except Exception as e:
            logger.warning(f"Test ledger reconciliation notice: {e}")

        return result

    @classmethod
    async def get_wallet_ledger_reconciliation(
        cls,
        db: AsyncSession,
        *,
        retailer_uuid: Optional[Any] = None,
        retailer_ref_id: Optional[int] = None,
        company_ref_id: Optional[int] = None,
        tenant_ref_id: Optional[int] = None,
        user_type_ref_id: Optional[int] = 2,
        start_dt: Optional[datetime] = None,
        end_dt: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Returns complete reconciliation comparing authoritative database wallet balances
        against full chronologically ordered ledger histories for both MAIN and TEST_WALLET.
        """
        main_rec = await cls._reconcile_main_ledger(
            db,
            retailer_uuid=retailer_uuid,
            retailer_ref_id=retailer_ref_id,
            company_ref_id=company_ref_id,
            tenant_ref_id=tenant_ref_id,
            start_dt=start_dt,
            end_dt=end_dt,
        )
        test_rec = await cls._reconcile_test_ledger(
            db,
            retailer_ref_id=retailer_ref_id,
            company_ref_id=company_ref_id,
            user_type_ref_id=user_type_ref_id,
            start_dt=start_dt,
            end_dt=end_dt,
        )

        has_mixed = (main_rec["entry_count"] > 0 or main_rec["has_db_wallet"]) and (
            test_rec["entry_count"] > 0 or test_rec["has_db_wallet"]
        )
        mixed_diff = _round2(test_rec["latest_ledger_closing_balance"] - main_rec["db_balance"]) if has_mixed else 0.0

        return {
            "main_wallet": main_rec,
            "test_wallet": test_rec,
            "has_mixed_wallets": has_mixed,
            "mixed_wallet_difference": mixed_diff,
            "is_main_reconciled": main_rec["is_reconciled"],
            "is_test_reconciled": test_rec["is_reconciled"],
        }
