"""Portal-specific government notice parsers."""

from app.collectors.government.parsers.banking import SbiCareersParser
from app.collectors.government.parsers.base import GovernmentPortalParser
from app.collectors.government.parsers.ibps import IbpsNoticeParser
from app.collectors.government.parsers.rrb_chennai import RrbChennaiNoticeParser
from app.collectors.government.parsers.ssc import SscNoticeParser
from app.collectors.government.parsers.tnpsc import TnpscExamDashboardParser, TnpscNoticeParser
from app.collectors.government.parsers.upsc import UpscActiveExamsParser, UpscRssFeedParser

PARSER_REGISTRY: dict[str, GovernmentPortalParser] = {
    "tnpsc": TnpscNoticeParser(),
    "tnpsc_exam_dashboard": TnpscExamDashboardParser(),
    "upsc_active_exams": UpscActiveExamsParser(),
    "upsc_rss_feed": UpscRssFeedParser(),
    "sbi_careers": SbiCareersParser(),
    "ssc": SscNoticeParser(),
    "ibps": IbpsNoticeParser(),
    "rrb_chennai": RrbChennaiNoticeParser(),
}

__all__ = [
    "GovernmentPortalParser",
    "IbpsNoticeParser",
    "PARSER_REGISTRY",
    "RrbChennaiNoticeParser",
    "SbiCareersParser",
    "SscNoticeParser",
    "TnpscExamDashboardParser",
    "TnpscNoticeParser",
    "UpscActiveExamsParser",
    "UpscRssFeedParser",
]

