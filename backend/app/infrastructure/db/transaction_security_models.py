"""
Enterprise Transaction Security, Risk Evaluation, Maker-Checker & Emergency Freeze Models.
All tables follow project conventions:
- Primary key: <table_name>_ref_id BIGINT AUTO_INCREMENT
- Canonical ref_id property + cmp_ref_id company isolation
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import JSON

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class CompanySecurityPolicyModel(Base):
    __tablename__ = "company_security_policy"

    company_security_policy_ref_id = Column(BigInteger, primary_key=True, autoincrement=True)
    public_id = Column(String(36), unique=True, nullable=False, default=lambda: str(uuid.uuid4()))
    cmp_ref_id = Column(BigInteger, nullable=False, unique=True, index=True)

    freeze_all_transfers = Column(Boolean, nullable=False, default=False)
    frozen_channels = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    enhanced_verification_enabled = Column(Boolean, nullable=False, default=False)
    require_tx_pin_for_transfers = Column(Boolean, nullable=False, default=True)

    maker_checker_threshold = Column(Float, nullable=False, default=25000.0)
    required_approvals = Column(Integer, nullable=False, default=1)
    per_tx_limit = Column(Float, nullable=False, default=200000.0)
    daily_limit = Column(Float, nullable=False, default=1000000.0)

    new_beneficiary_cooling_mins = Column(Integer, nullable=False, default=30)
    new_beneficiary_limit = Column(Float, nullable=False, default=10000.0)
    block_new_beneficiaries = Column(Boolean, nullable=False, default=False)

    freeze_reason = Column(String(500), nullable=True)
    updated_by = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    @property
    def ref_id(self) -> int:
        return int(self.company_security_policy_ref_id)


class TransactionAuthorizationModel(Base):
    __tablename__ = "transaction_authorizations"

    transaction_authorizations_ref_id = Column(BigInteger, primary_key=True, autoincrement=True)
    public_id = Column(String(36), unique=True, nullable=False, default=lambda: str(uuid.uuid4()))
    auth_reference = Column(String(64), unique=True, nullable=False, index=True)

    cmp_ref_id = Column(BigInteger, nullable=False, index=True)
    user_ref_id = Column(BigInteger, nullable=False, index=True)
    actor_email = Column(String(255), nullable=False)
    actor_role = Column(String(64), nullable=False, default="RETAILER")
    channel = Column(String(32), nullable=False, index=True)

    tx_amount = Column(Float, nullable=False)
    currency = Column(String(8), nullable=False, default="INR")
    beneficiary_ref = Column(String(128), nullable=True)
    destination_account = Column(String(128), nullable=True)
    payload_hash = Column(String(64), nullable=False, index=True)
    idempotency_key = Column(String(128), nullable=True, index=True)

    risk_score = Column(Integer, nullable=False, default=0)
    risk_level = Column(String(16), nullable=False, default="LOW")
    risk_factors = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)

    required_approvals = Column(Integer, nullable=False, default=0)
    approval_count = Column(Integer, nullable=False, default=0)
    approver_ids = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)

    status = Column(String(32), nullable=False, default="PENDING_VERIFICATION", index=True)
    tx_pin_verified = Column(Boolean, nullable=False, default=False)
    mfa_verified = Column(Boolean, nullable=False, default=False)
    device_id = Column(String(128), nullable=True)
    session_id = Column(String(128), nullable=True)
    ip_address = Column(String(64), nullable=True)
    decision_reason = Column(String(500), nullable=True)

    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    __table_args__ = (
        Index("ix_tx_auth_cmp_idem", "cmp_ref_id", "idempotency_key"),
    )

    @property
    def ref_id(self) -> int:
        return int(self.transaction_authorizations_ref_id)


class SecurityEntityControlModel(Base):
    __tablename__ = "security_entity_controls"

    security_entity_controls_ref_id = Column(BigInteger, primary_key=True, autoincrement=True)
    cmp_ref_id = Column(BigInteger, nullable=False, index=True)
    entity_type = Column(String(32), nullable=False, index=True)  # USER, BENEFICIARY, API_KEY
    entity_ref = Column(String(128), nullable=False, index=True)
    is_blocked = Column(Boolean, nullable=False, default=True)
    reason = Column(String(500), nullable=True)
    blocked_by = Column(String(255), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    @property
    def ref_id(self) -> int:
        return int(self.security_entity_controls_ref_id)


class SecurityIncidentAlertModel(Base):
    __tablename__ = "security_incident_alerts"

    security_incident_alerts_ref_id = Column(BigInteger, primary_key=True, autoincrement=True)
    cmp_ref_id = Column(BigInteger, nullable=False, index=True)
    user_ref_id = Column(BigInteger, nullable=True, index=True)
    severity = Column(String(16), nullable=False, index=True)  # LOW, MEDIUM, HIGH, CRITICAL
    category = Column(String(64), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    details = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False, default=dict)
    status = Column(String(24), nullable=False, default="OPEN", index=True)
    resolved_by = Column(String(255), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    @property
    def ref_id(self) -> int:
        return int(self.security_incident_alerts_ref_id)


class SecurityAuditEventModel(Base):
    __tablename__ = "security_audit_events"

    security_audit_events_ref_id = Column(BigInteger, primary_key=True, autoincrement=True)
    cmp_ref_id = Column(BigInteger, nullable=False, index=True)
    user_ref_id = Column(BigInteger, nullable=True, index=True)
    actor_email = Column(String(255), nullable=False)
    actor_role = Column(String(64), nullable=False)
    action = Column(String(64), nullable=False, index=True)
    resource_type = Column(String(64), nullable=True)
    resource_ref = Column(String(128), nullable=True)
    ip_address = Column(String(64), nullable=True)
    details = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False, default=dict)
    prev_hash = Column(String(64), nullable=False)
    event_hash = Column(String(64), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    @property
    def ref_id(self) -> int:
        return int(self.security_audit_events_ref_id)
