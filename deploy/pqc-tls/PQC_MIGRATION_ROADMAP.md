# Post-Quantum Cryptography (PQC) Migration Roadmap & Security Boundaries

## 1. Live Infrastructure Assessment (Observed Baseline)
- **Host OS**: Ubuntu 24.04.5 LTS (`Noble Numbat`)
- **Host OpenSSL**: `OpenSSL 3.0.13` (does **not** support `X25519MLKEM768` / ML-KEM)
- **Host Nginx**: `nginx/1.24.0` compiled against `OpenSSL 3.0.13`
- **Backend Container (`near4you-retailer-backend`)**: `OpenSSL 3.5.7` (supports `X25519MLKEM768`, `SecP256r1MLKEM768`, `ML-KEM-768`, `ML-KEM-1024`)
- **Live Domains (`admin.near4you.store`, `login.near4you.store`, `api.near4you.store`)**: Currently negotiate `TLSv1.3` (`TLS_AES_256_GCM_SHA384`), classical `ecdsa_secp256r1_sha256` signature, classical `X25519` key exchange.

## 2. Security Boundaries (Important)
Hybrid TLS (`X25519MLKEM768`) protects **in-transit key exchange** against Harvest-Now-Decrypt-Later (HNDL) attacks. It does **not** make the entire platform quantum-proof on its own:

| Layer | Current Algorithm | PQC Status | Migration Path |
|---|---|---|---|
| **TLS Key Exchange** | `X25519` (host Nginx / OpenSSL 3.0.13) | Classical | Upgrade edge reverse proxy to OpenSSL 3.5+ (`X25519MLKEM768` via `nginx-pqc-tls13.conf`) |
| **TLS Certificates & Signatures** | `ECDSA P-256` / `RSA` (Let's Encrypt) | Classical | Track CA/B Forum & ACME ML-DSA / SLH-DSA certificate issuance |
| **At-Rest Agreement Storage** | Fernet (`AES-128-CBC` + `HMAC-SHA256`) | Classical symmetric | Plan rotation to `AES-256-GCM` with envelope KMS key versioning |
| **Executed PDF Encryption** | `AES-256` (`pypdf`) | Quantum-resistant symmetric (256-bit) | Retain AES-256; replace PAN password with OTP/passkey delivery |
| **App Authentication & Tokens** | `Argon2`/`Bcrypt`, `HS256` JWT | Classical | Enforce MFA/Passkeys + Transaction Security Gateway |
| **Transaction Authorization** | Server-side TX PIN + Maker-Checker + SHA-256 payload binding | Active | Independent of quantum key exchange |

## 3. Staged Rollout & Rollback Plan
1. **Phase 1 (Complete)**: Baseline OpenSSL/Nginx audit & TLS handshake telemetry recorded.
2. **Phase 2 (Staging)**: Deploy an OpenSSL 3.5+ Nginx edge proxy on staging using `deploy/pqc-tls/nginx-pqc-tls13.conf` and verify `X25519MLKEM768` negotiation using `deploy/pqc-tls/verify_pqc_tls.py`.
3. **Phase 3 (Compatibility)**: Test Chrome, Edge, Firefox, Safari, Android, iOS, and external payment gateway webhooks against the staging edge.
4. **Phase 4 (Controlled Production Rollout)**: Cut over edge port `443` during maintenance window; keep `nginx` host binary intact for instant rollback (`systemctl start nginx`).
5. **Phase 5 (Continuous Monitoring)**: Monitor handshake latency, TLS 1.3 group negotiation, and Let's Encrypt certificate renewal.
