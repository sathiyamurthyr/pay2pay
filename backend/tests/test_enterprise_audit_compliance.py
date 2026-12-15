import io
import uuid
from datetime import date, datetime, timezone

import openpyxl
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import BigInteger, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from app.application import audit_compliance_service as acs_mod
from app.application.audit_compliance_service import AuditComplianceService
from app.core.database import Base, get_db
from app.core.security import password_hash
from app.infrastructure.db.aeps_models import AepsTransactionModel
from app.infrastructure.db.audit_compliance_models import (
    AuditEvidenceModel,
    AuditExportLogModel,
    AuditObservationHistoryModel,
    AuditObservationModel,
    AuditPeriodLockModel,
    AuditPortalActivityLogModel,
    AuditReconciliationItemModel,
    AuditSnapshotModel,
    AuditUserAssignmentModel,
    GstReturnFilingModel,
    OtherTaxObligationModel,
    TaxRuleConfigModel,
    TdsChallanDepositModel,
    TdsDeductionRegisterModel,
)
from app.infrastructure.db.bank_deposit_models import BankDepositSlipModel, CompanyDepositBankModel
from app.infrastructure.db.bbps_models import BbpsTransactionModel
from app.infrastructure.db.commercial_charges_models import CommercialTransactionSnapshotModel
from app.infrastructure.db.customer_models import CustomerServiceConfigurationModel
from app.infrastructure.db.dmt_models import DmtTransactionModel
from app.infrastructure.db.enterprise_payout_models import EnterprisePayoutTransactionModel, PayoutTransactionStatus
from app.infrastructure.db.mobile_recharge_models import MobileRechargeTransactionModel
from app.infrastructure.db.models import (
    AdminUserModel,
    CompanyAddressModel,
    CompanyModel,
    RetailerModel,
    RoleModel,
    TenantModel,
    UserRoleModel,
    UserSessionModel,
    UserTypeModel,
)
from app.infrastructure.db.payin_models import (
    PayinPaymentModeModel,
    PayinServiceTypeModel,
    PayinTransactionModel,
    PayinVendorModel,
)
from app.infrastructure.db.payout_workflow_models import PayoutWorkflowTransactionModel
from app.infrastructure.db.recharge_models import RechargeTransactionModel
from app.infrastructure.db.swipe_settlement_models import SwipeMachineSettlementModel, SwipeSettlementStatus
from app.infrastructure.db.topup_request_model import TopupRequestModel
from app.infrastructure.db.unisus_pay_models import UnisusPayPaymentRequestModel
from app.main import app


@pytest.fixture
async def audit_db(tmp_path, monkeypatch):
    monkeypatch.setattr(acs_mod, "AUDIT_EVIDENCE_DIR", tmp_path / "audit_evidences")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    tables = [
        TenantModel.__table__,
        CompanyModel.__table__,
        CompanyAddressModel.__table__,
        UserTypeModel.__table__,
        RoleModel.__table__,
        UserRoleModel.__table__,
        UserSessionModel.__table__,
        AdminUserModel.__table__,
        RetailerModel.__table__,
        CustomerServiceConfigurationModel.__table__,
        DmtTransactionModel.__table__,
        AepsTransactionModel.__table__,
        BbpsTransactionModel.__table__,
        MobileRechargeTransactionModel.__table__,
        RechargeTransactionModel.__table__,
        UnisusPayPaymentRequestModel.__table__,
        CompanyDepositBankModel.__table__,
        BankDepositSlipModel.__table__,
        TopupRequestModel.__table__,
        PayinServiceTypeModel.__table__,
        PayinPaymentModeModel.__table__,
        PayinVendorModel.__table__,
        PayinTransactionModel.__table__,
        EnterprisePayoutTransactionModel.__table__,
        PayoutWorkflowTransactionModel.__table__,
        SwipeMachineSettlementModel.__table__,
        CommercialTransactionSnapshotModel.__table__,
        AuditUserAssignmentModel.__table__,
        TaxRuleConfigModel.__table__,
        GstReturnFilingModel.__table__,
        TdsChallanDepositModel.__table__,
        TdsDeductionRegisterModel.__table__,
        OtherTaxObligationModel.__table__,
        AuditPeriodLockModel.__table__,
        AuditSnapshotModel.__table__,
        AuditObservationModel.__table__,
        AuditObservationHistoryModel.__table__,
        AuditEvidenceModel.__table__,
        AuditReconciliationItemModel.__table__,
        AuditExportLogModel.__table__,
        AuditPortalActivityLogModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda sc: Base.metadata.create_all(sc, tables=tables))

    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as s:
        tid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
        c1_id = uuid.UUID("c1111111-1111-1111-1111-111111111111")
        c2_id = uuid.UUID("b1e02b56-7742-4549-a4ef-31f5378f00a8")
        s.add(TenantModel(id=1, public_id=tid, tenant_id=tid, tenant_ref_id=1, name="Default Tenant", code="DEFAULT", status="ACTIVE"))
        s.add(UserTypeModel(user_type_ref_id=1, user_type_code="ADMIN", user_type_name="Admin", code="ADMIN", name="Admin"))
        s.add(UserTypeModel(user_type_ref_id=5, user_type_code="AUDIT_USER", user_type_name="Audit User", code="AUDIT_USER", name="Audit User"))
        s.add(RoleModel(id=1, tenant_id=tid, name="ADMIN", code="ADMIN", is_system=True))
        s.add(RoleModel(id=2, tenant_id=tid, name="AUDIT_USER", code="AUDIT_USER", is_system=True))

        s.add(
            CompanyModel(
                id=1,
                public_id=c1_id,
                company_ref_id=1,
                tenant_ref_id=1,
                tenant_id=tid,
                tenant_code="NEAR4YOU",
                company_code="NEAR4YOU",
                company_name="SATHUS TECHNOLOGY PRIVATE LIMITED",
                legal_name="SATHUS TECHNOLOGY PRIVATE LIMITED",
                display_name="Near4You",
                gst_number="33AALCS4455F1Z5",
                status="ACTIVE",
            )
        )
        s.add(
            CompanyModel(
                id=2,
                public_id=c2_id,
                company_ref_id=2,
                tenant_ref_id=1,
                tenant_id=tid,
                tenant_code="SMSPAY",
                company_code="SMSPAY",
                company_name="INSPEL TECHNOLOGIES SOLUTIONS PVT",
                legal_name="INSPEL TECHNOLOGIES SOLUTIONS PVT",
                display_name="SMSPAY",
                gst_number="27AABCI1234F1Z2",
                status="ACTIVE",
            )
        )
        s.add(
            AdminUserModel(
                id=1,
                public_id=uuid.uuid4(),
                tenant_ref_id=1,
                tenant_id=tid,
                company_id=c1_id,
                company_ref_id=1,
                username="n4y_adm",
                email="admin@near4you.store",
                full_name="Near4You Admin",
                hashed_password=password_hash.hash("AdminPass!123"),
                user_type="ADMIN",
                status="ACTIVE",
            )
        )
        s.add(
            AdminUserModel(
                id=2,
                public_id=uuid.uuid4(),
                tenant_ref_id=1,
                tenant_id=tid,
                company_id=c2_id,
                company_ref_id=2,
                username="sms_adm",
                email="admin@smspay.in",
                full_name="SMSPAY Admin",
                hashed_password=password_hash.hash("AdminPass!123"),
                user_type="ADMIN",
                status="ACTIVE",
            )
        )

        # Seed real multi-service transactions for Company 1 and Company 2
        now = datetime.now(timezone.utc)
        ret1_id = uuid.uuid4()
        s.add(
            RetailerModel(
                id=101,
                public_id=ret1_id,
                retailer_ref_id=101,
                tenant_ref_id=1,
                tenant_id=tid,
                company_id=c1_id,
                company_ref_id=1,
                retailer_code="N4Y-101",
                owner_name="Retailer 1",
                store_name="Store 1",
                legal_name="Store 1 Legal",
                status="ACTIVE",
            )
        )

        # DMT: 1 SUCCESS + 1 REVERSED (reversed GST must NOT count in collected output GST)
        s.add(
            DmtTransactionModel(
                id=1,
                public_id=uuid.uuid4(),
                tenant_id=tid,
                company_id=c1_id,
                transaction_number="DMT-1001",
                customer_id=uuid.uuid4(),
                beneficiary_id=uuid.uuid4(),
                retailer_id=ret1_id,
                transfer_amount=10000.0,
                service_charge=100.0,
                gst_amount=18.0,
                total_debit_amount=10118.0,
                net_beneficiary_credit=10000.0,
                bank_account_number="XXXX1234",
                bank_ifsc="HDFC0000001",
                bank_name="HDFC",
                beneficiary_name="John",
                transaction_status="SUCCESS",
                initiated_at=now,
            )
        )
        s.add(
            DmtTransactionModel(
                id=2,
                public_id=uuid.uuid4(),
                tenant_id=tid,
                company_id=c1_id,
                transaction_number="DMT-REV-1002",
                customer_id=uuid.uuid4(),
                beneficiary_id=uuid.uuid4(),
                retailer_id=ret1_id,
                transfer_amount=5000.0,
                service_charge=50.0,
                gst_amount=9.0,
                total_debit_amount=5059.0,
                net_beneficiary_credit=5000.0,
                bank_account_number="XXXX1234",
                bank_ifsc="HDFC0000001",
                bank_name="HDFC",
                beneficiary_name="Jane",
                transaction_status="REVERSED",
                initiated_at=now,
            )
        )
        # Company 2 DMT transaction (must NEVER leak to Company 1 auditor)
        s.add(
            DmtTransactionModel(
                id=3,
                public_id=uuid.uuid4(),
                tenant_id=tid,
                company_id=c2_id,
                transaction_number="DMT-C2-9999",
                customer_id=uuid.uuid4(),
                beneficiary_id=uuid.uuid4(),
                retailer_id=uuid.uuid4(),
                transfer_amount=99000.0,
                service_charge=990.0,
                gst_amount=178.20,
                total_debit_amount=100168.20,
                net_beneficiary_credit=99000.0,
                bank_account_number="XXXX9999",
                bank_ifsc="ICIC0000001",
                bank_name="ICICI",
                beneficiary_name="C2User",
                transaction_status="SUCCESS",
                initiated_at=now,
            )
        )

        # BBPS & CC Bill Pay
        s.add(
            BbpsTransactionModel(
                bbps_transactions_ref_id=1,
                order_id="BBPS-2001",
                tenant_id=tid,
                company_ref_id=1,
                user_ref_id=101,
                vendor_ref_id=1,
                category_ref_id=1,
                service_ref_id=1,
                biller_ref_id=1,
                user_uuid=ret1_id,
                vendor_code="BBPS_BOU",
                category_name="Electricity",
                service_name="ELECTRICITY_BILL",
                biller_id="TANGEDCO",
                biller_name="TANGEDCO",
                masked_identifier="XX99",
                masked_mobile="XX11",
                fetch_ref_id="F1",
                bill_amount=2000.0,
                service_charge=20.0,
                gst_amount=3.60,
                total_debit=2023.60,
                bbps_status="SUCCESS",
            )
        )
        s.add(
            BbpsTransactionModel(
                bbps_transactions_ref_id=2,
                order_id="CC-3001",
                tenant_id=tid,
                company_ref_id=1,
                user_ref_id=101,
                vendor_ref_id=1,
                category_ref_id=2,
                service_ref_id=2,
                biller_ref_id=2,
                user_uuid=ret1_id,
                vendor_code="BBPS_BOU",
                category_name="Credit Card",
                service_name="CC_BILL_PAY",
                biller_id="HDFCCC",
                biller_name="HDFC CC",
                masked_identifier="XX44",
                masked_mobile="XX11",
                fetch_ref_id="F2",
                bill_amount=15000.0,
                service_charge=150.0,
                gst_amount=27.0,
                total_debit=15177.0,
                bbps_status="SUCCESS",
            )
        )

        # Recharge with ITC (vendor_gst_amount)
        s.add(
            MobileRechargeTransactionModel(
                mobile_recharge_transactions_ref_id=1,
                order_id="RCH-4001",
                cmp_ref_id=1,
                user_type_ref_id=2,
                user_ref_id=101,
                retailer_uuid=ret1_id,
                service_mode="PREPAID",
                mobile_number="9999999999",
                masked_mobile="XXXXXX9999",
                operator_code="JIO",
                operator_name="Reliance Jio",
                earthlypath_op_code="RJ",
                recharge_amount=299.0,
                service_fee=10.0,
                gst_amount=1.80,
                commission_amount=3.0,
                vendor_commission_amount=5.0,
                vendor_gst_amount=0.90,
                company_commission_amount=2.0,
                company_gst_amount=0.36,
                total_debit_amount=310.80,
                status="SUCCESS",
            )
        )

        # Payout with TDS & GST
        s.add(
            EnterprisePayoutTransactionModel(
                id=1,
                public_id=uuid.uuid4(),
                tenant_id=tid,
                company_id=c1_id,
                transaction_number="PAY-5001",
                idempotency_key="IDEMP-5001",
                customer_id=uuid.uuid4(),
                beneficiary_id=uuid.uuid4(),
                retailer_id=ret1_id,
                amount=25000.0,
                charges=50.0,
                commission=20.0,
                net_debit=25059.0,
                gst_amount=9.0,
                tds_amount=1.0,
                company_charges=10.0,
                company_gst=1.80,
                mode="IMPS",
                status=PayoutTransactionStatus.SUCCESS,
                vendor_name="BulkPe",
                initiated_at=now,
            )
        )

        await s.commit()

    async def override_get_db():
        async with Session() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    AuditComplianceService._tables_ready = True
    yield Session
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest.mark.asyncio
async def test_enterprise_audit_portal_rbac_isolation_reconciliation_maker_checker_and_exports(audit_db):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Admin logs in to Audit Portal & creates dedicated AUDIT_USER
        adm_login = await client.post(
            "/api/v1/audit-portal/auth/login",
            json={"identifier": "admin@near4you.store", "password": "AdminPass!123"},
        )
        assert adm_login.status_code == 200
        adm_headers = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}

        create_aud = await client.post(
            "/api/v1/audit-portal/users",
            headers=adm_headers,
            json={
                "full_name": "Chief Statutory Auditor",
                "email": "auditor1@near4you.store",
                "password": "AuditPassword!99",
                "domain_scope": "audit.near4you.store",
                "reporting_scope": "FULL_COMPANY",
                "can_export": True,
                "can_create_observations": True,
                "can_upload_evidence": True,
                "can_verify_reconciliation": True,
            },
        )
        assert create_aud.status_code == 200

        # 2. AUDIT_USER CANNOT sign into Admin/Retailer login endpoints (must use /audit/login)
        blocked_portal = await client.post(
            "/api/v1/auth/enterprise/login-password",
            json={
                "mobile_number": "auditor1@near4you.store",
                "password": "AuditPassword!99",
                "portal_role": "ADMIN",
            },
        )
        assert blocked_portal.status_code == 403

        # 3. Domain-scoped AUDIT_USER rejected on wrong Host header, allowed on assigned Host
        wrong_domain = await client.post(
            "/api/v1/audit-portal/auth/login",
            headers={"Host": "admin.smspay.store"},
            json={"identifier": "auditor1@near4you.store", "password": "AuditPassword!99"},
        )
        assert wrong_domain.status_code == 403

        aud_login = await client.post(
            "/api/v1/audit-portal/auth/login",
            headers={"Host": "audit.near4you.store"},
            json={"identifier": "auditor1@near4you.store", "password": "AuditPassword!99"},
        )
        assert aud_login.status_code == 200
        aud_data = aud_login.json()
        assert aud_data["user"]["role"] == "AUDIT_USER"
        assert aud_data["redirect_url"] == "/audit/dashboard"
        aud_headers = {
            "Authorization": f"Bearer {aud_data['access_token']}",
            "Host": "audit.near4you.store",
        }

        # 4. AUDIT_USER explicitly denied operational endpoints & audit user management
        for url in (
            "/api/v1/companies",
            "/api/v1/financial-config/configurations",
            "/api/v1/admin/commercial/metadata",
            "/api/v1/payouts/requests",
            "/api/v1/audit-portal/users",
        ):
            r_op = await client.get(url, headers=aud_headers)
            assert r_op.status_code == 403, f"Expected 403 on {url}, got {r_op.status_code}"

        # 5. Cross-company data isolation enforced
        cross_comp = await client.get("/api/v1/audit-portal/dashboard?company_ref_id=2", headers=aud_headers)
        assert cross_comp.status_code == 403

        # 6. Dashboard aggregates dynamically from Company 1 records ONLY (no Company 2 leak, no reversed GST inflation)
        dash = await client.get("/api/v1/audit-portal/dashboard", headers=aud_headers)
        assert dash.status_code == 200
        d_json = dash.json()
        assert d_json["company"]["company_ref_id"] == 1
        assert d_json["kpis"]["tds_deducted"] == pytest.approx(1.0)
        assert d_json["status_indicators"]["gst"] == "PENDING"  # No filing recorded yet!

        # 7. Independent service-wise GST reports (DMT, BBPS, CC_BILL_PAY, RECHARGE, PAYOUT separated)
        dmt_rep = (await client.get("/api/v1/audit-portal/gst/service/DMT", headers=aud_headers)).json()
        assert dmt_rep["summary"]["successful_transactions"] == 1
        assert dmt_rep["summary"]["reversed_transactions"] == 1
        assert dmt_rep["summary"]["total_gst"] == pytest.approx(18.0)  # Reversed 9.0 excluded!
        assert all(row["txn_ref"] != "DMT-C2-9999" for row in dmt_rep["items"])

        cc_rep = (await client.get("/api/v1/audit-portal/gst/service/CC_BILL_PAY", headers=aud_headers)).json()
        assert cc_rep["summary"]["taxable_value"] == pytest.approx(150.0)
        assert cc_rep["summary"]["total_gst"] == pytest.approx(27.0)

        # Transaction drill-down traceability
        drill = await client.get("/api/v1/audit-portal/gst/transaction/RECHARGE/RCH-4001", headers=aud_headers)
        assert drill.status_code == 200
        assert drill.json()["transaction"]["itc_eligible"] == pytest.approx(0.90)

        # 8. Maker-Checker Observations + Evidence Upload + Immutable History
        obs_res = await client.post(
            "/api/v1/audit-portal/observations",
            headers=aud_headers,
            json={
                "severity": "HIGH",
                "category": "GST",
                "service_code": "DMT",
                "source_txn_ref": "DMT-1001",
                "title": "GSTR-3B filing pending for DMT",
                "finding_details": "Output GST 18.00 collected, return not filed.",
                "recommended_action": "File GSTR-3B before due date.",
                "discrepancy_amount": 18.0,
            },
        )
        assert obs_res.status_code == 200
        obs_id = obs_res.json()["observation_ref_id"]

        # Creator CANNOT approve own observation (Maker-Checker violation -> 403)
        self_approve = await client.post(
            f"/api/v1/audit-portal/observations/{obs_id}/review",
            headers=aud_headers,
            json={"action": "APPROVE", "review_notes": "Self approval test"},
        )
        assert self_approve.status_code == 403

        # Checker (Admin) CAN approve observation
        checker_approve = await client.post(
            f"/api/v1/audit-portal/observations/{obs_id}/review",
            headers=adm_headers,
            json={"action": "APPROVE", "review_notes": "Verified with GSTR working papers"},
        )
        assert checker_approve.status_code == 200
        assert checker_approve.json()["status"] == "RESOLVED"

        hist = (await client.get(f"/api/v1/audit-portal/observations/{obs_id}/history", headers=aud_headers)).json()
        assert len(hist["items"]) == 2

        # Upload & download evidence
        ev_up = await client.post(
            "/api/v1/audit-portal/evidences",
            headers=aud_headers,
            files={"file": ("working_paper.pdf", b"%PDF-1.4\n%Audit Evidence", "application/pdf")},
            data={"observation_ref_id": str(obs_id), "description": "GSTR working sheet"},
        )
        assert ev_up.status_code == 200
        ev_code = ev_up.json()["evidence_code"]
        ev_dl = await client.get(f"/api/v1/audit-portal/evidences/{ev_code}/download", headers=aud_headers)
        assert ev_dl.status_code == 200
        assert ev_dl.content.startswith(b"%PDF-1.4")

        # 9. Period locking prevents historical changes
        ym_now = datetime.now(timezone.utc).strftime("%Y-%m")
        fy_now = d_json["financial_year"]
        lock_res = await client.post(
            "/api/v1/audit-portal/period-locks",
            headers=adm_headers,
            json={"financial_year": fy_now, "tax_period": ym_now, "module_scope": "ALL", "is_locked": True},
        )
        assert lock_res.status_code == 200
        locked_edit = await client.post(
            "/api/v1/audit-portal/gst/filings",
            headers=adm_headers,
            json={"financial_year": fy_now, "tax_period": ym_now, "service_code": "DMT", "return_type": "GSTR3B"},
        )
        assert locked_edit.status_code == 423

        # Historical snapshot
        snap = await client.post("/api/v1/audit-portal/snapshots", headers=aud_headers, json={"snapshot_type": "DASHBOARD"})
        assert snap.status_code == 200
        assert len(snap.json()["data_hash"]) == 64

        # 10. Real Excel, CSV, and PDF exports + Export & Activity Logs
        xlsx_res = await client.post(
            "/api/v1/audit-portal/exports/generate",
            headers=aud_headers,
            json={"report_type": "GST_SERVICE", "service_code": "DMT", "export_format": "XLSX"},
        )
        assert xlsx_res.status_code == 200
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_res.content))
        assert "Audit Data" in wb.sheetnames
        assert wb["Audit Data"]["A3"].value == "Company"

        csv_res = await client.post(
            "/api/v1/audit-portal/exports/generate",
            headers=aud_headers,
            json={"report_type": "TDS_SUMMARY", "export_format": "CSV"},
        )
        assert csv_res.status_code == 200
        assert "PAY-5001" in csv_res.text

        pdf_res = await client.post(
            "/api/v1/audit-portal/exports/generate",
            headers=aud_headers,
            json={"report_type": "OBSERVATIONS", "export_format": "PDF"},
        )
        assert pdf_res.status_code == 200
        assert pdf_res.content.startswith(b"%PDF-")

        exp_logs = (await client.get("/api/v1/audit-portal/exports/logs", headers=aud_headers)).json()
        assert len(exp_logs["items"]) == 3

        act_logs = (await client.get("/api/v1/audit-portal/activity-logs", headers=aud_headers)).json()
        assert len(act_logs["items"]) >= 4
