"""
Enterprise MDR & Commercial Charges Management Database Models.

Strict separation:
1. VendorCommercialChargeModel (`vendor_commercial_charges`): Internal vendor cost, audit, and profitability ONLY.
2. N4yCommercialChargeModel (`n4y_commercial_charges`): Retailer-facing Near4You commercial charges & GST.
3. CommercialChargeHistoryModel (`commercial_charge_history`): Immutable configuration change audit.
4. CommercialTransactionSnapshotModel (`commercial_transaction_snapshots`): Immutable per-transaction financial snapshot.

Every table has `<table_name>_ref_id BIGINT AUTO_INCREMENT PRIMARY KEY` per project convention.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.entities.base import Base

PK_BIGINT = BigInteger().with_variant(Integer, "sqlite")


class VendorCommercialChargeModel(Base):
    """Internal Vendor Commercial Charges — NEVER debited from retailer wallet."""

    __tablename__ = "vendor_commercial_charges"
    __table_args__ = (
        Index("idx_vcc_scope", "cmp_ref_id", "vendor_ref_id", "service_ref_id"),
        {"extend_existing": True},
    )

    vendor_commercial_charges_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    public_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False)

    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    vendor_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    service_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)

    charge_type: Mapped[str] = mapped_column(String(20), default="FIXED", nullable=False)  # FIXED | PERCENTAGE | PERCENT_PLUS_FIXED
    charge_value: Mapped[float] = mapped_column(Numeric(14, 4), default=0.0, nullable=False)
    fixed_charge: Mapped[float] = mapped_column(Numeric(14, 4), default=0.0, nullable=False)
    min_charge: Mapped[Optional[float]] = mapped_column(Numeric(14, 2), nullable=True)
    max_charge: Mapped[Optional[float]] = mapped_column(Numeric(14, 2), nullable=True)

    # Internal vendor accounting GST only — NEVER added to retailer debit
    gst_applicable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    gst_rate: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)

    effective_from: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    effective_to: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    @property
    def ref_id(self) -> int:
        return self.vendor_commercial_charges_ref_id


class N4yCommercialChargeModel(Base):
    """Near4You Commercial Charges — ONLY commercial charge debited from retailer wallet."""

    __tablename__ = "n4y_commercial_charges"
    __table_args__ = (
        Index("idx_n4ycc_scope", "cmp_ref_id", "vendor_ref_id", "service_ref_id"),
        {"extend_existing": True},
    )

    n4y_commercial_charges_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    public_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False)

    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    vendor_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    service_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)

    charge_type: Mapped[str] = mapped_column(String(20), default="FIXED", nullable=False)  # FIXED | PERCENTAGE | PERCENT_PLUS_FIXED
    charge_value: Mapped[float] = mapped_column(Numeric(14, 4), default=0.0, nullable=False)
    fixed_charge: Mapped[float] = mapped_column(Numeric(14, 4), default=0.0, nullable=False)
    min_charge: Mapped[Optional[float]] = mapped_column(Numeric(14, 2), nullable=True)
    max_charge: Mapped[Optional[float]] = mapped_column(Numeric(14, 2), nullable=True)

    gst_applicable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    gst_rate: Mapped[float] = mapped_column(Numeric(8, 4), default=18.0, nullable=False)
    tax_calc_basis: Mapped[str] = mapped_column(String(40), default="ON_N4Y_CHARGE", nullable=False)

    effective_from: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    effective_to: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    @property
    def ref_id(self) -> int:
        return self.n4y_commercial_charges_ref_id


class CompanyCommercialChargeModel(Base):
    """Company-level Commercial MDR Configuration (cmp_ref_id, service_ref_id) — NEVER added to retailer debit."""

    __tablename__ = "company_commercial_charges"
    __table_args__ = (
        Index("idx_ccc_scope", "cmp_ref_id", "service_ref_id"),
        {"extend_existing": True},
    )

    company_commercial_charges_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    public_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False)

    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    service_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)

    charge_type: Mapped[str] = mapped_column(String(20), default="FIXED", nullable=False)  # FIXED | PERCENTAGE | PERCENT_PLUS_FIXED
    charge_value: Mapped[float] = mapped_column(Numeric(14, 4), default=0.0, nullable=False)
    fixed_charge: Mapped[float] = mapped_column(Numeric(14, 4), default=0.0, nullable=False)
    min_charge: Mapped[Optional[float]] = mapped_column(Numeric(14, 2), nullable=True)
    max_charge: Mapped[Optional[float]] = mapped_column(Numeric(14, 2), nullable=True)

    gst_applicable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    gst_rate: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)

    effective_from: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    effective_to: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    @property
    def ref_id(self) -> int:
        return self.company_commercial_charges_ref_id


class CommercialChargeHistoryModel(Base):
    """Immutable audit log of all Vendor & Near4You commercial configuration changes."""

    __tablename__ = "commercial_charge_history"
    __table_args__ = (
        Index("idx_cch_scope", "charge_scope", "cmp_ref_id", "created_at"),
        {"extend_existing": True},
    )

    commercial_charge_history_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    charge_scope: Mapped[str] = mapped_column(String(20), nullable=False)  # VENDOR | COMPANY | N4Y | GST
    config_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    vendor_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    service_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    action: Mapped[str] = mapped_column(String(30), nullable=False)  # CREATE | UPDATE | TOGGLE | SEED
    actor_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    previous_snapshot: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    new_snapshot: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class CommercialTransactionSnapshotModel(Base):
    """
    Immutable per-transaction financial snapshot for Commercial Audit & Profitability.
    Retailer debit NEVER includes vendor_commercial_charge.
    """

    __tablename__ = "commercial_transaction_snapshots"
    __table_args__ = (
        Index("idx_cts_txn_ref", "txn_reference", unique=True),
        Index("idx_cts_scope_date", "cmp_ref_id", "vendor_ref_id", "service_ref_id", "created_at"),
        {"extend_existing": True},
    )

    commercial_transaction_snapshots_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    txn_reference: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)

    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    vendor_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    service_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)

    txn_amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    vendor_commercial_charge: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    vendor_gst_internal: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    company_commercial_charge: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    company_gst_internal: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    n4y_commercial_charge: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    n4y_gst_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    retailer_debit_amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    gross_commercial_margin: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)

    vendor_charge_config_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    company_charge_config_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    n4y_charge_config_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)

    txn_status: Mapped[str] = mapped_column(String(30), default="FETCHED", nullable=False, index=True)
    calculation_details: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
