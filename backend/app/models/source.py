"""Source registry, check history, and immutable raw document models."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JSONType, TimestampMixin, UUIDPrimaryKeyMixin, utc_now
from app.models.enums import (
    ConnectorType,
    DocumentExtractionStatus,
    MonitorRunStatus,
    OpportunityCategory,
    PipelineType,
    SourceCheckStatus,
    SourceReviewStatus,
    SourceType,
)

if TYPE_CHECKING:
    from app.models.opportunity import Opportunity


class Source(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Configured private-sector or official government opportunity source."""

    __tablename__ = "sources"
    __table_args__ = (
        UniqueConstraint("connector_key", "name", name="connector_name"),
        Index("ix_sources_pipeline_category", "pipeline", "category"),
        Index("ix_sources_active", "is_active"),
        Index("ix_sources_connector_type", "connector_type"),
        Index("ix_sources_review_status", "review_status"),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    organization: Mapped[str | None] = mapped_column(String(250), nullable=True)
    pipeline: Mapped[PipelineType] = mapped_column(
        Enum(PipelineType, native_enum=False, length=32), nullable=False
    )
    source_type: Mapped[SourceType] = mapped_column(
        Enum(SourceType, native_enum=False, length=40), nullable=False
    )
    connector_type: Mapped[ConnectorType | None] = mapped_column(
        Enum(ConnectorType, native_enum=False, length=40), nullable=True
    )
    review_status: Mapped[SourceReviewStatus] = mapped_column(
        Enum(SourceReviewStatus, native_enum=False, length=40),
        default=SourceReviewStatus.ACTIVE,
        server_default=SourceReviewStatus.ACTIVE.value,
        nullable=False,
    )
    category: Mapped[OpportunityCategory] = mapped_column(
        Enum(OpportunityCategory, native_enum=False, length=40), nullable=False
    )
    connector_key: Mapped[str] = mapped_column(String(100), nullable=False)
    base_url: Mapped[str] = mapped_column(Text, nullable=False)
    robots_policy_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    rate_limit_rpm: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    request_timeout_seconds: Mapped[int] = mapped_column(
        Integer, default=20, server_default="20", nullable=False
    )
    request_delay_seconds: Mapped[float] = mapped_column(
        Float, default=1.0, server_default="1.0", nullable=False
    )
    check_interval_minutes: Mapped[int] = mapped_column(Integer, default=1440, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_successful_check_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_status: Mapped[SourceCheckStatus | None] = mapped_column(
        Enum(SourceCheckStatus, native_enum=False, length=32), nullable=True
    )
    config_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    checks: Mapped[list["SourceCheck"]] = relationship(
        back_populates="source", cascade="all, delete-orphan"
    )
    raw_documents: Mapped[list["RawDocument"]] = relationship(
        back_populates="source", cascade="all, delete-orphan"
    )
    opportunities: Mapped[list["Opportunity"]] = relationship(back_populates="source")


class SourceCheck(Base, UUIDPrimaryKeyMixin):
    """Audit record of each monitoring poll executed against a source."""

    __tablename__ = "source_checks"
    __table_args__ = (
        Index("ix_source_checks_source_started", "source_id", "started_at"),
        Index("ix_source_checks_status", "status"),
    )

    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sources.id", ondelete="CASCADE"), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[SourceCheckStatus] = mapped_column(
        Enum(SourceCheckStatus, native_enum=False, length=32), nullable=False
    )
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    items_discovered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    items_new: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    items_updated: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    items_modified: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    request_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, nullable=False
    )

    source: Mapped["Source"] = relationship(back_populates="checks")
    raw_documents: Mapped[list["RawDocument"]] = relationship(back_populates="source_check")


class RawDocument(Base, UUIDPrimaryKeyMixin):
    """Immutable snapshot metadata and content hash for fetched source artifacts."""

    __tablename__ = "raw_documents"
    __table_args__ = (
        UniqueConstraint("source_id", "content_hash", name="source_content_hash"),
        Index("ix_raw_documents_source_fetched", "source_id", "fetched_at"),
        Index("ix_raw_documents_content_hash", "content_hash"),
        Index("ix_raw_documents_source_url", "source_id", "source_url"),
        Index("ix_raw_documents_extraction_status", "extraction_status"),
        Index("ix_raw_documents_parent_id", "parent_document_id"),
    )

    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sources.id", ondelete="CASCADE"), nullable=False
    )
    source_check_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("source_checks.id", ondelete="SET NULL"), nullable=True
    )
    parent_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("raw_documents.id", ondelete="SET NULL"), nullable=True
    )
    external_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_page_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    document_title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_status: Mapped[DocumentExtractionStatus] = mapped_column(
        Enum(DocumentExtractionStatus, native_enum=False, length=32),
        default=DocumentExtractionStatus.PENDING,
        server_default=DocumentExtractionStatus.PENDING.value,
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )
    is_latest: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    byte_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    http_etag: Mapped[str | None] = mapped_column(String(255), nullable=True)
    http_last_modified: Mapped[str | None] = mapped_column(String(255), nullable=True)
    headers_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)

    source: Mapped["Source"] = relationship(back_populates="raw_documents")
    source_check: Mapped["SourceCheck | None"] = relationship(back_populates="raw_documents")


class MonitorRun(Base, UUIDPrimaryKeyMixin):
    """Aggregate execution record for a batch or single-source monitoring run."""

    __tablename__ = "monitor_runs"
    __table_args__ = (
        Index("ix_monitor_runs_started_at", "started_at"),
        Index("ix_monitor_runs_status", "status"),
    )

    trigger_type: Mapped[str] = mapped_column(String(40), default="MANUAL", nullable=False)
    status: Mapped[MonitorRunStatus] = mapped_column(
        Enum(MonitorRunStatus, native_enum=False, length=24),
        default=MonitorRunStatus.RUNNING,
        nullable=False,
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sources_targeted: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sources_succeeded: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sources_failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sources_skipped: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    items_discovered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    items_new: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    items_modified: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

