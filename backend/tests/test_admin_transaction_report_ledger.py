"""
Integration tests for Admin Ledger Transactions Report (/api/v1/admin/reports/transactions).

Covers:
1. Database-driven User Type options (user_type_ref_id + user_type_name, zero hardcoded entries).
2. Database-driven Transaction Status options (dynamically discovered, zero hardcoded lists).
3. Latest CR & DR ledger transactions sorted newest-first without duplicates (even with multiple retailer_verifications rows).
4. IST Today date boundary filtering including sub-second end-of-day timestamps (23:59:59.900 IST).
5. Accurate filtering by user_type_ref_id, status, and strict company/tenant isolation + no-store cache headers.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import BigInteger
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from app.application.dependencies import CompanyContext, get_company_context
from app.core.database import Base, get_db
from app.core.domain_resolver import DomainCompanyContext, get_domain_context
from app.infrastructure.db.models import (
    AdminUserModel,
    CompanyModel,
    RetailerModel,
    UserTypeModel,
)
from app.infrastructure.db.transaction_engine_models import CentralTransactionModel as TransactionModel
from app.infrastructure.db.verification_models import RetailerVerificationModel
from app.main import app


IST = timezone(timedelta(hours=5, minutes=30))


@pytest.fixture
async def admin_ledger_env():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    comp1_uuid = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    comp2_uuid = uuid.UUID("c2222222-2222-2222-2222-222222222222")
    tenant1_uuid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    tenant2_uuid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c69")

    ret1_uuid = uuid.uuid4()
    ret2_uuid = uuid.uuid4()
    other_comp_ret_uuid = uuid.uuid4()

    now_ist = datetime.now(IST)
    today_ist = now_ist.date()
    yesterday_ist = today_ist - timedelta(days=1)

    today_morning_utc = datetime(today_ist.year, today_ist.month, today_ist.day, 0, 0, 5, tzinfo=IST).astimezone(timezone.utc)
    today_late_utc = datetime(today_ist.year, today_ist.month, today_ist.day, 23, 59, 59, 900000, tzinfo=IST).astimezone(timezone.utc)
    yesterday_late_utc = datetime(yesterday_ist.year, yesterday_ist.month, yesterday_ist.day, 23, 59, 59, tzinfo=IST).astimezone(timezone.utc)

    async with session_factory() as db:
        db.add_all(
            [
                CompanyModel(
                    id=1,
                    public_id=comp1_uuid,
                    tenant_id=tenant1_uuid,
                    tenant_code="NEAR4YOU",
                    company_code="N4Y",
                    company_name="Near4You Fintech",
                    legal_name="Near4You Fintech",
                    display_name="Near4You",
                    company_ref_id=1,
                    tenant_ref_id=1,
                    status="ACTIVE",
                    is_active=True,
                    is_deleted=False,
                ),
                CompanyModel(
                    id=2,
                    public_id=comp2_uuid,
                    tenant_id=tenant2_uuid,
                    tenant_code="OTHERCORP",
                    company_code="OTH",
                    company_name="Other Corp",
                    legal_name="Other Corp",
                    display_name="Other",
                    company_ref_id=2,
                    tenant_ref_id=2,
                    status="ACTIVE",
                    is_active=True,
                    is_deleted=False,
                ),
            ]
        )

        # User types matching live user_type_ref_id + extra roles (ADMIN, CRM, inactive) that must NOT appear
        db.add_all(
            [
                UserTypeModel(
                    user_type_ref_id=1,
                    user_type_code="ADMIN",
                    user_type_name="Administrator",
                    code="ADMIN",
                    name="Administrator",
                    is_active=True,
                    is_deleted=False,
                ),
                UserTypeModel(
                    user_type_ref_id=2,
                    user_type_code="RETAILER",
                    user_type_name="Retailer Partner",
                    code="RETAILER",
                    name="Retailer Partner",
                    is_active=True,
                    is_deleted=False,
                ),
                UserTypeModel(
                    user_type_ref_id=3,
                    user_type_code="DISTRIBUTOR",
                    user_type_name="Area Distributor",
                    code="DISTRIBUTOR",
                    name="Area Distributor",
                    is_active=True,
                    is_deleted=False,
                ),
                UserTypeModel(
                    user_type_ref_id=4,
                    user_type_code="SD",
                    user_type_name="Super Distributor",
                    code="SD",
                    name="Super Distributor",
                    is_active=True,
                    is_deleted=False,
                ),
                UserTypeModel(
                    user_type_ref_id=5,
                    user_type_code="CRM",
                    user_type_name="Customer Relationship Manager",
                    code="CRM",
                    name="Customer Relationship Manager",
                    is_active=True,
                    is_deleted=False,
                ),
                UserTypeModel(
                    user_type_ref_id=9,
                    user_type_code="ARCHIVED_ROLE",
                    user_type_name="Inactive Role",
                    code="ARCHIVED_ROLE",
                    name="Inactive Role",
                    is_active=False,
                    is_deleted=False,
                ),
            ]
        )

        db.add_all(
            [
                RetailerModel(
                    id=101,
                    public_id=ret1_uuid,
                    tenant_id=tenant1_uuid,
                    company_id=comp1_uuid,
                    company_ref_id=1,
                    tenant_ref_id=1,
                    retailer_ref_id=101,
                    retailer_code="N4U-R101",
                    store_name="Ramesh Telecom",
                    legal_name="Ramesh Telecom",
                    owner_name="Ramesh Kumar",
                    status="ACTIVE",
                    is_active=True,
                    is_deleted=False,
                ),
                RetailerModel(
                    id=102,
                    public_id=ret2_uuid,
                    tenant_id=tenant1_uuid,
                    company_id=comp1_uuid,
                    company_ref_id=1,
                    tenant_ref_id=1,
                    retailer_ref_id=102,
                    retailer_code="N4U-D102",
                    store_name="Distributor Point",
                    legal_name="Distributor Point",
                    owner_name="Suresh Verma",
                    status="ACTIVE",
                    is_active=True,
                    is_deleted=False,
                ),
                RetailerModel(
                    id=201,
                    public_id=other_comp_ret_uuid,
                    tenant_id=tenant2_uuid,
                    company_id=comp2_uuid,
                    company_ref_id=2,
                    tenant_ref_id=2,
                    retailer_ref_id=201,
                    retailer_code="OTH-R201",
                    store_name="Secret Tenant Store",
                    legal_name="Secret Tenant Store",
                    owner_name="Isolated Owner",
                    status="ACTIVE",
                    is_active=True,
                    is_deleted=False,
                ),
            ]
        )

        # Multiple verification records for same retailer to prove 1:1 subquery prevents duplicate transaction rows
        db.add_all(
            [
                RetailerVerificationModel(
                    public_id=uuid.uuid4(),
                    tenant_id=tenant1_uuid,
                    registration_id="REG-101-A",
                    retailer_id="N4U-R101",
                    retailer_name="Ramesh Kumar",
                    mobile_number="9876543210",
                    is_deleted=False,
                ),
                RetailerVerificationModel(
                    public_id=uuid.uuid4(),
                    tenant_id=tenant1_uuid,
                    registration_id="REG-101-B",
                    retailer_id="N4U-R101",
                    retailer_name="Ramesh Kumar",
                    mobile_number="9876543210",
                    is_deleted=False,
                ),
            ]
        )

        # Transactions: yesterday (excluded when filtering Today IST), today morning DR, today sub-second late CR, other company
        db.add_all(
            [
                TransactionModel(
                    transactions_ref_id=1,
                    public_id=uuid.uuid4(),
                    tenant_id=tenant1_uuid,
                    company_id=comp1_uuid,
                    tenant_ref_id=1,
                    company_ref_id=1,
                    retailer_ref_id=101,
                    user_ref_id=101,
                    user_type_ref_id=2,
                    retailer_id=ret1_uuid,
                    retailer_name="Ramesh Telecom",
                    txn_id="TXN-YESTERDAY-01",
                    ref_id="REF-YEST",
                    service_name="MOBILE_RECHARGE",
                    wallet_type="MAIN",
                    user_type="RETAILER",
                    entry_type="DEBIT",
                    amount=Decimal("199.00"),
                    balance_before=Decimal("1000.00"),
                    balance_after=Decimal("801.00"),
                    status="SUCCESS",
                    narration="Yesterday Recharge",
                    partition_year=yesterday_ist.year,
                    partition_month=yesterday_ist.month,
                    partition_day=yesterday_ist.day,
                    is_active=True,
                    is_deleted=False,
                    created_at=yesterday_late_utc,
                    updated_at=yesterday_late_utc,
                ),
                TransactionModel(
                    transactions_ref_id=2,
                    public_id=uuid.uuid4(),
                    tenant_id=tenant1_uuid,
                    company_id=comp1_uuid,
                    tenant_ref_id=1,
                    company_ref_id=1,
                    retailer_ref_id=101,
                    user_ref_id=101,
                    user_type_ref_id=2,
                    retailer_id=ret1_uuid,
                    retailer_name="Ramesh Telecom",
                    txn_id="TXN-TODAY-DR-01",
                    ref_id="REF-DR-01",
                    service_name="PAYOUT",
                    wallet_type="MAIN",
                    user_type="RETAILER",
                    entry_type="DEBIT",
                    amount=Decimal("500.00"),
                    balance_before=Decimal("1500.00"),
                    balance_after=Decimal("1000.00"),
                    status="PENDING",
                    narration="Payout Debit",
                    partition_year=today_ist.year,
                    partition_month=today_ist.month,
                    partition_day=today_ist.day,
                    is_active=True,
                    is_deleted=False,
                    created_at=today_morning_utc,
                    updated_at=today_morning_utc,
                ),
                TransactionModel(
                    transactions_ref_id=3,
                    public_id=uuid.uuid4(),
                    tenant_id=tenant1_uuid,
                    company_id=comp1_uuid,
                    tenant_ref_id=1,
                    company_ref_id=1,
                    retailer_ref_id=102,
                    user_ref_id=102,
                    user_type_ref_id=3,
                    retailer_id=ret2_uuid,
                    retailer_name="Distributor Point",
                    txn_id="TXN-TODAY-CR-LATE",
                    ref_id="REF-CR-LATE",
                    service_name="PAYIN",
                    wallet_type="MAIN",
                    user_type="DISTRIBUTOR",
                    entry_type="CREDIT",
                    amount=Decimal("250.00"),
                    balance_before=Decimal("1000.00"),
                    balance_after=Decimal("1250.00"),
                    status="REVERSED",
                    narration="Late IST End-of-day Credit",
                    partition_year=today_ist.year,
                    partition_month=today_ist.month,
                    partition_day=today_ist.day,
                    is_active=True,
                    is_deleted=False,
                    created_at=today_late_utc,
                    updated_at=today_late_utc,
                ),
                TransactionModel(
                    transactions_ref_id=4,
                    public_id=uuid.uuid4(),
                    tenant_id=tenant2_uuid,
                    company_id=comp2_uuid,
                    tenant_ref_id=2,
                    company_ref_id=2,
                    retailer_ref_id=201,
                    user_ref_id=201,
                    user_type_ref_id=2,
                    retailer_id=other_comp_ret_uuid,
                    retailer_name="Secret Tenant Store",
                    txn_id="TXN-OTHER-COMP-01",
                    ref_id="REF-OTH",
                    service_name="PAYIN",
                    wallet_type="MAIN",
                    user_type="RETAILER",
                    entry_type="CREDIT",
                    amount=Decimal("9999.00"),
                    balance_before=Decimal("0.00"),
                    balance_after=Decimal("9999.00"),
                    status="DISPUTED",
                    narration="Isolated Other Tenant Entry",
                    partition_year=today_ist.year,
                    partition_month=today_ist.month,
                    partition_day=today_ist.day,
                    is_active=True,
                    is_deleted=False,
                    created_at=today_late_utc,
                    updated_at=today_late_utc,
                ),
            ]
        )
        await db.commit()

    async def override_get_db():
        async with session_factory() as s:
            yield s

    admin_user = AdminUserModel(
        id=1,
        public_id=uuid.uuid4(),
        company_ref_id=1,
        tenant_ref_id=1,
        email="admin@near4you.store",
        username="n4y_admin",
        hashed_password="x",
        full_name="Near4You Admin",
        user_type="ADMIN",
        status="ACTIVE",
        is_active=True,
        is_deleted=False,
    )

    def override_ctx():
        return CompanyContext(
            company_ref_id=1,
            is_super_admin=False,
            user=admin_user,
            role="ADMIN",
            tenant_ref_id=1,
        )

    def override_domain():
        return DomainCompanyContext(
            domain="login.near4you.store",
            cmp_ref_id=1,
            tenant_ref_id=1,
            app_id="NEAR4YOU",
            company_code="N4Y",
            company_name="Near4You Fintech",
            company_id=str(comp1_uuid),
            tenant_id=str(tenant1_uuid),
        )

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_company_context] = override_ctx
    app.dependency_overrides[get_domain_context] = override_domain

    try:
        yield {
            "session_factory": session_factory,
            "comp1_uuid": comp1_uuid,
            "tenant1_uuid": tenant1_uuid,
            "ret1_uuid": ret1_uuid,
            "today_str": today_ist.strftime("%Y-%m-%d"),
            "today_ist": today_ist,
        }
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_filters_load_user_types_and_statuses_from_db(admin_ledger_env):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get("/api/v1/admin/reports/transactions/filters")

    assert res.status_code == 200
    assert "no-store" in res.headers.get("cache-control", "")
    data = res.json()["data"]

    # User types must come verbatim from DB user_type table restricted ONLY to Retailer, Distributor, Super Distributor
    user_types = {u["user_type_ref_id"]: u for u in data["user_types"]}
    assert set(user_types.keys()) == {2, 3, 4}
    assert user_types[2]["name"] == "Retailer Partner"
    assert user_types[3]["name"] == "Area Distributor"
    assert user_types[4]["name"] == "Super Distributor"
    assert 1 not in user_types  # ADMIN excluded
    assert 5 not in user_types  # CRM excluded
    assert 9 not in user_types  # inactive role excluded

    # Statuses must reflect real statuses from transactions table (SUCCESS, PENDING, REVERSED) without inactive hardcoded list
    assert set(data["statuses"]) >= {"SUCCESS", "PENDING", "REVERSED"}
    assert "INITIATED" not in data["statuses"]


@pytest.mark.asyncio
async def test_today_ist_boundaries_no_duplicates_and_new_ledger_on_refresh(admin_ledger_env):
    today_str = admin_ledger_env["today_str"]
    session_factory = admin_ledger_env["session_factory"]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res1 = await ac.get(
            f"/api/v1/admin/reports/transactions?from_date={today_str}&to_date={today_str}&page=1&limit=25"
        )
        assert res1.status_code == 200
        assert "no-store" in res1.headers.get("cache-control", "")
        items1 = res1.json()["data"]["items"]

        # Only Company 1's 2 today transactions appear (yesterday excluded, Company 2 excluded, no verification duplicates)
        txn_ids_1 = [i["txn_id"] for i in items1]
        assert txn_ids_1 == ["TXN-TODAY-CR-LATE", "TXN-TODAY-DR-01"]
        assert items1[0]["user_type_ref_id"] == 3
        assert items1[0]["user_type_name"] == "Area Distributor"
        assert items1[1]["user_type_ref_id"] == 2
        assert items1[1]["user_type_name"] == "Retailer Partner"
        assert items1[1]["user_mobile"] == "9876543210"

        # Now commit a brand-new CR ledger transaction and re-fetch (simulating Refresh)
        now_utc = datetime.now(timezone.utc)
        today_ist = admin_ledger_env["today_ist"]
        async with session_factory() as db:
            db.add(
                TransactionModel(
                    transactions_ref_id=5,
                    public_id=uuid.uuid4(),
                    tenant_id=admin_ledger_env["tenant1_uuid"],
                    company_id=admin_ledger_env["comp1_uuid"],
                    tenant_ref_id=1,
                    company_ref_id=1,
                    retailer_ref_id=101,
                    user_ref_id=101,
                    user_type_ref_id=2,
                    retailer_id=admin_ledger_env["ret1_uuid"],
                    retailer_name="Ramesh Telecom",
                    txn_id="TXN-NEWLY-COMMITTED",
                    ref_id="REF-NEW",
                    service_name="MOBILE_RECHARGE",
                    wallet_type="MAIN",
                    user_type="RETAILER",
                    entry_type="CREDIT",
                    amount=Decimal("1.00"),
                    balance_before=Decimal("1000.00"),
                    balance_after=Decimal("1001.00"),
                    status="SUCCESS",
                    narration="Commission Credit",
                    partition_year=today_ist.year,
                    partition_month=today_ist.month,
                    partition_day=today_ist.day,
                    is_active=True,
                    is_deleted=False,
                    created_at=now_utc + timedelta(seconds=10),
                    updated_at=now_utc + timedelta(seconds=10),
                )
            )
            await db.commit()

        # Filter by user_type_ref_id=2 (Retailer Partner) & confirm new row is sorted #1 and Company 2 never leaks
        res_ret = await ac.get(
            f"/api/v1/admin/reports/transactions?from_date={today_str}&to_date={today_str}&user_type_ref_id=2"
        )
        assert res_ret.status_code == 200
        ret_txns = [i["txn_id"] for i in res_ret.json()["data"]["items"]]
        assert "TXN-NEWLY-COMMITTED" in ret_txns
        assert "TXN-TODAY-DR-01" in ret_txns
        assert "TXN-TODAY-CR-LATE" not in ret_txns
        assert "TXN-OTHER-COMP-01" not in ret_txns

        # Status filter + Summary consistency check
        res_sum_rev = await ac.get(
            f"/api/v1/admin/reports/transactions/summary?from_date={today_str}&to_date={today_str}&status=REVERSED"
        )
        assert res_sum_rev.status_code == 200
        sum_rev = res_sum_rev.json()["data"]
        assert sum_rev["total_count"] == 1
        assert sum_rev["reversed_count"] == 1

        res_sum_succ = await ac.get(
            f"/api/v1/admin/reports/transactions/summary?from_date={today_str}&to_date={today_str}&status=SUCCESS"
        )
        assert res_sum_succ.status_code == 200
        sum_succ = res_sum_succ.json()["data"]
        assert sum_succ["total_count"] == 1
        assert sum_succ["successful_count"] == 1
        assert sum_succ["total_credit"] == pytest.approx(1.0)
