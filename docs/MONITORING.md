# CAREEROS Monitoring & Observability

## Health & Probe Endpoints

| Endpoint | Purpose | Success | Failure |
|---|---|---|---|
| `GET /api/v1/health/live` | Process liveness | `200 {"status": "alive"}` | unreachable |
| `GET /api/v1/health/ready` | Readiness (PostgreSQL + Redis) | `200 {"status": "ready"}` | `503 not_ready` |
| `GET /api/v1/health/dependencies` | Safe summary (DB, Redis, storage, active AI provider) | `200 {"status": "ok"}` | `503 degraded` |
| `GET /api/v1/health` | Backward-compatible M1 DB probe | `200 {"status": "ok"}` | `503 degraded` |

## Structured JSON Logging
- Single-line JSON output to `stdout` (`JsonLogFormatter`).
- Fields: `timestamp`, `level`, `logger`, `message`, `request_id`, `method`, `path`, `status_code`, `duration_ms`, `error_code`.
- Never logs passwords, cookies, session tokens, CSRF tokens, API keys, or raw resume contents.
- Every response returns `X-Request-ID` for correlation.

## Prometheus Metrics (`GET /api/v1/metrics`)
- `careeros_http_requests_total{method,path,status}` (UUID/numeric path segments normalized to `:id`/`:num`)
- `careeros_http_errors_total`
- `careeros_http_request_duration_ms_sum` & `careeros_http_request_duration_ms_count`
- `careeros_dependency_up{dependency="postgresql"|"redis"}`
- Auth-gated in `production` when `METRICS_REQUIRE_AUTH_IN_PRODUCTION=true`.

