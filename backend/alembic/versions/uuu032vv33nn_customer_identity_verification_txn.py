"""Add customer_identity_verification_txn table for company-wise PAN/Aadhaar verification traceability & idempotency.

Revision ID: uuu032vv33nn
Revises: ttt031uu22mm
Create Date: 2026-12-10 17:45:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "uuu032vv33nn"
down_revision: Union[str, None] = "ttt031uu22mm"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "customer_identity_verification_txn",
        sa.Column("customer_identity_verification_txn_ref_id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("public_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("company_ref_id", sa.BigInteger(), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("retailer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("mobile_number", sa.String(length=20), nullable=False),
        sa.Column("verification_method", sa.String(length=20), nullable=False),
        sa.Column("masked_identifier", sa.String(length=32), nullable=False),
        sa.Column("identifier_hash", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("charge_amount", sa.Numeric(precision=12, scale=2), nullable=False, server_default="4.00"),
        sa.Column("verification_status", sa.String(length=30), nullable=False, server_default="DEBITED"),
        sa.Column("provider_name", sa.String(length=50), nullable=False, server_default="CASHFREE"),
        sa.Column("provider_ref_id", sa.String(length=120), nullable=True),
        sa.Column("debit_txn_id", sa.String(length=100), nullable=True),
        sa.Column("refund_txn_id", sa.String(length=100), nullable=True),
        sa.Column("verified_name", sa.String(length=255), nullable=True),
        sa.Column("email_status", sa.String(length=30), nullable=True),
        sa.Column("email_error", sa.Text(), nullable=True),
        sa.Column("qr_token", sa.String(length=128), nullable=True),
        sa.Column("qr_revoked", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("qr_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("customer_identity_verification_txn_ref_id"),
        sa.UniqueConstraint("idempotency_key", name="uq_cust_id_verif_txn_idempotency"),
        sa.UniqueConstraint("public_id", name="uq_cust_id_verif_txn_public_id"),
    )
    op.create_index("ix_cust_id_verif_txn_company_ref", "customer_identity_verification_txn", ["company_ref_id"])
    op.create_index("ix_cust_id_verif_txn_mobile", "customer_identity_verification_txn", ["mobile_number"])
    op.create_index("ix_cust_id_verif_txn_status", "customer_identity_verification_txn", ["verification_status"])
    op.create_index("ix_cust_id_verif_txn_ident_hash", "customer_identity_verification_txn", ["company_ref_id", "verification_method", "identifier_hash"])


def downgrade() -> None:
    op.drop_index("ix_cust_id_verif_txn_ident_hash", table_name="customer_identity_verification_txn")
    op.drop_index("ix_cust_id_verif_txn_status", table_name="customer_identity_verification_txn")
    op.drop_index("ix_cust_id_verif_txn_mobile", table_name="customer_identity_verification_txn")
    op.drop_index("ix_cust_id_verif_txn_company_ref", table_name="customer_identity_verification_txn")
    op.drop_table("customer_identity_verification_txn")
