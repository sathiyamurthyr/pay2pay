"""
Bank Deposit Slip & Credit Management ORM Models.

Adheres strictly to enterprise reference-ID & multi-tenant standards:
- Primary keys named `<table_name>_ref_id BIGINT AUTO_INCREMENT`
- Includes `ref_id BIGINT`, `public_id UUID`, `tenant_id UUID`, `company_ref_id BIGINT`
- Concise financial column names (`txn_amount`, `txn_status`, etc.)
- Separate generated deposit slip vs uploaded bank acknowledgement receipt
"""

import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class CompanyDepositBankModel(Base):
    """Admin-configured company bank accounts available for retailer deposits."""

    __tablename__ = "company_deposit_bank"

    company_deposit_bank_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False, index=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=lambda: uuid.UUID("547aa7bb-a790-4fe2-bd5b-27214ed176c8"), nullable=False, index=True
    )
    company_ref_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("company.company_ref_id", ondelete="CASCADE"), nullable=False, index=True
    )

    bank_name: Mapped[str] = mapped_column(String(150), nullable=False)
    account_holder_name: Mapped[str] = mapped_column(String(255), nullable=False)
    account_number: Mapped[str] = mapped_column(String(50), nullable=False)
    ifsc_code: Mapped[str] = mapped_column(String(20), nullable=False)
    branch_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    account_type: Mapped[str] = mapped_column(String(30), default="CURRENT", nullable=False)

    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_company_deposit_bank_comp_enabled", "company_ref_id", "is_enabled", "is_deleted"),
        {"extend_existing": True},
    )


class CompanyDepositBankHistoryModel(Base):
    """Audit history for Admin company bank account configuration changes."""

    __tablename__ = "company_deposit_bank_history"

    company_deposit_bank_history_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    company_deposit_bank_ref_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("company_deposit_bank.company_deposit_bank_ref_id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    action_type: Mapped[str] = mapped_column(String(40), nullable=False)
    changes_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = ({"extend_existing": True},)


class DepositChargeConfigModel(Base):
    """Admin-configured deposit debit charges & GST rules per company."""

    __tablename__ = "deposit_charge_config"

    deposit_charge_config_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False, index=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=lambda: uuid.UUID("547aa7bb-a790-4fe2-bd5b-27214ed176c8"), nullable=False, index=True
    )
    company_ref_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("company.company_ref_id", ondelete="CASCADE"), nullable=False, index=True
    )

    fixed_charge: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    percent_charge: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)
    min_charge: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    max_charge: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    gst_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)

    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_deposit_charge_cfg_comp_enabled", "company_ref_id", "is_enabled", "is_deleted"),
        {"extend_existing": True},
    )


class DepositChargeConfigHistoryModel(Base):
    """Audit history for Admin deposit charge configuration changes."""

    __tablename__ = "deposit_charge_config_history"

    deposit_charge_config_history_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    deposit_charge_config_ref_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("deposit_charge_config.deposit_charge_config_ref_id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    action_type: Mapped[str] = mapped_column(String(40), nullable=False)
    snapshot_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    actor_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = ({"extend_existing": True},)


class BankDepositSlipModel(Base):
    """
    Retailer Bank Deposit Slip & Acknowledgement Lifecycle.

    Statuses:
    - DRAFT
    - SLIP_GENERATED
    - PENDING_SUBMISSION
    - SUBMITTED
    - UNDER_VERIFICATION
    - CORRECTION_REQUIRED
    - APPROVED
    - REJECTED
    - CREDITED
    """

    __tablename__ = "bank_deposit_slip"

    bank_deposit_slip_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    public_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False, index=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), default=lambda: uuid.UUID("547aa7bb-a790-4fe2-bd5b-27214ed176c8"), nullable=False, index=True
    )
    company_ref_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("company.company_ref_id", ondelete="CASCADE"), nullable=False, index=True
    )
    retailer_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    retailer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    retailer_code: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    retailer_business_name: Mapped[str] = mapped_column(String(255), nullable=False)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)

    deposit_ref_no: Mapped[str] = mapped_column(String(60), nullable=False, unique=True, index=True)
    company_deposit_bank_ref_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("company_deposit_bank.company_deposit_bank_ref_id", ondelete="RESTRICT"), nullable=False, index=True
    )

    # Snapshot of destination bank at slip generation time
    dest_bank_name: Mapped[str] = mapped_column(String(150), nullable=False)
    dest_account_holder: Mapped[str] = mapped_column(String(255), nullable=False)
    dest_account_number: Mapped[str] = mapped_column(String(50), nullable=False)
    dest_ifsc_code: Mapped[str] = mapped_column(String(20), nullable=False)
    dest_branch_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    dest_account_type: Mapped[str] = mapped_column(String(30), default="CURRENT", nullable=False)

    # Source bank & depositor details
    source_bank_name: Mapped[str] = mapped_column(String(150), nullable=False)
    depositor_name: Mapped[str] = mapped_column(String(255), nullable=False)
    depositor_mobile: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    deposit_mode: Mapped[str] = mapped_column(String(30), nullable=False)  # CASH, CHEQUE, DD, NEFT, RTGS, IMPS
    cheque_or_utr_no: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    utr_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    cash_denominations_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Amounts & calculated debit charges (recorded separately)
    txn_amount: Mapped[float] = mapped_column(Numeric(14, 2), nullable=False)
    amount_in_words: Mapped[str] = mapped_column(String(500), nullable=False)
    processing_charge: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    gst_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    total_debit_charges: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    net_credit_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)

    deposit_date: Mapped[date] = mapped_column(Date, nullable=False)
    retailer_remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    admin_remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Uploaded Bank Acknowledgement Receipt (strictly separate from generated slip)
    ack_file_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    ack_file_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    ack_file_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    ack_file_size: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    ack_uploaded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Status & wallet credit tracking
    txn_status: Mapped[str] = mapped_column(String(40), default="SLIP_GENERATED", nullable=False, index=True)
    wallet_credit_ref: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, unique=True)
    wallet_txn_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    credited_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    rejected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_bank_deposit_comp_ret_status", "company_ref_id", "retailer_ref_id", "txn_status", "is_deleted"),
        Index("ix_bank_deposit_comp_utr", "company_ref_id", "utr_number"),
        {"extend_existing": True},
    )


class BankDepositAuditLogModel(Base):
    """Immutable audit log for all deposit slip lifecycle & admin actions."""

    __tablename__ = "bank_deposit_audit_log"

    bank_deposit_audit_log_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    bank_deposit_slip_ref_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("bank_deposit_slip.bank_deposit_slip_ref_id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    actor_role: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    from_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    to_status: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    changes_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = ({"extend_existing": True},)
