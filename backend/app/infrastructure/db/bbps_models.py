"""
Unified Enterprise BBPS Database Models.
Single source of truth for all BBPS categories, services, vendors, mappings,
transactions (`bbps_transactions`), lifecycle histories, and audit logs.
Every table has its own BIGINT AUTO_INCREMENT PK named `<table_name>_ref_id`.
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


class BbpsVendorModel(Base):
    """Centralized BBPS vendor master scoped per company."""

    __tablename__ = "bbps_vendors"
    __table_args__ = (
        Index("idx_bbps_vendors_co_code", "company_ref_id", "vendor_code", unique=True),
        {"extend_existing": True},
    )

    bbps_vendors_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    public_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    vendor_code: Mapped[str] = mapped_column(String(50), nullable=False)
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


class BbpsCategoryModel(Base):
    """BBPS Category Master (Phase 1: CREDIT_CARD active; future categories inactive)."""

    __tablename__ = "bbps_categories"
    __table_args__ = (
        Index("idx_bbps_cat_code", "category_code", unique=True),
        {"extend_existing": True},
    )

    bbps_categories_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    category_code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    category_name: Mapped[str] = mapped_column(String(120), nullable=False)
    api_category_key: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BbpsServiceModel(Base):
    """BBPS Service Master linked to category_ref_id."""

    __tablename__ = "bbps_services"
    __table_args__ = (
        Index("idx_bbps_svc_code", "service_code", unique=True),
        {"extend_existing": True},
    )

    bbps_services_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    category_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    service_code: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    service_name: Mapped[str] = mapped_column(String(150), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BbpsBillerMasterModel(Base):
    """Unified BBPS Biller Master scoped by company, vendor, category, and service."""

    __tablename__ = "bbps_biller_master"
    __table_args__ = (
        Index("idx_bbps_biller_uniq", "company_ref_id", "vendor_ref_id", "service_ref_id", "biller_id", unique=True),
        {"extend_existing": True},
    )

    bbps_biller_master_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    vendor_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    category_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    service_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    biller_id: Mapped[str] = mapped_column(String(100), nullable=False)
    biller_name: Mapped[str] = mapped_column(String(200), nullable=False)
    icon_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    raw_biller_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BbpsVendorServiceMappingModel(Base):
    """Maps BBPS vendor to company, category, service, and optional biller."""

    __tablename__ = "bbps_vendor_service_mapping"
    __table_args__ = (
        Index("idx_bbps_vsm_lookup", "company_ref_id", "category_ref_id", "service_ref_id", "vendor_ref_id"),
        {"extend_existing": True},
    )

    bbps_vendor_service_mapping_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    vendor_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    category_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    service_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    biller_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class BbpsChargeConfigModel(Base):
    """Dynamic BBPS service/category/biller charge & GST configuration per company."""

    __tablename__ = "bbps_charge_config"
    __table_args__ = (
        Index("idx_bbps_chg_cfg_scope", "company_ref_id", "category_ref_id", "service_ref_id", "biller_ref_id"),
        {"extend_existing": True},
    )

    bbps_charge_config_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    category_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    service_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    biller_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    vendor_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    mdr_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)
    fixed_charge: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    gst_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=18.0, nullable=False)
    calc_method: Mapped[str] = mapped_column(String(30), default="PERCENT_PLUS_FIXED", nullable=False)
    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class BbpsTransactionModel(Base):
    """
    Unified BBPS Transactions Table (`bbps_transactions`) — Single Source of Truth.
    Carries all mandatory references:
    company_ref_id, user_ref_id, user_type_ref_id, vendor_ref_id, category_ref_id, service_ref_id, biller_ref_id.
    """

    __tablename__ = "bbps_transactions"
    __table_args__ = (
        Index("idx_bbps_txn_order", "order_id", unique=True),
        Index("idx_bbps_txn_company_user", "company_ref_id", "user_ref_id", "user_type_ref_id"),
        Index("idx_bbps_txn_cat_svc", "category_ref_id", "service_ref_id"),
        Index("idx_bbps_txn_vendor_biller", "vendor_ref_id", "biller_ref_id"),
        Index("idx_bbps_txn_status", "bbps_status"),
        {"extend_existing": True},
    )

    bbps_transactions_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    public_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False)
    order_id: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=DEFAULT_TENANT_ID, nullable=False)

    # Mandatory enterprise references
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, default=2, nullable=False)
    vendor_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    category_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    service_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    biller_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)

    user_uuid: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_code: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    user_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    vendor_code: Mapped[str] = mapped_column(String(50), nullable=False)
    category_name: Mapped[str] = mapped_column(String(120), nullable=False)
    service_name: Mapped[str] = mapped_column(String(150), nullable=False)
    biller_id: Mapped[str] = mapped_column(String(100), nullable=False)
    biller_name: Mapped[str] = mapped_column(String(200), nullable=False)

    masked_identifier: Mapped[str] = mapped_column(String(60), nullable=False)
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

    bill_amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    service_charge: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    gst_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    total_debit: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    mdr_config_snapshot: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)

    wallet_debit_txn_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    wallet_debit_status: Mapped[str] = mapped_column(String(30), default="NOT_STARTED", nullable=False)
    wallet_balance_before: Mapped[Optional[float]] = mapped_column(Numeric(18, 2), nullable=True)
    wallet_balance_after: Mapped[Optional[float]] = mapped_column(Numeric(18, 2), nullable=True)

    reversal_txn_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    reversal_status: Mapped[str] = mapped_column(String(30), default="NONE", nullable=False)
    reversal_amount: Mapped[Optional[float]] = mapped_column(Numeric(18, 2), nullable=True)

    bbps_operator_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    bbps_txn_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    bbps_status: Mapped[str] = mapped_column(String(30), default="FETCHED", nullable=False)
    status_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class BbpsBillFetchHistoryModel(Base):
    __tablename__ = "bbps_bill_fetch_history"
    __table_args__ = ({"extend_existing": True},)

    bbps_bill_fetch_history_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    bbps_transactions_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    vendor_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    category_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    service_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    biller_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    order_id: Mapped[str] = mapped_column(String(80), nullable=False)
    fetch_ref_id: Mapped[str] = mapped_column(String(120), nullable=False)
    request_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    response_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BbpsPaymentRequestHistoryModel(Base):
    __tablename__ = "bbps_payment_request_history"
    __table_args__ = ({"extend_existing": True},)

    bbps_payment_request_history_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    bbps_transactions_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    vendor_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    category_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    service_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    biller_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    order_id: Mapped[str] = mapped_column(String(80), nullable=False)
    vendor_txn_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    request_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    response_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    status_code: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BbpsStatusCheckHistoryModel(Base):
    __tablename__ = "bbps_status_check_history"
    __table_args__ = ({"extend_existing": True},)

    bbps_status_check_history_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    bbps_transactions_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    vendor_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    category_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    service_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    biller_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    order_id: Mapped[str] = mapped_column(String(80), nullable=False)
    checked_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    response_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BbpsReversalHistoryModel(Base):
    __tablename__ = "bbps_reversal_history"
    __table_args__ = ({"extend_existing": True},)

    bbps_reversal_history_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    bbps_transactions_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    vendor_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    category_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    service_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    biller_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    order_id: Mapped[str] = mapped_column(String(80), nullable=False)
    reversal_txn_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    reversal_amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    reversal_status: Mapped[str] = mapped_column(String(30), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BbpsTransactionAuditLogModel(Base):
    __tablename__ = "bbps_transaction_audit_logs"
    __table_args__ = ({"extend_existing": True},)

    bbps_transaction_audit_logs_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    bbps_transactions_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    vendor_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    category_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    service_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    biller_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    order_id: Mapped[str] = mapped_column(String(80), nullable=False)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    actor_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    details: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
