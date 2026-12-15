"""
Enterprise Audit Management & Tax Compliance Database Models.

Strict Schema Standards:
- Every table defines `<table_name>_ref_id` as its BIGINT AUTO_INCREMENT primary key.
- Multi-tenant company & domain isolation enforced via `company_ref_id`, `tenant_ref_id`, and `domain_scope`.
- Read-only source transaction architecture: references existing transaction/invoice/tax tables
  without duplicating transaction volumes or mutating operational records.
"""

import uuid
from datetime import datetime, date
from typing import Optional, Dict, Any, List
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
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

UUIDType = Uuid(as_uuid=True)


class AuditUserAssignmentModel(Base):
    """Stores dedicated AUDIT_USER role assignments scoped by company, domain, and reporting scope."""

    __tablename__ = "audit_user_assignments"
    __table_args__ = (
        UniqueConstraint("admin_user_id", "company_ref_id", name="uq_audit_user_assignment_user_comp"),
        Index("ix_audit_user_assign_comp_status", "company_ref_id", "status"),
        Index("ix_audit_user_assign_email", "audit_email"),
        {"extend_existing": True},
    )

    audit_user_assignments_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    public_id: Mapped[uuid.UUID] = mapped_column(UUIDType, default=uuid.uuid4, unique=True, nullable=False, index=True)
    tenant_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    admin_user_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("admin_user.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    admin_user_public_id: Mapped[uuid.UUID] = mapped_column(UUIDType, nullable=False, index=True)
    audit_email: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    domain_scope: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    reporting_scope: Mapped[str] = mapped_column(String(64), default="FULL_COMPANY", nullable=False)
    service_scope: Mapped[Optional[List[str]]] = mapped_column(JSONB, nullable=True)
    permission_scope: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="ACTIVE", nullable=False, index=True)
    assigned_by_user_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    assigned_by_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class TaxRuleConfigModel(Base):
    """Effective-date-aware statutory tax rules for GST, TDS sections, and Other Statutory Taxes."""

    __tablename__ = "tax_rule_configs"
    __table_args__ = (
        Index("ix_tax_rule_comp_cat_svc", "company_ref_id", "tax_category", "service_code"),
        Index("ix_tax_rule_effective", "effective_from", "effective_to"),
        {"extend_existing": True},
    )

    tax_rule_configs_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    public_id: Mapped[uuid.UUID] = mapped_column(UUIDType, default=uuid.uuid4, unique=True, nullable=False)
    tenant_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    tax_category: Mapped[str] = mapped_column(String(30), nullable=False)  # GST, TDS, OTHER_TAX
    tax_code: Mapped[str] = mapped_column(String(50), nullable=False)
    tax_name: Mapped[str] = mapped_column(String(150), nullable=False)
    service_code: Mapped[str] = mapped_column(String(64), default="ALL", nullable=False)
    section_code: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)  # e.g., 194H, 194J, 194O
    sac_hsn_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    rate_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)
    cgst_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)
    sgst_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)
    igst_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)
    cess_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)
    threshold_amount: Mapped[float] = mapped_column(Numeric(16, 2), default=0.0, nullable=False)
    applies_to: Mapped[str] = mapped_column(String(64), default="SERVICE_CHARGE", nullable=False)
    applicability_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class GstReturnFilingModel(Base):
    """Statutory GST return / ITC / payment reconciliation records (GSTR-1, GSTR-2B, GSTR-3B, PMT-06)."""

    __tablename__ = "gst_return_filings"
    __table_args__ = (
        Index("ix_gst_ret_comp_fy_period", "company_ref_id", "financial_year", "tax_period"),
        Index("ix_gst_ret_service_type", "service_code", "return_type"),
        {"extend_existing": True},
    )

    gst_return_filings_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    public_id: Mapped[uuid.UUID] = mapped_column(UUIDType, default=uuid.uuid4, unique=True, nullable=False)
    tenant_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    domain_scope: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    financial_year: Mapped[str] = mapped_column(String(20), nullable=False)
    tax_period: Mapped[str] = mapped_column(String(20), nullable=False)  # YYYY-MM
    service_code: Mapped[str] = mapped_column(String(64), default="ALL", nullable=False)
    return_type: Mapped[str] = mapped_column(String(20), nullable=False)  # GSTR1, GSTR2B, GSTR3B, PMT06
    gstin: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    books_taxable_value: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    books_output_gst: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    books_itc_eligible: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    return_taxable_value: Mapped[Optional[float]] = mapped_column(Numeric(18, 2), nullable=True)
    return_output_gst: Mapped[Optional[float]] = mapped_column(Numeric(18, 2), nullable=True)
    return_itc_claimed: Mapped[Optional[float]] = mapped_column(Numeric(18, 2), nullable=True)
    tax_paid_cash: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    tax_paid_itc: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    adjustment_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    reconciliation_status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False)  # RECONCILED, PENDING, MISMATCH
    filing_status: Mapped[str] = mapped_column(String(30), default="PENDING", nullable=False)  # FILED, PENDING, NOT_AVAILABLE
    arn_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    filed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class TdsChallanDepositModel(Base):
    """Challan 281 TDS deposit & quarterly return summary (Form 26Q / 24Q / 27Q)."""

    __tablename__ = "tds_challan_deposits"
    __table_args__ = (
        Index("ix_tds_challan_comp_fy_q", "company_ref_id", "financial_year", "quarter"),
        Index("ix_tds_challan_section", "section_code"),
        {"extend_existing": True},
    )

    tds_challan_deposits_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    public_id: Mapped[uuid.UUID] = mapped_column(UUIDType, default=uuid.uuid4, unique=True, nullable=False)
    tenant_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    domain_scope: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    challan_no: Mapped[str] = mapped_column(String(80), nullable=False)
    bsr_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    deposit_date: Mapped[date] = mapped_column(Date, nullable=False)
    section_code: Mapped[str] = mapped_column(String(30), nullable=False)
    financial_year: Mapped[str] = mapped_column(String(20), nullable=False)
    quarter: Mapped[str] = mapped_column(String(10), nullable=False)  # Q1, Q2, Q3, Q4
    total_tds_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    interest_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    penalty_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    return_form: Mapped[str] = mapped_column(String(20), default="26Q", nullable=False)
    return_status: Mapped[str] = mapped_column(String(30), default="PENDING", nullable=False)  # FILED, PENDING, NOT_AVAILABLE
    acknowledgement_no: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class TdsDeductionRegisterModel(Base):
    """Links persisted service/vendor payments & TDS deductions with Challan 281 deposits."""

    __tablename__ = "tds_deduction_register"
    __table_args__ = (
        Index("ix_tds_ded_reg_comp_fy_q", "company_ref_id", "financial_year", "quarter"),
        Index("ix_tds_ded_reg_svc_sec", "service_code", "section_code"),
        {"extend_existing": True},
    )

    tds_deduction_register_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    public_id: Mapped[uuid.UUID] = mapped_column(UUIDType, default=uuid.uuid4, unique=True, nullable=False)
    tenant_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    domain_scope: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    source_table: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    source_txn_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    service_code: Mapped[str] = mapped_column(String(64), nullable=False)
    vendor_code: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    vendor_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    vendor_pan: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    section_code: Mapped[str] = mapped_column(String(30), nullable=False)
    gross_payment_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    tds_rate_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)
    tds_deducted_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    tds_deposited_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    challan_deposit_ref_id: Mapped[Optional[int]] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("tds_challan_deposits.tds_challan_deposits_ref_id", ondelete="SET NULL"),
        nullable=True,
    )
    deduction_date: Mapped[date] = mapped_column(Date, nullable=False)
    financial_year: Mapped[str] = mapped_column(String(20), nullable=False)
    quarter: Mapped[str] = mapped_column(String(10), nullable=False)
    reconciliation_status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False)  # RECONCILED, PENDING, MISMATCH
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class OtherTaxObligationModel(Base):
    """Independent Professional Tax & Other Statutory Tax obligations ledger (strictly separate from GST/TDS)."""

    __tablename__ = "other_tax_obligations"
    __table_args__ = (
        Index("ix_other_tax_comp_fy_period", "company_ref_id", "financial_year", "tax_period"),
        Index("ix_other_tax_category", "tax_category"),
        {"extend_existing": True},
    )

    other_tax_obligations_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    public_id: Mapped[uuid.UUID] = mapped_column(UUIDType, default=uuid.uuid4, unique=True, nullable=False)
    tenant_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    domain_scope: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    tax_category: Mapped[str] = mapped_column(String(60), nullable=False)  # PROFESSIONAL_TAX, STAMP_DUTY, CESS, OTHER_STATUTORY
    tax_type: Mapped[str] = mapped_column(String(120), nullable=False)
    applicability_status: Mapped[str] = mapped_column(String(30), default="APPLICABLE", nullable=False)  # APPLICABLE, EXEMPT, NOT_APPLICABLE
    state_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    financial_year: Mapped[str] = mapped_column(String(20), nullable=False)
    tax_period: Mapped[str] = mapped_column(String(20), nullable=False)
    taxable_base: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    tax_rate_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)
    tax_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    paid_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    challan_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    payment_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    payment_status: Mapped[str] = mapped_column(String(30), default="PENDING", nullable=False)  # PAID, PARTIAL, PENDING, NOT_AVAILABLE
    filing_status: Mapped[str] = mapped_column(String(30), default="PENDING", nullable=False)  # FILED, PENDING, NOT_AVAILABLE
    reconciliation_status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False)  # RECONCILED, PENDING, MISMATCH
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AuditPeriodLockModel(Base):
    """Period locking control to prevent undetected retroactive report changes."""

    __tablename__ = "audit_period_locks"
    __table_args__ = (
        UniqueConstraint("company_ref_id", "financial_year", "tax_period", "module_scope", name="uq_audit_period_lock"),
        Index("ix_audit_period_lock_comp", "company_ref_id", "is_locked"),
        {"extend_existing": True},
    )

    audit_period_locks_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    public_id: Mapped[uuid.UUID] = mapped_column(UUIDType, default=uuid.uuid4, unique=True, nullable=False)
    tenant_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    financial_year: Mapped[str] = mapped_column(String(20), nullable=False)
    tax_period: Mapped[str] = mapped_column(String(20), nullable=False)
    module_scope: Mapped[str] = mapped_column(String(40), default="ALL", nullable=False)  # ALL, GST, TDS, OTHER_TAX
    is_locked: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    locked_by_user_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    locked_by_email: Mapped[str] = mapped_column(String(255), nullable=False)
    locked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    lock_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    unlocked_by_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    unlocked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditSnapshotModel(Base):
    """Immutable historical point-in-time snapshot preserving figures reviewed by an auditor."""

    __tablename__ = "audit_snapshots"
    __table_args__ = (
        Index("ix_audit_snapshots_comp_type", "company_ref_id", "snapshot_type"),
        {"extend_existing": True},
    )

    audit_snapshots_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    public_id: Mapped[uuid.UUID] = mapped_column(UUIDType, default=uuid.uuid4, unique=True, nullable=False)
    snapshot_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    tenant_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    domain_scope: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    snapshot_type: Mapped[str] = mapped_column(String(64), nullable=False)  # DASHBOARD, GST, TDS, OTHER_TAX, RECONCILIATION
    reporting_period: Mapped[str] = mapped_column(String(64), nullable=False)
    filters_json: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    metrics_json: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    data_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by_user_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_by_email: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AuditObservationModel(Base):
    """Audit observations & findings with strict maker-checker approval separation."""

    __tablename__ = "audit_observations"
    __table_args__ = (
        Index("ix_audit_obs_comp_status", "company_ref_id", "status"),
        Index("ix_audit_obs_severity", "severity"),
        Index("ix_audit_obs_source_txn", "source_txn_ref"),
        {"extend_existing": True},
    )

    audit_observations_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    public_id: Mapped[uuid.UUID] = mapped_column(UUIDType, default=uuid.uuid4, unique=True, nullable=False, index=True)
    observation_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    tenant_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    domain_scope: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)  # CRITICAL, HIGH, MEDIUM, LOW
    category: Mapped[str] = mapped_column(String(40), nullable=False)  # GST, TDS, OTHER_TAX, RECONCILIATION, GENERAL
    service_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    source_table: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    source_txn_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    tax_report_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    finding_details: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_action: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    discrepancy_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="OPEN", nullable=False)  # OPEN, IN_REVIEW, PENDING_APPROVAL, RESOLVED, REJECTED, CLOSED
    created_by_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by_email: Mapped[str] = mapped_column(String(255), nullable=False)
    reviewed_by_user_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    reviewed_by_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    review_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    history: Mapped[List["AuditObservationHistoryModel"]] = relationship(
        "AuditObservationHistoryModel", back_populates="observation", cascade="all, delete-orphan"
    )
    evidences: Mapped[List["AuditEvidenceModel"]] = relationship(
        "AuditEvidenceModel", back_populates="observation", cascade="all, delete-orphan"
    )


class AuditObservationHistoryModel(Base):
    """Immutable modification trail for audit observations."""

    __tablename__ = "audit_observation_history"
    __table_args__ = (
        Index("ix_audit_obs_hist_obs_ref", "observation_ref_id"),
        {"extend_existing": True},
    )

    audit_observation_history_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    observation_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("audit_observations.audit_observations_ref_id", ondelete="CASCADE"),
        nullable=False,
    )
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    previous_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    new_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    changes_json: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    actor_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_email: Mapped[str] = mapped_column(String(255), nullable=False)
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    observation: Mapped["AuditObservationModel"] = relationship("AuditObservationModel", back_populates="history")


class AuditEvidenceModel(Base):
    """Supporting audit documents and SHA-256 tamper-evident metadata attached to observations or transactions."""

    __tablename__ = "audit_evidences"
    __table_args__ = (
        Index("ix_audit_evidences_comp_obs", "company_ref_id", "observation_ref_id"),
        {"extend_existing": True},
    )

    audit_evidences_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    public_id: Mapped[uuid.UUID] = mapped_column(UUIDType, default=uuid.uuid4, unique=True, nullable=False)
    evidence_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    tenant_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    observation_ref_id: Mapped[Optional[int]] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("audit_observations.audit_observations_ref_id", ondelete="SET NULL"),
        nullable=True,
    )
    source_txn_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    uploaded_by_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    uploaded_by_email: Mapped[str] = mapped_column(String(255), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    observation: Mapped[Optional["AuditObservationModel"]] = relationship(
        "AuditObservationModel", back_populates="evidences"
    )


class AuditReconciliationItemModel(Base):
    """Transaction verification & discrepancy register linking source records cleanly."""

    __tablename__ = "audit_reconciliation_items"
    __table_args__ = (
        Index("ix_audit_recon_comp_status", "company_ref_id", "reconciliation_status"),
        Index("ix_audit_recon_service_txn", "service_code", "source_txn_ref"),
        {"extend_existing": True},
    )

    audit_reconciliation_items_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    public_id: Mapped[uuid.UUID] = mapped_column(UUIDType, default=uuid.uuid4, unique=True, nullable=False)
    tenant_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    domain_scope: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    audit_category: Mapped[str] = mapped_column(String(40), nullable=False)  # GST, TDS, OTHER_TAX, TRANSACTION
    service_code: Mapped[str] = mapped_column(String(64), nullable=False)
    source_table: Mapped[str] = mapped_column(String(100), nullable=False)
    source_txn_ref: Mapped[str] = mapped_column(String(120), nullable=False)
    invoice_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    vendor_code: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    expected_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    recorded_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    variance_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    reconciliation_status: Mapped[str] = mapped_column(String(20), default="PENDING", nullable=False)  # RECONCILED, PENDING, MISMATCH
    verification_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    observation_ref_id: Mapped[Optional[int]] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("audit_observations.audit_observations_ref_id", ondelete="SET NULL"),
        nullable=True,
    )
    verified_by_user_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    verified_by_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AuditExportLogModel(Base):
    """Tracks every Excel, CSV, and PDF report generated from the Audit Portal."""

    __tablename__ = "audit_export_logs"
    __table_args__ = (
        Index("ix_audit_export_comp_date", "company_ref_id", "created_at"),
        {"extend_existing": True},
    )

    audit_export_logs_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    public_id: Mapped[uuid.UUID] = mapped_column(UUIDType, default=uuid.uuid4, unique=True, nullable=False)
    export_ref: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    tenant_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    domain_scope: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    report_type: Mapped[str] = mapped_column(String(80), nullable=False)
    export_format: Mapped[str] = mapped_column(String(16), nullable=False)  # XLSX, CSV, PDF
    reporting_period: Mapped[str] = mapped_column(String(80), nullable=False)
    filters_json: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    source_references: Mapped[Optional[List[str]]] = mapped_column(JSONB, nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    file_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    generated_by_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    generated_by_email: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AuditPortalActivityLogModel(Base):
    """Dedicated immutable audit activity trail for all Audit Portal access and actions."""

    __tablename__ = "audit_portal_activity_logs"
    __table_args__ = (
        Index("ix_audit_portal_act_comp_date", "company_ref_id", "created_at"),
        Index("ix_audit_portal_act_action", "action"),
        {"extend_existing": True},
    )

    audit_portal_activity_logs_ref_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    public_id: Mapped[uuid.UUID] = mapped_column(UUIDType, default=uuid.uuid4, unique=True, nullable=False)
    tenant_ref_id: Mapped[int] = mapped_column(BigInteger, default=1, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    domain_scope: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    actor_user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_email: Mapped[str] = mapped_column(String(255), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(50), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_ref: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    details_json: Mapped[Dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
