"""Transparent, deterministic 17-department, specialization, and sector classifiers.

Rules are strictly rule-based and testable — never invent missing qualifications,
salaries, or experience requirements. Ambiguous roles fall back to `Other` / `UNKNOWN`.
"""

from dataclasses import dataclass, field
import re
from typing import Literal

PRIMARY_DEPARTMENTS: tuple[str, ...] = (
    "Computer Science / IT",
    "Data Science / Data Analytics / AI / ML",
    "Electrical Engineering",
    "Electronics / ECE",
    "Semiconductor / VLSI",
    "Mechanical Engineering",
    "Automotive Engineering",
    "Manufacturing / Production",
    "Civil Engineering",
    "Chemical Engineering",
    "Biotechnology / Biomedical",
    "Aerospace Engineering",
    "Finance / Accounting",
    "HR",
    "Management / Operations",
    "Sales / Marketing",
    "Design / Product",
    "Legal / Compliance",
    "Healthcare / Life Sciences",
    "Research / Education",
    "Other",
)

ExperienceLevel = Literal["FRESHER", "JUNIOR", "MID", "SENIOR", "LEAD", "UNKNOWN"]
ExperienceCategory = Literal[
    "INTERNSHIP",
    "FRESHER_0Y",
    "ENTRY_0_1Y",
    "EARLY_0_2Y",
    "JUNIOR_1_3Y",
    "EXPERIENCED_3PLUS",
    "UNKNOWN",
]
InternshipPayStatus = Literal["PAID", "UNPAID", "UNKNOWN"]
LocationCategory = Literal[
    "INDIA", "INTERNATIONAL_REMOTE", "OTHER_INTERNATIONAL", "UNKNOWN_LOCATION"
]
BankingRoleCategory = Literal["PO", "CLERK", "SO", "ASSISTANT", "GRADE_B", "OFFICER", "OTHER"]
UpscNoticeKind = Literal[
    "DIRECT_RECRUITMENT", "COMPETITIVE_EXAM", "EXAM_SCHEDULE", "RESULT_OR_INFO"
]

_INDIA_LOCATION_RE = re.compile(
    r"\b(india|bengaluru|bangalore|chennai|hyderabad|pune|mumbai|navi mumbai|thane|nashik|nagpur|"
    r"gurugram|gurgaon|noida|greater noida|new delhi|delhi|ncr|faridabad|ghaziabad|kolkata|"
    r"ahmedabad|surat|vadodara|rajkot|gandhinagar|gujarat|kochi|cochin|coimbatore|madurai|"
    r"tiruchirappalli|trichy|salem|vellore|erode|hosur|jaipur|udaipur|indore|bhopal|chandigarh|"
    r"thiruvananthapuram|trivandrum|visakhapatnam|vizag|vijayawada|mysuru|mysore|mangaluru|"
    r"lucknow|kanpur|patna|bhubaneswar|ranchi|raipur|dehradun|guwahati|mohali|panaji|"
    r"tamil nadu|karnataka|maharashtra|telangana|andhra pradesh|kerala|rajasthan|"
    r"madhya pradesh|uttar pradesh|west bengal|odisha|bihar|punjab|haryana|assam|goa|"
    r"uttarakhand|jharkhand|chhattisgarh|himachal pradesh)\b",
    re.IGNORECASE,
)
_REMOTE_RE = re.compile(r"\b(remote|anywhere|distributed|work from home|wfh)\b", re.IGNORECASE)

_SPECIALIZATION_RULES: tuple[tuple[re.Pattern[str], str, str], ...] = (
    # --- Semiconductor / VLSI (checked before Electronics & generic SWE) ---
    (re.compile(r"\b(rtl\s+design|rtl\s+engineer|physical\s+design|design\s+verification|uvm\s+verification|dft\s+engineer|asic|fpga|vlsi|silicon\s+engineer|soc\s+design|semiconductor\s+test(?:ing)?|wafer|foundry|lithography|analog\s+ic)\b", re.I),
     "Semiconductor / VLSI", "VLSI / Semiconductor Engineer"),

    # --- Data Science / Data Analytics / AI / ML ---
    (re.compile(r"\b(mlops)\b", re.I),
     "Data Science / Data Analytics / AI / ML", "MLOps Engineer"),
    (re.compile(r"\b(machine\s+learning|ml\s+engineer|deep\s+learning|nlp\s+engineer|computer\s+vision)\b", re.I),
     "Data Science / Data Analytics / AI / ML", "Machine Learning Engineer"),
    (re.compile(r"\b(ai\s+engineer|applied\s+ai|genai|generative\s+ai|llm\s+engineer|ai\s+research)\b", re.I),
     "Data Science / Data Analytics / AI / ML", "AI Engineer"),
    (re.compile(r"\b(data\s+scientist|applied\s+scientist|decision\s+scientist|research\s+scientist)\b", re.I),
     "Data Science / Data Analytics / AI / ML", "Data Scientist"),
    (re.compile(r"\b(data\s+engineer|analytics\s+engineer|etl\s+developer|big\s+data\s+engineer)\b", re.I),
     "Data Science / Data Analytics / AI / ML", "Data Engineer"),
    (re.compile(r"\b(bi\s+developer|bi\s+engineer|business\s+intelligence\s+developer)\b", re.I),
     "Data Science / Data Analytics / AI / ML", "BI Developer"),
    (re.compile(r"\b(data\s+analyst|business\s+analyst|bi\s+analyst|quantitative\s+analyst|product\s+analyst)\b", re.I),
     "Data Science / Data Analytics / AI / ML", "Data Analyst"),

    # --- Automotive Engineering ---
    (re.compile(r"\b(ev\s+engineer|electric\s+vehicle|battery\s+(?:systems?|management|engineer)|bms\s+engineer|powertrain|chassis\s+engineer|vehicle\s+dynamics|vehicle\s+test(?:ing)?|adas\s+engineer|automotive\s+(?:design|electronics|engineer)|autosar)\b", re.I),
     "Automotive Engineering", "Automotive / EV Engineer"),

    # --- Manufacturing / Production ---
    (re.compile(r"\b(manufacturing\s+engineer|production\s+engineer|production\s+manager|industrial\s+engineer|process\s+engineer|plant\s+(?:engineer|manager)|quality\s+(?:engineer|control|assurance\s+engineer)|lean\s+manufacturing|tooling\s+engineer|maintenance\s+engineer)\b", re.I),
     "Manufacturing / Production", "Manufacturing / Production Engineer"),

    # --- Electronics / ECE ---
    (re.compile(r"\b(embedded|firmware|microcontroller|rtos|pcb\s+design|hardware\s+engineer|electronics?\s+engineer|rf\s+engineer|telecom|signal\s+processing|iot\s+engineer)\b", re.I),
     "Electronics / ECE", "Embedded / Electronics Engineer"),

    # --- Electrical Engineering ---
    (re.compile(r"\b(electrical\s+design|electrical\s+engineer|electrical\s+maintenance|power\s+systems?|high\s+voltage|switchgear|substation|plc\s+engineer|scada|power\s+electronics|grid\s+engineer|control\s+systems?\s+engineer|controls?\s+engineer|instrumentation\s+engineer)\b", re.I),
     "Electrical Engineering", "Electrical / Power & Controls Engineer"),

    # --- Mechanical Engineering ---
    (re.compile(r"\b(mechanical\s+(?:design|engineer)|cad\s*/?\s*cam|cad\s+engineer|thermal\s+engineer|hvac|robotics\s+mechanical|mechatronics|piping\s+engineer|cfd\s+engineer|fea\s+engineer)\b", re.I),
     "Mechanical Engineering", "Mechanical / Design Engineer"),

    # --- Civil Engineering ---
    (re.compile(r"\b(civil\s+engineer|structural\s+engineer|geotechnical|construction\s+(?:engineer|manager)|site\s+engineer|quantity\s+surveyor|highway\s+engineer|transportation\s+engineer|urban\s+planner|building\s+architect|architectural\s+engineer)\b", re.I),
     "Civil Engineering", "Civil / Structural Engineer"),

    # --- Computer Science / IT ---
    (re.compile(r"\b(python\s+developer|python\s+engineer|django|fastapi|flask\s+developer)\b", re.I),
     "Computer Science / IT", "Python Developer"),
    (re.compile(r"\b(java\s+developer|java\s+engineer|spring\s+boot)\b", re.I),
     "Computer Science / IT", "Java Developer"),
    (re.compile(r"\b(frontend|front-end|ui\s+engineer|react\s+developer|angular\s+developer|vue\s+developer)\b", re.I),
     "Computer Science / IT", "Frontend Developer"),
    (re.compile(r"\b(full[\s-]?stack)\b", re.I),
     "Computer Science / IT", "Full Stack Developer"),
    (re.compile(r"\b(back[\s-]?end|server[\s-]?side|api\s+engineer|distributed\s+systems)\b", re.I),
     "Computer Science / IT", "Backend Developer"),
    (re.compile(r"\b(android|ios|mobile\s+engineer|mobile\s+developer|flutter|react\s+native)\b", re.I),
     "Computer Science / IT", "Mobile Developer"),
    (re.compile(r"\b(devops|site\s+reliability|\bsre\b|platform\s+engineer|infrastructure\s+engineer|cloud\s+engineer|kubernetes)\b", re.I),
     "Computer Science / IT", "DevOps / Cloud Engineer"),
    (re.compile(r"\b(security\s+engineer|cyber[\s-]?security|infosec|appsec|penetration\s+test|soc\s+analyst)\b", re.I),
     "Computer Science / IT", "Cybersecurity Engineer"),
    (re.compile(r"\b(network\s+engineer|network\s+admin)\b", re.I),
     "Computer Science / IT", "Network Engineer"),
    (re.compile(r"\b(database\s+(?:admin|engineer)|\bdba\b)\b", re.I),
     "Computer Science / IT", "Database Engineer"),
    (re.compile(r"\b(qa\s+engineer|sdet|test\s+engineer|automation\s+test)\b", re.I),
     "Computer Science / IT", "QA / Testing Engineer"),
    (re.compile(r"\b(systems?\s+admin|it\s+support|help\s?desk|solutions?\s+architect|solutions?\s+engineer|sap\s+.*consultant|erp\s+consultant)\b", re.I),
     "Computer Science / IT", "IT Systems / Solutions Engineer"),
    (re.compile(r"\b(software\s+engineer|software\s+developer|\bswe\b|\bsde\b|programmer|application\s+developer|developer)\b", re.I),
     "Computer Science / IT", "Software Engineer"),

    # --- Design / Product ---
    (re.compile(r"\b(product\s+manager|group\s+product\s+manager|\bapm\b|associate\s+product\s+manager)\b", re.I),
     "Design / Product", "Product Management"),
    (re.compile(r"\b(product\s+designer|ux\s+designer|ui\s*/?\s*ux|ux\s+research|graphic\s+designer|visual\s+designer|brand\s+designer|interaction\s+designer)\b", re.I),
     "Design / Product", "UX / Product Design"),

    # --- Finance / Accounting ---
    (re.compile(r"\b(chartered\s+accountant|accountant|accounting|audit(?:or)?|tax\s+manager|bookkeep|accounts?\s+payable|accounts?\s+receivable|payroll|treasury|controller)\b", re.I),
     "Finance / Accounting", "Accounting / Audit"),
    (re.compile(r"\b(finance|financial\s+analyst|fp&a|investment|billing|risk\s+analyst|credit\s+analyst|revenue\s+analyst|underwriter|actuary|banking\s+operations)\b", re.I),
     "Finance / Accounting", "Finance / FP&A"),

    # --- HR ---
    (re.compile(r"\b(recruiter|talent\s+acquisition|sourcing\s+specialist|sourcer|staffing)\b", re.I),
     "HR", "Talent Acquisition / Recruiting"),
    (re.compile(r"\b(human\s+resources|\bhr\b|hrbp|people\s+ops|people\s+operations|people\s+partner|compensation\s+&\s+benefits|employee\s+relations|l&d|learning\s+and\s+development)\b", re.I),
     "HR", "HR Operations / People"),

    # --- Legal / Compliance ---
    (re.compile(r"\b(legal\s+counsel|corporate\s+counsel|attorney|lawyer|paralegal|compliance\s+(?:officer|manager|analyst)|regulatory\s+affairs|privacy\s+counsel|ethics\s+&\s+compliance)\b", re.I),
     "Legal / Compliance", "Legal / Compliance"),

    # --- Aerospace Engineering ---
    (re.compile(r"\b(aerospace|aeronautical|avionics|flight\s+dynamics|propulsion\s+engineer|satellite\s+systems?)\b", re.I),
     "Aerospace Engineering", "Aerospace / Avionics Engineer"),

    # --- Chemical Engineering ---
    (re.compile(r"\b(chemical\s+engineer|petrochemical|refinery\s+engineer|process\s+safety\s+engineer|polymer\s+engineer)\b", re.I),
     "Chemical Engineering", "Chemical / Process Engineer"),

    # --- Biotechnology / Biomedical ---
    (re.compile(r"\b(biotech(?:nology)?|biomedical|bioinformatics|genetic\s+engineer|molecular\s+biology|bioprocess)\b", re.I),
     "Biotechnology / Biomedical", "Biotechnology / Biomedical Engineer"),

    # --- Research / Education ---
    (re.compile(r"\b(research\s+(?:associate|fellow|assistant|intern)|post[\s-]?doc|faculty|lecturer|assistant\s+professor|academic\s+research)\b", re.I),
     "Research / Education", "Research / Academia"),

    # --- Healthcare / Life Sciences ---
    (re.compile(r"\b(clinical\s+research|microbiolog|chemist|laboratory\s+(?:analyst|technician|manager)|pharma|food\s+safety|medical\s+officer|nurse|physician|healthcare)\b", re.I),
     "Healthcare / Life Sciences", "Life Sciences / Laboratory"),

    # --- Sales / Marketing ---
    (re.compile(r"\b(account\s+executive|sales\s+(?:manager|engineer|representative|director|development)|\bsdr\b|\bbdr\b|business\s+development|partnerships\s+manager|revenue\s+operations|marketing\s+manager|growth\s+marketing|seo\s+specialist|content\s+marketer|brand\s+manager|digital\s+marketing|communications\s+manager)\b", re.I),
     "Sales / Marketing", "Sales / Marketing / GTM"),

    # --- Management / Operations ---
    (re.compile(r"\b(project\s+manager|program\s+manager|\btpm\b|scrum\s+master|delivery\s+manager)\b", re.I),
     "Management / Operations", "Project / Program Management"),
    (re.compile(r"\b(operations|supply\s+chain|logistics|procurement|vendor\s+manager|business\s+operations|chief\s+of\s+staff|general\s+manager|strategy\s+&\s+ops|strategy\s+manager|store\s+manager|warehouse|sourcing\s+manager)\b", re.I),
     "Management / Operations", "Operations / Strategy"),
)

_SOURCE_DEPT_FALLBACKS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(r"\b(data|analytics|ml|ai|machine learning)\b", re.I), "Data Science / Data Analytics / AI / ML", "Data / AI Specialist"),
    (re.compile(r"\b(semiconductor|vlsi|silicon)\b", re.I), "Semiconductor / VLSI", "Semiconductor / VLSI"),
    (re.compile(r"\b(automotive|mobility)\b", re.I), "Automotive Engineering", "Automotive Engineering"),
    (re.compile(r"\b(manufacturing|production|plant)\b", re.I), "Manufacturing / Production", "Manufacturing / Production"),
    (re.compile(r"\b(engineering|technology|it|software|security|infrastructure)\b", re.I), "Computer Science / IT", "Technology / Engineering"),
    (re.compile(r"\b(electrical|power)\b", re.I), "Electrical Engineering", "Electrical Engineering"),
    (re.compile(r"\b(electronics|hardware|embedded|ece|telecom)\b", re.I), "Electronics / ECE", "Electronics / Hardware"),
    (re.compile(r"\b(mechanical)\b", re.I), "Mechanical Engineering", "Mechanical Engineering"),
    (re.compile(r"\b(civil|construction|facilities)\b", re.I), "Civil Engineering", "Civil Engineering"),
    (re.compile(r"\b(finance|accounting|audit|tax|treasury)\b", re.I), "Finance / Accounting", "Finance / Accounting"),
    (re.compile(r"\b(people|hr|human resources|talent|recruiting)\b", re.I), "HR", "Human Resources"),
    (re.compile(r"\b(legal|compliance|regulatory)\b", re.I), "Legal / Compliance", "Legal / Compliance"),
    (re.compile(r"\b(design|product|ux)\b", re.I), "Design / Product", "Design / Product"),
    (re.compile(r"\b(sales|marketing|growth|gtm|revenue)\b", re.I), "Sales / Marketing", "Sales / Marketing"),
    (re.compile(r"\b(health|clinical|laboratory|life\s+science|bio)\b", re.I), "Healthcare / Life Sciences", "Life Sciences"),
    (re.compile(r"\b(operations|ops|supply chain|management|strategy)\b", re.I), "Management / Operations", "Management / Operations"),
)

_SKILL_KEYWORDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Python", re.compile(r"\bpython\b", re.I)),
    ("Java", re.compile(r"\bjava\b(?!script)", re.I)),
    ("JavaScript", re.compile(r"\bjavascript\b", re.I)),
    ("TypeScript", re.compile(r"\btypescript\b", re.I)),
    ("Go", re.compile(r"\b(golang|go\s+language|\bgo\s+developer)\b", re.I)),
    ("C++", re.compile(r"\bc\+\+\b", re.I)),
    ("Rust", re.compile(r"\brust\b", re.I)),
    ("SQL", re.compile(r"\bsql\b", re.I)),
    ("PostgreSQL", re.compile(r"\bpostgres(?:ql)?\b", re.I)),
    ("MySQL", re.compile(r"\bmysql\b", re.I)),
    ("MongoDB", re.compile(r"\bmongodb\b", re.I)),
    ("Redis", re.compile(r"\bredis\b", re.I)),
    ("Kafka", re.compile(r"\bkafka\b", re.I)),
    ("React", re.compile(r"\breact(?:\.js)?\b", re.I)),
    ("Node.js", re.compile(r"\bnode(?:\.js)?\b", re.I)),
    ("FastAPI", re.compile(r"\bfastapi\b", re.I)),
    ("Django", re.compile(r"\bdjango\b", re.I)),
    ("Spring Boot", re.compile(r"\bspring\s*boot\b", re.I)),
    ("Docker", re.compile(r"\bdocker\b", re.I)),
    ("Kubernetes", re.compile(r"\bkubernetes|\bk8s\b", re.I)),
    ("Terraform", re.compile(r"\bterraform\b", re.I)),
    ("AWS", re.compile(r"\baws|amazon\s+web\s+services\b", re.I)),
    ("Azure", re.compile(r"\bazure\b", re.I)),
    ("GCP", re.compile(r"\bgcp|google\s+cloud\b", re.I)),
    ("PyTorch", re.compile(r"\bpytorch\b", re.I)),
    ("TensorFlow", re.compile(r"\btensorflow\b", re.I)),
    ("Pandas", re.compile(r"\bpandas\b", re.I)),
    ("Power BI", re.compile(r"\bpower\s*bi\b", re.I)),
    ("Tableau", re.compile(r"\btableau\b", re.I)),
    ("Spark", re.compile(r"\bpyspark|apache\s+spark\b", re.I)),
    ("Airflow", re.compile(r"\bairflow\b", re.I)),
    ("Git", re.compile(r"\bgit\b", re.I)),
    ("Linux", re.compile(r"\blinux\b", re.I)),
    ("Excel", re.compile(r"\bmicrosoft\s+excel|\badvanced\s+excel|\bexcel\b", re.I)),
    ("MATLAB", re.compile(r"\bmatlab\b", re.I)),
    ("AutoCAD", re.compile(r"\bautocad\b", re.I)),
    ("SolidWorks", re.compile(r"\bsolidworks\b", re.I)),
    ("Verilog", re.compile(r"\bverilog|systemverilog\b", re.I)),
    ("SAP", re.compile(r"\bsap\b", re.I)),
)

_QUALIFICATION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("B.Tech / B.E.", re.compile(r"\b(b\.?\s*tech|b\.?\s*e\.?|bachelor\s+of\s+(?:engineering|technology))\b", re.I)),
    ("M.Tech / M.E.", re.compile(r"\b(m\.?\s*tech|m\.?\s*e\.?|master\s+of\s+(?:engineering|technology))\b", re.I)),
    ("MCA", re.compile(r"\bmca\b", re.I)),
    ("MBA", re.compile(r"\bmba\b", re.I)),
    ("CA", re.compile(r"\bchartered\s+accountant|\bca\s+(?:qualified|inter)\b", re.I)),
    ("Bachelor's Degree", re.compile(r"\b(bachelor'?s\s+degree|undergraduate\s+degree|graduate\s+in)\b", re.I)),
)


@dataclass(slots=True)
class OpportunityClassification:
    primary_department: str
    specialization: str
    experience_level: ExperienceLevel
    qualification: str | None
    required_skills: list[str] = field(default_factory=list)
    is_india_relevant: bool = False
    is_international_remote: bool = False
    location_category: LocationCategory = "UNKNOWN_LOCATION"


def infer_experience_level(title: str) -> ExperienceLevel:
    t = title.lower()
    if re.search(r"\b(intern|internship|trainee|apprentice|fresher|new\s+grad|graduate\s+engineer|campus)\b", t):
        return "FRESHER"
    if re.search(r"\b(principal|staff|director|vp|vice\s+president|head\s+of|architect|lead|manager)\b", t):
        return "LEAD"
    if re.search(r"\b(senior|sr\.?|iii|level\s+3|l5|l6)\b", t):
        return "SENIOR"
    if re.search(r"\b(junior|jr\.?|associate|entry[\s-]?level|\bi\b|level\s+1)\b", t):
        return "JUNIOR"
    if re.search(r"\b(\bii\b|mid[\s-]?level|level\s+2)\b", t):
        return "MID"
    return "UNKNOWN"


def classify_location_relevance(
    location_text: str | None, work_mode: str = "UNKNOWN"
) -> tuple[bool, bool]:
    loc = location_text or ""
    is_india = bool(_INDIA_LOCATION_RE.search(loc))
    is_remote = work_mode.upper() == "REMOTE" or bool(_REMOTE_RE.search(loc))
    is_intl_remote = is_remote and not is_india
    return is_india, is_intl_remote


def classify_location_category(
    location_text: str | None,
    work_mode: str = "UNKNOWN",
    country: str | None = None,
) -> LocationCategory:
    loc = (location_text or "").strip()
    is_india = bool(_INDIA_LOCATION_RE.search(loc)) or (
        isinstance(country, str) and country.strip().lower() in ("india", "in")
    )
    if is_india:
        return "INDIA"
    is_remote = work_mode.upper() == "REMOTE" or bool(_REMOTE_RE.search(loc))
    if is_remote:
        return "INTERNATIONAL_REMOTE"
    if not loc or loc.lower() in ("unknown", "n/a", "-", "—"):
        return "UNKNOWN_LOCATION"
    return "OTHER_INTERNATIONAL"


def extract_skills_conservative(text: str) -> list[str]:
    if not text:
        return []
    found: list[str] = []
    cleaned = re.sub(r"<[^>]+>", " ", text)[:15000]
    for label, pat in _SKILL_KEYWORDS:
        if pat.search(cleaned):
            found.append(label)
            if len(found) >= 20:
                break
    return found


def extract_qualification_conservative(text: str) -> str | None:
    if not text:
        return None
    cleaned = re.sub(r"<[^>]+>", " ", text)[:12000]
    for label, pat in _QUALIFICATION_PATTERNS:
        if pat.search(cleaned):
            return label
    return None


def classify_opportunity(
    *,
    title: str,
    source_department: str | None = None,
    description_text: str | None = None,
    location_text: str | None = None,
    work_mode: str = "UNKNOWN",
) -> OpportunityClassification:
    primary_dept = "Other"
    specialization = "General / Unclassified"

    for pat, dept, spec in _SPECIALIZATION_RULES:
        if pat.search(title):
            primary_dept = dept
            specialization = spec
            break

    if primary_dept == "Other" and source_department:
        for pat, dept, spec in _SOURCE_DEPT_FALLBACKS:
            if pat.search(source_department):
                primary_dept = dept
                specialization = spec
                break

    combined_text = f"{title}\n{description_text or ''}"
    loc_category = classify_location_category(location_text, work_mode)
    return OpportunityClassification(
        primary_department=primary_dept,
        specialization=specialization,
        experience_level=infer_experience_level(title),
        qualification=extract_qualification_conservative(combined_text),
        required_skills=extract_skills_conservative(combined_text),
        is_india_relevant=loc_category == "INDIA",
        is_international_remote=loc_category == "INTERNATIONAL_REMOTE",
        location_category=loc_category,
    )


def classify_banking_role(title: str) -> BankingRoleCategory:
    t = title.lower()
    if re.search(r"\b(grade[\s-]*b|officer\s+grade\s+b)\b", t):
        return "GRADE_B"
    if re.search(r"\b(specialist\s+(?:cadre\s+)?officer|\bsco\b|\bso\b|crp[\s-]*spl|specialist\s+officers?)\b", t):
        return "SO"
    if re.search(r"\b(probationary\s+officer|\bpo/mt|\bpo\b|management\s+trainee)\b", t):
        return "PO"
    if re.search(r"\b(clerk|clerical|junior\s+associate|customer\s+service\s+associate|\bcsa\b)\b", t):
        return "CLERK"
    if re.search(r"\b(assistant)\b", t):
        return "ASSISTANT"
    if re.search(r"\b(officer|manager|scale\s+[ivx]+)\b", t):
        return "OFFICER"
    return "OTHER"


def classify_upsc_notice_kind(
    title: str, *, source_hint: str | None = None
) -> UpscNoticeKind:
    t = title.lower()
    if re.search(r"\b(result|final\s+result|written\s+result|marks|cut[\s-]?off|e-admit|admit\s+card|corrigendum|notice|interview\s+schedule)\b", t):
        if source_hint == "DIRECT_RECRUITMENT" and "advertisement" in t:
            return "DIRECT_RECRUITMENT"
        return "RESULT_OR_INFO"
    if re.search(r"\b(calendar|programme\s+of\s+examinations|annual\s+planner|schedule)\b", t):
        return "EXAM_SCHEDULE"
    if source_hint == "DIRECT_RECRUITMENT" or re.search(r"\b(advertisement\s+no|recruitment\s+advertisement|specialist|consultant|scientist|professor|engineer|medical\s+officer|lecturer)\b", t):
        return "DIRECT_RECRUITMENT"
    if source_hint == "COMPETITIVE_EXAM" or re.search(r"\b(civil\s+services|cds|nda|ldce|engineering\s+services|combined\s+defence|combined\s+medical|forest\s+service|capf|geologist|economic\s+service|statistical\s+service|examination)\b", t):
        return "COMPETITIVE_EXAM"
    return "RESULT_OR_INFO"


@dataclass(slots=True)
class ExperienceClassification:
    """Evidence-backed fresher-first experience classification."""

    experience_category: ExperienceCategory
    experience_level: ExperienceLevel
    min_years_required: float | None
    max_years_required: float | None
    is_fresher_friendly: bool
    is_internship: bool
    internship_pay_status: InternshipPayStatus
    is_graduate_programme: bool
    graduation_years: list[int] = field(default_factory=list)
    experience_reason: str = ""


_INTERN_TITLE_RE = re.compile(
    r"\b(intern|internship|summer\s+analyst|co-?op|industrial\s+trainee|student\s+worker|research\s+intern)\b",
    re.I,
)
_GRAD_PROG_TITLE_RE = re.compile(
    r"\b(graduate\s+engineer\s+trainee|\bget\b|management\s+trainee|engineer\s+trainee|apprentice(?:ship)?|"
    r"new\s+grad(?:uate)?|university\s+grad(?:uate)?|campus\s+hir(?:e|ing)|graduate\s+(?:programme|program|development)|"
    r"early\s+career\s+(?:programme|program)|freshers?\b)\b",
    re.I,
)
_SENIOR_TITLE_RE = re.compile(
    r"\b(principal|staff|director|vp|vice\s+president|head\s+of|senior|sr\.?|lead|architect|manager|iii|l5|l6|l7)\b",
    re.I,
)
_FRESHER_DESC_RE = re.compile(
    r"\b(freshers?\s+(?:can|may|are\s+welcome|eligible)|no\s+prior\s+experience(?:\s+required)?|"
    r"0\s*(?:-\s*|to\s*)?[012]\s*(?:years?|yrs?)|entry[\s-]?level|new\s+grad(?:uate)?s?|"
    r"recent\s+grad(?:uate)?s?|final[\s-]?year\s+students?)\b",
    re.I,
)
_YEARS_RANGE_RE = re.compile(
    r"\b(\d{1,2})\s*(?:-|to|–|—)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:relevant\s+|professional\s+|work\s+|industry\s+)?experience\b",
    re.I,
)
_YEARS_MIN_RE = re.compile(
    r"(?:minimum(?:\s+of)?|at\s+least|min\.?|requires?|\bwith)?\s*(\d{1,2})\s*\+\s*(?:years?|yrs?)\s+(?:of\s+)?(?:relevant\s+|professional\s+|work\s+|industry\s+)?experience\b"
    r"|(?:minimum(?:\s+of)?|at\s+least|min\.?)\s*(\d{1,2})\s*(?:years?|yrs?)\s+(?:of\s+)?(?:relevant\s+|professional\s+|work\s+|industry\s+)?experience\b",
    re.I,
)
_GRAD_YEAR_RE = re.compile(
    r"\b(?:batch(?:es)?\s+of|class\s+of|graduat(?:ing|ion|es?)\s+(?:in|year|years)?|pass[\s-]?out\s+(?:of|year|years)?)\s*[:\-]?\s*(202[5-8](?:\s*(?:,|/|&|and|or|to|-)\s*202[5-8])*)\b"
    r"|\b(202[5-8](?:\s*(?:,|/|&|and|or|to|-)\s*202[5-8])*)\s+(?:batch(?:es)?|pass[\s-]?out|graduat(?:e|es|ing))\b",
    re.I,
)
_SINGLE_YEAR_RE = re.compile(r"\b(202[5-8])\b")
_UNPAID_RE = re.compile(r"\b(unpaid\s+internship|unpaid\s+role|without\s+stipend|no\s+stipend|volunteer\s+internship)\b", re.I)
_PAID_INTERN_RE = re.compile(r"\b(paid\s+internship|monthly\s+stipend|stipend\s+(?:of|will\s+be|:)|₹\s*\d|inr\s*\d|\$\s*\d{2,})\b", re.I)


def extract_graduation_years(text: str) -> list[int]:
    if not text:
        return []
    cleaned = re.sub(r"<[^>]+>", " ", text)[:15000]
    years: set[int] = set()
    for m in _GRAD_YEAR_RE.finditer(cleaned):
        span = m.group(1) or m.group(2) or ""
        for ym in _SINGLE_YEAR_RE.finditer(span):
            years.add(int(ym.group(1)))
    return sorted(years)


def classify_experience_detailed(
    *,
    title: str,
    description_text: str | None = None,
    experience_raw: str | None = None,
    has_disclosed_pay: bool = False,
) -> ExperienceClassification:
    """Classify fresher/internship/experience level using BOTH title and full description.

    Strict rule: NEVER mark a role fresher-friendly based solely on title when its
    description explicitly requires 3+ years of experience.
    """
    t = (title or "").strip()
    desc_clean = re.sub(r"<[^>]+>", " ", description_text or "")[:18000]
    combined = f"{t}\n{experience_raw or ''}\n{desc_clean}"

    is_internship = bool(_INTERN_TITLE_RE.search(t))
    is_grad_prog = bool(_GRAD_PROG_TITLE_RE.search(t))
    grad_years = extract_graduation_years(combined)

    min_yrs: float | None = None
    max_yrs: float | None = None
    reason_parts: list[str] = []

    range_matches = list(_YEARS_RANGE_RE.finditer(desc_clean))
    if range_matches:
        lo_vals = [int(m.group(1)) for m in range_matches]
        hi_vals = [int(m.group(2)) for m in range_matches]
        # Prefer smallest realistic range stated (avoids picking senior team bio mentions unless high only)
        best_idx = min(range(len(lo_vals)), key=lambda i: lo_vals[i])
        min_yrs = float(lo_vals[best_idx])
        max_yrs = float(hi_vals[best_idx])
        reason_parts.append(f"Description states {lo_vals[best_idx]}-{hi_vals[best_idx]} yrs experience.")
    else:
        min_matches = list(_YEARS_MIN_RE.finditer(desc_clean))
        if min_matches:
            vals = [int(m.group(1) or m.group(2)) for m in min_matches if (m.group(1) or m.group(2))]
            if vals:
                min_yrs = float(min(vals))
                reason_parts.append(f"Description states {int(min_yrs)}+ yrs experience.")

    exp_raw_low = (experience_raw or "").strip().lower()
    fresher_in_raw = any(k in exp_raw_low for k in ("entry", "intern", "graduate", "fresher", "student"))
    senior_in_raw = any(k in exp_raw_low for k in ("mid-senior", "director", "executive", "senior"))
    fresher_in_desc = bool(_FRESHER_DESC_RE.search(desc_clean))

    # Internship pay status (never invented)
    intern_pay: InternshipPayStatus = "UNKNOWN"
    if is_internship:
        if _UNPAID_RE.search(desc_clean):
            intern_pay = "UNPAID"
        elif has_disclosed_pay or _PAID_INTERN_RE.search(desc_clean):
            intern_pay = "PAID"

    # Guard: Explicit 3+ years overrides misleading titles like "Associate" or "Graduate"
    if min_yrs is not None and min_yrs >= 3 and not is_internship:
        return ExperienceClassification(
            experience_category="EXPERIENCED_3PLUS",
            experience_level="SENIOR" if min_yrs >= 5 else "MID",
            min_years_required=min_yrs,
            max_years_required=max_yrs,
            is_fresher_friendly=False,
            is_internship=False,
            internship_pay_status="UNKNOWN",
            is_graduate_programme=False,
            graduation_years=grad_years,
            experience_reason=" ".join(reason_parts) or f"Requires {int(min_yrs)}+ years experience.",
        )

    if is_internship:
        return ExperienceClassification(
            experience_category="INTERNSHIP",
            experience_level="FRESHER",
            min_years_required=min_yrs if min_yrs is not None else 0.0,
            max_years_required=max_yrs,
            is_fresher_friendly=True,
            is_internship=True,
            internship_pay_status=intern_pay,
            is_graduate_programme=is_grad_prog,
            graduation_years=grad_years,
            experience_reason="Internship role identified from title." + (f" {' '.join(reason_parts)}" if reason_parts else ""),
        )

    if _SENIOR_TITLE_RE.search(t) or senior_in_raw:
        return ExperienceClassification(
            experience_category="EXPERIENCED_3PLUS",
            experience_level="LEAD" if re.search(r"\b(principal|staff|director|vp|head\s+of|architect|lead|manager)\b", t, re.I) else "SENIOR",
            min_years_required=min_yrs,
            max_years_required=max_yrs,
            is_fresher_friendly=False,
            is_internship=False,
            internship_pay_status="UNKNOWN",
            is_graduate_programme=False,
            graduation_years=grad_years,
            experience_reason="Senior/lead seniority in title or ATS metadata.",
        )

    if min_yrs is not None:
        if min_yrs == 0 and (max_yrs is None or max_yrs == 0):
            return ExperienceClassification("FRESHER_0Y", "FRESHER", 0.0, max_yrs, True, False, "UNKNOWN", is_grad_prog, grad_years, " ".join(reason_parts))
        if min_yrs == 0 and max_yrs is not None and max_yrs <= 1:
            return ExperienceClassification("ENTRY_0_1Y", "FRESHER", 0.0, max_yrs, True, False, "UNKNOWN", is_grad_prog, grad_years, " ".join(reason_parts))
        if min_yrs == 0 and max_yrs is not None and max_yrs <= 2:
            return ExperienceClassification("EARLY_0_2Y", "JUNIOR", 0.0, max_yrs, True, False, "UNKNOWN", is_grad_prog, grad_years, " ".join(reason_parts))
        if min_yrs <= 1 and (max_yrs is None or max_yrs <= 3):
            return ExperienceClassification("JUNIOR_1_3Y", "JUNIOR", min_yrs, max_yrs, min_yrs == 0, False, "UNKNOWN", is_grad_prog, grad_years, " ".join(reason_parts))
        if min_yrs <= 2:
            return ExperienceClassification("JUNIOR_1_3Y", "JUNIOR", min_yrs, max_yrs, False, False, "UNKNOWN", False, grad_years, " ".join(reason_parts))

    if is_grad_prog:
        return ExperienceClassification(
            "FRESHER_0Y",
            "FRESHER",
            0.0,
            None,
            True,
            False,
            "UNKNOWN",
            True,
            grad_years,
            "Graduate/trainee programme with no contradictory 3+ yr requirement.",
        )

    if fresher_in_desc or fresher_in_raw:
        return ExperienceClassification(
            "ENTRY_0_1Y",
            "FRESHER",
            0.0,
            1.0 if not max_yrs else max_yrs,
            True,
            False,
            "UNKNOWN",
            is_grad_prog,
            grad_years,
            "Fresher/entry-level explicitly stated in description or ATS experience level.",
        )

    if re.search(r"\b(junior|jr\.?|associate)\b", t, re.I) and min_yrs is None:
        return ExperienceClassification(
            "UNKNOWN",
            "JUNIOR",
            None,
            None,
            False,
            False,
            "UNKNOWN",
            False,
            grad_years,
            "Title suggests Junior/Associate, but description omits explicit years — kept UNKNOWN pending review.",
        )

    return ExperienceClassification(
        "UNKNOWN",
        infer_experience_level(t),
        min_yrs,
        max_yrs,
        False,
        False,
        "UNKNOWN",
        False,
        grad_years,
        "No explicit experience requirement found in title or description.",
    )
