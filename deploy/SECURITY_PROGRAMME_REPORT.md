# Enterprise Security Programme Report — Sathus Technology / Near4You

## 1. Executive Summary & Scope
This report consolidates the phased security, post-quantum TLS, and high-availability upgrades implemented across **Near4You**, **Retailer Portal**, **Admin Portal**, and affiliated Sathus company applications.

> **Production Sign-Off Gate:** Automated functional and security tests pass, but full production certification requires independent penetration testing, staged 10,000-VU load testing against the multi-replica HA cluster, and an OpenSSL 3.5+ TLS edge rollout.

---

## 2. Vulnerability & Risk Register

| ID | Severity | Component | Finding | Status | Control / Reference |
|---|---|---|---|---|---|
| **SEC-01** | Critical | `enterprise_payout_execution_router.py` | Unauthenticated payout execution & status lookup trusting body `retailer_id` and `X-User-Role` | **Remediated** | JWT + company/retailer ownership + `TransactionSecurityService.authorize_transaction` |
| **SEC-02** | Critical | `beneficiary.py` | Unauthenticated `POST /epic014/add-and-verify` endpoint | **Remediated** | Enforced `get_current_token_payload`, identity resolution, and incident logging |
| **SEC-03** | Critical | `dmt.py`, `payouts.py` | Login-only JWT could initiate transfers without fresh TX PIN, risk check, or maker-checker | **Remediated** | Centralized Transaction Authorization Gateway + fresh PIN + maker != checker (`403`) |
| **SEC-04** | High | `transaction_security_service.py` | No company-scoped emergency freeze, payload-bound approvals, or tamper-evident audit chain | **Remediated** | `CompanySecurityPolicyModel`, SHA-256 `payload_hash`, `SecurityIncidentAlertModel`, SHA-256 `SecurityAuditEventModel` |
| **SEC-05** | High | `company_branding_router.py` | `company_ref_id_param` lacked JWT role/company validation | **Remediated** | Enforced `401` unauthenticated / `403` cross-company rejection |
| **SCALE-01** | High | `database.py` | `NullPool` on PostgreSQL caused per-request connection churn | **Remediated** | Bounded `AsyncAdaptedQueuePool` (`size=20, max_overflow=30`) + PgBouncer HA template |
| **SCALE-02** | High | Single-node Docker | Single backend (`2` workers) without LB or shared Redis store | **Partially Remediated** | `CentralizedCacheManager`, `/health/live`, `/health/ready`, `deploy/ha/docker-compose.ha.yml`, `nginx-lb.conf` (pending multi-node cutover) |
| **PQC-01** | Medium | Host Nginx (`1.24.0`) | Host OpenSSL `3.0.13` lacks `X25519MLKEM768` (TLS 1.3 uses classical `X25519`) | **Assessed / Staged** | `deploy/pqc-tls/nginx-pqc-tls13.conf` + `docker-compose.pqc-edge.yml` + `verify_pqc_tls.py` ready for OpenSSL 3.5+ edge rollout |

---

## 3. Programme Architecture & Controls Implemented

### A. Transaction Fraud Prevention & Emergency Controls
- **Gateway**: `backend/app/application/transaction_security_service.py` + `backend/app/presentation/api/v1/transaction_security_router.py`
- **Controls**: Fresh TX PIN/MPIN verification, SHA-256 exact-payload binding, idempotency conflict protection (`409`), real-time risk scoring (`LOW`/`MEDIUM`/`HIGH`/`CRITICAL`), per-tx & daily limits, rapid-transfer & duplicate detection, maker-checker dual control, company/channel freeze, session revocation, and SHA-256 chained audit logs.
- **Control Panel UI**: `frontend/src/components/security/EmergencySecurityPanel.tsx` on `/developer/global-security` and `/global-security`.

### B. High Availability & 10,000-User Readiness Foundation
- **Pooling & Cache**: `backend/app/core/database.py`, `backend/app/core/redis_cache.py` (`cmp:{cmp_ref_id}:{namespace}:{key}` tenant-isolated cache, rate limiting, replay nonces, circuit-breaker fallback).
- **Observability & Probes**: `backend/app/core/observability.py` (`/health/live`, `/health/ready` with graceful shutdown draining, `/api/v1/observability/metrics`).
- **HA Deployment & Load Harness**: `deploy/ha/docker-compose.ha.yml`, `deploy/ha/nginx-lb.conf`, `backend/tests/load_test_10k.py`.

### C. Post-Quantum Hybrid TLS 1.3 (`X25519MLKEM768`)
- **Assessment**: Host `nginx/1.24.0` (`OpenSSL 3.0.13`) negotiates `TLSv1.3` (`TLS_AES_256_GCM_SHA384`) classically; backend container has `OpenSSL 3.5.7` with native `X25519MLKEM768`.
- **Staged Configs & Rollback**: `deploy/pqc-tls/nginx-pqc-tls13.conf`, `deploy/pqc-tls/docker-compose.pqc-edge.yml`, `deploy/pqc-tls/PQC_MIGRATION_ROADMAP.md`, `deploy/pqc-tls/verify_pqc_tls.py`.

---

## 4. Verification Evidence & Remaining Production Gates
- **Automated Backend Suite**: `pytest` (`test_scalability_and_observability.py`, `test_enterprise_transaction_security.py`, `test_company_branding_isolation.py`, `test_retailer_agreements.py`) — **6 passed**.
- **Live VPS Probes**: `/health/live` (`ALIVE`), `/health/ready` (`READY`, `AsyncAdaptedQueuePool`), TLS 1.3 handshake (`Verification: OK`, TLS 1.0/1.1 rejected).
- **Required Before Final Sign-Off**:
  1. Deploy OpenSSL 3.5+ Nginx edge proxy and verify `pqc_hybrid_active: True` via `verify_pqc_tls.py`.
  2. Provision `deploy/ha/docker-compose.ha.yml` (Redis + PgBouncer + 3x backend replicas) and execute `load_test_10k.py` (`1,000 → 10,000` VUs) to verify `P95 < 500 ms` and `< 0.5%` error rate.
  3. Complete independent external penetration testing and infrastructure hardening audit (firewall, SSH, DB network isolation, encrypted backup restore drill).
