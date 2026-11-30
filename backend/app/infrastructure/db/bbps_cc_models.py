"""
Near4You Credit Card Bill Payment (BBPS) Database Models.
Strictly isolated to Near4You (company_ref_id = 1).
Supports dynamic vendor routing (EarthlyPath or other configured vendors),
service/MDR configuration, biller caching, and atomic CR/DR + reversal tracking.
"""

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

NEAR4YOU_COMPANY_REF_ID = 1
NEAR4YOU_COMPANY_ID = uuid.UUID("c1111111-1111-1111-1111-111111111111")
DEFAULT_TENANT_ID = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
PK_BIGINT = BigInteger().with_variant(Integer, "sqlite")


class BbpsVendorConfigModel(Base):
    """Dynamic BBPS vendor configuration (EarthlyPath, etc.) managed by Near4You Admin."""

    __tablename__ = "bbps_vendor_config"
    __table_args__ = (
        Index("idx_bbps_vendor_company_code", "company_ref_id", "vendor_code", unique=True),
        Index("idx_bbps_vendor_active", "company_ref_id", "is_active"),
        {"extend_existing": True},
    )

    bbps_vendor_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    public_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, default=NEAR4YOU_COMPANY_REF_ID, nullable=False)

    vendor_code: Mapped[str] = mapped_column(String(50), nullable=False)  # e.g. EARTHLYPATH
    vendor_name: Mapped[str] = mapped_column(String(120), nullable=False)
    base_url: Mapped[str] = mapped_column(String(255), nullable=False)
    authorised_key: Mapped[str] = mapped_column(Text, nullable=False)
    token_key: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class BbpsCcServiceConfigModel(Base):
    """Near4You Admin configuration for Credit Card Bill Payment charges & service toggle."""

    __tablename__ = "bbps_cc_service_config"
    __table_args__ = (
        Index("idx_bbps_cc_cfg_company", "company_ref_id", unique=True),
        {"extend_existing": True},
    )

    bbps_cc_config_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    public_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, default=NEAR4YOU_COMPANY_REF_ID, nullable=False)

    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    active_vendor_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    mdr_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)
    fixed_charge: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    gst_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=18.0, nullable=False)
    calc_method: Mapped[str] = mapped_column(String(30), default="PERCENT_PLUS_FIXED", nullable=False)

    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class BbpsCcBillerCacheModel(Base):
    """Daily cached list of Credit Card billers from active BBPS vendor."""

    __tablename__ = "bbps_cc_biller_cache"
    __table_args__ = (
        Index("idx_bbps_cc_biller_vendor", "company_ref_id", "vendor_code", "biller_id", unique=True),
        {"extend_existing": True},
    )

    bbps_biller_cache_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, default=NEAR4YOU_COMPANY_REF_ID, nullable=False)
    vendor_code: Mapped[str] = mapped_column(String(50), nullable=False)
    biller_id: Mapped[str] = mapped_column(String(100), nullable=False)
    biller_name: Mapped[str] = mapped_column(String(200), nullable=False)
    category_key: Mapped[str] = mapped_column(String(30), default="C15", nullable=False)
    category_name: Mapped[str] = mapped_column(String(100), default="Credit Card", nullable=False)
    icon_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    raw_biller_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BbpsCcTransactionModel(Base):
    """
    Authoritative Credit Card Bill Payment transaction record.
    Tracks Step 1 (Fetch), Step 4 (CR/DR Debit), Step 5 (BBPS Pay),
    Step 6 (Status Check), and Step 7 (Reversal) on a single original record.
    """

    __tablename__ = "bbps_cc_transactions"
    __table_args__ = (
        Index("idx_bbps_cc_txn_order", "order_id", unique=True),
        Index("idx_bbps_cc_txn_company_ret", "company_ref_id", "retailer_ref_id"),
        Index("idx_bbps_cc_txn_status", "bbps_status"),
        Index("idx_bbps_cc_txn_fetch_ref", "fetch_ref_id"),
        {"extend_existing": True},
    )

    bbps_cc_txn_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    public_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False)
    order_id: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, default=NEAR4YOU_COMPANY_REF_ID, nullable=False)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=DEFAULT_TENANT_ID, nullable=False)

    retailer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    retailer_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    retailer_code: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    retailer_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    vendor_code: Mapped[str] = mapped_column(String(50), nullable=False)
    service_name: Mapped[str] = mapped_column(String(100), default="Credit Card Bill Payment", nullable=False)
    biller_id: Mapped[str] = mapped_column(String(100), nullable=False)
    biller_name: Mapped[str] = mapped_column(String(200), nullable=False)

    # Masked card & customer details (never store full raw card PAN/number in plain text)
    masked_card_number: Mapped[str] = mapped_column(String(40), nullable=False)
    masked_mobile: Mapped[str] = mapped_column(String(25), nullable=False)
    customer_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    fetch_ref_id: Mapped[str] = mapped_column(String(120), nullable=False)
    bill_number: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    bill_date: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    due_date: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    bill_period: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)

    outstanding_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    min_amount_due: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    min_permissible_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    max_permissible_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)

    # Financial breakdown & config snapshot
    bill_amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    service_charge: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    gst_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    total_debit: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    mdr_config_snapshot: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)

    # CR/DR Debit & Reversal linkage
    wallet_debit_txn_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    wallet_debit_status: Mapped[str] = mapped_column(String(30), default="NOT_STARTED", nullable=False)  # NOT_STARTED | SUCCESS | FAILED
    wallet_balance_before: Mapped[Optional[float]] = mapped_column(Numeric(18, 2), nullable=True)
    wallet_balance_after: Mapped[Optional[float]] = mapped_column(Numeric(18, 2), nullable=True)

    reversal_txn_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    reversal_status: Mapped[str] = mapped_column(String(30), default="NONE", nullable=False)  # NONE | REVERSED | FAILED
    reversal_amount: Mapped[Optional[float]] = mapped_column(Numeric(18, 2), nullable=True)

    # BBPS Gateway status & refs
    bbps_operator_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    bbps_txn_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    bbps_status: Mapped[str] = mapped_column(String(30), default="FETCHED", nullable=False)  # FETCHED | DEBIT_FAILED | PENDING | SUCCESS | FAILED
    status_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Raw API audit payloads
    fetch_response_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    pay_response_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    status_response_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
