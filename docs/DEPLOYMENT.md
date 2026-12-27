# CAREEROS Deployment Guide

## Production Architecture

```text
Internet (HTTPS via TLS terminator / reverse proxy)
   │
   ▼
frontend (Nginx 1.27-alpine, :8080 -> :80)
   ├── Static React SPA (/assets/, /)
   └── Reverse Proxy (/api/* -> backend:8000)
          │
          ▼  [Docker private network: careeros_internal]
       backend (FastAPI, 2 Uvicorn workers, non-root user)
          ├── postgres (PostgreSQL 16-alpine, NO public port, persistent volume)
          ├── redis (Redis 7-alpine AOF, NO public port, persistent volume)
          ├── celery-worker (2 concurrent workers, private volumes)
          ├── celery-beat (IST-aligned schedules)
          └── migrate (one-shot `alembic upgrade head` before app start)
```

## Production Docker Compose Startup

```powershell
# 1. Create and edit .env with strong unique passwords and exact CORS_ORIGINS
Copy-Item .env.example .env

# 2. Validate compose configuration
docker compose -f docker-compose.prod.yml config -q

# 3. Build production images & start stack (runs Alembic migration once first)
docker compose -f docker-compose.prod.yml up -d --build

# 4. Verify health & dependencies
Invoke-RestMethod http://localhost:8080/api/v1/health/live
Invoke-RestMethod http://localhost:8080/api/v1/health/ready
Invoke-RestMethod http://localhost:8080/api/v1/health/dependencies
```

## Initializing the Owner Account

```powershell
# Call once with OWNER_INIT_TOKEN from .env (cannot be replayed once an owner exists)
Invoke-RestMethod -Method Post -Uri http://localhost:8080/api/v1/auth/initialize-owner `
  -Headers @{ "X-Setup-Token" = "<OWNER_INIT_TOKEN>" } `
  -ContentType "application/json" `
  -Body '{"email":"owner@example.com","username":"owner","password":"<StrongPassword>"}'
```

## Rollback Procedure

1. Stop updated containers: `docker compose -f docker-compose.prod.yml stop backend celery-worker celery-beat`
2. If schema rollback is required, verify Alembic revision and downgrade explicitly (`docker compose -f docker-compose.prod.yml run --rm migrate alembic downgrade -1`) — or restore from the pre-deploy `pg_dump` backup into a clean DB.
3. Redeploy previous image tag and confirm `/api/v1/health/ready` returns `200`.

## Affordable Public Deployment Path

- Single Linux VPS (2 vCPU, 4 GB RAM, e.g. Hetzner / DigitalOcean / Lightsail) running Docker Engine + Compose + Caddy (automatic Let's Encrypt HTTPS terminating in front of `127.0.0.1:8080`). See [deploy/Caddyfile.example](../deploy/Caddyfile.example).
- `docker-compose.prod.yml` binds `frontend` to `127.0.0.1:${HTTP_PORT:-8080}:80` so plain HTTP is not exposed on public interfaces; `frontend/nginx.conf` preserves upstream `X-Forwarded-Proto` when Caddy terminates TLS so FastAPI sees `https` and keeps `Secure` cookies working correctly.
- **Note**: Public cloud deployment requires a purchased domain/VPS and explicit approval before provisioning. It has **not** been deployed publicly from this workspace.

## Reproducible Local HTTPS Production-Mode Verification

Use an isolated Compose project and a temporary `caddy:2-alpine` container (`tls internal` self-signed cert) to verify `APP_ENV=production` and `AUTH_COOKIE_SECURE=true` without touching development containers or volumes:

```powershell
# 1. Create temporary isolated env file (.env.https-verify) with:
#    APP_ENV=production
#    DEBUG=false
#    AUTH_COOKIE_SECURE=true
#    AUTH_CSRF_ENABLED=true
#    AUTH_RATE_LIMIT_FAIL_CLOSED=true
#    POSTGRES_USER=careeros_tls
#    POSTGRES_PASSWORD=<UniqueStrongPassword>
#    POSTGRES_DB=careeros_tls
#    HTTP_PORT=18080
#    CORS_ORIGINS=https://localhost:18443
#    TRUSTED_HOSTS=localhost,127.0.0.1,frontend,backend
#    OWNER_INIT_TOKEN=<UniqueStrongToken>
#    LLM_PROVIDER=none

# 2. Boot isolated stack (does NOT touch careeros-postgres / careeros-redis)
$env:ENV_FILE = ".env.https-verify"
docker compose -p careeros-tls-verify -f docker-compose.prod.yml --env-file .env.https-verify up -d --build

# 3. Start temporary Caddy container with local self-signed TLS on https://localhost:18443
#    attached to the isolated Compose network and proxying to frontend:80
#    (using the exact security and forwarding headers from deploy/Caddyfile.example):
#
#    localhost:8443 {
#        tls internal
#        encode gzip zstd
#        header {
#            Strict-Transport-Security "max-age=31536000; includeSubDomains"
#            X-Content-Type-Options "nosniff"
#            X-Frame-Options "DENY"
#            Referrer-Policy "strict-origin-when-cross-origin"
#            Permissions-Policy "geolocation=(), microphone=(), camera=()"
#            -Server
#        }
#        reverse_proxy frontend:80 {
#            header_up X-Real-IP {remote_host}
#        }
#    }
docker run -d --name careeros-tls-caddy `
  --network careeros-tls-verify_careeros_internal `
  -p 127.0.0.1:18443:8443 `
  -v "${PWD}/deploy/Caddyfile.local-verify:/etc/caddy/Caddyfile:ro" `
  caddy:2-alpine

# 4. Run checks against https://localhost:18443 (with verify=False for local self-signed cert only):
#    - Confirm /api/v1/health/live and /api/v1/health/dependencies return 200
#    - Confirm /api/v1/openapi.json returns 404 (disabled when APP_ENV=production; /docs serves SPA fallback)
#    - Confirm untrusted Host header returns 400 (TrustedHostMiddleware)
#    - Confirm CORS allows https://localhost:18443 and denies https://evil.example.com
#    - Confirm login Set-Cookie includes HttpOnly, Secure, and SameSite=lax
#    - Confirm CSRF-protected POST without X-CSRF-Token returns 403 and succeeds with X-CSRF-Token
#    - Confirm single-valued HSTS (no preload), X-Content-Type-Options, X-Frame-Options, Referrer-Policy, Permissions-Policy

# 5. Clean up ONLY the isolated test resources
docker rm -f careeros-tls-caddy
docker compose -p careeros-tls-verify -f docker-compose.prod.yml --env-file .env.https-verify down -v --rmi local
Remove-Item -Force .env.https-verify
```

> **Note:** Self-signed `tls internal` validates production-mode app/cookie/proxy behavior locally only. It is **not** a substitute for real Let's Encrypt issuance on a public domain.

