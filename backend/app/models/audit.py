"""Agent execution logs and immutable system audit event models."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, Enum, Index, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, JSONType, UUIDPrimaryKeyMixin, utc_now
from app.models.enums import ActorType, AgentRunStatus


class AgentRun(Base, UUIDPrimaryKeyMixin):
    """Execution log for future LangGraph and agentic AI workflows."""

    __tablename__ = "agent_runs"
    __table_args__ = (
        Index("ix_agent_runs_workflow_started", "workflow_name", "started_at"),
        Index("ix_agent_runs_status", "status"),
    )

    workflow_name: Mapped[str] = mapped_column(String(160), nullable=False)
    run_type: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[AgentRunStatus] = mapped_column(
        Enum(AgentRunStatus, native_enum=False, length=24),
        default=AgentRunStatus.PENDING,
        nullable=False,
    )
    model_provider: Mapped[str | None] = mapped_column(String(80), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    triggered_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    input_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    output_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    tokens_used: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_estimate_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 6), nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditEvent(Base, UUIDPrimaryKeyMixin):
    """Append-only audit trail for user, collector, and system state changes."""

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_entity", "entity_type", "entity_id"),
        Index("ix_audit_events_created_at", "created_at"),
    )

    actor_type: Mapped[ActorType] = mapped_column(
        Enum(ActorType, native_enum=False, length=24), nullable=False
    )
    actor_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

