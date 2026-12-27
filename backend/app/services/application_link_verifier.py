"""Safe, SSRF-guarded Application Link Verification Engine.

Distinguishes 7 exact verification states (never conflating HTTP 200 with verified open!):
1. `SYNTACTICALLY_VALID`       - valid URL format, not yet HTTP-checked
2. `HOMEPAGE_REJECTED`         - bare domain homepage rejected as fake apply link
3. `HTTP_REACHABLE`            - HTTP 2xx/3xx reachable, destination body unconfirmed
4. `DESTINATION_VERIFIED`      - HTTP 200 + job title/org/posting markers matched
5. `APPLICATION_OPEN`          - destination verified + open posting markers & not expired
6. `APPLICATION_CLOSED`        - HTTP 404/410, explicit closed wording, or past deadline
7. `VERIFICATION_UNAVAILABLE`  - robots blocked, 401/403/429, timeout, SSRF, or network error

Safety rules:
- Uses `validate_public_url` SSRF guard before every request and redirect hop.
- Respects `robots.txt` and polite per-host delays via `SafeHttpClient`.
- Never submits forms, never follows authenticated login walls, never invents URLs.
- Never replaces a broken link with a company homepage.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.collectors.base import (
    AccessRestrictedError,
    CollectorError,
    RateLimitExceededError,
    RobotsDisallowedError,
)
from app.collectors.http_client import SafeHttpClient, validate_public_url
from app.database.base import utc_now
from app.models.enums import OpportunityStatus
from app.services.application_links import is_bare_homepage, is_valid_http_url

_CLOSED_PHRASES_RE = re.compile(
    r"\b("
    r"no\s+longer\s+accepting\s+applications|"
    r"this\s+(?:job|position|role|posting|opening)\s+(?:has\s+been\s+)?(?:closed|filled|expired|removed)|"
    r"job\s+not\s+found|"
    r"page\s+not\s+found|"
    r"applications?\s+(?:are\s+)?closed|"
    r"deadline\s+has\s+passed"
    r")\b",
    re.I,
)
_OPEN_MARKERS_RE = re.compile(
    r"\b(apply\s+(?:now|for\s+this\s+job|online|today)|submit\s+application|easy\s+apply|interested\?)\b",
    re.I,
)
_STOPWORDS = frozenset(
    {"the", "and", "for", "with", "from", "that", "this", "are", "you", "your", "job", "role", "senior", "junior"}
)


@dataclass(slots=True)
class LinkVerificationResult:
    application_url: str | None
    application_link_status: str
    application_link_verified_at: str | None
    application_link_verification_method: str
    application_link_error: str | None = None
    http_status: int | None = None
    final_url: str | None = None

    def to_metadata_update(self) -> dict[str, Any]:
        return {
            "application_link_status": self.application_link_status,
            "application_link_verified_at": self.application_link_verified_at,
            "application_link_verification_method": self.application_link_verification_method,
            "application_link_error": self.application_link_error,
            "last_link_verified_at": self.application_link_verified_at,
        }


def _title_tokens(title: str) -> list[str]:
    words = re.findall(r"[a-z0-9]{3,}", (title or "").lower())
    return [w for w in words if w not in _STOPWORDS][:6]


def classify_response_body(
    *,
    http_status: int,
    body_text: str,
    title: str,
    organization: str,
    application_deadline_at: datetime | None,
    opportunity_status: OpportunityStatus,
) -> tuple[str, str | None]:
    """Return (status, error_note) without ever assuming HTTP 200 alone means open."""
    if http_status in (404, 410):
        return "APPLICATION_CLOSED", f"HTTP {http_status} returned by posting destination."
    if opportunity_status in (OpportunityStatus.EXPIRED, OpportunityStatus.CANCELLED):
        return "APPLICATION_CLOSED", f"Opportunity status is {opportunity_status.value}."
    if application_deadline_at is not None:
        dl = (
            application_deadline_at
            if application_deadline_at.tzinfo is not None
            else application_deadline_at.replace(tzinfo=timezone.utc)
        )
        if dl < utc_now():
            return "APPLICATION_CLOSED", "Official application deadline has passed."

    if http_status < 200 or http_status >= 400:
        return "VERIFICATION_UNAVAILABLE", f"Unexpected HTTP {http_status}."

    # Strip tags safely for conservative text check (never execute/render HTML)
    text_sample = re.sub(r"<[^>]+>", " ", (body_text or "")[:120000]).lower()

    if _CLOSED_PHRASES_RE.search(text_sample):
        return "APPLICATION_CLOSED", "Destination page explicitly states the posting is closed/filled."

    # Check whether the page actually matches the job/company (never assume soft-404 == verified!)
    toks = _title_tokens(title)
    title_hits = sum(1 for tok in toks if tok in text_sample)
    org_clean = (organization or "").strip().lower()
    org_hit = bool(org_clean and len(org_clean) >= 3 and org_clean in text_sample)

    matched_destination = (toks and title_hits >= max(1, (len(toks) + 1) // 2)) or (org_hit and title_hits >= 1)
    if not matched_destination:
        return (
            "HTTP_REACHABLE",
            "HTTP 2xx reachable, but job title/employer markers were not confirmed (possible SPA or soft redirect).",
        )

    if _OPEN_MARKERS_RE.search(text_sample):
        return "APPLICATION_OPEN", None

    return "DESTINATION_VERIFIED", None


async def verify_application_link(
    *,
    application_url: str | None,
    title: str,
    organization: str,
    application_deadline_at: datetime | None = None,
    opportunity_status: OpportunityStatus = OpportunityStatus.ACTIVE,
    http_client: SafeHttpClient | None = None,
    check_robots_txt: bool = True,
    timeout_seconds: int = 12,
) -> LinkVerificationResult:
    """Safely verify one opportunity's application URL using SSRF & robots guards."""
    now_iso = utc_now().isoformat()

    if opportunity_status in (OpportunityStatus.EXPIRED, OpportunityStatus.CANCELLED):
        return LinkVerificationResult(
            application_url=application_url,
            application_link_status="APPLICATION_CLOSED",
            application_link_verified_at=now_iso,
            application_link_verification_method="STATUS_CHECK",
            application_link_error=f"Opportunity marked {opportunity_status.value}.",
        )

    if not is_valid_http_url(application_url):
        return LinkVerificationResult(
            application_url=None,
            application_link_status="VERIFICATION_UNAVAILABLE",
            application_link_verified_at=now_iso,
            application_link_verification_method="SYNTAX_ONLY",
            application_link_error="Application URL is missing or syntactically invalid.",
        )

    assert application_url is not None
    cleaned_url = application_url.strip()

    if is_bare_homepage(cleaned_url):
        return LinkVerificationResult(
            application_url=None,
            application_link_status="HOMEPAGE_REJECTED",
            application_link_verified_at=now_iso,
            application_link_verification_method="SYNTAX_ONLY",
            application_link_error="Bare company homepage rejected as application destination.",
        )

    try:
        validate_public_url(cleaned_url)
    except CollectorError as exc:
        return LinkVerificationResult(
            application_url=cleaned_url,
            application_link_status="VERIFICATION_UNAVAILABLE",
            application_link_verified_at=now_iso,
            application_link_verification_method="SSRF_BLOCKED",
            application_link_error=str(exc)[:200],
        )

    client = http_client or SafeHttpClient(
        user_agent="CAREEROS-LinkVerifier/1.0 (read-only link health check)",
        timeout_seconds=timeout_seconds,
        max_retries=1,
        backoff_base_seconds=0.5,
        request_delay_seconds=0.5,
        respect_robots_txt=check_robots_txt,
    )

    try:
        resp = await client.get(
            cleaned_url,
            accept="text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.5",
            check_robots_txt=check_robots_txt,
            delay_seconds=0.5,
        )
        # Re-check final redirect target isn't a bare homepage
        if is_bare_homepage(resp.url):
            return LinkVerificationResult(
                application_url=cleaned_url,
                application_link_status="HOMEPAGE_REJECTED",
                application_link_verified_at=now_iso,
                application_link_verification_method="HTTP_GET_CONTENT_CHECK",
                application_link_error=f"URL redirected to bare homepage: {resp.url}",
                http_status=resp.status_code,
                final_url=resp.url,
            )

        status_label, err = classify_response_body(
            http_status=resp.status_code,
            body_text=resp.text,
            title=title,
            organization=organization,
            application_deadline_at=application_deadline_at,
            opportunity_status=opportunity_status,
        )
        return LinkVerificationResult(
            application_url=cleaned_url,
            application_link_status=status_label,
            application_link_verified_at=now_iso,
            application_link_verification_method="HTTP_GET_CONTENT_CHECK",
            application_link_error=err,
            http_status=resp.status_code,
            final_url=resp.url,
        )
    except RobotsDisallowedError as exc:
        return LinkVerificationResult(
            application_url=cleaned_url,
            application_link_status="VERIFICATION_UNAVAILABLE",
            application_link_verified_at=now_iso,
            application_link_verification_method="ROBOTS_SKIPPED",
            application_link_error=exc.message[:200],
        )
    except (AccessRestrictedError, RateLimitExceededError) as exc:
        return LinkVerificationResult(
            application_url=cleaned_url,
            application_link_status="VERIFICATION_UNAVAILABLE",
            application_link_verified_at=now_iso,
            application_link_verification_method="HTTP_GET_CONTENT_CHECK",
            application_link_error=f"HTTP {exc.http_status}: {exc.message[:180]}",
            http_status=exc.http_status,
        )
    except CollectorError as exc:
        if "Blocked " in exc.message:
            return LinkVerificationResult(
                application_url=cleaned_url,
                application_link_status="VERIFICATION_UNAVAILABLE",
                application_link_verified_at=now_iso,
                application_link_verification_method="SSRF_BLOCKED",
                application_link_error=exc.message[:200],
            )
        if exc.http_status in (404, 410):
            return LinkVerificationResult(
                application_url=cleaned_url,
                application_link_status="APPLICATION_CLOSED",
                application_link_verified_at=now_iso,
                application_link_verification_method="HTTP_GET_CONTENT_CHECK",
                application_link_error=f"HTTP {exc.http_status}: posting removed or expired.",
                http_status=exc.http_status,
            )
        return LinkVerificationResult(
            application_url=cleaned_url,
            application_link_status="VERIFICATION_UNAVAILABLE",
            application_link_verified_at=now_iso,
            application_link_verification_method="HTTP_GET_CONTENT_CHECK",
            application_link_error=exc.message[:200],
            http_status=exc.http_status,
        )
