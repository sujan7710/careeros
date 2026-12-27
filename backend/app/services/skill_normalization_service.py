"""Deterministic skill normalization, categorization, and candidate confirmation service."""

import re
import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.database.base import utc_now
from app.models.audit import AuditEvent
from app.models.auth import User
from app.models.candidate import CandidateSkill, Resume
from app.models.eligibility import CandidateProfileVersion
from app.models.enums import ActorType, SkillConfirmationStatus, SkillProficiency
from app.models.resume_intelligence import ResumeSkill
from app.repositories.profile_repository import ProfileRepository, serialize_profile_snapshot
from app.services.resume_parser import ParsedResumeResult

# Canonical skill -> (category, tuple of lowercase aliases)
_SKILL_CATALOG: dict[str, tuple[str, tuple[str, ...]]] = {
    # Languages
    "Python": ("Languages", ("python", "python3", "python 3", "py")),
    "Java": ("Languages", ("java", "core java", "java 8", "java 11", "java 17")),
    "JavaScript": ("Languages", ("javascript", "js", "ecmascript", "es6")),
    "TypeScript": ("Languages", ("typescript", "ts")),
    "C": ("Languages", ("c language", "ansi c")),
    "C++": ("Languages", ("c++", "cpp", "cplusplus")),
    "C#": ("Languages", ("c#", "csharp", "c sharp")),
    "Go": ("Languages", ("golang", "go language")),
    "Rust": ("Languages", ("rust", "rustlang")),
    "SQL": ("Languages", ("sql", "structured query language", "t-sql", "pl/sql")),
    "HTML": ("Languages", ("html", "html5")),
    "CSS": ("Languages", ("css", "css3")),
    "Bash": ("Languages", ("bash", "shell scripting", "sh")),
    "R": ("Languages", ("r language", "r programming")),
    "Kotlin": ("Languages", ("kotlin",)),
    "Swift": ("Languages", ("swift",)),
    "PHP": ("Languages", ("php",)),
    "Scala": ("Languages", ("scala",)),
    # Frameworks & Libraries
    "React": ("Frameworks", ("react", "reactjs", "react.js")),
    "Next.js": ("Frameworks", ("next.js", "nextjs")),
    "Angular": ("Frameworks", ("angular", "angularjs")),
    "Vue.js": ("Frameworks", ("vue", "vue.js", "vuejs")),
    "Node.js": ("Frameworks", ("node", "node.js", "nodejs")),
    "Express.js": ("Frameworks", ("express", "express.js", "expressjs")),
    "FastAPI": ("Frameworks", ("fastapi", "fast api")),
    "Django": ("Frameworks", ("django", "django rest framework", "drf")),
    "Flask": ("Frameworks", ("flask",)),
    "Spring Boot": ("Frameworks", ("spring boot", "springboot", "spring framework")),
    "Tailwind CSS": ("Frameworks", ("tailwind", "tailwind css", "tailwindcss")),
    "SQLAlchemy": ("Frameworks", ("sqlalchemy",)),
    "Pandas": ("Data & ML", ("pandas",)),
    "NumPy": ("Data & ML", ("numpy",)),
    "Scikit-learn": ("Data & ML", ("scikit-learn", "sklearn", "scikit learn")),
    "PyTorch": ("Data & ML", ("pytorch", "torch")),
    "TensorFlow": ("Data & ML", ("tensorflow", "tf")),
    "Keras": ("Data & ML", ("keras",)),
    "NLP": ("Data & ML", ("nlp", "natural language processing")),
    "Machine Learning": ("Data & ML", ("machine learning", "ml")),
    "Deep Learning": ("Data & ML", ("deep learning", "dl")),
    "Data Analysis": ("Data & ML", ("data analysis", "data analytics")),
    "Power BI": ("Data & ML", ("power bi", "powerbi")),
    "Tableau": ("Data & ML", ("tableau",)),
    "Excel": ("Tools & Platforms", ("excel", "ms excel", "microsoft excel")),
    # Databases
    "PostgreSQL": ("Databases", ("postgresql", "postgres", "psql")),
    "MySQL": ("Databases", ("mysql",)),
    "SQLite": ("Databases", ("sqlite", "sqlite3")),
    "MongoDB": ("Databases", ("mongodb", "mongo")),
    "Redis": ("Databases", ("redis",)),
    "Oracle DB": ("Databases", ("oracle", "oracle db", "oracle database")),
    "Elasticsearch": ("Databases", ("elasticsearch", "elastic search")),
    # Cloud & DevOps
    "AWS": ("Cloud & DevOps", ("aws", "amazon web services")),
    "Azure": ("Cloud & DevOps", ("azure", "microsoft azure")),
    "GCP": ("Cloud & DevOps", ("gcp", "google cloud", "google cloud platform")),
    "Docker": ("Cloud & DevOps", ("docker", "containers")),
    "Kubernetes": ("Cloud & DevOps", ("kubernetes", "k8s")),
    "Terraform": ("Cloud & DevOps", ("terraform",)),
    "CI/CD": ("Cloud & DevOps", ("ci/cd", "cicd", "github actions", "jenkins", "gitlab ci")),
    "Linux": ("Cloud & DevOps", ("linux", "ubuntu", "unix")),
    "Nginx": ("Cloud & DevOps", ("nginx",)),
    "Celery": ("Cloud & DevOps", ("celery",)),
    # Tools & Architecture
    "Git": ("Tools & Platforms", ("git", "github", "gitlab", "bitbucket")),
    "REST APIs": ("Core CS", ("rest", "rest api", "rest apis", "restful", "restful apis")),
    "GraphQL": ("Core CS", ("graphql",)),
    "Microservices": ("Core CS", ("microservices", "microservice architecture")),
    "System Design": ("Core CS", ("system design",)),
    "Data Structures & Algorithms": ("Core CS", ("dsa", "data structures", "algorithms", "data structures & algorithms")),
    "OOP": ("Core CS", ("oop", "object-oriented programming", "object oriented programming")),
    "Operating Systems": ("Core CS", ("operating systems", "os")),
    "DBMS": ("Core CS", ("dbms", "database management systems")),
    "Computer Networks": ("Core CS", ("computer networks", "networking")),
    "Pytest": ("Tools & Platforms", ("pytest",)),
    "Jest": ("Tools & Platforms", ("jest",)),
    "Vitest": ("Tools & Platforms", ("vitest",)),
    "Postman": ("Tools & Platforms", ("postman",)),
    "Jira": ("Tools & Platforms", ("jira",)),
}

# Build fast lowercase alias -> (canonical_name, category) lookup
_ALIAS_INDEX: dict[str, tuple[str, str]] = {}
for canonical, (cat, aliases) in _SKILL_CATALOG.items():
    _ALIAS_INDEX[canonical.lower()] = (canonical, cat)
    for alias in aliases:
        _ALIAS_INDEX[alias.lower()] = (canonical, cat)

# Related skill families for partial matching during gap analysis
RELATED_SKILL_FAMILIES: dict[str, set[str]] = {
    "SQL": {"PostgreSQL", "MySQL", "SQLite", "Oracle DB"},
    "PostgreSQL": {"SQL", "MySQL"},
    "MySQL": {"SQL", "PostgreSQL"},
    "JavaScript": {"TypeScript", "Node.js", "React"},
    "TypeScript": {"JavaScript", "Node.js", "React"},
    "AWS": {"GCP", "Azure"},
    "GCP": {"AWS", "Azure"},
    "Azure": {"AWS", "GCP"},
    "PyTorch": {"TensorFlow", "Scikit-learn", "Machine Learning"},
    "TensorFlow": {"PyTorch", "Scikit-learn", "Machine Learning"},
    "Machine Learning": {"Scikit-learn", "PyTorch", "TensorFlow", "Deep Learning"},
    "React": {"Next.js", "Vue.js", "Angular", "JavaScript", "TypeScript"},
    "FastAPI": {"Django", "Flask", "Python"},
    "Django": {"FastAPI", "Flask", "Python"},
    "Flask": {"FastAPI", "Django", "Python"},
    "Kubernetes": {"Docker"},
    "Pytest": {"Python"},
    "Vitest": {"Jest", "TypeScript", "JavaScript"},
    "Jest": {"Vitest", "JavaScript", "TypeScript"},
}

# Precompile safe whole-token regex patterns for scanning prose (skip ultra-short ambiguous aliases like "c", "r", "go", "py")
_SCAN_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = []
_AMBIGUOUS_PROSE_ALIASES = {"c", "r", "go", "py", "ts", "js", "tf", "os", "ml", "dl", "sh", "node", "rest"}
for alias, (canonical, cat) in sorted(_ALIAS_INDEX.items(), key=lambda kv: -len(kv[0])):
    if alias in _AMBIGUOUS_PROSE_ALIASES or len(alias) < 2:
        continue
    # Escape special regex characters cleanly (e.g., C++, C#, Node.js)
    pattern = re.compile(rf"(?<![A-Za-z0-9]){re.escape(alias)}(?![A-Za-z0-9])", re.I)
    _SCAN_PATTERNS.append((canonical, cat, pattern))


@dataclass(slots=True)
class NormalizedSkillCandidate:
    original_text: str
    normalized_name: str
    category: str
    is_explicit: bool
    page_number: int | None
    evidence_text: str
    confidence_score: Decimal


def normalize_skill_token(raw_token: str) -> tuple[str, str]:
    """Normalize capitalization/alias and classify into a skill category."""
    cleaned = re.sub(r"\s+", " ", raw_token.strip(" \t\r\n.,;:()[]{}•-*|/"))
    if not cleaned:
        return "", "Other"
    key = cleaned.lower()
    if key in _ALIAS_INDEX:
        return _ALIAS_INDEX[key]
    # Preserve clean casing for unknown tokens without fabricating aliases
    if cleaned.islower() and len(cleaned) > 3:
        return cleaned.title(), "Other"
    return cleaned, "Other"


def extract_known_skills_from_text(text: str) -> list[tuple[str, str, str]]:
    """Scan prose conservatively for cataloged skills. Returns (original_match, canonical, category)."""
    if not text:
        return []
    found: dict[str, tuple[str, str, str]] = {}
    for canonical, cat, pattern in _SCAN_PATTERNS:
        if canonical in found:
            continue
        match = pattern.search(text)
        if match:
            found[canonical] = (match.group(0), canonical, cat)
    return list(found.values())


def _split_skill_line(line: str) -> list[str]:
    # Strip optional inline label prefix like "Languages: Python, SQL"
    if ":" in line:
        prefix, rest = line.split(":", 1)
        if len(prefix.strip()) <= 32 and rest.strip():
            line = rest.strip()
    raw_tokens = re.split(r"[,;|•·/]+", line)
    tokens: list[str] = []
    for tok in raw_tokens:
        cleaned = tok.strip(" \t\r\n.-–—()[]{}")
        # Ignore overly long prose fragments inside a skills block
        if 1 <= len(cleaned) <= 45 and len(cleaned.split()) <= 5:
            tokens.append(cleaned)
    return tokens


class SkillNormalizationService:
    """Extracts, normalizes, deduplicates, and manages candidate confirmation for resume skills."""

    def __init__(self, db: Session | None = None) -> None:
        self.db = db

    def extract_from_parsed_resume(self, parsed: ParsedResumeResult) -> list[NormalizedSkillCandidate]:
        """Extract explicit skills (Skills section) and inferred skills (experience/projects/etc.)."""
        deduped: dict[str, NormalizedSkillCandidate] = {}

        # 1. Explicit skills from dedicated Skills section
        for item in parsed.skills_lines:
            for token in _split_skill_line(item.text):
                canonical, category = normalize_skill_token(token)
                if not canonical or canonical.lower() in {"skills", "tools", "frameworks", "languages", "databases"}:
                    continue
                if canonical not in deduped:
                    deduped[canonical] = NormalizedSkillCandidate(
                        original_text=token,
                        normalized_name=canonical,
                        category=category,
                        is_explicit=True,
                        page_number=item.page_number,
                        evidence_text=item.evidence_text,
                        confidence_score=Decimal("0.95"),
                    )

        # 2. Inferred skills conservatively matched from experience/internships/projects/certifications
        inferred_sources = (
            parsed.experience
            + parsed.internships
            + parsed.projects
            + parsed.certifications
            + parsed.summary_lines
        )
        for item in inferred_sources:
            for orig_match, canonical, category in extract_known_skills_from_text(item.text):
                if canonical not in deduped:
                    deduped[canonical] = NormalizedSkillCandidate(
                        original_text=orig_match,
                        normalized_name=canonical,
                        category=category,
                        is_explicit=False,
                        page_number=item.page_number,
                        evidence_text=item.evidence_text,
                        confidence_score=Decimal("0.70"),
                    )

        return sorted(deduped.values(), key=lambda s: (not s.is_explicit, s.normalized_name.lower()))

    def persist_extracted_skills(
        self,
        *,
        resume: Resume,
        user_id: uuid.UUID,
        candidates: list[NormalizedSkillCandidate],
        preserve_existing_reviews: bool = True,
    ) -> list[ResumeSkill]:
        """Persist extracted skills as PENDING (never auto-adding to verified candidate_skills)."""
        assert self.db is not None
        existing_rows = list(
            self.db.scalars(select(ResumeSkill).where(ResumeSkill.resume_id == resume.id)).all()
        )
        existing_by_norm = {r.normalized_name: r for r in existing_rows}

        kept_norms: set[str] = set()
        result_rows: list[ResumeSkill] = []
        for cand in candidates:
            kept_norms.add(cand.normalized_name)
            existing = existing_by_norm.get(cand.normalized_name)
            if existing is not None:
                existing.original_text = cand.original_text
                existing.category = cand.category
                existing.is_explicit = cand.is_explicit
                existing.page_number = cand.page_number
                existing.evidence_text = cand.evidence_text
                existing.confidence_score = cand.confidence_score
                if not preserve_existing_reviews:
                    existing.confirmation_status = SkillConfirmationStatus.PENDING
                    existing.confirmed_at = None
                result_rows.append(existing)
            else:
                row = ResumeSkill(
                    resume_id=resume.id,
                    user_id=user_id,
                    original_text=cand.original_text,
                    normalized_name=cand.normalized_name,
                    category=cand.category,
                    is_explicit=cand.is_explicit,
                    page_number=cand.page_number,
                    evidence_text=cand.evidence_text,
                    confidence_score=cand.confidence_score,
                    confirmation_status=SkillConfirmationStatus.PENDING,
                )
                self.db.add(row)
                result_rows.append(row)

        # Remove stale unreviewed skills on reparse while keeping confirmed/rejected audit links
        for norm, row in existing_by_norm.items():
            if norm not in kept_norms and row.confirmation_status == SkillConfirmationStatus.PENDING:
                self.db.delete(row)

        self.db.flush()
        return result_rows

    def confirm_skill(
        self,
        *,
        user: User,
        resume_id: uuid.UUID,
        skill_id: uuid.UUID,
        proficiency: SkillProficiency = SkillProficiency.UNKNOWN,
        commit: bool = True,
    ) -> ResumeSkill:
        """Explicitly confirm an extracted skill and add/link it to the candidate profile."""
        assert self.db is not None
        skill = self.db.scalars(
            select(ResumeSkill).where(
                ResumeSkill.id == skill_id,
                ResumeSkill.resume_id == resume_id,
                ResumeSkill.user_id == user.id,
            )
        ).first()
        if skill is None:
            raise NotFoundError(f"Resume skill {skill_id} was not found.")

        profile_repo = ProfileRepository(self.db)
        profile = profile_repo.get_or_create_default(commit=commit)

        existing_cand_skill = self.db.scalars(
            select(CandidateSkill).where(
                CandidateSkill.profile_id == profile.id,
                CandidateSkill.name == skill.normalized_name,
            )
        ).first()
        if existing_cand_skill is None:
            existing_cand_skill = CandidateSkill(
                profile_id=profile.id,
                name=skill.normalized_name,
                category=skill.category,
                proficiency=proficiency,
            )
            self.db.add(existing_cand_skill)
            self.db.flush()
            # Refresh skills collection so the version snapshot includes the newly confirmed skill.
            self.db.refresh(profile, ["skills"])
            profile.profile_version = (profile.profile_version or 1) + 1
            self.db.add(
                CandidateProfileVersion(
                    profile_id=profile.id,
                    version_number=profile.profile_version,
                    snapshot_json=serialize_profile_snapshot(profile),
                )
            )
        elif proficiency != SkillProficiency.UNKNOWN:
            existing_cand_skill.proficiency = proficiency

        skill.confirmation_status = SkillConfirmationStatus.CONFIRMED
        skill.confirmed_at = utc_now()
        skill.candidate_skill_id = existing_cand_skill.id

        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=str(user.id),
                action="RESUME_SKILL_CONFIRMED",
                entity_type="resume_skill",
                entity_id=str(skill.id),
                details_json={
                    "resume_id": str(resume_id),
                    "normalized_name": skill.normalized_name,
                    "original_text": skill.original_text,
                    "candidate_skill_id": str(existing_cand_skill.id),
                },
            )
        )
        if commit:
            self.db.commit()
            self.db.refresh(skill)
        else:
            self.db.flush()
        return skill

    def reject_skill(
        self, *, user: User, resume_id: uuid.UUID, skill_id: uuid.UUID
    ) -> ResumeSkill:
        """Mark an extracted skill as rejected without modifying candidate_skills."""
        assert self.db is not None
        skill = self.db.scalars(
            select(ResumeSkill).where(
                ResumeSkill.id == skill_id,
                ResumeSkill.resume_id == resume_id,
                ResumeSkill.user_id == user.id,
            )
        ).first()
        if skill is None:
            raise NotFoundError(f"Resume skill {skill_id} was not found.")

        skill.confirmation_status = SkillConfirmationStatus.REJECTED
        skill.confirmed_at = utc_now()
        self.db.add(
            AuditEvent(
                actor_type=ActorType.USER,
                actor_id=str(user.id),
                action="RESUME_SKILL_REJECTED",
                entity_type="resume_skill",
                entity_id=str(skill.id),
                details_json={
                    "resume_id": str(resume_id),
                    "normalized_name": skill.normalized_name,
                },
            )
        )
        self.db.commit()
        self.db.refresh(skill)
        return skill

