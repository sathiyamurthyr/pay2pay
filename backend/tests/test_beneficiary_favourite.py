import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.application.beneficiary_dtos import BeneficiarySearchRequest
from app.application.beneficiary_service import BeneficiaryService
from app.presentation.api.v1.beneficiary import toggle_beneficiary_favorite


def _make_mock_db():
    db = MagicMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.flush = AsyncMock()
    db.rollback = AsyncMock()
    return db


def _scalar_result(value):
    res = MagicMock()
    res.scalars.return_value.first.return_value = value
    return res


def _scalars_all_result(values):
    res = MagicMock()
    res.scalars.return_value.all.return_value = values
    return res


@pytest.mark.asyncio
async def test_1_toggle_epic014_master_after_sp_error_rolls_back_and_toggles_true_to_false():
    db = _make_mock_db()
    bene_uuid = uuid.uuid4()
    company_uuid = uuid.uuid4()

    master = SimpleNamespace(
        public_id=bene_uuid,
        company_id=company_uuid,
        is_favourite=False,
        is_active=True,
        is_deleted=False,
        status="ACTIVE",
        updated_date=None,
    )

    # Call 1: b_obj -> None
    # Call 2: bm_obj -> master
    # Call 3: sp_toggle_beneficiary_favorite -> raises error (simulating missing SP / SQL error)
    db.execute = AsyncMock(
        side_effect=[
            _scalar_result(None),
            _scalar_result(master),
            RuntimeError("function public.sp_toggle_beneficiary_favorite does not exist"),
        ]
    )

    req = MagicMock()
    identity = SimpleNamespace(company_id=company_uuid)

    with patch(
        "app.application.menu_favorite_service.MenuFavoriteService.resolve_authenticated_identity",
        new=AsyncMock(return_value=identity),
    ):
        resp = await toggle_beneficiary_favorite(
            beneficiary_id=str(bene_uuid),
            request=req,
            payload={"sub": "user-1"},
            current_user=SimpleNamespace(id=1, company_id=company_uuid),
            db=db,
        )

    assert db.rollback.await_count == 1
    assert db.commit.await_count == 1
    assert master.is_favourite is True
    assert master.updated_date is not None
    assert resp.data["is_favourite"] is True
    assert resp.data["is_favorite"] is True

    # Toggle back True -> False cleanly
    db2 = _make_mock_db()
    db2.execute = AsyncMock(
        side_effect=[
            _scalar_result(None),
            _scalar_result(master),
            RuntimeError("SP unavailable"),
        ]
    )
    with patch(
        "app.application.menu_favorite_service.MenuFavoriteService.resolve_authenticated_identity",
        new=AsyncMock(return_value=identity),
    ):
        resp2 = await toggle_beneficiary_favorite(
            beneficiary_id=str(bene_uuid),
            request=req,
            payload={"sub": "user-1"},
            current_user=SimpleNamespace(id=1, company_id=company_uuid),
            db=db2,
        )

    assert db2.rollback.await_count == 1
    assert master.is_favourite is False
    assert resp2.data["is_favourite"] is False
    assert resp2.data["is_favorite"] is False


@pytest.mark.asyncio
async def test_2_cross_company_favourite_toggle_blocked_with_403():
    db = _make_mock_db()
    bene_uuid = uuid.uuid4()
    owner_company = uuid.uuid4()
    caller_company = uuid.uuid4()

    master = SimpleNamespace(
        public_id=bene_uuid,
        company_id=owner_company,
        is_favourite=False,
        is_active=True,
        is_deleted=False,
        status="ACTIVE",
    )
    db.execute = AsyncMock(side_effect=[_scalar_result(None), _scalar_result(master)])

    req = MagicMock()
    identity = SimpleNamespace(company_id=caller_company)

    with patch(
        "app.application.menu_favorite_service.MenuFavoriteService.resolve_authenticated_identity",
        new=AsyncMock(return_value=identity),
    ):
        with pytest.raises(HTTPException) as exc:
            await toggle_beneficiary_favorite(
                beneficiary_id=str(bene_uuid),
                request=req,
                payload={"sub": "attacker"},
                current_user=SimpleNamespace(id=2, company_id=caller_company),
                db=db,
            )

    assert exc.value.status_code == 403
    assert master.is_favourite is False
    assert db.commit.await_count == 0


@pytest.mark.asyncio
async def test_3_inactive_or_deleted_beneficiary_returns_404():
    db = _make_mock_db()
    db.execute = AsyncMock(side_effect=[_scalar_result(None), _scalar_result(None)])
    req = MagicMock()
    identity = SimpleNamespace(company_id=uuid.uuid4())

    with patch(
        "app.application.menu_favorite_service.MenuFavoriteService.resolve_authenticated_identity",
        new=AsyncMock(return_value=identity),
    ):
        with pytest.raises(HTTPException) as exc:
            await toggle_beneficiary_favorite(
                beneficiary_id=str(uuid.uuid4()),
                request=req,
                payload={"sub": "user-1"},
                current_user=None,
                db=db,
            )

    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_4_list_beneficiaries_preserves_epic014_persisted_is_favourite():
    db = _make_mock_db()
    cust_uuid = uuid.uuid4()
    fav_master_uuid = uuid.uuid4()
    non_fav_master_uuid = uuid.uuid4()
    now = datetime.now(timezone.utc)

    mapping_fav = SimpleNamespace(customer_id=cust_uuid, beneficiary_id=fav_master_uuid, nickname="Primary")
    mapping_non = SimpleNamespace(customer_id=cust_uuid, beneficiary_id=non_fav_master_uuid, nickname="Secondary")

    master_fav = SimpleNamespace(
        public_id=fav_master_uuid,
        account_holder_name="SATHIYA MURTHY",
        registered_name_in_bank="SATHIYA MURTHY",
        account_number="1234567890126974",
        account_number_masked="XXXX-XXXX-6974",
        ifsc_code="IBKL0000001",
        bank_name="IDBI Bank Ltd",
        verification_status="VERIFIED",
        tenant_id=uuid.uuid4(),
        company_id=uuid.uuid4(),
        created_date=now,
        is_favourite=True,
    )
    master_non = SimpleNamespace(
        public_id=non_fav_master_uuid,
        account_holder_name="MEENAKSHI VISWANATHAN",
        registered_name_in_bank="MEENAKSHI VISWANATHAN",
        account_number="2000123456784321",
        account_number_masked="XXXX-XXXX-4321",
        ifsc_code="SBIN0000800",
        bank_name="State Bank of India",
        verification_status="VERIFIED",
        tenant_id=uuid.uuid4(),
        company_id=uuid.uuid4(),
        created_date=now,
        is_favourite=False,
    )

    db.execute = AsyncMock(
        side_effect=[
            _scalars_all_result([]),  # legacy BeneficiaryModel
            _scalars_all_result([mapping_fav, mapping_non]),  # mappings
            _scalar_result(master_fav),
            _scalar_result(master_non),
        ]
    )

    req = BeneficiarySearchRequest(customer_id=str(cust_uuid), page=1, page_size=20)
    out = await BeneficiaryService.list_beneficiaries(db, req)

    assert len(out) == 2
    by_id = {str(b.public_id): b for b in out}
    assert by_id[str(fav_master_uuid)].is_favourite is True
    assert by_id[str(non_fav_master_uuid)].is_favourite is False
