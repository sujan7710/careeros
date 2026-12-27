"""Central export of all CAREEROS SQLAlchemy models for Alembic discovery."""

from app.models.audit import AgentRun, AuditEvent
from app.models.analytics import (
    ApplicationStatusHistory,
    JobMatchHistory,
    RecommendationFeedback,
    RecommendationRecord,
)
from app.models.assistant import (
    AssistantApproval,
    AssistantConversation,
    AssistantMessage,
    CareerKnowledgeChunk,
)
from app.models.auth import User, UserSession
from app.models.candidate import CandidateProfile, CandidateSkill, Resume
from app.models.eligibility import (
    CandidateProfileVersion,
    EligibilityEvaluation,
    EligibilityEvaluationCheck,
    EvidenceVerificationAction,
)
from app.models.government_intelligence import (
    NotificationFieldChange,
    NotificationRelationship,
    RecruitmentFieldEvidence,
    RecruitmentPost,
)
from app.models.opportunity import (
    EligibilityRule,
    ExamEvent,
    NotificationVersion,
    Opportunity,
)
from app.models.resume_intelligence import ResumeSkill, SkillGapAnalysis, SkillGapItem
from app.models.source import MonitorRun, RawDocument, Source, SourceCheck
from app.models.tracking import Alert, Application, DailyDigest, JobMatch

__all__ = [
    "AgentRun",
    "Alert",
    "Application",
    "ApplicationStatusHistory",
    "AssistantApproval",
    "AssistantConversation",
    "AssistantMessage",
    "AuditEvent",
    "CandidateProfile",
    "CandidateProfileVersion",
    "CandidateSkill",
    "CareerKnowledgeChunk",
    "DailyDigest",
    "EligibilityEvaluation",
    "EligibilityEvaluationCheck",
    "EligibilityRule",
    "EvidenceVerificationAction",
    "ExamEvent",
    "JobMatch",
    "JobMatchHistory",
    "MonitorRun",
    "NotificationFieldChange",
    "NotificationRelationship",
    "NotificationVersion",
    "Opportunity",
    "RawDocument",
    "RecommendationFeedback",
    "RecommendationRecord",
    "RecruitmentFieldEvidence",
    "RecruitmentPost",
    "Resume",
    "ResumeSkill",
    "SkillGapAnalysis",
    "SkillGapItem",
    "Source",
    "SourceCheck",
    "User",
    "UserSession",
]

