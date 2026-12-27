"""Tests for PDF text extraction, OCR_REQUIRED detection, and government portal collector."""

import io
import httpx
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.collectors.base import InvalidPayloadError
from app.collectors.government.portal_monitor import OfficialGovernmentPortalCollector
from app.collectors.http_client import SafeHttpClient
from app.collectors.private_jobs.greenhouse import GreenhouseCollector, parse_greenhouse_job
from app.collectors.private_jobs.lever import LeverCollector, parse_lever_posting
from app.models.enums import DocumentExtractionStatus, OpportunityCategory, PayStatus, WorkMode
from app.services.pdf_extractor import extract_pdf_text


def _build_pdf_with_text(text: str) -> bytes:
    """Create a minimal valid single-page PDF containing extractable text."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=200)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )
    stream = DecodedStreamObject()
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream.set_data(f"BT /F1 12 Tf 50 100 Td ({escaped}) Tj ET".encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _build_blank_pdf() -> bytes:
    """Create a valid PDF with no embedded text (simulating a scanned PDF)."""
    writer = PdfWriter()
    writer.add_blank_page(width=400, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_pdf_text_extraction_success() -> None:
    pdf_bytes = _build_pdf_with_text("TNPSC Recruitment Notification 2026")
    result = extract_pdf_text(pdf_bytes)
    assert result.status == DocumentExtractionStatus.EXTRACTED
    assert result.extracted_text is not None
    assert "TNPSC Recruitment Notification 2026" in result.extracted_text
    assert result.page_count == 1


def test_empty_pdf_marked_ocr_required() -> None:
    pdf_bytes = _build_blank_pdf()
    result = extract_pdf_text(pdf_bytes)
    assert result.status == DocumentExtractionStatus.OCR_REQUIRED
    assert result.extracted_text is None
    assert result.page_count == 1


def test_private_parsers_handle_missing_optional_fields() -> None:
    gh = parse_greenhouse_job(
        {"id": 101, "title": "Engineer", "absolute_url": "https://boards.greenhouse.io/x/jobs/101"},
        organization="XCorp",
        board_token="x",
    )
    assert gh.department is None
    assert gh.location_text is None
    assert gh.work_mode == WorkMode.UNKNOWN
    assert gh.pay_status == PayStatus.PAY_NOT_DISCLOSED
    assert gh.compensation_min_annual is None

    lv = parse_lever_posting(
        {"id": "lv1", "text": "Analyst", "applyUrl": "https://jobs.lever.co/x/lv1/apply"},
        organization="XCorp",
        company_slug="x",
    )
    assert lv.department is None
    assert lv.location_text is None
    assert lv.work_mode == WorkMode.UNKNOWN
    assert lv.pay_status == PayStatus.PAY_NOT_DISCLOSED
    assert lv.published_at is None


@pytest.mark.asyncio
async def test_invalid_provider_responses_raise() -> None:
    async def noop(_s: float) -> None:
        return None

    bad_gh_client = SafeHttpClient(
        user_agent="Test/1.0",
        respect_robots_txt=False,
        request_delay_seconds=0,
        sleep_fn=noop,
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, text='{"not_jobs": []}')),
    )
    with pytest.raises(InvalidPayloadError):
        await GreenhouseCollector(user_agent="Test/1.0", http_client=bad_gh_client).collect(
            {"board_token": "acme"}
        )

    bad_lv_client = SafeHttpClient(
        user_agent="Test/1.0",
        respect_robots_txt=False,
        request_delay_seconds=0,
        sleep_fn=noop,
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, text='{"error": "object"}')),
    )
    with pytest.raises(InvalidPayloadError):
        await LeverCollector(user_agent="Test/1.0", http_client=bad_lv_client).collect(
            {"company_slug": "acme"}
        )


@pytest.mark.asyncio
async def test_government_portal_collector_discovers_and_extracts_pdf() -> None:
    pdf_bytes = _build_pdf_with_text("Official Recruitment Notice 2026")
    html = """
    <html><body>
      <a href="/notices/recruitment-2026.pdf">Combined Examination Recruitment Notification 2026</a>
      <a href="/about-us">About Us</a>
    </body></html>
    """

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if request.url.path == "/notices/recruitment-2026.pdf":
            return httpx.Response(
                200,
                content=pdf_bytes,
                headers={"content-type": "application/pdf"},
            )
        return httpx.Response(200, text=html, headers={"content-type": "text/html"})

    async def noop(_s: float) -> None:
        return None

    client = SafeHttpClient(
        user_agent="CAREEROS-Test/1.0",
        request_delay_seconds=0,
        sleep_fn=noop,
        transport=httpx.MockTransport(handler),
    )
    collector = OfficialGovernmentPortalCollector(
        user_agent="CAREEROS-Test/1.0",
        http_client=client,
        request_delay_seconds=0,
    )
    res = await collector.collect(
        {
            "base_url": "https://portal.example.gov.in/",
            "organization": "Example Commission",
            "category": OpportunityCategory.UPSC.value,
        }
    )

    assert len(res.opportunities) == 1
    assert res.opportunities[0].pay_status == PayStatus.PAY_NOT_DISCLOSED
    # 1 listing page artifact + 1 PDF notice artifact
    assert len(res.artifacts) == 2
    pdf_art = [a for a in res.artifacts if "pdf" in a.content_type][0]
    assert pdf_art.extraction_status == DocumentExtractionStatus.EXTRACTED
    assert "Official Recruitment Notice 2026" in (pdf_art.extracted_text or "")

