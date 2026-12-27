"""Deterministic fixture tests for all 5 government portal parsers, date formats, and PDF page evidence."""

import io
from datetime import date

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.collectors.government.parsers import (
    IbpsNoticeParser,
    RrbChennaiNoticeParser,
    SscNoticeParser,
    TnpscNoticeParser,
    UpscActiveExamsParser,
    UpscRssFeedParser,
)
from app.collectors.government.parsers.common import (
    detect_relationship_type,
    extract_fields_from_pdf_pages,
    parse_indian_date,
)
from app.models.enums import (
    DocumentExtractionStatus,
    FieldVerificationStatus,
    NotificationRelationshipType,
    OpportunityCategory,
)
from app.services.pdf_extractor import extract_pdf_pages


def _build_multipage_pdf(page_texts: list[str | None]) -> bytes:
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font)

    for text in page_texts:
        page = writer.add_blank_page(width=600, height=400)
        if text:
            page[NameObject("/Resources")] = DictionaryObject(
                {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
            )
            stream = DecodedStreamObject()
            safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            lines = safe.split("\n")
            ops = ["BT /F1 11 Tf 40 350 Td 14 TL"]
            for line in lines:
                ops.append(f"({line}) Tj T*")
            ops.append("ET")
            stream.set_data("\n".join(ops).encode("latin-1"))
            page[NameObject("/Contents")] = writer._add_object(stream)

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_parse_indian_date_formats() -> None:
    assert parse_indian_date("15 February 2027") == date(2027, 2, 15)
    assert parse_indian_date("27 Feb 2027") == date(2027, 2, 27)
    assert parse_indian_date("5 Jan 2027, 06:00 PM") == date(2027, 1, 5)
    assert parse_indian_date("25/11/2024") == date(2024, 11, 25)
    assert parse_indian_date("08-02-2025 (FN)") == date(2025, 2, 8)
    assert parse_indian_date("2027-03-31") == date(2027, 3, 31)
    assert parse_indian_date("—") is None
    assert parse_indian_date("To be notified") is None


def test_upsc_active_exams_and_rss_extraction() -> None:
    html = """
    <table>
      <tr><th>Examination Name</th><th>Notice No.</th><th>Date of Commencement</th><th>Last date</th></tr>
      <tr>
        <td><a href="/active-examinations/cds-i-2027/">Combined Defence Services Examination (I), 2027</a></td>
        <td>04/2027</td>
        <td>11 Apr 2027</td>
        <td>24 Dec 2026, 06:00 PM</td>
      </tr>
      <tr>
        <td><a href="/active-examinations/cbi-dsp/">CBI (DSP) LDCE, 2027</a></td>
        <td>—</td>
        <td>27 Feb 2027</td>
        <td>5 Jan 2027, 06:00 PM</td>
      </tr>
    </table>
    """
    notices = UpscActiveExamsParser().parse_listing(html)
    assert len(notices) == 2
    assert notices[0].advertisement_number == "04/2027"
    assert notices[0].examination_date == date(2027, 4, 11)
    assert notices[0].application_closing_date == date(2026, 12, 24)
    assert notices[0].job_category == OpportunityCategory.UPSC
    assert notices[0].pay_level is None
    assert notices[1].advertisement_number is None

    rss = """<?xml version="1.0" encoding="utf-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>UPSC</title>
        <link>https://www.upsc.gov.in/uploads/2026/12/AdvtNo-16-2026.pdf</link>
        <guid>AdvtNo-16-2026</guid>
        <description>Advertisement No. 16/2026 Recruitment Notice</description>
        <pubDate>Sat, 26 Dec 2026 07:14:46 +0000</pubDate>
      </item>
    </channel></rss>"""
    rss_notices = UpscRssFeedParser().parse_listing(rss)
    assert len(rss_notices) == 1
    assert rss_notices[0].publication_date == date(2026, 12, 26)
    assert rss_notices[0].official_notification_link.endswith("AdvtNo-16-2026.pdf")


def test_tnpsc_parser_extracts_dates_pdf_apply_and_addendum() -> None:
    html = """
    <table>
      <tr>
        <td>2</td>
        <td>16/2024</td>
        <td>
          COMBINED CIVIL SERVICES EXAMINATION (GROUP VA SERVICES)
          <a href="../Document/english/GroupVA.pdf">Download</a>
          <a href="https://apply.tnpscexams.in/otr">APPLY ONLINE</a>
          <a href="../Document/English/Addendum_16A.pdf">Addendum</a>
        </td>
        <td>17/10/2024</td>
        <td>15/11/2024</td>
        <td>04/01/2025 FN &amp; AN</td>
      </tr>
    </table>
    """
    notices = TnpscNoticeParser().parse_listing(html)
    assert len(notices) == 1
    n = notices[0]
    assert n.advertisement_number == "16/2024"
    assert n.application_opening_date == date(2024, 10, 17)
    assert n.application_closing_date == date(2024, 11, 15)
    assert n.examination_date == date(2025, 1, 4)
    assert n.official_notification_link.endswith("GroupVA.pdf")
    assert n.official_application_link == "https://apply.tnpscexams.in/otr"
    assert n.is_corrigendum is True
    assert len(n.corrigendum_references) == 1
    assert "Addendum_16A.pdf" in n.corrigendum_references[0]["url"]


def test_ssc_ibps_and_rrb_fixture_parsers() -> None:
    ssc_html = '<ul><li><a href="/notices/cgl-corrigendum.pdf">Corrigendum to CGL Examination 2026</a> 20/12/2026</li></ul>'
    ssc_res = SscNoticeParser().parse_listing(ssc_html)
    assert len(ssc_res) == 1
    assert ssc_res[0].relationship_type == NotificationRelationshipType.CORRIGENDUM
    assert ssc_res[0].publication_date == date(2026, 12, 20)

    ibps_html = '<div><a href="/crp-po-2026.pdf">CRP PO/MT-XVI Recruitment Notification</a> 01 Aug 2026</div>'
    ibps_res = IbpsNoticeParser().parse_listing(ibps_html)
    assert len(ibps_res) == 1
    assert ibps_res[0].job_category == OpportunityCategory.BANKING
    assert ibps_res[0].publication_date == date(2026, 8, 1)

    rrb_html = '<ul><li>CEN 01/2026 <a href="/notices/cen01.pdf">Assistant Loco Pilot Recruitment Notice</a> 15/01/2026</li></ul>'
    rrb_res = RrbChennaiNoticeParser().parse_listing(rrb_html)
    assert len(rrb_res) == 1
    assert rrb_res[0].advertisement_number == "CEN 01/2026"
    assert rrb_res[0].job_category == OpportunityCategory.RAILWAYS


def test_multipage_pdf_page_level_evidence_and_blank_page_detection() -> None:
    pdf_bytes = _build_multipage_pdf(
        [
            "Advertisement No: 09/2026\nTotal Vacancies: 145",
            None,  # Blank / image-only page
            "Last date for online application is 15 February 2027.\n"
            "Last date for online fee payment is 17 February 2027.\n"
            "Age limit as on 01/01/2027: 21 to 30 years.\n"
            "Pay Level 10\nBasic Pay: Rs. 56,100",
        ]
    )
    res = extract_pdf_pages(pdf_bytes)
    assert res.status == DocumentExtractionStatus.EXTRACTED
    assert res.page_count == 3
    assert res.blank_page_numbers == [2]

    fields, evidence = extract_fields_from_pdf_pages(
        res.pages, source_url="https://example.gov.in/advt-09-2026.pdf"
    )
    assert fields["advertisement_number"] == "09/2026"
    assert fields["vacancy_count"] == 145
    assert fields["application_closing_date"] == date(2027, 2, 15)
    assert fields["fee_payment_deadline"] == date(2027, 2, 17)
    assert fields["age_cutoff_date"] == date(2027, 1, 1)
    assert fields["min_age"] == 21 and fields["max_age"] == 30
    assert fields["pay_level"] == "Pay Level 10"
    assert str(fields["basic_pay"]) == "56100"
    assert fields["currency"] == "INR"

    ev_by_field = {ev.field: ev for ev in evidence}
    assert ev_by_field["vacancy_count"].page_number == 1
    assert ev_by_field["application_closing_date"].page_number == 3
    assert ev_by_field["age_cutoff_date"].page_number == 3
    assert ev_by_field["application_closing_date"].verification_status == FieldVerificationStatus.UNVERIFIED
    # Qualification intentionally absent in PDF -> never fabricated
    assert "qualification_requirements" not in fields


def test_blank_pdf_marked_ocr_required() -> None:
    pdf_bytes = _build_multipage_pdf([None, None])
    res = extract_pdf_pages(pdf_bytes)
    assert res.status == DocumentExtractionStatus.OCR_REQUIRED
    assert res.blank_page_numbers == [1, 2]
    assert res.extracted_text is None


def test_detect_relationship_types() -> None:
    assert detect_relationship_type("Corrigendum - Notice 02/2026") == NotificationRelationshipType.CORRIGENDUM
    assert detect_relationship_type("Extension of last date for online submission") == NotificationRelationshipType.DEADLINE_EXTENSION
    assert detect_relationship_type("Revised Vacancies Notice") == NotificationRelationshipType.VACANCY_MODIFICATION
    assert detect_relationship_type("Recruitment Notice Cancelled") == NotificationRelationshipType.CANCELLATION
    assert detect_relationship_type("Addendum to Advertisement") == NotificationRelationshipType.ADDENDUM

