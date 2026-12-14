"""Enrich enterprise_login_history, location_history, and browser_registry for login geolocation tracking.

Revision ID: vvv033ww44oo
Revises: uuu032vv33nn
Create Date: 2026-12-14 19:00:00.000000
"""
from typing import Sequence, Union
from alembic import op

revision: str = "vvv033ww44oo"
down_revision: Union[str, None] = "uuu032vv33nn"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_SQL = [
    # enterprise_login_history
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS tenant_ref_id BIGINT;",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS company_ref_id BIGINT;",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS retailer_ref_id BIGINT;",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS user_type_ref_id BIGINT;",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS postal_code VARCHAR(20);",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS latitude DOUBLE PRECISION;",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS longitude DOUBLE PRECISION;",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS location_accuracy DOUBLE PRECISION;",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS location_address TEXT;",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS location_captured_at TIMESTAMPTZ;",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS location_permission_status VARCHAR(50);",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS capture_source VARCHAR(50);",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS device_type VARCHAR(50);",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS device_model VARCHAR(150);",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS browser_version VARCHAR(100);",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS os_version VARCHAR(100);",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS user_agent TEXT;",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS login_timezone VARCHAR(100);",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS email_notification_status VARCHAR(50);",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS email_notified_at TIMESTAMPTZ;",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS email_notification_id VARCHAR(150);",
    "ALTER TABLE IF EXISTS enterprise_login_history ADD COLUMN IF NOT EXISTS details JSONB;",
    # location_history
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS tenant_ref_id BIGINT;",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS company_ref_id BIGINT;",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS retailer_ref_id BIGINT;",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS login_event_id UUID;",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS session_id VARCHAR(100);",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS postal_code VARCHAR(20);",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS address TEXT;",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS accuracy_meters DOUBLE PRECISION;",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS captured_at TIMESTAMPTZ;",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS permission_status VARCHAR(50);",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS capture_source VARCHAR(50);",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS timezone VARCHAR(100);",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS device_type VARCHAR(50);",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS device_model VARCHAR(150);",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS os_name VARCHAR(100);",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS os_version VARCHAR(100);",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS browser_name VARCHAR(100);",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS browser_version VARCHAR(100);",
    "ALTER TABLE IF EXISTS location_history ADD COLUMN IF NOT EXISTS user_agent TEXT;",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_location_history_session_id ON location_history (session_id) WHERE session_id IS NOT NULL;",
    # browser_registry
    "ALTER TABLE IF EXISTS browser_registry ADD COLUMN IF NOT EXISTS user_id UUID;",
]


def upgrade() -> None:
    for stmt in UPGRADE_SQL:
        op.execute(stmt)


def downgrade() -> None:
    pass
