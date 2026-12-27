# CAREEROS Security Architecture & Controls

## Authentication & Sessions
- Single-owner account hashed with **Argon2id** (`argon2-cffi`).
- Server-side `HttpOnly`, `SameSite=Lax` cookie (`careeros_session`), `Secure=True` automatically enforced in `production`/`staging`.
- Session tokens and CSRF tokens stored only as **SHA-256 hashes** in PostgreSQL (`user_sessions`).
- Double-submit CSRF protection (`careeros_csrf` cookie + `X-CSRF-Token` header) on all state-changing requests.
- Atomic Redis Lua sliding-window rate limiting on login and AI assistant message endpoints (fails closed with HTTP `503` in production if Redis is down).

## API & Transport Hardening
- Production startup validator (`Settings.validate_production_settings()`) fails fast on `DEBUG=true`, `AUTH_COOKIE_SECURE=false`, `AUTH_CSRF_ENABLED=false`, wildcard CORS `*`, or placeholder DB credentials.
- Baseline security headers added on both FastAPI and Nginx: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`.
- Optional `TRUSTED_HOSTS` middleware.
- OpenAPI docs disabled automatically in production unless `DOCS_ENABLED_IN_PRODUCTION=true`.
- Metrics endpoint (`/api/v1/metrics`) requires authenticated session in production by default.

## Storage & Upload Hardening
- Streaming 64 KB chunk upload limit enforcement (`413 FILE_TOO_LARGE` before buffering full payload into RAM).
- PDF MIME + `%PDF-` magic-byte header validation.
- Filename sanitization and resolved-path confinement inside `resume_storage_dir`.
- Private authenticated downloads (`X-Content-Type-Options: nosniff`); internal `storage_uri` never returned.

## AI & Ingestion Security
- **Prompt injection defense**: Retrieved RAG snippets wrapped in `<untrusted_data>` XML delimiters; prompt-injection patterns suppress approval proposals; approval validation runs independently of LLM output.
- **Atomic approvals**: Single PostgreSQL transaction with conditional CAS (`WHERE status = 'PENDING'`) prevents double execution, replay (`409`), tampering (`409`), expiry (`410`), and stuck `APPROVED` limbo.
- **SSRF defense**: `SafeHttpClient` blocks non-HTTP(S) schemes, `localhost`, `.local`/`.internal`, and non-global (private/loopback/link-local/metadata) IPs before requests and after redirects.
- **Robots & terms compliance**: Respects `robots.txt`, rate delays, HTTP `429 Retry-After`, and stops on `403`.

