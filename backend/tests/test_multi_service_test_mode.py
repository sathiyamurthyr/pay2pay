import uuid
from decimal import Decimal

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import BigInteger, event, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from app.application.bankme_payin_adapter import MockPayInAdapter
from app.application.bbps_service import bbps_unified_service
from app.application.commercial_charges_service import CommercialChargesService
from app.application.enterprise_payout_execution_service import EnterprisePayoutExecutionService
from app.application.menu_favorite_service import MenuFavoriteService
from app.application.mobile_recharge_service import MobileRechargeService
from app.application.payin_dtos import BankMeWebhookPayload, CommonPayInRequest
from app.application.payin_service import PayInService
from app.application.payout_vendor_adapter import PayoutVendorAdapterFactory, SimulatedVendorAdapter
from app.application.retailer_card_service import RetailerCardService
from app.application.service_test_mode import (
    SERVICE_REGISTRY,
    ServiceTestModeGuard,
    ServiceTestWalletEngine,
)
from app.application.unisus_pay_service import unisus_pay_service
from app.application.wallet_balance_service import WalletBalanceAdjustmentService
from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.infrastructure.db.bank_master_models import BankMasterModel
from app.infrastructure.db.bbps_models import (
    BbpsBillFetchHistoryModel,
    BbpsBillerMasterModel,
    BbpsCategoryModel,
    BbpsChargeConfigModel,
    BbpsPaymentRequestHistoryModel,
    BbpsReversalHistoryModel,
    BbpsServiceModel,
    BbpsStatusCheckHistoryModel,
    BbpsTransactionAuditLogModel,
    BbpsTransactionModel,
    BbpsVendorModel,
    BbpsVendorServiceMappingModel,
)
from app.infrastructure.db.beneficiary_models import BeneficiaryModel
from app.infrastructure.db.commercial_charges_models import (
    CommercialChargeHistoryModel,
    CompanyCommercialChargeModel,
    N4yCommercialChargeModel,
    VendorCommercialChargeModel,
)
from app.infrastructure.db.customer_models import CustomerModel, CustomerServiceConfigurationModel
from app.infrastructure.db.enterprise_payout_models import EnterprisePayoutTransactionModel
from app.infrastructure.db.mobile_recharge_models import (
    MobileRechargeAuditLogModel,
    MobileRechargeBillFetchModel,
    MobileRechargeCircleModel,
    MobileRechargeMockWalletLedgerModel,
    MobileRechargeMockWalletModel,
    MobileRechargeOperatorModel,
    MobileRechargePlanCacheModel,
    MobileRechargeRuleConfigModel,
    MobileRechargeTransactionModel,
    MobileRechargeVendorConfigModel,
)
from app.infrastructure.db.models import (
    AdminUserModel,
    CompanyConfigurationModel,
    CompanyModel,
    MdrConfigurationModel,
    PayoutTransactionModel,
    RetailerModel,
    RetailerMpinAuditModel,
    RetailerWalletModel,
    RoleModel,
    UserRoleModel,
    UserSessionModel,
    UserTypeModel,
    WalletLedgerModel,
)
from app.infrastructure.db.payin_models import (
    PayinApiLogModel,
    PayinAuditLogModel,
    PayinCallbackLogModel,
    PayinCardTypeModel,
    PayinCompanyCfgModel,
    PayinCompanyVendorModel,
    PayinMdrCfgModel,
    PayinPaymentModeModel,
    ReceiptShortLinkModel,
    PayinServiceTypeModel,
    PayinTransactionModel,
    PayinVendorModel,
)
from app.infrastructure.db.payout_workflow_models import CustomerPinModel
from app.infrastructure.db.retailer_card_models import (
    RetailerCardAuditLogModel,
    RetailerCreditCardModel,
)
from app.infrastructure.db.topup_request_model import TopupRequestModel
from app.infrastructure.db.unisus_pay_models import (
    UnisusPayConfigModel,
    UnisusPayPaymentRequestModel,
    UnisusPayQrCodeModel,
    UnisusQrMdrConfigModel,
)
from app.main import app


@pytest.fixture
async def multi_svc_env(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)

    @event.listens_for(engine.sync_engine, "before_cursor_execute", retval=True)
    def _strip_public_schema_for_sqlite(conn, cursor, statement, parameters, context, executemany):
        if "public." in statement:
            statement = statement.replace("public.", "")
        return statement, parameters

    MobileRechargeService.reset_runtime_cache()

    tables = [
        CompanyModel.__table__,
        CompanyConfigurationModel.__table__,
        MdrConfigurationModel.__table__,
        UserTypeModel.__table__,
        RoleModel.__table__,
        UserRoleModel.__table__,
        UserSessionModel.__table__,
        AdminUserModel.__table__,
        RetailerModel.__table__,
        RetailerMpinAuditModel.__table__,
        RetailerWalletModel.__table__,
        WalletLedgerModel.__table__,
        CustomerPinModel.__table__,
        CustomerModel.__table__,
        BeneficiaryModel.__table__,
        CustomerServiceConfigurationModel.__table__,
        BankMasterModel.__table__,
        BbpsVendorModel.__table__,
        BbpsCategoryModel.__table__,
        BbpsServiceModel.__table__,
        BbpsBillerMasterModel.__table__,
        BbpsVendorServiceMappingModel.__table__,
        BbpsChargeConfigModel.__table__,
        BbpsTransactionModel.__table__,
        BbpsBillFetchHistoryModel.__table__,
        BbpsPaymentRequestHistoryModel.__table__,
        BbpsStatusCheckHistoryModel.__table__,
        BbpsReversalHistoryModel.__table__,
        BbpsTransactionAuditLogModel.__table__,
        CommercialChargeHistoryModel.__table__,
        CompanyCommercialChargeModel.__table__,
        N4yCommercialChargeModel.__table__,
        VendorCommercialChargeModel.__table__,
        MobileRechargeVendorConfigModel.__table__,
        MobileRechargeOperatorModel.__table__,
        MobileRechargeCircleModel.__table__,
        MobileRechargeRuleConfigModel.__table__,
        MobileRechargeTransactionModel.__table__,
        MobileRechargeBillFetchModel.__table__,
        MobileRechargePlanCacheModel.__table__,
        MobileRechargeAuditLogModel.__table__,
        MobileRechargeMockWalletModel.__table__,
        MobileRechargeMockWalletLedgerModel.__table__,
        PayoutTransactionModel.__table__,
        EnterprisePayoutTransactionModel.__table__,
        RetailerCreditCardModel.__table__,
        RetailerCardAuditLogModel.__table__,
        UnisusPayQrCodeModel.__table__,
        UnisusPayPaymentRequestModel.__table__,
        UnisusPayConfigModel.__table__,
        UnisusQrMdrConfigModel.__table__,
        TopupRequestModel.__table__,
        PayinServiceTypeModel.__table__,
        PayinPaymentModeModel.__table__,
        PayinCardTypeModel.__table__,
        PayinVendorModel.__table__,
        PayinCompanyCfgModel.__table__,
        PayinCompanyVendorModel.__table__,
        PayinMdrCfgModel.__table__,
        PayinTransactionModel.__table__,
        PayinCallbackLogModel.__table__,
        PayinAuditLogModel.__table__,
        PayinApiLogModel.__table__,
        ReceiptShortLinkModel.__table__,
    ]

    async with engine.begin() as conn:
        for t in tables:
            await conn.run_sync(lambda sync_conn, tbl=t: tbl.create(sync_conn, checkfirst=True))
    CommercialChargesService._tables_ready = True

    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    # CRITICAL NEGATIVE ASSERTION INFRASTRUCTURE: Record ANY outgoing live HTTP attempt
    outgoing_http_calls = []
    orig_async_send = httpx.AsyncClient.send

    async def _forbidden_async_send(self, request, *args, **kwargs):
        if str(request.url.host) in ("login.near4you.store", "test"):
            return await orig_async_send(self, request, *args, **kwargs)
        outgoing_http_calls.append(f"{request.method} {request.url}")
        raise AssertionError(f"FORBIDDEN LIVE VENDOR HTTP REQUEST IN TEST MODE: {request.method} {request.url}")

    monkeypatch.setattr(httpx.AsyncClient, "send", _forbidden_async_send)

    # Guard WalletBalanceAdjustmentService so Test Mode NEVER triggers production wallet SP
    prod_wallet_sp_calls = []
    orig_prod_wallet_sp = WalletBalanceAdjustmentService.execute_wallet_balance_update

    @classmethod
    async def _guarded_prod_wallet_sp(cls, db, dto):
        prod_wallet_sp_calls.append((dto.service_name, dto.entry_type, dto.amount, dto.txn_id))
        return await orig_prod_wallet_sp(db, dto)

    monkeypatch.setattr(WalletBalanceAdjustmentService, "execute_wallet_balance_update", _guarded_prod_wallet_sp)

    # Seed Tenant, Company 1 (Near4You), Users, Wallets, Operators & Vendors
    tenant_uuid = uuid.UUID("547aa7bb-a790-4fe2-bd5b-27214ed176c8")
    comp1_uuid = uuid.UUID("0bf4371b-4c74-4916-a817-61c203b353e8")
    ret_uuid = uuid.uuid4()
    admin_uuid = uuid.uuid4()
    ret_code = "N4U-R778899"

    async with session_factory() as db:
        db.add(
            CompanyModel(
                id=1,
                public_id=comp1_uuid,
                tenant_id=tenant_uuid,
                tenant_code="NEAR4YOU",
                company_code="N4Y",
                company_name="Near4You Pvt Ltd",
                legal_name="Near4You Pvt Ltd",
                display_name="Near4You",
                website="login.near4you.store",
                company_ref_id=1,
                tenant_ref_id=1,
                status="ACTIVE",
                is_active=True,
                is_deleted=False,
            )
        )
        db.add_all(
            [
                UserTypeModel(user_type_ref_id=1, user_type_code="ADMIN", user_type_name="Administrator", code="ADMIN", name="Administrator", is_active=True),
                UserTypeModel(user_type_ref_id=2, user_type_code="RETAILER", user_type_name="Retailer", code="RETAILER", name="Retailer", is_active=True),
            ]
        )
        db.add_all(
            [
                RoleModel(id=1, public_id=uuid.uuid4(), tenant_id=tenant_uuid, code="SUPER_ADMIN", name="Super Admin"),
                RoleModel(id=2, public_id=uuid.uuid4(), tenant_id=tenant_uuid, code="RETAILER", name="Retailer"),
            ]
        )
        db.add(
            AdminUserModel(
                id=1,
                public_id=admin_uuid,
                tenant_id=tenant_uuid,
                company_id=comp1_uuid,
                company_ref_id=1,
                tenant_ref_id=1,
                admin_user_ref_id=1,
                username="n4y_adm",
                email="admin@near4you.store",
                hashed_password="hashed",
                full_name="Near4You Admin",
                user_type="ADMIN",
                status="ACTIVE",
                is_active=True,
                is_deleted=False,
            )
        )
        db.add(
            RetailerModel(
                id=101,
                public_id=ret_uuid,
                tenant_id=tenant_uuid,
                company_id=comp1_uuid,
                company_ref_id=1,
                tenant_ref_id=1,
                retailer_ref_id=101,
                retailer_code=ret_code,
                store_name="Multi Test Mart",
                legal_name="Multi Test Mart",
                owner_name="Test Retailer",
                status="ACTIVE",
                is_active=True,
                is_deleted=False,
            )
        )
        db.add(
            RetailerWalletModel(
                id=1,
                public_id=uuid.uuid4(),
                tenant_id=tenant_uuid,
                company_id=comp1_uuid,
                retailer_id=ret_uuid,
                user_ref_id=101,
                user_type_ref_id=2,
                wallet_balance=5000.00,
                is_frozen=False,
                is_active=True,
                is_deleted=False,
            )
        )
        db.add(
            MobileRechargeOperatorModel(
                cmp_ref_id=1,
                operator_code="AIRTEL",
                operator_name="Airtel",
                service_mode="PREPAID",
                earthlypath_op_code="1",
                is_verified_code=True,
                is_active=True,
            )
        )
        db.add(
            MobileRechargeCircleModel(
                cmp_ref_id=1,
                circle_id="1",
                circle_name="Tamil Nadu",
                is_active=True,
            )
        )
        db.add(
            PayinServiceTypeModel(payin_service_type_ref_id=1, svc_code="UTILITY", svc_name="Utility", is_enabled=True)
        )
        db.add(
            PayinPaymentModeModel(payin_payment_mode_ref_id=1, pay_mode_code="UPI", pay_mode_name="UPI", is_enabled=True)
        )
        db.add(
            PayinVendorModel(
                payin_vendor_ref_id=1,
                vendor_code="BANKME",
                vendor_name="BankMe",
                provider_name="BANKME",
                api_base_url="https://api.bankme.invalid",
                auth_type="HMAC",
                cred_ref="TEST_ONLY",
                callback_url="https://api.bankme.invalid/cb",
                vendor_status="ACTIVE",
            )
        )
        db.add(
            PayinCompanyCfgModel(
                payin_company_cfg_ref_id=1,
                company_ref_id=1,
                payin_enabled=True,
                default_vendor_ref_id=1,
                min_amount=10.0,
                max_amount=500000.0,
                customer_payable_policy="WITHOUT_MDR",
            )
        )
        db.add(
            PayinMdrCfgModel(
                payin_mdr_cfg_ref_id=1,
                company_ref_id=1,
                payin_vendor_ref_id=1,
                payin_service_type_ref_id=1,
                payin_payment_mode_ref_id=1,
                mdr_pct=Decimal("0.0150"),
                mdr_fixed=Decimal("0.00"),
                tax_pct=Decimal("0.1800"),
                min_mdr=Decimal("0.00"),
                max_mdr=Decimal("5000.00"),
                mdr_treatment="DEDUCT_FROM_TOPUP",
                priority=1,
                is_enabled=True,
            )
        )
        await db.commit()
        await bbps_unified_service._seed_masters(db)
        bbps_unified_service._tables_ready = True
        unisus_pay_service._tables_ready = True
        await bbps_unified_service.upsert_vendor(
            db=db,
            company_ref_id=1,
            vendor_code="EARTHLYPATH",
            vendor_name="EarthlyPath BBPS",
            base_url="https://api.Earthlypath.com/api",
            authorised_key="PROD-KEY-DO-NOT-CALL",
            token_key="PROD-TOKEN-DO-NOT-CALL",
            priority=1,
            is_active=True,
            actor_email="admin@near4you.store",
        )

    admin_token = create_access_token(
        subject=str(admin_uuid),
        tenant_id=str(tenant_uuid),
        company_id=str(comp1_uuid),
        roles=["SUPER_ADMIN", "ADMIN"],
        email="admin@near4you.store",
        company_ref_id=1,
        tenant_ref_id=1,
        user_type="ADMIN",
        user_ref_id=1,
        admin_user_ref_id=1,
    )
    retailer_token = create_access_token(
        subject=str(ret_uuid),
        tenant_id=str(tenant_uuid),
        company_id=str(comp1_uuid),
        roles=["RETAILER"],
        email="retailer@near4you.store",
        company_ref_id=1,
        tenant_ref_id=1,
        user_type="RETAILER",
        user_ref_id=101,
        retailer_ref_id=101,
        retailer_code=ret_code,
    )

    yield {
        "engine": engine,
        "session_factory": session_factory,
        "monkeypatch": monkeypatch,
        "outgoing_http_calls": outgoing_http_calls,
        "prod_wallet_sp_calls": prod_wallet_sp_calls,
        "admin_token": admin_token,
        "retailer_token": retailer_token,
        "ret_uuid": ret_uuid,
        "ret_code": ret_code,
        "tenant_uuid": tenant_uuid,
        "comp1_uuid": comp1_uuid,
    }

    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_admin_independent_toggle_auth_and_prod_safety(multi_svc_env):
    monkeypatch = multi_svc_env["monkeypatch"]
    monkeypatch.setenv("APP_ENV", "production")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://login.near4you.store") as client:
        # Non-admin retailer cannot access admin test mode configuration
        r_forb = await client.get(
            "/api/v1/admin/services/test-mode",
            headers={"Authorization": f"Bearer {multi_svc_env['retailer_token']}"},
        )
        assert r_forb.status_code == 403

        r_forb_patch = await client.patch(
            "/api/v1/admin/services/test-mode/RECHARGE",
            json={"mode": "TEST"},
            headers={"Authorization": f"Bearer {multi_svc_env['retailer_token']}"},
        )
        assert r_forb_patch.status_code == 403

        # In PROD without explicit override, all 5 services default to LIVE
        r_list = await client.get(
            "/api/v1/admin/services/test-mode?company_ref_id=1",
            headers={"Authorization": f"Bearer {multi_svc_env['admin_token']}"},
        )
        assert r_list.status_code == 200
        svcs = r_list.json()["services"]
        assert len(svcs) == 5
        assert {s["service_code"] for s in svcs} == set(SERVICE_REGISTRY.keys())
        assert all(s["current_mode"] == "LIVE" and s["environment"] == "PROD" for s in svcs)

        # Toggle ONLY PAYOUT -> TEST; other 4 services must remain LIVE
        r_enable = await client.patch(
            "/api/v1/admin/services/test-mode/PAYOUT?company_ref_id=1",
            json={"mode": "TEST", "reason": "Test Payout simulator"},
            headers={"Authorization": f"Bearer {multi_svc_env['admin_token']}"},
        )
        assert r_enable.status_code == 200
        assert r_enable.json()["service"]["current_mode"] == "TEST"

        r_after = await client.get(
            "/api/v1/admin/services/test-mode?company_ref_id=1",
            headers={"Authorization": f"Bearer {multi_svc_env['admin_token']}"},
        )
        by_code = {s["service_code"]: s for s in r_after.json()["services"]}
        assert by_code["PAYOUT"]["current_mode"] == "TEST"
        assert by_code["RECHARGE"]["current_mode"] == "LIVE"
        assert by_code["CREDIT_CARD"]["current_mode"] == "LIVE"
        assert by_code["QR_CODE"]["current_mode"] == "LIVE"
        assert by_code["PAYIN"]["current_mode"] == "LIVE"

        # Switching TEST -> LIVE without confirmation must be blocked
        r_noconfirm = await client.patch(
            "/api/v1/admin/services/test-mode/PAYOUT?company_ref_id=1",
            json={"mode": "LIVE", "confirm_live_switch": False},
            headers={"Authorization": f"Bearer {multi_svc_env['admin_token']}"},
        )
        assert r_noconfirm.status_code == 400

        # Switching TEST -> LIVE WITH explicit confirmation succeeds and writes audit trail
        r_confirm = await client.patch(
            "/api/v1/admin/services/test-mode/PAYOUT?company_ref_id=1",
            json={"mode": "LIVE", "confirm_live_switch": True, "reason": "UAT signed off"},
            headers={"Authorization": f"Bearer {multi_svc_env['admin_token']}"},
        )
        assert r_confirm.status_code == 200
        svc_data = r_confirm.json()["service"]
        assert svc_data["current_mode"] == "LIVE"
        assert len(svc_data["audit_trail"]) >= 2
        assert svc_data["audit_trail"][0]["previous_mode"] == "TEST"
        assert svc_data["audit_trail"][0]["new_mode"] == "LIVE"
        assert "UAT signed off" in (svc_data["audit_trail"][0].get("reason") or "")

    assert multi_svc_env["outgoing_http_calls"] == []


@pytest.mark.asyncio
async def test_recharge_test_mode_isolated_zero_http(multi_svc_env):
    monkeypatch = multi_svc_env["monkeypatch"]
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("RECHARGE_PROVIDER_MODE", "live")
    MobileRechargeService.reset_runtime_cache()

    async with multi_svc_env["session_factory"]() as db:
        await ServiceTestModeGuard.set_service_mode(
            db, company_ref_id=1, service_code="RECHARGE", target_mode="TEST", actor_email="admin@near4you.store", confirm_live_switch=True
        )
        await db.commit()

        plans_res = await MobileRechargeService.fetch_prepaid_plans(
            db,
            cmp_ref_id=1,
            user_type_ref_id=2,
            user_ref_id=101,
            actor_email="retailer@near4you.store",
            operator_code="AIRTEL",
            circle_id="1",
        )
        assert plans_res["plans"]
        rule_cfg = (
            await db.execute(select(MobileRechargeRuleConfigModel).where(MobileRechargeRuleConfigModel.cmp_ref_id == 1))
        ).scalars().first()
        if rule_cfg:
            rule_cfg.allow_custom_prepaid_amount = True
            await db.commit()
        first_plan = plans_res["plans"][0]

        res_ok = await MobileRechargeService.execute_prepaid_recharge(
            db,
            cmp_ref_id=1,
            user_type_ref_id=2,
            user_ref_id=101,
            retailer_uuid=multi_svc_env["ret_uuid"],
            retailer_code=multi_svc_env["ret_code"],
            retailer_name="Test Retailer",
            actor_email="retailer@near4you.store",
            mobile_number="9876543210",
            operator_code="AIRTEL",
            circle_id="1",
            plan_ref_id=first_plan.get("plan_ref_id"),
            amount=float(first_plan.get("amount") or 199.0),
            mock_scenario="SUCCESS",
            allow_mock_scenario_control=True,
        )
        assert res_ok["status"] == "SUCCESS"
        assert res_ok["execution_mode"] == "MOCK"
        assert res_ok["is_mock"] is True
        assert Decimal(str(res_ok["commission_amount"])) == Decimal("1.00")
        assert Decimal(str(res_ok["gst_amount"])) == Decimal("0.18")

        res_fail = await MobileRechargeService.execute_prepaid_recharge(
            db,
            cmp_ref_id=1,
            user_type_ref_id=2,
            user_ref_id=101,
            retailer_uuid=multi_svc_env["ret_uuid"],
            retailer_code=multi_svc_env["ret_code"],
            retailer_name="Test Retailer",
            actor_email="retailer@near4you.store",
            mobile_number="9876543211",
            operator_code="AIRTEL",
            circle_id="1",
            plan_ref_id=first_plan.get("plan_ref_id"),
            amount=float(first_plan.get("amount") or 199.0),
            mock_scenario="FAILURE",
            allow_mock_scenario_control=True,
        )
        assert res_fail["status"] in ("FAILED", "REVERSED")

        # Real wallet balance remains untouched at 5000.00
        real_w = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == multi_svc_env["ret_uuid"]))).scalars().first()
        assert float(real_w.wallet_balance) == pytest.approx(5000.00)

    assert multi_svc_env["outgoing_http_calls"] == []
    assert multi_svc_env["prod_wallet_sp_calls"] == []


@pytest.mark.asyncio
async def test_payout_test_mode_isolated_scenarios_and_zero_http(multi_svc_env):
    monkeypatch = multi_svc_env["monkeypatch"]
    monkeypatch.setenv("APP_ENV", "development")

    async with multi_svc_env["session_factory"]() as db:
        await ServiceTestModeGuard.set_service_mode(
            db, company_ref_id=1, service_code="PAYOUT", target_mode="TEST", actor_email="admin@near4you.store", confirm_live_switch=True
        )
        await db.commit()

        adapter = PayoutVendorAdapterFactory.get_adapter(service_test_mode=True)
        assert isinstance(adapter, SimulatedVendorAdapter)

        for scen, exp_status in [
            ("SUCCESS", "SUCCESS"),
            ("FAILED", "FAILED"),
            ("PENDING", "PENDING"),
            ("TIMEOUT", "PENDING"),
            ("BENE_VALIDATION_FAILED", "FAILED"),
        ]:
            out = await adapter.initiate_payout(
                vendor_name="UTKALDIGITAL",
                merchant_ref=f"MR-{scen}",
                account_number="123456789012",
                ifsc_code="HDFC0001234",
                account_holder="Test Bene",
                amount=500.0,
                mode="IMPS",
                mock_scenario=scen,
            )
            assert out["status"] == exp_status
            assert out["is_mock"] is True

        # Debit + Reversal on ServiceTestWalletEngine preserves real RetailerWalletModel
        bal_start = await ServiceTestWalletEngine.get_balance(
            db, cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101, retailer_uuid=multi_svc_env["ret_uuid"]
        )
        await ServiceTestWalletEngine.adjust_balance(
            db,
            cmp_ref_id=1,
            user_type_ref_id=2,
            user_ref_id=101,
            retailer_uuid=multi_svc_env["ret_uuid"],
            retailer_code=multi_svc_env["ret_code"],
            order_id="TEST-PAY-001",
            ledger_txn_id="TPAY-001",
            entry_type="DEBIT",
            amount=525.0,
            service_name="PAYOUT_TEST",
            narration="[TEST] Payout debit",
            mock_scenario="FAILED",
        )
        await ServiceTestWalletEngine.adjust_balance(
            db,
            cmp_ref_id=1,
            user_type_ref_id=2,
            user_ref_id=101,
            retailer_uuid=multi_svc_env["ret_uuid"],
            retailer_code=multi_svc_env["ret_code"],
            order_id="TEST-PAY-001",
            ledger_txn_id="TREV-001",
            entry_type="CREDIT",
            amount=525.0,
            service_name="PAYOUT_TEST_REVERSAL",
            narration="[TEST] Payout reversal",
            mock_scenario="REVERSED",
        )
        await db.commit()
        bal_end = await ServiceTestWalletEngine.get_balance(
            db, cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101, retailer_uuid=multi_svc_env["ret_uuid"]
        )
        assert bal_end == bal_start

        real_w = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == multi_svc_env["ret_uuid"]))).scalars().first()
        assert float(real_w.wallet_balance) == pytest.approx(5000.00)

    assert multi_svc_env["outgoing_http_calls"] == []
    assert multi_svc_env["prod_wallet_sp_calls"] == []


@pytest.mark.asyncio
async def test_credit_card_test_mode_fetch_pay_bulk_and_masking(multi_svc_env):
    async with multi_svc_env["session_factory"]() as db:
        await ServiceTestModeGuard.set_service_mode(
            db, company_ref_id=1, service_code="CREDIT_CARD", target_mode="TEST", actor_email="admin@near4you.store", confirm_live_switch=True
        )
        await db.commit()

        raw_card = "4111222233334444"
        fetched = await bbps_unified_service.fetch_bill(
            db=db,
            company_ref_id=1,
            user_ref_id=101,
            user_type_ref_id=2,
            user_uuid=multi_svc_env["ret_uuid"],
            user_code=multi_svc_env["ret_code"],
            user_name="Test Retailer",
            biller_id="HDFC00000NAT01",
            biller_name="HDFC Bank Credit Card",
            card_number=raw_card,
            mobile_no="9876543210",
        )
        assert fetched["order_id"].startswith("MOCKCC")
        assert fetched["is_mock"] is True
        assert raw_card not in str(fetched)

        # Failed CC pay triggers isolated ServiceTestWalletEngine reversal
        paid_fail = await bbps_unified_service.confirm_and_pay(
            db=db,
            company_ref_id=1,
            user_ref_id=101,
            user_type_ref_id=2,
            user_uuid=multi_svc_env["ret_uuid"],
            user_code=multi_svc_env["ret_code"],
            actor_email="retailer@near4you.store",
            order_id=fetched["order_id"],
            payment_mode="FULL",
            mock_scenario="FAILED",
            allow_mock_scenario_control=True,
        )
        assert paid_fail["bbps_status"] == "REVERSED"
        assert paid_fail["reversal_status"] == "REVERSED"
        assert paid_fail["execution_mode"] == "TEST"

        # Verify raw card number NEVER persisted in fetch or payment logs
        fetch_logs = (await db.execute(select(BbpsBillFetchHistoryModel))).scalars().all()
        pay_logs = (await db.execute(select(BbpsPaymentRequestHistoryModel))).scalars().all()
        assert all(raw_card not in str(l.request_payload) for l in fetch_logs)
        assert all(raw_card not in str(l.request_payload) for l in pay_logs)

        # Success CC pay on a fresh bill
        fetched2 = await bbps_unified_service.fetch_bill(
            db=db,
            company_ref_id=1,
            user_ref_id=101,
            user_type_ref_id=2,
            user_uuid=multi_svc_env["ret_uuid"],
            user_code=multi_svc_env["ret_code"],
            user_name="Test Retailer",
            biller_id="ICIC00000NAT01",
            biller_name="ICICI Bank Credit Card",
            card_number="5500111122223333",
            mobile_no="9876543210",
        )
        paid_ok = await bbps_unified_service.confirm_and_pay(
            db=db,
            company_ref_id=1,
            user_ref_id=101,
            user_type_ref_id=2,
            user_uuid=multi_svc_env["ret_uuid"],
            user_code=multi_svc_env["ret_code"],
            actor_email="retailer@near4you.store",
            order_id=fetched2["order_id"],
            payment_mode="FULL",
            mock_scenario="SUCCESS",
            allow_mock_scenario_control=True,
        )
        assert paid_ok["bbps_status"] == "SUCCESS"
        assert paid_ok["is_mock"] is True

        # Regression check: /retailer/cards/pay confirms bill payment via ResolvedFavoriteIdentity
        # without raising "'ResolvedFavoriteIdentity' object has no attribute 'user_public_id'".
        resolved_ret = await MenuFavoriteService.resolve_authenticated_identity(
            db=db,
            request=None,
            token_payload={
                "sub": str(multi_svc_env["ret_uuid"]),
                "user_type": "RETAILER",
                "user_type_ref_id": 2,
                "roles": ["RETAILER"],
                "company_ref_id": 1,
                "retailer_ref_id": 101,
                "retailer_code": multi_svc_env["ret_code"],
            },
            current_user=None,
        )
        assert resolved_ret.user_public_id == str(multi_svc_env["ret_uuid"])
        created_card = await RetailerCardService.create_card(
            db,
            resolved_ret,
            card_name="Test Mode Card",
            mobile_no="9876543210",
            card_number="4111111111111111",
            card_type="Visa",
            bank_name="HDFC BANK",
            bill_gen_day=10,
            bill_due_day=25,
            bill_amount=1200.00,
        )
        card_pay = await RetailerCardService.confirm_bill_payments(
            db,
            resolved_ret,
            items=[{"card_ref_id": created_card["card"]["ref_id"]}],
            confirmed=True,
            mode="SINGLE",
        )
        assert card_pay["status"] == "SUCCESS"
        assert card_pay["execution_mode"] == "TEST"
        assert card_pay["is_mock"] is True

        # Ensure zero production wallet SP or HTTP calls
        real_w = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == multi_svc_env["ret_uuid"]))).scalars().first()
        assert float(real_w.wallet_balance) == pytest.approx(5000.00)

    assert multi_svc_env["outgoing_http_calls"] == []
    assert multi_svc_env["prod_wallet_sp_calls"] == []


@pytest.mark.asyncio
async def test_qr_code_test_mode_static_dynamic_webhook_and_idempotency(multi_svc_env):
    async with multi_svc_env["session_factory"]() as db:
        await ServiceTestModeGuard.set_service_mode(
            db, company_ref_id=1, service_code="QR_CODE", target_mode="TEST", actor_email="admin@near4you.store", confirm_live_switch=True
        )
        await db.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r_qrs = await client.get(
            "/api/v1/unisus/qrs?amount=250",
            headers={"Authorization": f"Bearer {multi_svc_env['retailer_token']}"},
        )
        assert r_qrs.status_code == 200
        q_data = r_qrs.json()
        assert q_data["is_mock"] is True
        assert q_data["execution_mode"] == "TEST"
        qr_types = {q["qr_type"] for q in q_data["data"]["qrs"]}
        assert qr_types == {"STATIC", "DYNAMIC"}

        # Submit pending QR request using Admin token (authorized test controller)
        r_sub = await client.post(
            "/api/v1/unisus/submit-payment-request",
            json={
                "amount": 1000.0,
                "reference_no": "UTRTEST0001",
                "qr_id": "TEST-STATIC-QR-01",
                "receipt_image": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAAB",
                "mock_scenario": "PENDING",
            },
            headers={"Authorization": f"Bearer {multi_svc_env['retailer_token']}"},
        )
        assert r_sub.status_code == 200
        sub_body = r_sub.json()
        assert sub_body["is_mock"] is True
        assert sub_body["status"] == "PENDING"
        ref_no = sub_body["reference_no"]

        # Webhook 1 -> SUCCESS credits Test Wallet ONCE
        r_wh1 = await client.post(
            "/api/v1/unisus/webhook",
            json={
                "event": "PAYMENT_REQUEST_STATUS",
                "payment_request_id": sub_body["payment_request_id"],
                "reference_no": ref_no,
                "status": "SUCCESS",
                "amount": 1000.0,
            },
        )
        assert r_wh1.status_code == 200
        assert r_wh1.json()["data"]["status"] == "SUCCESS_SETTLED"
        bal_after_first = r_wh1.json()["data"]["test_wallet_balance_after"]

        # Duplicate callback -> idempotent no-op without double-crediting
        r_wh2 = await client.post(
            "/api/v1/unisus/webhook",
            json={
                "event": "PAYMENT_REQUEST_STATUS",
                "payment_request_id": sub_body["payment_request_id"],
                "reference_no": ref_no,
                "status": "SUCCESS",
                "amount": 1000.0,
            },
        )
        assert r_wh2.status_code == 200
        assert r_wh2.json()["data"]["status"] == "ALREADY_APPROVED"
        assert r_wh2.json()["data"]["duplicate_ignored"] is True

        # Expired QR payment scenario
        r_exp = await client.post(
            "/api/v1/unisus/submit-payment-request",
            json={
                "amount": 250.0,
                "reference_no": "UTRTEST0002",
                "qr_id": "TEST-DYNAMIC-QR-01",
                "receipt_image": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAAB",
            },
            headers={"Authorization": f"Bearer {multi_svc_env['retailer_token']}"},
        )
        ref_exp = r_exp.json()["reference_no"]
        r_wh_exp = await client.post(
            "/api/v1/unisus/webhook",
            json={"event": "PAYMENT_REQUEST_STATUS", "reference_no": ref_exp, "status": "EXPIRED"},
        )
        assert r_wh_exp.status_code == 200
        assert r_wh_exp.json()["data"]["status"] == "EXPIRED"

    async with multi_svc_env["session_factory"]() as db:
        topup_count = (await db.execute(select(func.count()).select_from(TopupRequestModel))).scalar()
        assert topup_count == 0
        real_w = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == multi_svc_env["ret_uuid"]))).scalars().first()
        assert float(real_w.wallet_balance) == pytest.approx(5000.00)
        bal_final = float(
            await ServiceTestWalletEngine.get_balance(
                db, cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101, retailer_uuid=multi_svc_env["ret_uuid"]
            )
        )
        assert bal_final == pytest.approx(bal_after_first)

    assert multi_svc_env["outgoing_http_calls"] == []
    assert multi_svc_env["prod_wallet_sp_calls"] == []


@pytest.mark.asyncio
async def test_payin_test_mode_initiate_webhook_duplicate_and_zero_http(multi_svc_env):
    async with multi_svc_env["session_factory"]() as db:
        await ServiceTestModeGuard.set_service_mode(
            db, company_ref_id=1, service_code="PAYIN", target_mode="TEST", actor_email="admin@near4you.store", confirm_live_switch=True
        )
        await db.commit()

        start_test_bal = float(
            await ServiceTestWalletEngine.get_balance(
                db, cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101, retailer_uuid=multi_svc_env["ret_uuid"]
            )
        )

        # 1. Initiate PayIn in PENDING mode -> Test Wallet unchanged yet, TID prefixed TEST-
        init_res = await PayInService.initiate_payin(
            db=db,
            request_dto=CommonPayInRequest(
                amount=1000.0,
                customer_name="Test Customer",
                customer_mobile="9876543210",
                reference_id=f"PI-REF-{uuid.uuid4().hex[:8]}",
                payment_mode="UPI",
                mock_scenario="PENDING",
            ),
            auth_context={
                "company_ref_id": 1,
                "tenant_id": multi_svc_env["tenant_uuid"],
                "user_ref_id": 101,
                "user_type_ref_id": 2,
                "user_type_code": "RETAILER",
                "retailer_ref_id": 101,
                "roles": ["RETAILER"],
                "allow_mock_scenario_control": True,
            },
        )
        assert init_res.success is True
        assert init_res.status == "PENDING"
        assert init_res.tid.startswith("TEST-")
        assert init_res.is_mock is True
        assert init_res.execution_mode == "TEST"
        assert init_res.qr_code_url.startswith("data:image/png;base64,")

        # 2. Webhook SUCCESS settles Test Wallet
        wh1 = await PayInService.process_bankme_webhook(
            db=db,
            payload=BankMeWebhookPayload(
                event="payin.success",
                status="SUCCESS",
                tid=init_res.tid,
                referenceId=init_res.tid,
                orderId=init_res.provider_reference,
                utr="MOCKUTR123456",
                amount=1000.0,
            ),
        )
        assert wh1["status"] == "PROCESSED"
        assert wh1["txn_status"] == "SUCCESS"
        assert wh1["is_mock"] is True

        mid_test_bal = float(
            await ServiceTestWalletEngine.get_balance(
                db, cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101, retailer_uuid=multi_svc_env["ret_uuid"]
            )
        )
        assert mid_test_bal > start_test_bal

        # 3. Duplicate webhook -> ALREADY_PROCESSED (no double credit)
        wh2 = await PayInService.process_bankme_webhook(
            db=db,
            payload=BankMeWebhookPayload(
                event="payin.success",
                status="SUCCESS",
                tid=init_res.tid,
                referenceId=init_res.tid,
                orderId=init_res.provider_reference,
                utr="MOCKUTR123456",
                amount=1000.0,
            ),
        )
        assert wh2["status"] == "ALREADY_PROCESSED"
        end_test_bal = float(
            await ServiceTestWalletEngine.get_balance(
                db, cmp_ref_id=1, user_type_ref_id=2, user_ref_id=101, retailer_uuid=multi_svc_env["ret_uuid"]
            )
        )
        assert end_test_bal == pytest.approx(mid_test_bal)

        # 4. Simulated FAILED PayIn leaves Test Wallet unaffected
        fail_res = await PayInService.initiate_payin(
            db=db,
            request_dto=CommonPayInRequest(
                amount=400.0,
                customer_name="Test Fail",
                customer_mobile="9876543210",
                reference_id=f"PI-FAIL-{uuid.uuid4().hex[:8]}",
                payment_mode="UPI",
                mock_scenario="FAILED",
            ),
            auth_context={
                "company_ref_id": 1,
                "tenant_id": multi_svc_env["tenant_uuid"],
                "user_ref_id": 101,
                "user_type_ref_id": 2,
                "user_type_code": "RETAILER",
                "retailer_ref_id": 101,
                "roles": ["RETAILER"],
                "allow_mock_scenario_control": True,
            },
        )
        assert fail_res.success is False
        assert fail_res.status == "FAILED"

        # 5. Real wallet untouched
        real_w = (await db.execute(select(RetailerWalletModel).where(RetailerWalletModel.retailer_id == multi_svc_env["ret_uuid"]))).scalars().first()
        assert float(real_w.wallet_balance) == pytest.approx(5000.00)

    assert multi_svc_env["outgoing_http_calls"] == []
    assert multi_svc_env["prod_wallet_sp_calls"] == []
