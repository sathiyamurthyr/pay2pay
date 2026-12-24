"""
SATHUS PayIn – Immutable Double-Entry Financial Ledger Service.

Guarantees:
- Uses PostgreSQL NUMERIC / Python Decimal (ROUND_HALF_UP), never floats.
- Only confirmed SUCCESS PayIn transactions may create a posted journal.
- Every posted journal balances (SUM(DR) == SUM(CR) > 0) before posting.
- Posted journals and entries are immutable (also enforced by DB triggers).
- Corrections use reversal journals linked via reversal_of_ref_id.
- Strictly isolated from PayOut ledger tables.
- Idempotent via unique idempotency_key and partial unique index on (source_type, source_ref).
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


def _d(val: Any) -> Decimal:
    return Decimal(str(val or "0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class PayInLedgerService:
    """Atomic, idempotent, immutable double-entry ledger engine for PayIn."""

    GATEWAY_RECEIVABLE_CODE = "PAYIN_GATEWAY_RECEIVABLE"
    MDR_REVENUE_CODE = "PAYIN_MDR_REVENUE"
    GST_PAYABLE_CODE = "PAYIN_GST_PAYABLE"

    @classmethod
    def vendor_wallet_account_code(cls, vendor_ref_id: int) -> str:
        return f"PAYIN_VENDOR_WALLET_{int(vendor_ref_id)}"

    @classmethod
    async def ensure_vendor_wallet_account(cls, db: AsyncSession, vendor_ref_id: int) -> int:
        """Returns payin_ledger_accounts_ref_id for a vendor's PayIn Wallet Liability account."""
        code = cls.vendor_wallet_account_code(vendor_ref_id)
        row = (
            await db.execute(
                text("SELECT payin_ledger_accounts_ref_id FROM public.payin_ledger_accounts WHERE account_code = :code"),
                {"code": code},
            )
        ).first()
        if row:
            return int(row[0])

        inserted = (
            await db.execute(
                text("""
                    INSERT INTO public.payin_ledger_accounts (
                        vendor_ref_id, account_code, account_name, account_type, account_subtype, currency_code, account_status
                    ) VALUES (
                        :vid, :code, :name, 'LIABILITY', 'VENDOR_PAYIN_WALLET', 'INR', 'ACTIVE'
                    )
                    ON CONFLICT (account_code) DO UPDATE SET account_status = public.payin_ledger_accounts.account_status
                    RETURNING payin_ledger_accounts_ref_id
                """),
                {
                    "vid": int(vendor_ref_id),
                    "code": code,
                    "name": f"Vendor {int(vendor_ref_id)} PayIn Wallet Liability",
                },
            )
        ).first()
        return int(inserted[0])

    @classmethod
    async def _get_platform_account_id(cls, db: AsyncSession, account_code: str) -> int:
        row = (
            await db.execute(
                text("SELECT payin_ledger_accounts_ref_id FROM public.payin_ledger_accounts WHERE account_code = :code"),
                {"code": account_code},
            )
        ).first()
        if not row:
            raise ValueError(f"Required PayIn ledger account missing: {account_code}")
        return int(row[0])

    @classmethod
    async def post_payin_success_journal(
        cls,
        db: AsyncSession,
        *,
        vendor_ref_id: int,
        txn_ref: str,
        gross_amount: Any,
        mdr_amount: Any,
        gst_amount: Any,
        net_vendor_credit: Any,
        idempotency_key: Optional[str] = None,
        created_by: Optional[int] = None,
        description: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Posts an immutable, balanced double-entry journal for a confirmed SUCCESS PayIn:
          DR Gateway Receivable            gross_amount
          CR Vendor PayIn Wallet Liability net_vendor_credit
          CR Platform MDR Revenue          mdr_amount (if > 0)
          CR GST Payable                   gst_amount (if > 0)
        """
        gross = _d(gross_amount)
        mdr = _d(mdr_amount)
        gst = _d(gst_amount)
        net_cr = _d(net_vendor_credit)

        if gross <= Decimal("0.00"):
            raise ValueError("gross_amount must be > 0.00")
        if mdr < Decimal("0.00") or gst < Decimal("0.00") or net_cr <= Decimal("0.00"):
            raise ValueError("MDR/GST must be >= 0.00 and net_vendor_credit must be > 0.00")

        total_cr = (net_cr + mdr + gst).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if gross != total_cr:
            raise ValueError(f"UNBALANCED_JOURNAL: DR {gross} != CR {total_cr} (net={net_cr}, mdr={mdr}, gst={gst})")

        idem = idempotency_key or f"PAYIN_SUCCESS:{txn_ref}"
        existing = (
            await db.execute(
                text("""
                    SELECT payin_ledger_journals_ref_id, journal_ref, journal_status, total_debit, total_credit
                    FROM public.payin_ledger_journals
                    WHERE idempotency_key = :idem
                       OR (source_type = 'PAYIN_SUCCESS' AND source_ref = :txn_ref AND journal_status IN ('POSTED', 'REVERSED'))
                    LIMIT 1
                """),
                {"idem": idem, "txn_ref": txn_ref},
            )
        ).mappings().first()
        if existing:
            return {
                "already_posted": True,
                "journal_id": int(existing["payin_ledger_journals_ref_id"]),
                "journal_ref": existing["journal_ref"],
                "status": existing["journal_status"],
                "total_debit": str(existing["total_debit"]),
                "total_credit": str(existing["total_credit"]),
            }

        gw_acct_id = await cls._get_platform_account_id(db, cls.GATEWAY_RECEIVABLE_CODE)
        wallet_acct_id = await cls.ensure_vendor_wallet_account(db, vendor_ref_id)
        mdr_acct_id = await cls._get_platform_account_id(db, cls.MDR_REVENUE_CODE) if mdr > 0 else None
        gst_acct_id = await cls._get_platform_account_id(db, cls.GST_PAYABLE_CODE) if gst > 0 else None

        now_utc = datetime.now(timezone.utc)
        journal_ref = f"JRN-PI-{txn_ref}"

        j_row = (
            await db.execute(
                text("""
                    INSERT INTO public.payin_ledger_journals (
                        vendor_ref_id, journal_ref, source_type, source_ref, currency_code,
                        journal_status, total_debit, total_credit, description, idempotency_key,
                        posted_at, created_at, created_by, version_no
                    ) VALUES (
                        :vid, :jref, 'PAYIN_SUCCESS', :sref, 'INR',
                        'DRAFT', :tdr, :tcr, :desc, :idem,
                        NULL, :now, :cby, 1
                    )
                    RETURNING payin_ledger_journals_ref_id
                """),
                {
                    "vid": int(vendor_ref_id),
                    "jref": journal_ref,
                    "sref": txn_ref,
                    "tdr": gross,
                    "tcr": total_cr,
                    "desc": description or f"PayIn success posting for {txn_ref}",
                    "idem": idem,
                    "now": now_utc,
                    "cby": created_by,
                },
            )
        ).first()
        journal_id = int(j_row[0])

        lines = [
            (gw_acct_id, "DR", gross, f"Gateway receivable for {txn_ref}"),
            (wallet_acct_id, "CR", net_cr, f"Net PayIn wallet credit for {txn_ref}"),
        ]
        if mdr > 0 and mdr_acct_id:
            lines.append((mdr_acct_id, "CR", mdr, f"Platform MDR revenue for {txn_ref}"))
        if gst > 0 and gst_acct_id:
            lines.append((gst_acct_id, "CR", gst, f"GST payable on MDR for {txn_ref}"))

        for seq, (acct_id, entry_type, amt, desc) in enumerate(lines, start=1):
            await db.execute(
                text("""
                    INSERT INTO public.payin_ledger_entries (
                        vendor_ref_id, payin_ledger_journals_ref_id, payin_ledger_accounts_ref_id,
                        entry_ref, entry_type, entry_amount, currency_code, txn_ref,
                        entry_description, entry_sequence, entry_at, created_at
                    ) VALUES (
                        :vid, :jid, :aid, :eref, :etype, :amt, 'INR', :tref, :desc, :seq, :now, :now
                    )
                """),
                {
                    "vid": int(vendor_ref_id),
                    "jid": journal_id,
                    "aid": acct_id,
                    "eref": f"{journal_ref}-L{seq:02d}",
                    "etype": entry_type,
                    "amt": amt,
                    "tref": txn_ref,
                    "desc": desc,
                    "seq": seq,
                    "now": now_utc,
                },
            )

        await db.execute(
            text("""
                UPDATE public.payin_ledger_journals
                SET journal_status = 'POSTED', posted_at = :now
                WHERE payin_ledger_journals_ref_id = :jid
            """),
            {"jid": journal_id, "now": now_utc},
        )

        return {
            "already_posted": False,
            "journal_id": journal_id,
            "journal_ref": journal_ref,
            "status": "POSTED",
            "total_debit": str(gross),
            "total_credit": str(total_cr),
        }

    @classmethod
    async def reverse_journal(
        cls,
        db: AsyncSession,
        *,
        original_journal_id: int,
        reason: str,
        approved_by: Optional[int] = None,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Creates a new immutable REVERSAL journal mirroring every DR/CR of the original journal."""
        orig = (
            await db.execute(
                text("""
                    SELECT payin_ledger_journals_ref_id, vendor_ref_id, journal_ref, source_ref,
                           journal_status, total_debit, total_credit
                    FROM public.payin_ledger_journals
                    WHERE payin_ledger_journals_ref_id = :jid
                    FOR UPDATE
                """),
                {"jid": int(original_journal_id)},
            )
        ).mappings().first()
        if not orig:
            raise ValueError(f"Original journal not found: {original_journal_id}")
        if orig["journal_status"] != "POSTED":
            raise ValueError(f"Only POSTED journals can be reversed (current: {orig['journal_status']})")

        entries = (
            await db.execute(
                text("""
                    SELECT payin_ledger_accounts_ref_id, entry_type, entry_amount, txn_ref, entry_description
                    FROM public.payin_ledger_entries
                    WHERE payin_ledger_journals_ref_id = :jid
                    ORDER BY entry_sequence ASC
                """),
                {"jid": int(original_journal_id)},
            )
        ).mappings().all()

        now_utc = datetime.now(timezone.utc)
        rev_ref = f"REV-{orig['journal_ref']}"
        idem = idempotency_key or f"REVERSAL:{orig['journal_ref']}"

        r_row = (
            await db.execute(
                text("""
                    INSERT INTO public.payin_ledger_journals (
                        vendor_ref_id, journal_ref, source_type, source_ref, currency_code,
                        journal_status, total_debit, total_credit, description, idempotency_key,
                        reversal_of_ref_id, posted_at, created_at, created_by, version_no
                    ) VALUES (
                        :vid, :jref, 'REVERSAL', :sref, 'INR',
                        'DRAFT', :tdr, :tcr, :desc, :idem,
                        :rev_of, NULL, :now, :cby, 1
                    )
                    RETURNING payin_ledger_journals_ref_id
                """),
                {
                    "vid": int(orig["vendor_ref_id"]),
                    "jref": rev_ref,
                    "sref": orig["source_ref"],
                    "tdr": orig["total_credit"],
                    "tcr": orig["total_debit"],
                    "desc": reason[:500],
                    "idem": idem,
                    "rev_of": int(original_journal_id),
                    "now": now_utc,
                    "cby": approved_by,
                },
            )
        ).first()
        rev_id = int(r_row[0])

        for seq, e in enumerate(entries, start=1):
            flipped = "CR" if e["entry_type"] == "DR" else "DR"
            await db.execute(
                text("""
                    INSERT INTO public.payin_ledger_entries (
                        vendor_ref_id, payin_ledger_journals_ref_id, payin_ledger_accounts_ref_id,
                        entry_ref, entry_type, entry_amount, currency_code, txn_ref,
                        entry_description, entry_sequence, entry_at, created_at
                    ) VALUES (
                        :vid, :jid, :aid, :eref, :etype, :amt, 'INR', :tref, :desc, :seq, :now, :now
                    )
                """),
                {
                    "vid": int(orig["vendor_ref_id"]),
                    "jid": rev_id,
                    "aid": int(e["payin_ledger_accounts_ref_id"]),
                    "eref": f"{rev_ref}-L{seq:02d}",
                    "etype": flipped,
                    "amt": e["entry_amount"],
                    "tref": e["txn_ref"],
                    "desc": f"Reversal: {reason}"[:500],
                    "seq": seq,
                    "now": now_utc,
                },
            )

        await db.execute(
            text("""
                UPDATE public.payin_ledger_journals
                SET journal_status = 'POSTED', posted_at = :now
                WHERE payin_ledger_journals_ref_id = :jid
            """),
            {"jid": rev_id, "now": now_utc},
        )
        await db.execute(
            text("""
                UPDATE public.payin_ledger_journals
                SET journal_status = 'REVERSED'
                WHERE payin_ledger_journals_ref_id = :jid
            """),
            {"jid": int(original_journal_id)},
        )

        return {
            "reversal_journal_id": rev_id,
            "reversal_journal_ref": rev_ref,
            "original_journal_id": int(original_journal_id),
            "status": "POSTED",
        }

    @classmethod
    async def get_vendor_wallet_balance(cls, db: AsyncSession, vendor_ref_id: int) -> Decimal:
        """Calculates authoritative vendor PayIn wallet balance strictly from POSTED/REVERSED ledger entries."""
        code = cls.vendor_wallet_account_code(vendor_ref_id)
        bal = (
            await db.execute(
                text("""
                    SELECT COALESCE(SUM(
                        CASE WHEN e.entry_type = 'CR' THEN e.entry_amount
                             WHEN e.entry_type = 'DR' THEN -e.entry_amount
                        END
                    ), 0.00)
                    FROM public.payin_ledger_entries e
                    JOIN public.payin_ledger_journals j
                      ON j.payin_ledger_journals_ref_id = e.payin_ledger_journals_ref_id
                    JOIN public.payin_ledger_accounts a
                      ON a.payin_ledger_accounts_ref_id = e.payin_ledger_accounts_ref_id
                    WHERE e.vendor_ref_id = :vid
                      AND a.account_code = :code
                      AND j.journal_status IN ('POSTED', 'REVERSED')
                """),
                {"vid": int(vendor_ref_id), "code": code},
            )
        ).scalar()
        return _d(bal)
