"""
Mobile Recharge Enterprise Database Models (Prepaid & Postpaid via EarthlyPath).

Conventions:
- Every table uses `<table_name>_ref_id BIGINT AUTO_INCREMENT` (SQLite Integer variant for tests) as primary key.
- Every operational, configuration, fetch, transaction, and audit table carries:
  `cmp_ref_id`, `user_type_ref_id`, and `user_ref_id` for strict multi-tenant & user isolation.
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


class MobileRechargeVendorConfigModel(Base):
    """Per-company provider configuration and credentials for Mobile Recharge."""

    __tablename__ = "mobile_recharge_vendor_config"
    __table_args__ = (
        Index("idx_mr_vc_scope", "cmp_ref_id", "vendor_code", unique=True),
        Index("idx_mr_vc_user_scope", "cmp_ref_id", "user_type_ref_id", "user_ref_id"),
        {"extend_existing": True},
    )

    mobile_recharge_vendor_config_ref_id: Mapped[int] = mapped_column(
        PK_BIGINT, primary_key=True, autoincrement=True
    )
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False
    )
    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False, index=True)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False, index=True)

    vendor_code: Mapped[str] = mapped_column(String(50), default="EARTHLYPATH", nullable=False)
    vendor_name: Mapped[str] = mapped_column(String(120), default="EarthlyPath", nullable=False)
    base_url: Mapped[str] = mapped_column(
        String(255), default="https://api.Earthlypath.com/api", nullable=False
    )
    authorised_key: Mapped[str] = mapped_column(Text, default="", nullable=False)
    token_key: Mapped[str] = mapped_column(Text, default="", nullable=False)
    callback_secret: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class MobileRechargeOperatorModel(Base):
    """Per-company Telecom Operator master mapping internal operator codes to EarthlyPath OpCode/operatorCode."""

    __tablename__ = "mobile_recharge_operators"
    __table_args__ = (
        Index(
            "idx_mr_op_scope_code",
            "cmp_ref_id",
            "service_mode",
            "operator_code",
            unique=True,
        ),
        Index("idx_mr_op_user_scope", "cmp_ref_id", "user_type_ref_id", "user_ref_id"),
        {"extend_existing": True},
    )

    mobile_recharge_operators_ref_id: Mapped[int] = mapped_column(
        PK_BIGINT, primary_key=True, autoincrement=True
    )
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False
    )
    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False, index=True)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False, index=True)

    service_mode: Mapped[str] = mapped_column(String(20), nullable=False, index=True)  # PREPAID | POSTPAID
    operator_code: Mapped[str] = mapped_column(String(50), nullable=False)
    operator_name: Mapped[str] = mapped_column(String(120), nullable=False)
    earthlypath_op_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    vendor_code: Mapped[str] = mapped_column(String(50), default="EARTHLYPATH", nullable=False)
    is_verified_code: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    supports_plan_fetch: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    supports_bill_fetch: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    min_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=10.00, nullable=False)
    max_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=50000.00, nullable=False)
    logo_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    display_order: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class MobileRechargeCircleModel(Base):
    """EarthlyPath documented telecom circle master (CircleId 1..40) scoped per company."""

    __tablename__ = "mobile_recharge_circles"
    __table_args__ = (
        Index("idx_mr_circle_scope", "cmp_ref_id", "circle_id", unique=True),
        Index("idx_mr_circle_user_scope", "cmp_ref_id", "user_type_ref_id", "user_ref_id"),
        {"extend_existing": True},
    )

    mobile_recharge_circles_ref_id: Mapped[int] = mapped_column(
        PK_BIGINT, primary_key=True, autoincrement=True
    )
    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False, index=True)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False, index=True)

    circle_id: Mapped[str] = mapped_column(String(20), nullable=False)
    circle_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    display_order: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class MobileRechargeRuleConfigModel(Base):
    """Per-company, per-user-type commission, fee, GST, and limit rules for Prepaid & Postpaid."""

    __tablename__ = "mobile_recharge_rule_configs"
    __table_args__ = (
        Index(
            "idx_mr_rule_scope",
            "cmp_ref_id",
            "user_type_ref_id",
            "service_mode",
            "operator_code",
        ),
        {"extend_existing": True},
    )

    mobile_recharge_rule_configs_ref_id: Mapped[int] = mapped_column(
        PK_BIGINT, primary_key=True, autoincrement=True
    )
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False
    )
    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, default=2, nullable=False, index=True)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False, index=True)

    service_mode: Mapped[str] = mapped_column(String(20), nullable=False, index=True)  # PREPAID | POSTPAID
    operator_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    is_service_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allow_custom_prepaid_amount: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    commission_type: Mapped[str] = mapped_column(String(20), default="PERCENTAGE", nullable=False)  # NONE | PERCENTAGE | FIXED
    commission_value: Mapped[float] = mapped_column(Numeric(10, 4), default=0.0, nullable=False)

    # Vendor & Company Commercial Commission Configuration (editable per company & operator)
    vendor_commission_type: Mapped[str] = mapped_column(String(20), default="PERCENTAGE", nullable=False)
    vendor_commission_value: Mapped[float] = mapped_column(Numeric(10, 4), default=0.0, nullable=False)
    vendor_gst_applicable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    vendor_gst_rate: Mapped[float] = mapped_column(Numeric(6, 2), default=18.0, nullable=False)

    company_commission_type: Mapped[str] = mapped_column(String(20), default="PERCENTAGE", nullable=False)
    company_commission_value: Mapped[float] = mapped_column(Numeric(10, 4), default=0.0, nullable=False)
    company_gst_applicable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    company_gst_rate: Mapped[float] = mapped_column(Numeric(6, 2), default=18.0, nullable=False)

    fee_type: Mapped[str] = mapped_column(String(25), default="NONE", nullable=False)  # NONE | PERCENTAGE | FIXED | PERCENT_PLUS_FIXED
    fee_value: Mapped[float] = mapped_column(Numeric(10, 4), default=0.0, nullable=False)
    fixed_fee: Mapped[float] = mapped_column(Numeric(10, 2), default=0.0, nullable=False)
    gst_percent: Mapped[float] = mapped_column(Numeric(6, 2), default=18.0, nullable=False)

    min_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=10.0, nullable=False)
    max_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=50000.0, nullable=False)

    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class MobileRechargePlanCacheModel(Base):
    """Verified provider plans returned from EarthlyPath /PlanFetchApi for strict Prepaid plan matching."""

    __tablename__ = "mobile_recharge_plan_cache"
    __table_args__ = (
        Index(
            "idx_mr_plan_lookup",
            "cmp_ref_id",
            "operator_code",
            "circle_id",
            "amount",
        ),
        Index("idx_mr_plan_user_scope", "cmp_ref_id", "user_type_ref_id", "user_ref_id"),
        {"extend_existing": True},
    )

    mobile_recharge_plan_cache_ref_id: Mapped[int] = mapped_column(
        PK_BIGINT, primary_key=True, autoincrement=True
    )
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False
    )
    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)

    operator_code: Mapped[str] = mapped_column(String(50), nullable=False)
    earthlypath_op_code: Mapped[str] = mapped_column(String(50), nullable=False)
    circle_id: Mapped[str] = mapped_column(String(20), nullable=False)
    category_name: Mapped[str] = mapped_column(String(100), nullable=False)
    plan_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    validity: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    last_update: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    raw_plan_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)

    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class MobileRechargeBillFetchModel(Base):
    """Persisted Postpaid bill fetch verification lock returned from EarthlyPath /DoPostpaidBillFetch."""

    __tablename__ = "mobile_recharge_bill_fetches"
    __table_args__ = (
        Index("idx_mr_bf_ref", "fetch_reference", unique=True),
        Index("idx_mr_bf_user_scope", "cmp_ref_id", "user_type_ref_id", "user_ref_id"),
        {"extend_existing": True},
    )

    mobile_recharge_bill_fetches_ref_id: Mapped[int] = mapped_column(
        PK_BIGINT, primary_key=True, autoincrement=True
    )
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False
    )
    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    retailer_uuid: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)

    fetch_reference: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    mobile_number: Mapped[str] = mapped_column(String(20), nullable=False)
    operator_code: Mapped[str] = mapped_column(String(50), nullable=False)
    earthlypath_op_code: Mapped[str] = mapped_column(String(50), nullable=False)

    bill_validation_id: Mapped[str] = mapped_column(String(120), nullable=False)
    consumer_no: Mapped[str] = mapped_column(String(60), nullable=False)
    consumer_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    bill_date: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    due_date: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    bill_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    service_fee: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    gst_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    commission_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    vendor_commission_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    vendor_gst_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    company_commission_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    company_gst_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    total_debit_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)

    is_consumed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consumed_order_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    execution_environment: Mapped[str] = mapped_column(String(20), default="PROD", nullable=False)
    execution_mode: Mapped[str] = mapped_column(String(20), default="LIVE", nullable=False)
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    raw_response: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class MobileRechargeTransactionModel(Base):
    """Authoritative transaction store for Mobile Prepaid Recharge & Postpaid Bill Payment."""

    __tablename__ = "mobile_recharge_transactions"
    __table_args__ = (
        Index("idx_mr_txn_order", "order_id", unique=True),
        Index(
            "idx_mr_txn_idemp_scope",
            "cmp_ref_id",
            "user_type_ref_id",
            "user_ref_id",
            "idempotency_key",
            unique=True,
        ),
        Index("idx_mr_txn_scope_created", "cmp_ref_id", "user_type_ref_id", "user_ref_id", "created_at"),
        Index("idx_mr_txn_status", "status"),
        {"extend_existing": True},
    )

    mobile_recharge_transactions_ref_id: Mapped[int] = mapped_column(
        PK_BIGINT, primary_key=True, autoincrement=True
    )
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False
    )
    order_id: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    # Mandatory enterprise tenant & user isolation identifiers
    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)

    retailer_uuid: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    retailer_code: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    retailer_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    actor_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    service_mode: Mapped[str] = mapped_column(String(20), nullable=False)  # PREPAID | POSTPAID
    mobile_number: Mapped[str] = mapped_column(String(20), nullable=False)
    masked_mobile: Mapped[str] = mapped_column(String(20), nullable=False)
    operator_code: Mapped[str] = mapped_column(String(50), nullable=False)
    operator_name: Mapped[str] = mapped_column(String(120), nullable=False)
    earthlypath_op_code: Mapped[str] = mapped_column(String(50), nullable=False)
    circle_id: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    circle_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    # Prepaid Plan Snapshot
    plan_cache_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    plan_category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    plan_validity: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    plan_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Postpaid Bill Snapshot
    bill_fetch_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    bill_validation_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    consumer_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    bill_date: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    due_date: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)

    # Financials (authoritative backend values)
    recharge_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    service_fee: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    gst_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    commission_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    vendor_commission_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    vendor_gst_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    company_commission_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    company_gst_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    total_debit_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)

    opening_balance: Mapped[Optional[float]] = mapped_column(Numeric(18, 2), nullable=True)
    closing_balance: Mapped[Optional[float]] = mapped_column(Numeric(18, 2), nullable=True)

    wallet_debit_txn_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    wallet_debit_status: Mapped[str] = mapped_column(String(30), default="NOT_STARTED", nullable=False)

    commission_credit_txn_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    commission_credit_status: Mapped[str] = mapped_column(String(30), default="NONE", nullable=False)

    reversal_txn_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    reversal_status: Mapped[str] = mapped_column(String(30), default="NONE", nullable=False)
    reversal_amount: Mapped[Optional[float]] = mapped_column(Numeric(14, 2), nullable=True)

    # Provider / EarthlyPath References
    vendor_code: Mapped[str] = mapped_column(String(50), default="EARTHLYPATH", nullable=False)
    vendor_txn_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    operator_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    voucher_code: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    provider_status_code: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    provider_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    status_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Environment & Provider Execution Metadata
    execution_environment: Mapped[str] = mapped_column(String(20), default="PROD", nullable=False)
    execution_mode: Mapped[str] = mapped_column(String(20), default="LIVE", nullable=False, index=True)
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    mock_scenario: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    status: Mapped[str] = mapped_column(String(30), default="INITIATED", nullable=False, index=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class MobileRechargeAuditLogModel(Base):
    """Immutable lifecycle, provider request/response, callback, and status-check log."""

    __tablename__ = "mobile_recharge_audit_logs"
    __table_args__ = (
        Index("idx_mr_audit_scope_order", "cmp_ref_id", "order_id"),
        Index("idx_mr_audit_user_scope", "cmp_ref_id", "user_type_ref_id", "user_ref_id"),
        {"extend_existing": True},
    )

    mobile_recharge_audit_logs_ref_id: Mapped[int] = mapped_column(
        PK_BIGINT, primary_key=True, autoincrement=True
    )
    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)

    transaction_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    order_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    actor_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    request_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    response_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class MobileRechargeMockWalletModel(Base):
    """Isolated DEV/TEST/STAGING virtual wallet for mock recharge simulation (never touches real wallets)."""

    __tablename__ = "mobile_recharge_mock_wallets"
    __table_args__ = (
        Index(
            "idx_mr_mw_scope",
            "cmp_ref_id",
            "user_type_ref_id",
            "user_ref_id",
            unique=True,
        ),
        {"extend_existing": True},
    )

    mobile_recharge_mock_wallets_ref_id: Mapped[int] = mapped_column(
        PK_BIGINT, primary_key=True, autoincrement=True
    )
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False
    )
    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    retailer_uuid: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)

    balance: Mapped[float] = mapped_column(Numeric(18, 2), default=100000.00, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class MobileRechargeMockWalletLedgerModel(Base):
    """Isolated simulation CR/DR ledger for DEV/MOCK mobile recharge tests (never enters production accounting)."""

    __tablename__ = "mobile_recharge_mock_wallet_ledger"
    __table_args__ = (
        Index("idx_mr_mwl_scope_created", "cmp_ref_id", "user_type_ref_id", "user_ref_id", "created_at"),
        Index("idx_mr_mwl_order", "order_id"),
        {"extend_existing": True},
    )

    mobile_recharge_mock_wallet_ledger_ref_id: Mapped[int] = mapped_column(
        PK_BIGINT, primary_key=True, autoincrement=True
    )
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False
    )
    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    retailer_uuid: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)

    order_id: Mapped[str] = mapped_column(String(80), nullable=False)
    txn_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    entry_type: Mapped[str] = mapped_column(String(10), nullable=False)  # DEBIT | CREDIT
    service_name: Mapped[str] = mapped_column(String(60), nullable=False)

    amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    principal_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    service_fee: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    gst_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)
    commission_amount: Mapped[float] = mapped_column(Numeric(12, 2), default=0.0, nullable=False)

    balance_before: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    balance_after: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    mock_scenario: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    narration: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
