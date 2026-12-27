# Source Registry

All sources in CAREEROS are stored in the `sources` table and seeded idempotently via:

```powershell
cd c:\Users\sujan\careeros\backend
.\.venv\Scripts\python.exe -m app.cli.seed_sources --dry-run
.\.venv\Scripts\python.exe -m app.cli.seed_sources --include-verified-private
```

Existing records are **never** overwritten or auto-reactivated.

## 1. Automated Free Public Job Portals (`JOB_PORTAL`)

| Portal | Connector | Official Endpoint | Terms / Attribution | Status |
| --- | --- | --- | --- | --- |
| Jobicy Remote Jobs API (India) | `JOBICY` | `https://jobicy.com/api/v2/remote-jobs?count=50&geo=india` | Attribution visible, canonical URL preserved, max 1 sync/hr | `ACTIVE` |
| Himalayas Remote Jobs API | `HIMALAYAS` | `https://himalayas.app/jobs/api?limit=50` | Canonical `?utm_source=api` URL preserved, explicit `expiryDate` | `ACTIVE` |
| Arbeitnow Job Board API | `ARBEITNOW` | `https://www.arbeitnow.com/api/job-board-api` | Free JSON API, canonical URL & attribution preserved | `ACTIVE` |
| RemoteOK Remote Jobs API | `REMOTEOK` | `https://remoteok.com/api` | Canonical backlink & text attribution, no logo used | `ACTIVE` |
| Remotive Remote Jobs API | `REMOTIVE` | `https://remotive.com/api/remote-jobs?limit=100` | Terms prohibit third-party website aggregation | `DISABLED` (pending written permission) |

## 2. Manual-Link-Only / Closed Portals (`MANUAL_LINK_ONLY`, `is_active = false`)

Unauthorized scraping, login bypass, and `robots.txt` bypass are strictly prohibited. Users can still navigate directly to these portals from the Dashboard **Job & Internship Portals Directory**.

- **Robots Disallowed (`Disallow: /` verified 2026-12-27):** Internshala, Unstop
- **Partner/Commercial API Required:** LinkedIn Jobs, Naukri.com, Indeed India, Foundit (Monster India), Freshersworld, Wellfound
- **Login / Platform-Native Only:** Cutshort, Apna, Superset, YC Work at a Startup
- **Government-Supported Internship/Apprenticeship Portals (manual link pending public API):** AICTE Internship Portal, National Career Service (NCS), Apprenticeship India, NATS

## 3. Verified Public Company Career Boards (`COMPANY_CAREERS` / `PRIVATE_JOB_BOARD`)

Seeded when opted in via `--include-verified-private` (HTTP 200 & real jobs verified 2026-12-27):

- **Greenhouse (`boards-api.greenhouse.io`):** `databricks`, `okta`, `mongodb`, `stripe`, `rubrik`, `inmobi`, `gitlab`, `elastic`, `groww`, `zscaler`, `razorpaysoftwareprivatelimited` (Razorpay), `hackerrank`, `twilio`, `anthropic`, `datadog`, `druva`, `coinbase`, `figma`
- **Lever (`api.lever.co`):** `meesho`, `paytm`, `cred`, `coupa`, `zeta`, `fampay`
- **Ashby (`api.ashbyhq.com`):** `sarvam`, `openai`, `snowflake`, `supabase`, `notion`, `atlan`
- **SmartRecruiters (`api.smartrecruiters.com`, `country=in` paginated):** `BoschGroup`, `Eurofins`, `Sutherland`, `AbbVie`, `Freshworks`, `Experian`, `AveryDennison`, `Continental`, `WesternDigital`

## 4. Official Government Recruitment Sources

- **`ACTIVE` (verified parsers):**
  - `SBI Careers Official Portal` (`https://sbi.bank.in/web/careers/current-openings`)
  - `UPSC Active Examinations` (`https://www.upsc.gov.in/active-examinations/`) — *note: `SafeHttpClient` skips conservatively if `robots.txt` returns `403`*
  - `UPSC Recruitment Advertisements (RSS)` (`https://www.upsc.gov.in/rss-feed/`) — *note: skips conservatively if `robots.txt` returns `403`*
  - `TNPSC Exam Dashboard (Current)` (`https://tnpsc.gov.in/English/examdashboard/web/index.aspx`) — *note: skips conservatively if `robots.txt` times out*
- **`PAUSED`:** `TNPSC Official Portal` (historical `Notification.aspx`)
- **`NEEDS_CONNECTOR_REVIEW` (`is_active = false`):**
  - Banking: IBPS, RBI Opportunities, NABARD
  - SSC & Railways: SSC, RRB Chennai, UPSC Official Portal (calendar base)
  - PSUs & Scientific/Defence: NTPC, ONGC, BHEL, IOCL, GAIL, BPCL, HPCL, Power Grid, Coal India, SAIL, BEL, HAL, ECIL, BARC, DRDO, ISRO, NPCIL
  - Tamil Nadu State Boards: TNUSRB, TN TRB, TN MRB, TANGEDCO

## 5. Robots, Terms, SSRF & Rate-Limit Policy
- Every source URL is validated by `validate_public_url()` (SSRF guard) on create & update.
- Descriptive `User-Agent`, polite request delay (`1.0s` private / `2.0s` government), bounded retries with backoff, honors HTTP 429 `Retry-After`.
- Stops immediately on HTTP `401`/`403` and unavailable `robots.txt` — never attempts bypasses or CAPTCHA circumvention.
- Incomplete snapshots (`is_complete_snapshot=False` on rolling portal feeds or truncated pagination) **never** expire previously persisted jobs.
