# CAREEROS Troubleshooting

- **Backend fails to start in `APP_ENV=production`**: Check the critical log line listing failed checks from `validate_production_settings()` (e.g., `DEBUG=true`, wildcard `CORS_ORIGINS`, default `POSTGRES_PASSWORD`, `AUTH_COOKIE_SECURE=false`).
- **`/api/v1/health/ready` returns `503`**: Inspect `/api/v1/health/dependencies` to see whether `postgresql` or `redis` is `down`. Confirm containers are healthy on `careeros_internal`.
- **Login returns `503` in production**: Redis is unreachable and `AUTH_RATE_LIMIT_FAIL_CLOSED=true` is intentionally blocking unthrottled logins. Restore Redis connectivity.
- **`403 Invalid or missing CSRF token`**: Ensure browser/client sends `X-CSRF-Token` matching the `careeros_csrf` cookie on `POST`/`PUT`/`PATCH`/`DELETE`.
- **Celery tasks not executing**: Confirm `celery-worker` passes `celery -A app.workers.celery_app inspect ping` and Redis is reachable. On Windows development hosts, run Celery with `--pool=solo`.
- **Assistant returns deterministic fallback**: `LLM_PROVIDER=none` is active (no external API key configured). Set `LLM_PROVIDER` (`openai`, `gemini`, or `ollama`) and restart the backend.
- **Resume shows `OCR_REQUIRED`**: PDF has no selectable text layer. OCR is not enabled in this build; upload a text-based PDF.

