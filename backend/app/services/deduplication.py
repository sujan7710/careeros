"""Conservative cross-source opportunity deduplication helpers.

Design guarantees:
- Same-source distinct external_ids are NEVER merged.
- Different employers, different cities, or different seniority levels are NEVER merged.
- When two different sources report the exact same vacancy (matching normalized employer,
  normalized title, and normalized city/remote key), both source references are preserved
  under `metadata_json["source_references"]`.
- Verified direct employer (`COMPANY_CAREERS`) application URLs are preferred over
  third-party `JOB_PORTAL` URLs as the canonical `source_url`.
"""

import re
from typing import Any

from app.collectors.base import compute_content_hash
from app.models.enums import SourceType

_CORP_SUFFIX_RE = re.compile(
    r"\b(inc|incorporated|llc|ltd|limited|pvt|private|corp|corporation|co|gmbh|ag|sa|bv|india|technologies|technology|group)\b\.?",
    re.IGNORECASE,
)
_TITLE_NOISE_RE = re.compile(r"\((?:remote|hybrid|onsite|on-site|full[\s-]?time|wfh)\)", re.IGNORECASE)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_CITY_ALIASES: dict[str, str] = {
    "bangalore": "bengaluru",
    "bengaluru": "bengaluru",
    "gurgaon": "gurugram",
    "gurugram": "gurugram",
    "new delhi": "delhi",
    "delhi": "delhi",
    "trivandrum": "thiruvananthapuram",
    "thiruvananthapuram": "thiruvananthapuram",
    "chennai": "chennai",
    "hyderabad": "hyderabad",
    "pune": "pune",
    "mumbai": "mumbai",
    "noida": "noida",
    "kolkata": "kolkata",
    "coimbatore": "coimbatore",
    "kochi": "kochi",
    "ahmedabad": "ahmedabad",
}

DIRECT_EMPLOYER_SOURCE_TYPES = frozenset(
    {SourceType.COMPANY_CAREERS, SourceType.PRIVATE_JOB_BOARD}
)


def normalize_employer(name: str | None) -> str:
    if not name:
        return ""
    stripped = _CORP_SUFFIX_RE.sub(" ", name.lower())
    return _NON_ALNUM_RE.sub(" ", stripped).strip()


def normalize_title(title: str | None) -> str:
    """Normalize punctuation & boilerplate while strictly preserving seniority/level tokens."""
    if not title:
        return ""
    cleaned = _TITLE_NOISE_RE.sub(" ", title.lower())
    return _NON_ALNUM_RE.sub(" ", cleaned).strip()


def normalize_location_key(location_text: str | None, work_mode: str = "UNKNOWN") -> str:
    """Return a city-level or remote key; never collapse two distinct cities together."""
    loc = (location_text or "").lower()
    for alias, canonical in _CITY_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", loc):
            return canonical
    if work_mode.upper() == "REMOTE" or "remote" in loc or "anywhere" in loc:
        return "remote"
    return _NON_ALNUM_RE.sub(" ", loc).strip()[:40] or "unknown"


def compute_dedup_fingerprint(
    *,
    organization: str,
    title: str,
    location_text: str | None,
    work_mode: str = "UNKNOWN",
) -> str | None:
    """Return stable SHA-256 fingerprint for cross-source matching, or None if insufficient."""
    emp = normalize_employer(organization)
    t = normalize_title(title)
    loc = normalize_location_key(location_text, work_mode)
    if not emp or not t or loc == "unknown":
        return None
    canonical = f"{emp}|{t}|{loc}"
    return compute_content_hash(canonical)[:32]


def extract_requisition_id(metadata: dict[str, Any] | None) -> str | None:
    """Return normalized employer requisition / reference number if explicitly provided."""
    if not metadata:
        return None
    for key in ("ref_number", "requisition_id", "job_req_id"):
        val = metadata.get(key)
        if isinstance(val, (str, int)) and str(val).strip():
            return str(val).strip().upper()
    return None


def are_distinct_requisitions(
    existing_meta: dict[str, Any] | None,
    incoming_meta: dict[str, Any] | None,
) -> bool:
    """Return True when both records carry explicit, DIFFERENT requisition/ref IDs."""
    a = extract_requisition_id(existing_meta)
    b = extract_requisition_id(incoming_meta)
    return bool(a and b and a != b)


def build_source_reference(
    *,
    source_id: str,
    source_name: str,
    source_type: str,
    external_id: str,
    source_url: str,
    is_direct_employer: bool,
    seen_at_iso: str,
    preserve_canonical_url: bool = False,
) -> dict[str, Any]:
    return {
        "source_id": source_id,
        "source_name": source_name,
        "source_type": source_type,
        "external_id": external_id,
        "source_url": source_url,
        "is_direct_employer": is_direct_employer,
        "preserve_canonical_url": preserve_canonical_url,
        "seen_at": seen_at_iso,
    }


def merge_source_reference(
    existing_refs: list[dict[str, Any]] | None,
    new_ref: dict[str, Any],
) -> list[dict[str, Any]]:
    refs = list(existing_refs or [])
    for idx, ref in enumerate(refs):
        if (
            ref.get("source_id") == new_ref["source_id"]
            and ref.get("external_id") == new_ref["external_id"]
        ):
            refs[idx] = new_ref
            return refs
    refs.append(new_ref)
    return refs

