"""Application destination resolution, homepage rejection, and honest UI button labels.

Rules enforced:
- Prefer the individual official application URL when valid.
- Preserve attribution-bound canonical portal URLs (`preserve_canonical_url=True`).
- Never invent URLs and never substitute a bare company homepage as an application URL.
- For government notices, link directly to the application form when available, otherwise
  the official notification PDF/page.
- Closed/expired opportunities never render an active 'Apply' button.
"""

from typing import Any
from urllib.parse import urlparse

from app.models.enums import OpportunityStatus, OpportunityType, PipelineType

_PORTAL_HOSTS = (
    "jobicy.com",
    "himalayas.app",
    "arbeitnow.com",
    "remoteok.com",
    "remotive.com",
    "linkedin.com",
    "naukri.com",
    "indeed.",
    "foundit.in",
    "freshersworld.com",
    "wellfound.com",
    "cutshort.io",
    "apna.co",
    "internshala.com",
    "unstop.com",
    "joinsuperset.com",
)


def is_valid_http_url(url: str | None) -> bool:
    if not url or not isinstance(url, str):
        return False
    cleaned = url.strip()
    if len(cleaned) < 10:
        return False
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    if "." not in parsed.netloc:
        return False
    return True


def is_bare_homepage(url: str | None) -> bool:
    """Return True when a URL points only at a domain root with no path or query."""
    if not is_valid_http_url(url):
        return False
    assert url is not None
    parsed = urlparse(url.strip())
    path = (parsed.path or "").strip("/")
    return not path and not parsed.query and not parsed.fragment


def is_portal_host(url: str | None) -> bool:
    if not is_valid_http_url(url):
        return False
    assert url is not None
    host = (urlparse(url).hostname or "").lower()
    return any(tok in host for tok in _PORTAL_HOSTS)


def build_application_link_metadata(
    *,
    pipeline: PipelineType | str,
    opportunity_type: OpportunityType | str,
    status: OpportunityStatus | str,
    source_url: str | None,
    metadata: dict[str, Any] | None = None,
    verified_at_iso: str | None = None,
) -> dict[str, Any]:
    """Derive safe, transparent application-link fields and exact button label."""
    meta = dict(metadata or {})
    pipe_val = pipeline.value if isinstance(pipeline, PipelineType) else str(pipeline)
    type_val = (
        opportunity_type.value
        if isinstance(opportunity_type, OpportunityType)
        else str(opportunity_type)
    )
    status_val = status.value if isinstance(status, OpportunityStatus) else str(status)

    preserve_canonical = bool(meta.get("preserve_canonical_url", False))
    is_direct_employer = bool(meta.get("is_direct_employer", False))

    raw_source = source_url.strip() if isinstance(source_url, str) and source_url.strip() else None
    raw_app = (
        str(meta.get("application_url")).strip()
        if isinstance(meta.get("application_url"), str) and str(meta.get("application_url")).strip()
        else None
    )
    raw_employer = (
        str(meta.get("employer_career_url")).strip()
        if isinstance(meta.get("employer_career_url"), str)
        and str(meta.get("employer_career_url")).strip()
        else None
    )

    canonical_source_url = raw_source if is_valid_http_url(raw_source) else None
    source_listing_url = canonical_source_url
    employer_career_url = raw_employer if (is_valid_http_url(raw_employer) and not is_bare_homepage(raw_employer)) else None

    if is_direct_employer and canonical_source_url and not is_bare_homepage(canonical_source_url):
        employer_career_url = employer_career_url or canonical_source_url

    # Select candidate application_url without violating attribution rules or using homepages
    candidate_app: str | None = None
    rejected_homepage = False
    if preserve_canonical and canonical_source_url and not is_bare_homepage(canonical_source_url):
        candidate_app = canonical_source_url
    else:
        for opt in (raw_app, canonical_source_url):
            if not is_valid_http_url(opt):
                continue
            if is_bare_homepage(opt):
                rejected_homepage = True
                continue
            candidate_app = opt.strip() if opt else None
            break

    if status_val in ("EXPIRED", "CANCELLED"):
        return {
            "application_url": candidate_app,
            "canonical_source_url": canonical_source_url,
            "source_listing_url": source_listing_url,
            "employer_career_url": employer_career_url,
            "application_method": "CLOSED",
            "application_link_status": "CLOSED",
            "application_button_label": "Application Closed",
            "last_link_verified_at": meta.get("last_link_verified_at") or verified_at_iso,
        }

    if not candidate_app:
        return {
            "application_url": None,
            "canonical_source_url": canonical_source_url,
            "source_listing_url": source_listing_url,
            "employer_career_url": employer_career_url,
            "application_method": "UNAVAILABLE",
            "application_link_status": "HOMEPAGE_REJECTED" if rejected_homepage else "UNAVAILABLE",
            "application_button_label": "Application Link Unavailable",
            "last_link_verified_at": meta.get("last_link_verified_at"),
        }

    is_internship = type_val == "INTERNSHIP" or bool(meta.get("is_internship"))
    if pipe_val == "GOVERNMENT":
        if raw_app and is_valid_http_url(raw_app) and not is_bare_homepage(raw_app) and raw_app != canonical_source_url:
            method = "OFFICIAL_PORTAL_FORM"
            label = "Apply Through Official Notification"
        else:
            method = "OFFICIAL_NOTIFICATION"
            label = "Apply Through Official Notification"
    elif is_internship:
        method = "INTERNSHIP_PAGE"
        label = "View Internship"
    elif preserve_canonical or (not is_direct_employer and is_portal_host(candidate_app)):
        method = "JOB_PORTAL"
        label = "Apply on Job Portal"
    elif is_direct_employer and not is_portal_host(candidate_app):
        method = "COMPANY_WEBSITE"
        label = "Apply on Company Website"
    else:
        method = "SOURCE_LISTING"
        label = "View Source Listing"

    return {
        "application_url": candidate_app,
        "canonical_source_url": canonical_source_url,
        "source_listing_url": source_listing_url,
        "employer_career_url": employer_career_url,
        "application_method": method,
        "application_link_status": meta.get("application_link_status")
        if meta.get("application_link_status")
        in (
            "HTTP_REACHABLE",
            "DESTINATION_VERIFIED",
            "APPLICATION_OPEN",
            "APPLICATION_CLOSED",
            "VERIFICATION_UNAVAILABLE",
            "HOMEPAGE_REJECTED",
        )
        else "SYNTACTICALLY_VALID",
        "application_button_label": label,
        "application_link_verified_at": meta.get("application_link_verified_at"),
        "application_link_verification_method": meta.get("application_link_verification_method")
        or "SYNTAX_ONLY",
        "application_link_error": meta.get("application_link_error"),
        "last_link_verified_at": meta.get("last_link_verified_at") or meta.get("application_link_verified_at"),
    }

