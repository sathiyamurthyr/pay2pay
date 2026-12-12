"""
Enterprise Unisus Pay Integration Database Models.
Module: QR Code Management, Partner Payment Requests, and Webhook Telemetry.
Strictly scoped to SATHUS Company and authorized Super Distributors, Distributors, and Retailers.
"""

import uuid
from datetime import datetime, timezone
from typing import Optional, Dict, Any
from sqlalchemy import (
    String, Text, Boolean, Integer, Numeric, DateTime, ForeignKey, Index, BigInteger, func
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.entities.base import BaseEntity, EnterpriseBaseMixin, Base


# Near4You Company Details (SATHUS TECHNOLOGY PRIVATE LIMITED, company_ref_id = 1)
SATHUS_COMPANY_ID = uuid.UUID("c1111111-1111-1111-1111-111111111111")
SATHUS_COMPANY_REF_ID = 1
DEFAULT_TENANT_ID = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")


class UnisusPayQrCodeModel(Base):
    """
    Locally cached QR codes delivered by Unisus Pay via webhook (QR_CALLBACK)
    or manual fallback fetch (/api/apiclient/qr-code).
    Replaced whenever a fresh QR list is received.
    """
    __tablename__ = "unisus_pay_qr_codes"
    __table_args__ = (
        Index("idx_unisus_qr_id", "qr_id", unique=True),
        Index("idx_unisus_qr_company", "company_id"),
        Index("idx_unisus_qr_active", "is_active"),
        {"extend_existing": True}
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    public_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False, index=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=DEFAULT_TENANT_ID, nullable=False, index=True)
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=SATHUS_COMPANY_ID, nullable=False, index=True)

    qr_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="Primary Collection QR")
    qr_image_base64: Mapped[str] = mapped_column(Text, nullable=False)
    is_default_qr: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    unisus_user_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    created_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class UnisusPayPaymentRequestModel(Base):
    """
    Tracks payment requests submitted to Unisus Pay (/api/apiclient/payment-request)
    and status callbacks received (/api/v1/unisus/webhook with event PAYMENT_REQUEST_STATUS).
    """
    __tablename__ = "unisus_pay_payment_requests"
    __table_args__ = (
        Index("idx_unisus_pr_ref", "reference_no", unique=True),
        Index("idx_unisus_pr_topup_id", "topup_request_id"),
        Index("idx_unisus_pr_status", "status"),
        Index("idx_unisus_pr_company", "company_id"),
        Index("idx_unisus_pr_user", "user_id"),
        {"extend_existing": True}
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    public_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False, index=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=DEFAULT_TENANT_ID, nullable=False, index=True)
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=SATHUS_COMPANY_ID, nullable=False, index=True)

    # Internal links
    company_ref_id: Mapped[int] = mapped_column(BigInteger, default=SATHUS_COMPANY_REF_ID, nullable=False, index=True)
    retailer_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True, index=True)
    topup_request_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    user_type: Mapped[str] = mapped_column(String(50), nullable=False, default="RETAILER") # RETAILER, DISTRIBUTOR, SUPER_DISTRIBUTOR
    user_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)

    # Unisus Pay fields
    unisus_payment_request_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True) # e.g. PR0001234
    unisus_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True) # e.g. _id in response
    reference_no: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True) # UTR or Bank Ref
    qr_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    mdr_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)
    mdr_fixed: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    mdr_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    gst_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)
    gst_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    total_charges: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    net_amount: Mapped[float] = mapped_column(Numeric(18, 2), default=0.0, nullable=False)
    mdr_config_snapshot: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="PENDING", index=True) # PENDING, SUCCESS, FAIL
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    receipt_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    admin_remark: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    raw_response: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    raw_callback: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)
    callback_received_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    created_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class UnisusPayConfigModel(Base):
    """
    Configuration and session state storage for Unisus Pay partner API.
    Maintains cached bearer token to prevent unneeded login calls.
    """
    __tablename__ = "unisus_pay_config"
    __table_args__ = (
        Index("idx_unisus_cfg_service", "service_name", unique=True),
        {"extend_existing": True}
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    service_name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, default="UNISUSPAY")
    base_url: Mapped[str] = mapped_column(String(255), nullable=False, default="https://api.unisuspe.com/api/apiclient")
    email: Mapped[str] = mapped_column(String(255), nullable=False, default="admin@sathus.in")
    password: Mapped[str] = mapped_column(String(255), nullable=False, default="Sathus@1621")
    web_code: Mapped[str] = mapped_column(String(50), nullable=False, default="UNISUSPAY")

    cached_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    token_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    wallet_balance: Mapped[Optional[float]] = mapped_column(Numeric(18, 2), nullable=True)
    last_balance_check_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_qr_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    qr_sync_date: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    qr_sync_count_today: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class UnisusQrMdrConfigModel(Base):
    """
    Near4You Admin-configurable MDR & GST settings for UnisusPay QR Payin.
    """
    __tablename__ = "unisus_qr_mdr_config"
    __table_args__ = (
        Index("idx_unisus_mdr_company", "company_ref_id"),
        {"extend_existing": True}
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, default=SATHUS_COMPANY_REF_ID, nullable=False, index=True)
    mdr_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=0.0, nullable=False)
    fixed_charge: Mapped[float] = mapped_column(Numeric(14, 2), default=0.0, nullable=False)
    gst_percent: Mapped[float] = mapped_column(Numeric(8, 4), default=18.0, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class UnisusQrReceiptSubmissionModel(Base):
    """
    Near4You QR Payment Receipt Upload & OCR Verification Record.
    Maintains three separate records: OCR-extracted data, retailer-confirmed data,
    and bank/API-verified data. Strictly isolated to Near4You (company_ref_id=1).
    """
    __tablename__ = "unisus_qr_receipt_submissions"
    __table_args__ = (
        Index("idx_n4y_rcpt_sub_ref", "submission_ref", unique=True),
        Index("idx_n4y_rcpt_company", "company_ref_id"),
        Index("idx_n4y_rcpt_retailer", "retailer_id"),
        Index("idx_n4y_rcpt_utr", "confirmed_utr_number"),
        Index("idx_n4y_rcpt_txid", "confirmed_transaction_id"),
        Index("idx_n4y_rcpt_status", "verification_status"),
        {"extend_existing": True},
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    public_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4, unique=True, nullable=False, index=True)
    submission_ref: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=DEFAULT_TENANT_ID, nullable=False)
    company_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=SATHUS_COMPANY_ID, nullable=False)
    company_ref_id: Mapped[int] = mapped_column(BigInteger, default=SATHUS_COMPANY_REF_ID, nullable=False)

    retailer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    retailer_ref_id: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    retailer_code: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)

    # Original receipt file metadata & secure storage reference (never public URL)
    receipt_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    receipt_mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    receipt_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    receipt_storage_path: Mapped[str] = mapped_column(Text, nullable=False)

    # Separate records: OCR-detected, Confidence scores, Retailer-confirmed, API/Bank-verified
    ocr_extracted_data: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False)
    ocr_confidence_scores: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False)
    retailer_confirmed_data: Mapped[Dict[str, Any]] = mapped_column(JSONB, nullable=False)
    api_verified_data: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)

    # Indexed confirmed fields for search, filter, and duplicate detection
    confirmed_transaction_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    confirmed_utr_number: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    confirmed_amount: Mapped[Optional[float]] = mapped_column(Numeric(18, 2), nullable=True)
    confirmed_upi_id: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    confirmed_payment_date: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    confirmed_payment_time: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)

    # Verification lifecycle: PENDING_VERIFICATION | VERIFIED | REJECTED
    verification_status: Mapped[str] = mapped_column(String(30), default="PENDING_VERIFICATION", nullable=False)
    admin_remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verified_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    created_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
