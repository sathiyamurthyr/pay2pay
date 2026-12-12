"""
Retailer Agreement Management, Digital Signing & PDF Generation Database Models.

Project conventions:
- Every table has `<table_name>_ref_id BIGINT AUTO_INCREMENT PRIMARY KEY` + `@property ref_id`.
- Private/encrypted storage keys only (never public URLs for signatures or executed PDFs).
- Immutable agreement content snapshot & SHA-256 checksum on executed PDFs.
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
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.entities.base import Base

PK_BIGINT = BigInteger().with_variant(Integer, "sqlite")


class CompanyAgreementAssetModel(Base):
    """Company Agreement Assets: Logo & Authorized Director Signature."""

    __tablename__ = "company_agreement_assets"
    __table_args__ = (
        Index("idx_caa_cmp_type_active", "cmp_ref_id", "asset_type", "is_active"),
        {"extend_existing": True},
    )

    company_agreement_assets_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    public_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False)

    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    asset_type: Mapped[str] = mapped_column(String(30), nullable=False)  # LOGO | DIRECTOR_SIGNATURE

    director_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    director_designation: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    effective_from: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    effective_to: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(30), default="ACTIVE", nullable=False)

    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    @property
    def ref_id(self) -> int:
        return self.company_agreement_assets_ref_id


class AgreementTemplateVersionModel(Base):
    """Versioned Agreement Templates per Company."""

    __tablename__ = "agreement_template_versions"
    __table_args__ = (
        Index("idx_atv_cmp_ver", "cmp_ref_id", "version_number"),
        Index("idx_atv_cmp_pub", "cmp_ref_id", "is_published", "is_active"),
        {"extend_existing": True},
    )

    agreement_template_versions_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    public_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False)

    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    version_number: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content_text: Mapped[str] = mapped_column(Text, nullable=False)

    source_file_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    source_file_type: Mapped[str] = mapped_column(String(20), default="TEXT", nullable=False)  # TEXT | DOCX | PDF

    effective_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    legal_review_flags: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)

    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    published_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    @property
    def ref_id(self) -> int:
        return self.agreement_template_versions_ref_id


class RetailerAgreementModel(Base):
    """
    Retailer Agreement Signing & Countersigning Record.
    Status Flow:
      DRAFT -> PENDING_RETAILER_SIGNATURE -> RETAILER_SIGNED -> PENDING_COMPANY_APPROVAL
      -> COMPANY_APPROVED -> FULLY_EXECUTED | REJECTED
    """

    __tablename__ = "retailer_agreements"
    __table_args__ = (
        Index("idx_ra_cmp_ret_ver", "cmp_ref_id", "retailer_ref_id", "agreement_version_ref_id"),
        Index("idx_ra_status", "cmp_ref_id", "status", "created_at"),
        {"extend_existing": True},
    )

    retailer_agreements_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    public_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False)
    agreement_reference: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)

    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    user_type_ref_id: Mapped[int] = mapped_column(BigInteger, default=2, nullable=False)
    user_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    retailer_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)

    agreement_version_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    version_number: Mapped[str] = mapped_column(String(40), nullable=False)

    status: Mapped[str] = mapped_column(String(40), default="PENDING_RETAILER_SIGNATURE", nullable=False, index=True)

    # Immutable snapshots captured at signing
    retailer_snapshot: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    agreement_content_snapshot: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Retailer signature
    retailer_accepted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    retailer_signature_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    retailer_signed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    retailer_signed_ist: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    retailer_ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    retailer_user_agent: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    # Company countersignature (applied ONLY after authorized Admin approval)
    director_asset_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    director_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    director_designation: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    company_signature_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    company_logo_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    company_approved_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    company_signed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    company_signed_ist: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    rejected_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Immutable Executed PDF + SHA-256
    executed_pdf_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    pdf_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    @property
    def ref_id(self) -> int:
        return self.retailer_agreements_ref_id


class AgreementAuditLogModel(Base):
    """Immutable Audit Trail for Agreement Assets, Versions, Signing, Approvals & Downloads."""

    __tablename__ = "agreement_audit_logs"
    __table_args__ = (
        Index("idx_aal_cmp_agr", "cmp_ref_id", "agreement_ref_id", "created_at"),
        {"extend_existing": True},
    )

    agreement_audit_logs_ref_id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    agreement_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    cmp_ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    retailer_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)

    action: Mapped[str] = mapped_column(String(60), nullable=False)
    actor_user_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    actor_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    actor_role: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    details: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    @property
    def ref_id(self) -> int:
        return self.agreement_audit_logs_ref_id
