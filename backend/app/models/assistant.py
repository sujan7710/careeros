"""Milestone 6 models: persistent assistant conversations, approvals, and RAG knowledge chunks."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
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
    ApprovalActionType,
    ApprovalStatus,
    AssistantIntent,
    AssistantMessageRole,
    FieldVerificationStatus,
    KnowledgeChunkType,
)


class AssistantConversation(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """User-owned persistent AI Career Assistant conversation."""

    __tablename__ = "assistant_conversations"
    __table_args__ = (
        Index("ix_assistant_conversations_user_updated", "user_id", "updated_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), default="New Career Chat", nullable=False)
    summary_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    message_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    messages: Mapped[list["AssistantMessage"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="AssistantMessage.created_at",
    )
    approvals: Mapped[list["AssistantApproval"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="AssistantApproval.created_at.desc()",
    )


class AssistantMessage(Base, UUIDPrimaryKeyMixin):
    """Persisted turn in an assistant conversation with citations, tool trace, and run link."""

    __tablename__ = "assistant_messages"
    __table_args__ = (
        Index("ix_assistant_messages_conv_created", "conversation_id", "created_at"),
        Index("ix_assistant_messages_user", "user_id"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("assistant_conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[AssistantMessageRole] = mapped_column(
        Enum(AssistantMessageRole, native_enum=False, length=24), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[AssistantIntent | None] = mapped_column(
        Enum(AssistantIntent, native_enum=False, length=40), nullable=True
    )
    agent_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("agent_runs.id", ondelete="SET NULL"), nullable=True
    )
    citations_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, default=list, server_default="[]", nullable=False
    )
    tool_trace_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, default=list, server_default="[]", nullable=False
    )
    structured_data_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, server_default="{}", nullable=False
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_llm_generated: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    model_provider: Mapped[str | None] = mapped_column(String(80), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    conversation: Mapped["AssistantConversation"] = relationship(back_populates="messages")


class AssistantApproval(Base, UUIDPrimaryKeyMixin):
    """Explicit human-in-the-loop approval record bound to user, exact payload hash, and TTL."""

    __tablename__ = "assistant_approvals"
    __table_args__ = (
        Index("ix_assistant_approvals_user_status", "user_id", "status"),
        Index("ix_assistant_approvals_conv", "conversation_id"),
        Index("ix_assistant_approvals_expires", "expires_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("assistant_conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("assistant_messages.id", ondelete="SET NULL"),
        nullable=True,
    )
    action_type: Mapped[ApprovalActionType] = mapped_column(
        Enum(ApprovalActionType, native_enum=False, length=40), nullable=False
    )
    action_summary: Mapped[str] = mapped_column(String(500), nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, server_default="{}", nullable=False
    )
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[ApprovalStatus] = mapped_column(
        Enum(ApprovalStatus, native_enum=False, length=24),
        default=ApprovalStatus.PENDING,
        server_default=ApprovalStatus.PENDING.value,
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    execution_result_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    conversation: Mapped["AssistantConversation"] = relationship(back_populates="approvals")


class CareerKnowledgeChunk(Base, UUIDPrimaryKeyMixin):
    """RAG knowledge chunk with strict provenance, verification status, and owner isolation.

    `owner_user_id` is NULL for public recruitment/opportunity data and set to the
    owning user's UUID for private candidate/resume/application records so vector
    retrieval never leaks across users.
    """

    __tablename__ = "career_knowledge_chunks"
    __table_args__ = (
        UniqueConstraint(
            "knowledge_type",
            "source_ref_id",
            "chunk_index",
            name="knowledge_chunk_source_idx",
        ),
        Index("ix_knowledge_chunks_owner_type", "owner_user_id", "knowledge_type"),
        Index("ix_knowledge_chunks_opp", "opportunity_id"),
        Index("ix_knowledge_chunks_hash", "content_hash"),
        Index("ix_knowledge_chunks_ver_status", "verification_status"),
    )

    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    knowledge_type: Mapped[KnowledgeChunkType] = mapped_column(
        Enum(KnowledgeChunkType, native_enum=False, length=40), nullable=False
    )
    source_ref_id: Mapped[str] = mapped_column(String(160), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    source_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("opportunities.id", ondelete="CASCADE"), nullable=True
    )
    recruitment_post_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("recruitment_posts.id", ondelete="SET NULL"), nullable=True
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("raw_documents.id", ondelete="SET NULL"), nullable=True
    )
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    version_info: Mapped[str | None] = mapped_column(String(120), nullable=True)
    verification_status: Mapped[FieldVerificationStatus] = mapped_column(
        Enum(FieldVerificationStatus, native_enum=False, length=24),
        default=FieldVerificationStatus.UNVERIFIED,
        server_default=FieldVerificationStatus.UNVERIFIED.value,
        nullable=False,
    )

    title: Mapped[str] = mapped_column(String(500), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(80), nullable=False)
    embedding_dim: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding_json: Mapped[list[float]] = mapped_column(
        JSONType, default=list, server_default="[]", nullable=False
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, server_default="{}", nullable=False
    )
    indexed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

