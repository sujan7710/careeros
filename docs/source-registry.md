# Source Registry

All sources in CAREEROS are registered in the `sources` table and seeded idempotently via `scripts/seed_sources.py`.

## Curated Official Government Sources (Seeded as `NEEDS_CONNECTOR_REVIEW`)

Official homepages only — no deep links or selectors are invented. Sources remain `is_active = false` until their notification endpoints, robots rules, and parsers are manually verified.

| Source Name | Category | Official URL | Connector Type | Status |
| --- | --- | --- | --- | --- |
| IBPS Official Portal | `BANKING` | `https://www.ibps.in` | `OFFICIAL_PORTAL` | `NEEDS_CONNECTOR_REVIEW` |
| SBI Careers Official Portal | `BANKING` | `https://sbi.co.in/web/careers` | `OFFICIAL_PORTAL` | `NEEDS_CONNECTOR_REVIEW` |
| RBI Opportunities Official Portal | `BANKING` | `https://opportunities.rbi.org.in` | `OFFICIAL_PORTAL` | `NEEDS_CONNECTOR_REVIEW` |
| SSC Official Portal | `SSC` | `https://ssc.gov.in` | `OFFICIAL_PORTAL` | `NEEDS_CONNECTOR_REVIEW` |
| UPSC Official Portal | `UPSC` | `https://www.upsc.gov.in` | `GOVERNMENT_EXAM_CALENDAR` | `NEEDS_CONNECTOR_REVIEW` |
| TNPSC Official Portal | `TNPSC` | `https://www.tnpsc.gov.in` | `OFFICIAL_PORTAL` | `NEEDS_CONNECTOR_REVIEW` |
| RRB Chennai Official Portal | `RAILWAYS` | `https://www.rrbchennai.gov.in` | `OFFICIAL_PORTAL` | `NEEDS_CONNECTOR_REVIEW` |
| NTPC Careers Portal | `PSU` | `https://careers.ntpc.co.in` | `OFFICIAL_PORTAL` | `NEEDS_CONNECTOR_REVIEW` |
| ONGC Official Portal | `PSU` | `https://ongcindia.com` | `OFFICIAL_PORTAL` | `NEEDS_CONNECTOR_REVIEW` |
| BHEL Careers Portal | `PSU` | `https://careers.bhel.in` | `OFFICIAL_PORTAL` | `NEEDS_CONNECTOR_REVIEW` |
| IOCL Official Portal | `PSU` | `https://iocl.com` | `OFFICIAL_PORTAL` | `NEEDS_CONNECTOR_REVIEW` |
| GAIL Official Portal | `PSU` | `https://gailonline.com` | `OFFICIAL_PORTAL` | `NEEDS_CONNECTOR_REVIEW` |

## Private-Sector Sources (Environment-Configured)

Never invent company board tokens. Provide real public board identifiers in `.env`:

```env
GREENHOUSE_BOARD_TOKENS=company_board_1,company_board_2
LEVER_SITE_NAMES=company_slug_1,company_slug_2
```

Then run:
```powershell
cd c:\Users\sujan\careeros\backend
.\.venv\Scripts\python.exe ..\scripts\seed_sources.py
```

## Source Onboarding Procedure
1. Verify official URL, terms of service, and `robots.txt`.
2. Register via `POST /api/v1/sources` or add to `CURATED_GOVERNMENT_SOURCES` in `app/services/source_seed.py`.
3. Set `review_status = NEEDS_CONNECTOR_REVIEW` and `is_active = false` until a manual check (`POST /api/v1/sources/{id}/check`) succeeds cleanly.
4. Set `review_status = ACTIVE` and `is_active = true` to include it in scheduled Celery monitoring.

## Robots, Terms & Rate-Limit Policy
- Descriptive `User-Agent` configured via `COLLECTOR_USER_AGENT`.
- Default per-source request delay: `1.0s` (private) / `2.0s` (government).
- Bounded retries with exponential backoff on timeouts and 5xx; honors HTTP 429 `Retry-After`.
- Stops immediately on HTTP 403/401 — never attempts bypasses or CAPTCHA circumvention.
- Unavailable `robots.txt` is treated conservatively (request skipped, uncertainty recorded).
