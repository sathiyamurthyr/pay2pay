"""
Comprehensive end-to-end tests for Retailer Agreement Management, Digital Signing & PDF Generation.
"""

from __future__ import annotations

import base64
import hashlib
import io
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image
from pypdf import PdfReader
from sqlalchemy import BigInteger, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


from app.application import agreement_service as agr_mod
from app.application.agreement_service import AgreementService
from app.core.database import get_db
from app.core.security import create_access_token
from app.infrastructure.db.agreement_models import (
    AgreementAuditLogModel,
    AgreementTemplateVersionModel,
    CompanyAgreementAssetModel,
    RetailerAgreementModel,
)
from app.infrastructure.db.models import (
    AdminUserModel,
    CompanyAddressModel,
    CompanyModel,
    RetailerAddressModel,
    RetailerContactModel,
    RetailerKycModel,
    RetailerModel,
    RoleModel,
    UserRoleModel,
    UserSessionModel,
    UserTypeModel,
)
from app.main import app


def _png_bytes(color=(162, 10, 58)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGBA", (120, 40), color + (255,))
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
async def agreement_db(tmp_path, monkeypatch):
    monkeypatch.setattr(agr_mod, "PRIVATE_STORAGE_ROOT", tmp_path / "private_storage")
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    tables = [
        CompanyModel.__table__,
        CompanyAddressModel.__table__,
        UserTypeModel.__table__,
        RoleModel.__table__,
        UserRoleModel.__table__,
        UserSessionModel.__table__,
        AdminUserModel.__table__,
        RetailerModel.__table__,
        RetailerContactModel.__table__,
        RetailerAddressModel.__table__,
        RetailerKycModel.__table__,
        CompanyAgreementAssetModel.__table__,
        AgreementTemplateVersionModel.__table__,
        RetailerAgreementModel.__table__,
        AgreementAuditLogModel.__table__,
    ]
    async with engine.begin() as conn:
        await conn.run_sync(lambda sc: [t.create(sc, checkfirst=True) for t in tables])

    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    AgreementService._tables_ready = True

    tid = uuid.UUID("93538c98-0b19-493c-a247-4cdb02a46c68")
    c1_id = uuid.UUID("c1111111-1111-1111-1111-111111111111")
    c2_id = uuid.UUID("b1e02b56-7742-4549-a4ef-31f5378f00a8")
    adm1_id, adm2_id = uuid.uuid4(), uuid.uuid4()
    r1_id, r2_id = uuid.uuid4(), uuid.uuid4()

    async with Session() as s:
        s.add_all([
            UserTypeModel(user_type_ref_id=1, user_type_code="ADMIN", user_type_name="Admin", code="ADMIN", name="Admin"),
            UserTypeModel(user_type_ref_id=2, user_type_code="RETAILER", user_type_name="Retailer", code="RETAILER", name="Retailer"),
            CompanyModel(id=1, public_id=c1_id, company_ref_id=1, tenant_ref_id=1, tenant_id=tid, tenant_code="NEAR4YOU", company_code="NEAR4YOU", company_name="SATHUS TECHNOLOGY PRIVATE LIMITED", legal_name="SATHUS TECHNOLOGY PRIVATE LIMITED", display_name="Near4You", status="ACTIVE"),
            CompanyModel(id=2, public_id=c2_id, company_ref_id=2, tenant_ref_id=1, tenant_id=tid, tenant_code="SMSPAY", company_code="SMSPAY", company_name="INSPEL TECHNOLOGIES SOLUTIONS PVT", legal_name="INSPEL TECHNOLOGIES SOLUTIONS PVT", display_name="SMSPAY", status="ACTIVE"),
            AdminUserModel(id=1, public_id=adm1_id, admin_user_ref_id=1, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, username="n4y_adm", email="admin@near4you.store", full_name="Near4You Admin", hashed_password="x", user_type="ADMIN", status="ACTIVE"),
            AdminUserModel(id=2, public_id=adm2_id, admin_user_ref_id=2, tenant_ref_id=1, tenant_id=tid, company_id=c2_id, company_ref_id=2, username="sms_adm", email="admin@smspay.in", full_name="SMSPAY Admin", hashed_password="x", user_type="ADMIN", status="ACTIVE"),
            RetailerModel(id=101, public_id=r1_id, retailer_ref_id=101, tenant_ref_id=1, tenant_id=tid, company_id=c1_id, company_ref_id=1, retailer_code="N4Y-R101", owner_name="Ramesh Kumar", store_name="Ramesh Enterprises", legal_name="Ramesh Enterprises", status="ACTIVE"),
            RetailerContactModel(id=1, public_id=uuid.uuid4(), tenant_id=tid, company_id=c1_id, retailer_id=r1_id, primary_contact="Ramesh Kumar", mobile="9876543210", email="ramesh@n4y.in"),
            RetailerAddressModel(id=1, public_id=uuid.uuid4(), tenant_id=tid, company_id=c1_id, retailer_id=r1_id, address="12 Anna Salai", city="Chennai", state="Tamil Nadu", pincode="600002"),
            RetailerKycModel(id=1, public_id=uuid.uuid4(), tenant_id=tid, company_id=c1_id, retailer_id=r1_id, pan_number="ABCDE1234F", gst_number="33ABCDE1234F1Z5"),
            RetailerModel(id=201, public_id=r2_id, retailer_ref_id=201, tenant_ref_id=1, tenant_id=tid, company_id=c2_id, company_ref_id=2, retailer_code="SMS-R201", owner_name="Suresh", store_name="Suresh Store", legal_name="Suresh Store", status="ACTIVE"),
        ])
        await s.commit()

    async def override_get_db():
        async with Session() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db
    yield Session, {"adm1": adm1_id, "adm2": adm2_id, "r1": r1_id, "r2": r2_id}
    app.dependency_overrides.clear()
    await engine.dispose()


def _hdr(uid: uuid.UUID, role: str, cmp_ref: int, user_ref: int = 0, code: str = ""):
    tok = create_access_token(
        subject=str(uid),
        tenant_id="93538c98-0b19-493c-a247-4cdb02a46c68",
        roles=[role],
        company_ref_id=cmp_ref,
        user_type_ref_id=1 if role == "ADMIN" else 2,
        retailer_ref_id=user_ref or None,
        retailer_code=code or None,
    )
    return {"Authorization": f"Bearer {tok}"}


@pytest.mark.asyncio
async def test_agreement_full_workflow_and_security(agreement_db):
    _, ids = agreement_db
    adm1 = _hdr(ids["adm1"], "ADMIN", 1)
    adm2 = _hdr(ids["adm2"], "ADMIN", 2)
    r1 = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-R101")

    logo_png = _png_bytes((162, 10, 58))
    sig_png = _png_bytes((15, 23, 42))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Retailer blocked from admin endpoints (403)
        assert (await client.get("/api/v1/admin/agreements/list", headers=r1)).status_code == 403

        # 2. Seeded v1.0 agreement preserves applicable clauses and removes YES Bank / BC Agent sections
        vers = (await client.get("/api/v1/admin/agreements/versions", headers=adm1)).json()["items"]
        assert len(vers) == 1
        assert vers[0]["version_number"] == "1.0"
        assert vers[0]["title"] == "Retail Partner Agreement"
        content_txt = vers[0]["content_text"]
        assert "SATHUS Technology Private Limited" in content_txt
        assert "PRIVACY & DATA SECURITY POLICY" in content_txt
        assert "TERMS AND CONDITIONS" in content_txt
        assert "RETAILER DECLARATION" in content_txt
        assert "Self-Declaration" in content_txt
        assert "YES BANK" not in content_txt.upper()
        assert "BC AGENT" not in content_txt.upper()
        assert "BC SERVICES" not in content_txt.upper()

        # Toggle version active/inactive
        t_off = await client.patch(f"/api/v1/admin/agreements/versions/{vers[0]['ref_id']}/toggle", headers=adm1, json={"is_active": False})
        assert t_off.status_code == 200 and t_off.json()["item"]["is_active"] is False
        t_on = await client.patch(f"/api/v1/admin/agreements/versions/{vers[0]['ref_id']}/toggle", headers=adm1, json={"is_active": True})
        assert t_on.status_code == 200 and t_on.json()["item"]["is_active"] is True

        # 3. Upload & replace Company Logo + Director Signature
        up_logo = await client.post("/api/v1/admin/agreements/assets/logo", headers=adm1, files={"file": ("logo.png", logo_png, "image/png")})
        assert up_logo.status_code == 200
        logo_id = up_logo.json()["item"]["ref_id"]
        assert (await client.get(f"/api/v1/admin/agreements/assets/{logo_id}/preview", headers=adm1)).status_code == 200

        up_dir = await client.post(
            "/api/v1/admin/agreements/assets/director-signature",
            headers=adm1,
            data={"director_name": "Vinothini V", "director_designation": "Managing Director"},
            files={"file": ("dir_sig.png", sig_png, "image/png")},
        )
        assert up_dir.status_code == 200

        # 4. Publish new v2.0 template version and verify history retained
        new_ver = await client.post(
            "/api/v1/admin/agreements/versions",
            headers=adm1,
            data={
                "version_number": "2.0",
                "title": "Retail Partner & BC Agent Agreement v2",
                "content_text": vers[0]["content_text"],
                "publish_now": "true",
            },
        )
        assert new_ver.status_code == 200

        # 5. Retailer portal loads auto-populated details & company logo
        ret_state = (await client.get("/api/v1/retailer/agreement/current", headers=r1)).json()
        assert ret_state["has_active_agreement"] is True
        assert ret_state["requires_signature"] is True
        assert ret_state["active_version"]["version_number"] == "2.0"
        assert ret_state["retailer_details"]["retailer_id"] == "N4Y-R101"
        assert ret_state["retailer_details"]["pan_masked"] == "ABC****4F"
        assert (await client.get("/api/v1/retailer/agreement/logo", headers=r1)).status_code == 200

        # 6. Retailer must explicitly accept before signing
        b64_sig = "data:image/png;base64," + base64.b64encode(sig_png).decode()
        bad_sign = await client.post("/api/v1/retailer/agreement/sign", headers=r1, json={"accepted": False, "signature_base64": b64_sig})
        assert bad_sign.status_code == 422

        # 7. Retailer signs agreement -> PENDING_COMPANY_APPROVAL with IST timestamp
        ok_sign = await client.post("/api/v1/retailer/agreement/sign", headers=r1, json={"accepted": True, "signature_base64": b64_sig})
        assert ok_sign.status_code == 200
        agr = ok_sign.json()["agreement"]
        assert agr["status"] == "PENDING_COMPANY_APPROVAL"
        assert "IST" in agr["retailer_signed_ist"]

        # 8. Cross-company admin (Company 2) cannot access or approve Company 1 agreement
        assert (await client.get(f"/api/v1/admin/agreements/{agr['ref_id']}", headers=adm2)).status_code == 404
        assert (await client.post(f"/api/v1/admin/agreements/{agr['ref_id']}/approve", headers=adm2)).status_code == 404

        # 9. Company 1 Admin approves -> inserts Director Signature, generates immutable PDF + SHA-256
        app_res = await client.post(f"/api/v1/admin/agreements/{agr['ref_id']}/approve", headers=adm1)
        assert app_res.status_code == 200
        executed = app_res.json()["item"]
        assert executed["status"] == "FULLY_EXECUTED"
        assert executed["director_name"] == "Vinothini V"
        assert executed["has_executed_pdf"] is True
        assert len(executed["pdf_sha256"]) == 64

        # 10. Download PDF from both Retailer & Admin and verify SHA-256 checksum + AES-256 PAN encryption
        r_pdf = await client.get(f"/api/v1/retailer/agreement/download?agreement_ref_id={agr['ref_id']}", headers=r1)
        a_pdf = await client.get(f"/api/v1/admin/agreements/{agr['ref_id']}/download", headers=adm1)
        assert r_pdf.status_code == 200 and a_pdf.status_code == 200
        assert r_pdf.content[:4] == b"%PDF"
        assert hashlib.sha256(r_pdf.content).hexdigest() == executed["pdf_sha256"]
        assert hashlib.sha256(a_pdf.content).hexdigest() == executed["pdf_sha256"]
        cd = r_pdf.headers.get("content-disposition", "")
        assert "Retailer_Agreement_" in cd and "_Signed.pdf" in cd

        reader = PdfReader(io.BytesIO(r_pdf.content))
        assert reader.is_encrypted is True
        assert reader.decrypt("WRONGPAN99") == 0
        assert reader.decrypt("ABCDE1234F") != 0
        assert len(reader.pages) >= 1
        first_page_text = reader.pages[0].extract_text() or ""
        assert "FULLY_EXECUTED" in first_page_text
        full_pdf_text = "\n".join((p.extract_text() or "") for p in reader.pages).upper()
        assert "YES BANK" not in full_pdf_text
        assert "BC AGENT" not in full_pdf_text

        # Cross-company admin cannot download Company 1's agreement
        assert (await client.get(f"/api/v1/admin/agreements/{agr['ref_id']}/download", headers=adm2)).status_code == 404

        # 11. Audit logs recorded signing, approval & downloads
        aud = (await client.get(f"/api/v1/admin/agreements/{agr['ref_id']}/audit", headers=adm1)).json()["items"]
        actions = {x["action"] for x in aud}
        assert {"RETAILER_SIGNED", "COMPANY_APPROVED_AND_EXECUTED", "PDF_DOWNLOADED"}.issubset(actions)


@pytest.mark.asyncio
async def test_pan_normalization_and_missing_pan_blocks_pdf(agreement_db):
    Session, ids = agreement_db
    r1 = _hdr(ids["r1"], "RETAILER", 1, 101, "N4Y-R101")
    r2 = _hdr(ids["r2"], "RETAILER", 2, 201, "SMS-R201")

    # Normalize lowercase/whitespace PAN -> UPPERCASE without spaces
    async with Session() as s:
        await s.execute(
            update(RetailerKycModel)
            .where(RetailerKycModel.retailer_id == ids["r1"])
            .values(pan_number=" abcde 1234f ")
        )
        await s.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res_ok = await client.get("/api/v1/retailer/agreement/download", headers=r1)
        assert res_ok.status_code == 200
        reader = PdfReader(io.BytesIO(res_ok.content))
        assert reader.is_encrypted is True
        assert reader.decrypt(" abcde 1234f ") == 0
        assert reader.decrypt("ABCDE1234F") != 0

        # Missing PAN blocks PDF generation with 422
        async with Session() as s:
            await s.execute(
                update(RetailerKycModel)
                .where(RetailerKycModel.retailer_id == ids["r1"])
                .values(pan_number="")
            )
            await s.commit()

        res_missing = await client.get("/api/v1/retailer/agreement/download", headers=r1)
        assert res_missing.status_code == 422
        assert "PAN" in res_missing.json()["detail"]

        # Retailer without KYC record in another company also blocked
        res_r2 = await client.get("/api/v1/retailer/agreement/download", headers=r2)
        assert res_r2.status_code == 422
