# CAREEROS Production Environment Variables

Never commit real secrets or `.env` files to version control. Copy `.env.example` to `.env` and replace all placeholder values before deploying with `docker-compose.prod.yml`.

## Required in Production

| Variable | Description | Example / Notes |
|---|---|---|
| `APP_ENV` | Runtime environment | `production` (enforces startup validation) |
| `POSTGRES_USER` | PostgreSQL username | `careeros` |
| `POSTGRES_PASSWORD` | Strong unique DB password | Required by `docker-compose.prod.yml` |
| `POSTGRES_DB` | PostgreSQL database name | `careeros` |
| `DATABASE_URL` | SQLAlchemy psycopg URL | Auto-composed in prod Compose |
| `REDIS_URL` | Redis broker/rate-limit URL | `redis://redis:6379/0` |
| `CORS_ORIGINS` | Explicit allowed origins | `https://careeros.example.com` (no `*` allowed) |
| `OWNER_INIT_TOKEN` | One-time bootstrap token | Strong random string used only once |

## Security & Session Controls

| Variable | Default | Production Requirement |
|---|---|---|
| `DEBUG` | `false` | Must be `false` (startup fails if `true`) |
| `AUTH_COOKIE_SECURE` | auto (`true` in prod) | Must be `true` (HTTPS required) |
| `AUTH_CSRF_ENABLED` | `true` | Must be `true` |
| `AUTH_RATE_LIMIT_FAIL_CLOSED` | auto (`true` in prod) | Fails login with `503` if Redis is down |
| `TRUSTED_HOSTS` | `*` | Set to exact domain(s) in production |
| `DOCS_ENABLED_IN_PRODUCTION` | `false` | Leave `false` unless access-restricted |
| `METRICS_ENABLED` | `true` | Enables `/api/v1/metrics` |
| `METRICS_REQUIRE_AUTH_IN_PRODUCTION` | `true` | Protects metrics behind session auth |

## Database Pool & Storage

| Variable | Default | Notes |
|---|---|---|
| `DB_POOL_SIZE` | `5` | Per-worker SQLAlchemy pool size |
| `DB_MAX_OVERFLOW` | `10` | Burst overflow connections |
| `DB_POOL_TIMEOUT_SECONDS` | `30` | Connection checkout timeout |
| `RAW_DOCUMENT_STORAGE_DIR` | `/app/data/raw_documents` | Persisted Docker volume `raw_documents_data` |
| `RESUME_STORAGE_DIR` | `/app/data/resumes` | Persisted Docker volume `resumes_data` |
| `RESUME_MAX_UPLOAD_BYTES` | `10485760` | 10 MB streaming upload cap |

## AI / LLM & Embeddings (Optional)

| Variable | Default | Notes |
|---|---|---|
| `LLM_PROVIDER` | `none` | `none` (deterministic fallback), `openai`, `gemini`, or `ollama` |
| `LLM_MODEL` | `""` | Provider model name |
| `LLM_API_KEY` | `""` | Required in prod if `LLM_PROVIDER` is `openai`/`gemini` |
| `LLM_BASE_URL` | `""` | Optional compatible endpoint |
| `LLM_TIMEOUT_SECONDS` | `30` | Request timeout |
| `EMBEDDING_PROVIDER` | `local_hash` | `local_hash` (lexical/n-gram) or `openai` |
| `EMBEDDING_MODEL` | `careeros-hash-v1` | Recorded on every knowledge chunk |
| `EMBEDDING_DIM` | `128` | Vector dimension |

