"""Curated, idempotent source registry seeder.

Rules enforced:
- Government sources use ONLY official portals.
- Unverified notification deep-links are NEVER invented; homepages are registered
  with review_status=NEEDS_CONNECTOR_REVIEW and is_active=False until verified.
- Private Greenhouse/Lever sources are loaded ONLY from explicit env vars
  (GREENHOUSE_BOARD_TOKENS, LEVER_SITE_NAMES); company IDs are never invented.
"""

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.enums import (
    ConnectorType,
    OpportunityCategory,
    PipelineType,
    SourceReviewStatus,
    SourceType,
)
from app.models.source import Source
from app.repositories.source_repository import SourceRepository


@dataclass(frozen=True)
class SourceSeedSpec:
    name: str
    organization: str
    pipeline: PipelineType
    source_type: SourceType
    connector_type: ConnectorType
    connector_key: str
    category: OpportunityCategory
    base_url: str
    review_status: SourceReviewStatus
    is_active: bool
    check_interval_minutes: int = 1440
    request_timeout_seconds: int = 20
    request_delay_seconds: float = 2.0
    rate_limit_rpm: int = 10
    description: str = ""
    config_json: dict[str, Any] = field(default_factory=dict)


CURATED_GOVERNMENT_SOURCES: tuple[SourceSeedSpec, ...] = (
    # --- Banking ---
    SourceSeedSpec(
        name="IBPS Official Portal",
        organization="Institute of Banking Personnel Selection (IBPS)",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.BANKING,
        base_url="https://www.ibps.in",
        review_status=SourceReviewStatus.NEEDS_CONNECTOR_REVIEW,
        is_active=False,
        description="Official IBPS homepage. Dedicated CRP/SO notification endpoint requires connector verification before activation.",
    ),
    SourceSeedSpec(
        name="SBI Careers Official Portal",
        organization="State Bank of India (SBI)",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.BANKING,
        base_url="https://sbi.bank.in/web/careers/current-openings",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        description=(
            "Verified official SBI Careers current-openings page (robots.txt allows all except search). "
            "Parsed by SbiCareersParser separating PO/Clerk/SCO/Officer roles; UNVERIFIED until human review."
        ),
        config_json={
            "parser_key": "sbi_careers",
            "fetch_documents": False,
            "max_notices_per_check": 30,
        },
    ),
    SourceSeedSpec(
        name="NABARD Careers Portal",
        organization="National Bank for Agriculture and Rural Development (NABARD)",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.BANKING,
        base_url="https://www.nabard.org/careers-notices1.aspx?cid=693&id=26",
        review_status=SourceReviewStatus.NEEDS_CONNECTOR_REVIEW,
        is_active=False,
        description="Official NABARD careers portal. Timed out during 2026-12-27 audit; keep disabled until reachable.",
    ),
    SourceSeedSpec(
        name="RBI Opportunities Official Portal",
        organization="Reserve Bank of India (RBI)",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.BANKING,
        base_url="https://opportunities.rbi.org.in",
        review_status=SourceReviewStatus.NEEDS_CONNECTOR_REVIEW,
        is_active=False,
        description="Official RBI recruitment opportunities portal. Requires endpoint and robots.txt verification.",
    ),
    # --- SSC ---
    SourceSeedSpec(
        name="SSC Official Portal",
        organization="Staff Selection Commission (SSC)",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.SSC,
        base_url="https://ssc.gov.in",
        review_status=SourceReviewStatus.NEEDS_CONNECTOR_REVIEW,
        is_active=False,
        description="Official SSC homepage. Dedicated notice board/API endpoint requires verification before enabling.",
    ),
    # --- UPSC ---
    SourceSeedSpec(
        name="UPSC Active Examinations",
        organization="Union Public Service Commission (UPSC)",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.EXAM_CALENDAR,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.UPSC,
        base_url="https://www.upsc.gov.in/active-examinations/",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        description=(
            "Verified official UPSC Active Examinations HTML table (competitive examinations only — "
            "classified as COMPETITIVE_EXAM, separate from direct recruitment vacancies)."
        ),
        config_json={
            "parser_key": "upsc_active_exams",
            "fetch_documents": False,
            "max_notices_per_check": 30,
        },
    ),
    SourceSeedSpec(
        name="UPSC Recruitment Advertisements (RSS)",
        organization="Union Public Service Commission (UPSC)",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.NOTIFICATION_FEED,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.UPSC,
        base_url="https://www.upsc.gov.in/rss-feed/",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        description=(
            "Verified official UPSC RSS 2.0 XML feed publishing direct recruitment advertisement PDFs. "
            "Stub items without links are skipped safely; deadlines stay UNKNOWN until PDF review."
        ),
        config_json={
            "parser_key": "upsc_rss_feed",
            "fetch_documents": False,
            "max_notices_per_check": 30,
        },
    ),
    SourceSeedSpec(
        name="UPSC Official Portal",
        organization="Union Public Service Commission (UPSC)",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.EXAM_CALENDAR,
        connector_type=ConnectorType.GOVERNMENT_EXAM_CALENDAR,
        connector_key="government_exam_calendar",
        category=OpportunityCategory.UPSC,
        base_url="https://www.upsc.gov.in/examination-calendar/",
        review_status=SourceReviewStatus.NEEDS_CONNECTOR_REVIEW,
        is_active=False,
        description="UPSC Examination Calendar page (Next.js rendered, 0 HTML table rows during audit). Kept disabled until dedicated parser is verified.",
    ),
    # --- TNPSC ---
    SourceSeedSpec(
        name="TNPSC Exam Dashboard (Current)",
        organization="Tamil Nadu Public Service Commission (TNPSC)",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.TNPSC,
        base_url="https://tnpsc.gov.in/web/examdashboard/index.aspx",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        description=(
            "Verified official TNPSC Exam Dashboard (current 2026 direct recruitment notices). "
            "Static HTML cards linking to detail pages with PDFs, application windows, exam dates, and addenda. "
            "Extracted fields remain UNVERIFIED until human evidence verification."
        ),
        config_json={
            "parser_key": "tnpsc_exam_dashboard",
            "fetch_documents": False,
            "max_notices_per_check": 25,
        },
    ),
    SourceSeedSpec(
        name="TNPSC Official Portal",
        organization="Tamil Nadu Public Service Commission (TNPSC)",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.TNPSC,
        base_url="https://tnpsc.gov.in/English/Notification.aspx",
        review_status=SourceReviewStatus.PAUSED,
        is_active=False,
        description=(
            "Archival TNPSC Notification.aspx table (contains predominantly 2024 and earlier notices; "
            "paused in favor of TNPSC Exam Dashboard for current direct recruitment). "
            "Historical records are kept for reference only."
        ),
        config_json={
            "parser_key": "tnpsc",
            "fetch_documents": False,
            "max_notices_per_check": 25,
        },
    ),
    # --- Railways ---
    SourceSeedSpec(
        name="RRB Chennai Official Portal",
        organization="Railway Recruitment Board Chennai",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.RAILWAYS,
        base_url="https://www.rrbchennai.gov.in",
        review_status=SourceReviewStatus.NEEDS_CONNECTOR_REVIEW,
        is_active=False,
        description="Official RRB Chennai regional portal. Notice links and PDFs require connector verification.",
    ),
    # --- PSU Organizations ---
    SourceSeedSpec(
        name="NTPC Careers Portal",
        organization="NTPC Limited",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.PSU,
        base_url="https://careers.ntpc.co.in",
        review_status=SourceReviewStatus.NEEDS_CONNECTOR_REVIEW,
        is_active=False,
        description="Official NTPC recruitment portal (PSU). Requires endpoint review.",
    ),
    SourceSeedSpec(
        name="ONGC Official Portal",
        organization="Oil and Natural Gas Corporation (ONGC)",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.PSU,
        base_url="https://ongcindia.com",
        review_status=SourceReviewStatus.NEEDS_CONNECTOR_REVIEW,
        is_active=False,
        description="Official ONGC homepage. Careers/recruitment deep link requires verification.",
    ),
    SourceSeedSpec(
        name="BHEL Careers Portal",
        organization="Bharat Heavy Electricals Limited (BHEL)",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.PSU,
        base_url="https://careers.bhel.in",
        review_status=SourceReviewStatus.NEEDS_CONNECTOR_REVIEW,
        is_active=False,
        description="Official BHEL careers portal (PSU). Requires parser review.",
    ),
    SourceSeedSpec(
        name="IOCL Official Portal",
        organization="Indian Oil Corporation Limited (IOCL)",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.PSU,
        base_url="https://iocl.com",
        review_status=SourceReviewStatus.NEEDS_CONNECTOR_REVIEW,
        is_active=False,
        description="Official IOCL homepage. Latest job openings deep link requires verification.",
    ),
    SourceSeedSpec(
        name="GAIL Official Portal",
        organization="GAIL (India) Limited",
        pipeline=PipelineType.GOVERNMENT,
        source_type=SourceType.GOVERNMENT_PORTAL,
        connector_type=ConnectorType.OFFICIAL_PORTAL,
        connector_key="official_government_portal",
        category=OpportunityCategory.PSU,
        base_url="https://gailonline.com",
        review_status=SourceReviewStatus.NEEDS_CONNECTOR_REVIEW,
        is_active=False,
        description="Official GAIL homepage. Careers/recruitment deep link requires verification.",
    ),
)


# Curated job portal inventory (JOB_PORTAL — strictly separated from COMPANY_CAREERS).
# Unauthorized scraping is NEVER performed. Closed/partner-only portals remain disabled.
CURATED_JOB_PORTAL_SOURCES: tuple[SourceSeedSpec, ...] = (
    # --- Major Indian & Global Portals (NO free compliant public search API) ---
    SourceSeedSpec(
        name="LinkedIn Jobs",
        organization="LinkedIn",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.JOB_PORTAL,
        connector_type=ConnectorType.MANUAL_LINK_ONLY,
        connector_key="manual_link_only",
        category=OpportunityCategory.PRIVATE,
        base_url="https://www.linkedin.com/jobs/",
        review_status=SourceReviewStatus.DISABLED,
        is_active=False,
        description="No public search API. Official Job Posting API is B2B partner-gated (write-only). Scraping prohibited.",
        config_json={
            "access_method": "MANUAL_LINK_ONLY",
            "authorization_status": "NEEDS_PARTNER_ACCESS",
            "cost_tier": "PAID_PARTNER_REQUIRED",
            "country_coverage": "India + Global",
        },
    ),
    SourceSeedSpec(
        name="Naukri.com",
        organization="Info Edge (Naukri)",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.JOB_PORTAL,
        connector_type=ConnectorType.MANUAL_LINK_ONLY,
        connector_key="manual_link_only",
        category=OpportunityCategory.PRIVATE,
        base_url="https://www.naukri.com/",
        review_status=SourceReviewStatus.DISABLED,
        is_active=False,
        description="No public search API. Official RMS/ATS integration requires paid commercial subscription and account manager.",
        config_json={
            "access_method": "MANUAL_LINK_ONLY",
            "authorization_status": "NEEDS_PARTNER_ACCESS",
            "cost_tier": "PAID_PARTNER_REQUIRED",
            "country_coverage": "India",
        },
    ),
    SourceSeedSpec(
        name="Indeed India",
        organization="Indeed",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.JOB_PORTAL,
        connector_type=ConnectorType.MANUAL_LINK_ONLY,
        connector_key="manual_link_only",
        category=OpportunityCategory.PRIVATE,
        base_url="https://in.indeed.com/",
        review_status=SourceReviewStatus.DISABLED,
        is_active=False,
        description="Legacy Publisher Search API is deprecated. Official Job Sync / Sponsored Jobs APIs are partner-only write APIs.",
        config_json={
            "access_method": "MANUAL_LINK_ONLY",
            "authorization_status": "NEEDS_PARTNER_ACCESS",
            "cost_tier": "PAID_PARTNER_REQUIRED",
            "country_coverage": "India + Global",
        },
    ),
    SourceSeedSpec(
        name="Foundit (Monster India)",
        organization="Foundit",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.JOB_PORTAL,
        connector_type=ConnectorType.MANUAL_LINK_ONLY,
        connector_key="manual_link_only",
        category=OpportunityCategory.PRIVATE,
        base_url="https://www.foundit.in/",
        review_status=SourceReviewStatus.DISABLED,
        is_active=False,
        description="No self-serve public API; closed enterprise/B2B ecosystem only.",
        config_json={
            "access_method": "MANUAL_LINK_ONLY",
            "authorization_status": "MANUAL_LINK_ONLY",
            "cost_tier": "PAID_PARTNER_REQUIRED",
            "country_coverage": "India + APAC",
        },
    ),
    SourceSeedSpec(
        name="Freshersworld",
        organization="Freshersworld",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.JOB_PORTAL,
        connector_type=ConnectorType.MANUAL_LINK_ONLY,
        connector_key="manual_link_only",
        category=OpportunityCategory.PRIVATE,
        base_url="https://www.freshersworld.com/",
        review_status=SourceReviewStatus.DISABLED,
        is_active=False,
        description="Legacy public RSS feeds largely phased out. Kept as manual reference link only.",
        config_json={
            "access_method": "MANUAL_LINK_ONLY",
            "authorization_status": "MANUAL_LINK_ONLY",
            "cost_tier": "FREE_WEB_ONLY",
            "country_coverage": "India",
        },
    ),
    SourceSeedSpec(
        name="Wellfound",
        organization="Wellfound (AngelList)",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.JOB_PORTAL,
        connector_type=ConnectorType.MANUAL_LINK_ONLY,
        connector_key="manual_link_only",
        category=OpportunityCategory.PRIVATE,
        base_url="https://wellfound.com/jobs",
        review_status=SourceReviewStatus.DISABLED,
        is_active=False,
        description="No self-serve public job search API; restricted to approved partners.",
        config_json={
            "access_method": "MANUAL_LINK_ONLY",
            "authorization_status": "NEEDS_PARTNER_ACCESS",
            "cost_tier": "FREE_WEB_ONLY",
            "country_coverage": "India + Global",
        },
    ),
    SourceSeedSpec(
        name="Cutshort",
        organization="Cutshort",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.JOB_PORTAL,
        connector_type=ConnectorType.MANUAL_LINK_ONLY,
        connector_key="manual_link_only",
        category=OpportunityCategory.PRIVATE,
        base_url="https://cutshort.io/jobs",
        review_status=SourceReviewStatus.DISABLED,
        is_active=False,
        description="No public developer API; platform-native workflows and enterprise ATS only.",
        config_json={
            "access_method": "MANUAL_LINK_ONLY",
            "authorization_status": "MANUAL_LINK_ONLY",
            "cost_tier": "FREE_WEB_ONLY",
            "country_coverage": "India",
        },
    ),
    SourceSeedSpec(
        name="Apna",
        organization="Apna",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.JOB_PORTAL,
        connector_type=ConnectorType.MANUAL_LINK_ONLY,
        connector_key="manual_link_only",
        category=OpportunityCategory.PRIVATE,
        base_url="https://apna.co/jobs",
        review_status=SourceReviewStatus.DISABLED,
        is_active=False,
        description="Closed B2B/enterprise ecosystem with no public job search API.",
        config_json={
            "access_method": "MANUAL_LINK_ONLY",
            "authorization_status": "MANUAL_LINK_ONLY",
            "cost_tier": "FREE_WEB_ONLY",
            "country_coverage": "India",
        },
    ),
)

# Verified FREE public JOB_PORTAL JSON APIs (opt-in via `--include-verified-private`).
# Remotive is intentionally DISABLED pending written permission regarding third-party website use.
VERIFIED_FREE_JOB_PORTAL_SOURCES: tuple[SourceSeedSpec, ...] = (
    SourceSeedSpec(
        name="Remotive Remote Jobs API",
        organization="Remotive",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.JOB_PORTAL,
        connector_type=ConnectorType.REMOTIVE,
        connector_key="remotive_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://remotive.com/api/remote-jobs?limit=100",
        review_status=SourceReviewStatus.DISABLED,
        is_active=False,
        rate_limit_rpm=4,
        check_interval_minutes=1440,
        description=(
            "TEMPORARILY DISABLED: Remotive official terms prohibit submission to third-party websites "
            "or mass aggregators. Do not reactivate until written permission confirms CAREEROS's intended use is allowed."
        ),
        config_json={
            "access_method": "PUBLIC_API",
            "authorization_status": "PENDING_WRITTEN_PERMISSION",
            "cost_tier": "FREE",
            "country_coverage": "Global / Remote",
            "preserve_canonical_url": True,
            "attribution_required": True,
            "attribution_text": "Remotive (https://remotive.com)",
            "check_robots_txt": False,
        },
    ),
    SourceSeedSpec(
        name="Jobicy Remote Jobs API (India)",
        organization="Jobicy",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.JOB_PORTAL,
        connector_type=ConnectorType.JOBICY,
        connector_key="jobicy_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://jobicy.com/api/v2/remote-jobs?count=50&geo=india",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=1,
        # Enforce at most one automated synchronization pass per hour per official usage terms.
        check_interval_minutes=60,
        description=(
            "Free public JSON API (7-day rolling window). Attribution visible, canonical Jobicy listing URL "
            "preserved (employer URL stored as supplementary reference only), max 1 sync/hour."
        ),
        config_json={
            "access_method": "PUBLIC_API",
            "authorization_status": "AUTHORIZED_PUBLIC",
            "cost_tier": "FREE",
            "country_coverage": "India / APAC Remote",
            "preserve_canonical_url": True,
            "attribution_required": True,
            "attribution_text": "Jobicy (https://jobicy.com)",
            "check_robots_txt": False,
        },
    ),
)

# Verified public private-sector COMPANY_CAREERS boards tested live on 2026-12-27 (zero API keys required).
# Seeded ONLY when explicitly opted in via CLI `--include-verified-private` or env vars.
VERIFIED_PUBLIC_PRIVATE_SOURCES: tuple[SourceSeedSpec, ...] = (
    # Greenhouse boards with live India hiring
    SourceSeedSpec(
        name="Greenhouse — databricks",
        organization="Databricks",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.COMPANY_CAREERS,
        connector_type=ConnectorType.GREENHOUSE,
        connector_key="greenhouse_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://boards-api.greenhouse.io/v1/boards/databricks/jobs?content=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Greenhouse API (48 India / 717 total roles observed 2026-12-27).",
        config_json={"board_token": "databricks", "organization": "Databricks"},
    ),
    SourceSeedSpec(
        name="Ashby — snowflake",
        organization="Snowflake",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.COMPANY_CAREERS,
        connector_type=ConnectorType.ASHBY,
        connector_key="ashby_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.ashbyhq.com/posting-api/job-board/snowflake?includeCompensation=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Ashby API (398 total roles observed 2026-12-27).",
        config_json={"org_slug": "snowflake", "organization": "Snowflake"},
    ),
    SourceSeedSpec(
        name="Greenhouse — okta",
        organization="Okta",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.GREENHOUSE,
        connector_key="greenhouse_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://boards-api.greenhouse.io/v1/boards/okta/jobs?content=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Greenhouse API (89 India roles observed 2026-12-27).",
        config_json={"board_token": "okta", "organization": "Okta"},
    ),
    SourceSeedSpec(
        name="Greenhouse — mongodb",
        organization="MongoDB",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.GREENHOUSE,
        connector_key="greenhouse_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://boards-api.greenhouse.io/v1/boards/mongodb/jobs?content=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Greenhouse API (86 India roles observed 2026-12-27).",
        config_json={"board_token": "mongodb", "organization": "MongoDB"},
    ),
    SourceSeedSpec(
        name="Greenhouse — stripe",
        organization="Stripe",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.GREENHOUSE,
        connector_key="greenhouse_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://boards-api.greenhouse.io/v1/boards/stripe/jobs?content=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Greenhouse API (42 India roles observed 2026-12-27).",
        config_json={"board_token": "stripe", "organization": "Stripe"},
    ),
    SourceSeedSpec(
        name="Greenhouse — rubrik",
        organization="Rubrik",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.GREENHOUSE,
        connector_key="greenhouse_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://boards-api.greenhouse.io/v1/boards/rubrik/jobs?content=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Greenhouse API (40 India roles observed 2026-12-27).",
        config_json={"board_token": "rubrik", "organization": "Rubrik"},
    ),
    SourceSeedSpec(
        name="Greenhouse — inmobi",
        organization="InMobi",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.GREENHOUSE,
        connector_key="greenhouse_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://boards-api.greenhouse.io/v1/boards/inmobi/jobs?content=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Greenhouse API (31 India roles observed 2026-12-27).",
        config_json={"board_token": "inmobi", "organization": "InMobi"},
    ),
    SourceSeedSpec(
        name="Greenhouse — gitlab",
        organization="GitLab",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.GREENHOUSE,
        connector_key="greenhouse_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://boards-api.greenhouse.io/v1/boards/gitlab/jobs?content=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Greenhouse API (18 India roles observed 2026-12-27).",
        config_json={"board_token": "gitlab", "organization": "GitLab"},
    ),
    SourceSeedSpec(
        name="Greenhouse — elastic",
        organization="Elastic",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.GREENHOUSE,
        connector_key="greenhouse_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://boards-api.greenhouse.io/v1/boards/elastic/jobs?content=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Greenhouse API (9 India roles observed 2026-12-27).",
        config_json={"board_token": "elastic", "organization": "Elastic"},
    ),
    SourceSeedSpec(
        name="Greenhouse — groww",
        organization="Groww",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.GREENHOUSE,
        connector_key="greenhouse_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://boards-api.greenhouse.io/v1/boards/groww/jobs?content=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Greenhouse API (8 India roles observed 2026-12-27).",
        config_json={"board_token": "groww", "organization": "Groww"},
    ),
    # Lever boards with live India hiring
    SourceSeedSpec(
        name="Lever — meesho",
        organization="Meesho",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.LEVER,
        connector_key="lever_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.lever.co/v0/postings/meesho?mode=json",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Lever API (57 India roles observed 2026-12-27).",
        config_json={"company_slug": "meesho", "organization": "Meesho"},
    ),
    SourceSeedSpec(
        name="Lever — paytm",
        organization="Paytm",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.LEVER,
        connector_key="lever_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.lever.co/v0/postings/paytm?mode=json",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Lever API (22 India roles observed 2026-12-27).",
        config_json={"company_slug": "paytm", "organization": "Paytm"},
    ),
    SourceSeedSpec(
        name="Lever — cred",
        organization="CRED",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.LEVER,
        connector_key="lever_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.lever.co/v0/postings/cred?mode=json",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Lever API (7 India roles observed 2026-12-27).",
        config_json={"company_slug": "cred", "organization": "CRED"},
    ),
    SourceSeedSpec(
        name="Lever — coupa",
        organization="Coupa",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.LEVER,
        connector_key="lever_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.lever.co/v0/postings/coupa?mode=json",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Lever API (9 India roles observed 2026-12-27).",
        config_json={"company_slug": "coupa", "organization": "Coupa"},
    ),
    # Ashby boards with live India & global remote hiring
    SourceSeedSpec(
        name="Ashby — openai",
        organization="OpenAI",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.PRIVATE_JOB_BOARD,
        connector_type=ConnectorType.ASHBY,
        connector_key="ashby_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.ashbyhq.com/posting-api/job-board/openai?includeCompensation=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Ashby API (11 India / 638 remote roles observed 2026-12-27).",
        config_json={"org_slug": "openai", "organization": "OpenAI"},
    ),
    SourceSeedSpec(
        name="Ashby — supabase",
        organization="Supabase",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.COMPANY_CAREERS,
        connector_type=ConnectorType.ASHBY,
        connector_key="ashby_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.ashbyhq.com/posting-api/job-board/supabase?includeCompensation=true",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=20,
        description="Live-verified public Ashby API (77 remote roles incl. APAC observed 2026-12-27; 0 explicit India-only city).",
        config_json={"org_slug": "supabase", "organization": "Supabase"},
    ),
    # SmartRecruiters core-engineering / automotive / semiconductor / manufacturing / science boards (India filter)
    SourceSeedSpec(
        name="SmartRecruiters — Bosch Group (India)",
        organization="Bosch Group",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.COMPANY_CAREERS,
        connector_type=ConnectorType.SMARTRECRUITERS,
        connector_key="smartrecruiters_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.smartrecruiters.com/v1/companies/BoschGroup/postings?country=in&limit=100",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=10,
        description="Live-verified SmartRecruiters public API (564 India roles observed 2026-12-27: Auto/Mech/Elec/ECE/IT).",
        config_json={
            "company_id": "BoschGroup",
            "organization": "Bosch Group",
            "country": "in",
            "max_pages": 6,
            "access_method": "PUBLIC_API",
            "authorization_status": "AUTHORIZED_PUBLIC",
            "cost_tier": "FREE",
            "country_coverage": "India",
            "check_robots_txt": False,
        },
    ),
    SourceSeedSpec(
        name="SmartRecruiters — Eurofins (India)",
        organization="Eurofins",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.COMPANY_CAREERS,
        connector_type=ConnectorType.SMARTRECRUITERS,
        connector_key="smartrecruiters_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.smartrecruiters.com/v1/companies/Eurofins/postings?country=in&limit=100",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=10,
        description="Live-verified SmartRecruiters public API (333 India roles observed 2026-12-27).",
        config_json={
            "company_id": "Eurofins",
            "organization": "Eurofins",
            "country": "in",
            "max_pages": 4,
            "access_method": "PUBLIC_API",
            "authorization_status": "AUTHORIZED_PUBLIC",
            "cost_tier": "FREE",
            "country_coverage": "India",
            "check_robots_txt": False,
        },
    ),
    SourceSeedSpec(
        name="SmartRecruiters — Avery Dennison (India)",
        organization="Avery Dennison",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.COMPANY_CAREERS,
        connector_type=ConnectorType.SMARTRECRUITERS,
        connector_key="smartrecruiters_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.smartrecruiters.com/v1/companies/AveryDennison/postings?country=in&limit=100",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=10,
        description="Live-verified SmartRecruiters public API (24 India manufacturing/ops roles observed 2026-12-27).",
        config_json={
            "company_id": "AveryDennison",
            "organization": "Avery Dennison",
            "country": "in",
            "max_pages": 1,
            "access_method": "PUBLIC_API",
            "authorization_status": "AUTHORIZED_PUBLIC",
            "cost_tier": "FREE",
            "country_coverage": "India",
            "check_robots_txt": False,
        },
    ),
    SourceSeedSpec(
        name="SmartRecruiters — Continental (India)",
        organization="Continental",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.COMPANY_CAREERS,
        connector_type=ConnectorType.SMARTRECRUITERS,
        connector_key="smartrecruiters_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.smartrecruiters.com/v1/companies/Continental/postings?country=in&limit=100",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=10,
        description="Live-verified SmartRecruiters public API (16 India automotive/embedded roles observed 2026-12-27).",
        config_json={
            "company_id": "Continental",
            "organization": "Continental",
            "country": "in",
            "max_pages": 1,
            "access_method": "PUBLIC_API",
            "authorization_status": "AUTHORIZED_PUBLIC",
            "cost_tier": "FREE",
            "country_coverage": "India",
            "check_robots_txt": False,
        },
    ),
    SourceSeedSpec(
        name="SmartRecruiters — Western Digital (India)",
        organization="Western Digital",
        pipeline=PipelineType.PRIVATE,
        source_type=SourceType.COMPANY_CAREERS,
        connector_type=ConnectorType.SMARTRECRUITERS,
        connector_key="smartrecruiters_public_api",
        category=OpportunityCategory.PRIVATE,
        base_url="https://api.smartrecruiters.com/v1/companies/WesternDigital/postings?country=in&limit=100",
        review_status=SourceReviewStatus.ACTIVE,
        is_active=True,
        rate_limit_rpm=10,
        description="Live-verified SmartRecruiters public API (7 India semiconductor/storage roles observed 2026-12-27).",
        config_json={
            "company_id": "WesternDigital",
            "organization": "Western Digital",
            "country": "in",
            "max_pages": 1,
            "access_method": "PUBLIC_API",
            "authorization_status": "AUTHORIZED_PUBLIC",
            "cost_tier": "FREE",
            "country_coverage": "India",
            "check_robots_txt": False,
        },
    ),
)


def _build_env_private_sources(settings: Settings) -> list[SourceSeedSpec]:
    specs: list[SourceSeedSpec] = []
    for token in dict.fromkeys(settings.greenhouse_board_token_list):
        specs.append(
            SourceSeedSpec(
                name=f"Greenhouse — {token}",
                organization=token,
                pipeline=PipelineType.PRIVATE,
                source_type=SourceType.PRIVATE_JOB_BOARD,
                connector_type=ConnectorType.GREENHOUSE,
                connector_key="greenhouse_public_api",
                category=OpportunityCategory.PRIVATE,
                base_url=f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true",
                review_status=SourceReviewStatus.ACTIVE,
                is_active=True,
                check_interval_minutes=1440,
                request_delay_seconds=1.0,
                rate_limit_rpm=20,
                description="Configured via GREENHOUSE_BOARD_TOKENS environment variable.",
                config_json={"board_token": token, "organization": token},
            )
        )
    for site in dict.fromkeys(settings.lever_site_name_list):
        specs.append(
            SourceSeedSpec(
                name=f"Lever — {site}",
                organization=site,
                pipeline=PipelineType.PRIVATE,
                source_type=SourceType.PRIVATE_JOB_BOARD,
                connector_type=ConnectorType.LEVER,
                connector_key="lever_public_api",
                category=OpportunityCategory.PRIVATE,
                base_url=f"https://api.lever.co/v0/postings/{site}?mode=json",
                review_status=SourceReviewStatus.ACTIVE,
                is_active=True,
                check_interval_minutes=1440,
                request_delay_seconds=1.0,
                rate_limit_rpm=20,
                description="Configured via LEVER_SITE_NAMES environment variable.",
                config_json={"company_slug": site, "organization": site},
            )
        )
    for org in dict.fromkeys(settings.ashby_org_slug_list):
        specs.append(
            SourceSeedSpec(
                name=f"Ashby — {org}",
                organization=org,
                pipeline=PipelineType.PRIVATE,
                source_type=SourceType.PRIVATE_JOB_BOARD,
                connector_type=ConnectorType.ASHBY,
                connector_key="ashby_public_api",
                category=OpportunityCategory.PRIVATE,
                base_url=f"https://api.ashbyhq.com/posting-api/job-board/{org}?includeCompensation=true",
                review_status=SourceReviewStatus.ACTIVE,
                is_active=True,
                check_interval_minutes=1440,
                request_delay_seconds=1.0,
                rate_limit_rpm=20,
                description="Configured via ASHBY_ORG_SLUGS environment variable.",
                config_json={"org_slug": org, "organization": org},
            )
        )
    return specs


def _collect_specs(
    settings: Settings, *, include_verified_private: bool = False
) -> list[SourceSeedSpec]:
    specs: list[SourceSeedSpec] = [
        *CURATED_GOVERNMENT_SOURCES,
        *CURATED_JOB_PORTAL_SOURCES,
    ]
    seen = {(s.connector_key, s.name) for s in specs}
    private_pool = [
        *_build_env_private_sources(settings),
        *(VERIFIED_FREE_JOB_PORTAL_SOURCES if include_verified_private else ()),
        *(VERIFIED_PUBLIC_PRIVATE_SOURCES if include_verified_private else ()),
    ]
    for spec in private_pool:
        key = (spec.connector_key, spec.name)
        if key not in seen:
            seen.add(key)
            specs.append(spec)
    return specs


def preview_source_seed(
    db: Session,
    *,
    settings: Settings | None = None,
    include_verified_private: bool = False,
) -> dict[str, Any]:
    """Return a read-only preview of what seed_sources() would insert."""
    cfg = settings or get_settings()
    repo = SourceRepository(db)
    specs = _collect_specs(cfg, include_verified_private=include_verified_private)

    would_create = 0
    existing = 0
    active_to_create = 0
    needs_review_to_create = 0
    names_to_create: list[str] = []

    for spec in specs:
        if repo.get_by_connector_and_name(spec.connector_key, spec.name) is not None:
            existing += 1
            continue
        would_create += 1
        names_to_create.append(spec.name)
        if spec.is_active and spec.review_status == SourceReviewStatus.ACTIVE:
            active_to_create += 1
        elif spec.review_status == SourceReviewStatus.NEEDS_CONNECTOR_REVIEW:
            needs_review_to_create += 1

    return {
        "created": 0,
        "would_create": would_create,
        "existing": existing,
        "total_specs": len(specs),
        "active_to_create": active_to_create,
        "needs_review_to_create": needs_review_to_create,
        "sources_to_create": names_to_create,
    }


def seed_sources(
    db: Session,
    *,
    settings: Settings | None = None,
    include_verified_private: bool = False,
) -> dict[str, int]:
    """Idempotently insert curated government sources and env-configured private boards.

    Existing records are NEVER overwritten or reactivated.
    """
    cfg = settings or get_settings()
    repo = SourceRepository(db)
    specs = _collect_specs(cfg, include_verified_private=include_verified_private)

    created = 0
    existing = 0
    active_created = 0
    needs_review_created = 0
    for spec in specs:
        found = repo.get_by_connector_and_name(spec.connector_key, spec.name)
        if found is not None:
            existing += 1
            continue

        db.add(
            Source(
                name=spec.name,
                organization=spec.organization,
                pipeline=spec.pipeline,
                source_type=spec.source_type,
                connector_type=spec.connector_type,
                connector_key=spec.connector_key,
                category=spec.category,
                base_url=spec.base_url,
                review_status=spec.review_status,
                is_active=spec.is_active,
                check_interval_minutes=spec.check_interval_minutes,
                request_timeout_seconds=spec.request_timeout_seconds,
                request_delay_seconds=spec.request_delay_seconds,
                rate_limit_rpm=spec.rate_limit_rpm,
                description=spec.description,
                config_json=spec.config_json,
            )
        )
        created += 1
        if spec.is_active and spec.review_status == SourceReviewStatus.ACTIVE:
            active_created += 1
        elif spec.review_status == SourceReviewStatus.NEEDS_CONNECTOR_REVIEW:
            needs_review_created += 1

    db.commit()
    return {
        "created": created,
        "existing": existing,
        "total_specs": len(specs),
        "active_created": active_created,
        "needs_review_created": needs_review_created,
    }
