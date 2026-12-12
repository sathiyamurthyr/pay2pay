import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.application.epic014_beneficiary_service import (
    INACTIVE_BENEFICIARY_STATUSES,
    Epic014BeneficiaryService,
)


def _make_mock_db():
    db = MagicMock()
    db.add = MagicMock()
    db.delete = MagicMock()
    db.commit = AsyncMock()
    db.flush = AsyncMock()
    db.rollback = AsyncMock()
    return db


@pytest.mark.asyncio
async def test_1_active_account_blocked_in_duplicate_check():
    db = _make_mock_db()
    active_master = MagicMock()
    active_master.public_id = uuid.uuid4()
    active_master.account_holder_name = "SATHIYA MURTHY RAGHU RAMAN"
    active_master.registered_name_in_bank = "SATHIYA MURTHY RAGHU RAMAN"
    active_master.account_number_masked = "XXXX-XXXX-6974"
    active_master.ifsc_code = "IBKL0000001"
    active_master.bank_name = "IDBI BANK"
    active_master.verification_status = "VERIFIED"

    res_mock = MagicMock()
    res_mock.scalars.return_value.first.return_value = active_master
    db.execute = AsyncMock(return_value=res_mock)

    out = await Epic014BeneficiaryService.check_existing_account_for_customer(
        db=db,
        customer_id=uuid.uuid4(),
        account_number="123456786974",
        ifsc_code="IBKL0000001",
    )
    assert out["is_duplicate"] is True
    assert out["message"] == "This bank account is already registered for this customer."

    # Verify compiled SQL enforces active & non-deleted filters
    executed_stmt = db.execute.call_args[0][0]
    sql_str = str(executed_stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    assert "beneficiary_master.is_active = true" in sql_str
    assert "beneficiary_master.is_deleted = false" in sql_str
    assert "beneficiary_customer_mapping.is_deleted = false" in sql_str
    for st in INACTIVE_BENEFICIARY_STATUSES:
        assert st in sql_str


@pytest.mark.asyncio
async def test_2_deleted_or_inactive_account_allowed_when_no_active_match():
    db = _make_mock_db()
    res_mock = MagicMock()
    res_mock.scalars.return_value.first.return_value = None
    db.execute = AsyncMock(return_value=res_mock)

    out = await Epic014BeneficiaryService.check_existing_account_for_customer(
        db=db,
        customer_id=uuid.uuid4(),
        account_number="123456786974",
        ifsc_code="IBKL0000001",
    )
    assert out == {"is_duplicate": False}


@pytest.mark.asyncio
async def test_3_register_blocks_active_duplicate_with_exact_409_message():
    db = _make_mock_db()
    active_master = MagicMock()
    active_master.public_id = uuid.uuid4()
    active_master.account_holder_name = "SATHIYA MURTHY RAGHU RAMAN"
    active_master.registered_name_in_bank = "SATHIYA MURTHY RAGHU RAMAN"
    active_master.account_number_masked = "XXXX-XXXX-6974"
    active_master.ifsc_code = "IBKL0000001"
    active_master.bank_name = "IDBI BANK"
    active_master.verification_status = "VERIFIED"
    active_master.status = "ACTIVE"

    res_mock = MagicMock()
    res_mock.scalars.return_value.first.return_value = active_master
    db.execute = AsyncMock(return_value=res_mock)

    with pytest.raises(HTTPException) as exc:
        await Epic014BeneficiaryService.register_and_verify_beneficiary(
            db=db,
            tenant_id=uuid.uuid4(),
            company_id=None,
            customer_id=uuid.uuid4(),
            account_number="123456786974",
            confirm_account_number="123456786974",
            ifsc_code="IBKL0000001",
            bank_name="IDBI BANK",
        )
    assert exc.value.status_code == 409
    assert exc.value.detail["message"] == "This bank account is already registered for this customer."


@pytest.mark.asyncio
async def test_4_soft_delete_never_physically_deletes_and_marks_all_inactive():
    db = _make_mock_db()
    b_uuid = uuid.uuid4()
    c_uuid = uuid.uuid4()

    mapping_row = MagicMock(is_active=True, is_deleted=False, deleted_at=None, deleted_by=None)
    master_row = MagicMock(is_active=True, is_deleted=False, status="ACTIVE", record_status="ACTIVE", deleted_at=None, deleted_by=None)
    leg_row = MagicMock(is_active=True, is_deleted=False, beneficiary_status="ACTIVE", record_status="ACTIVE", deleted_at=None, deleted_by=None)
    bba_row = MagicMock(is_active=True, is_deleted=False, deleted_at=None, deleted_by=None)

    r_map = MagicMock()
    r_map.scalars.return_value.all.return_value = [mapping_row]
    r_master = MagicMock()
    r_master.scalars.return_value.first.return_value = master_row
    r_leg = MagicMock()
    r_leg.scalars.return_value.first.return_value = leg_row
    r_bba = MagicMock()
    r_bba.scalars.return_value.all.return_value = [bba_row]

    db.execute = AsyncMock(side_effect=[r_map, r_master, r_leg, r_bba])

    res = await Epic014BeneficiaryService.soft_delete_beneficiary(
        db=db,
        beneficiary_id=str(b_uuid),
        customer_id=str(c_uuid),
        deleted_by="retailer@near4you.store",
    )

    assert res["status"] == "SUCCESS"
    assert res["is_deleted"] is True
    assert res["is_active"] is False
    db.delete.assert_not_called()
    assert mapping_row.is_active is False and mapping_row.is_deleted is True
    assert master_row.is_active is False and master_row.is_deleted is True and master_row.status == "INACTIVE"
    assert leg_row.is_active is False and leg_row.is_deleted is True and leg_row.beneficiary_status == "INACTIVE"
    assert bba_row.is_active is False and bba_row.is_deleted is True
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_5_directory_default_pagination_no_full_account_exposed():
    from datetime import datetime, timezone
    db = _make_mock_db()
    cust_id = uuid.uuid4()
    comp_id = uuid.uuid4()

    master = MagicMock()
    master.public_id = uuid.uuid4()
    master.account_holder_name = "SATHIYA MURTHY"
    master.registered_name_in_bank = "SATHIYA MURTHY"
    master.account_number = "123456786974"
    master.account_number_masked = "XXXX-XXXX-6974"
    master.ifsc_code = "IBKL0000001"
    master.bank_name = "IDBI BANK"
    master.verification_status = "VERIFIED"
    master.status = "ACTIVE"
    master.is_active = True
    master.is_deleted = False
    master.created_date = datetime(2026, 12, 11, tzinfo=timezone.utc)

    mapping = MagicMock()
    mapping.nickname = "Primary IDBI"
    mapping.is_active = True
    mapping.is_deleted = False

    r_count = MagicMock()
    r_count.scalar.return_value = 7
    r_active_count = MagicMock()
    r_active_count.scalar.return_value = 7
    r_banks = MagicMock()
    r_banks.scalars.return_value.all.return_value = ["HDFC Bank", "IDBI BANK"]
    r_rows = MagicMock()
    r_rows.all.return_value = [(master, mapping)]

    db.execute = AsyncMock(side_effect=[r_count, r_active_count, r_banks, r_rows])

    out = await Epic014BeneficiaryService.get_beneficiary_directory(
        db=db,
        customer_id=cust_id,
        company_id=comp_id,
        search="6974",
        status_filter="VERIFIED",
        bank_name="IDBI BANK",
        from_date="2026-12-01",
        to_date="2026-12-11",
        page=1,
        page_size=5,
    )

    assert out["total"] == 7
    assert out["active_total"] == 7
    assert out["page"] == 1
    assert out["page_size"] == 5
    assert out["total_pages"] == 2
    assert out["available_banks"] == ["HDFC Bank", "IDBI BANK"]
    assert len(out["items"]) == 1
    item = out["items"][0]
    assert "account_number" not in item
    assert item["maskedAccountNumber"] == "XXXX-XXXX-6974"
    assert item["ifsc"] == "IBKL0000001"

    # Verify stable secondary sort key (beneficiary_master.id DESC) in data query
    data_stmt = db.execute.call_args_list[3][0][0]
    sql_str = str(data_stmt.compile(dialect=postgresql.dialect()))
    assert "beneficiary_master.created_date DESC, beneficiary_master.id DESC" in sql_str
    assert "LIMIT" in sql_str
