"""Pydantic v2 schemas for Milestone 6 AI Career Assistant, approvals, and RAG indexing."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    AgentRunStatus,
    ApprovalActionType,
    ApprovalStatus,
    AssistantIntent,
    AssistantMessageRole,
)
from app.schemas.common import ORMModel, PaginatedResponse


class ConversationCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str | None = Field(default=None, max_length=200)


class ConversationSummaryResponse(ORMModel):
    id: uuid.UUID
    title: str
    summary_text: str | None
    message_count: int
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(PaginatedResponse):
    items: list[ConversationSummaryResponse]


class AssistantMessageCreateRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    content: str = Field(..., min_length=1, max_length=4000)


class AssistantMessageResponse(ORMModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    role: AssistantMessageRole
    content: str
    intent: AssistantIntent | None
    agent_run_id: uuid.UUID | None
    citations_json: list[dict[str, Any]]
    tool_trace_json: list[dict[str, Any]]
    structured_data_json: dict[str, Any]
    error_message: str | None
    is_llm_generated: bool
    model_provider: str | None
    model_name: str | None
    created_at: datetime


class AssistantApprovalResponse(ORMModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    message_id: uuid.UUID | None
    action_type: ApprovalActionType
    action_summary: str
    payload_json: dict[str, Any]
    payload_hash: str
    status: ApprovalStatus
    expires_at: datetime
    decided_at: datetime | None
    executed_at: datetime | None
    execution_result_json: dict[str, Any] | None
    created_at: datetime


class ConversationDetailResponse(ConversationSummaryResponse):
    messages: list[AssistantMessageResponse] = []
    approvals: list[AssistantApprovalResponse] = []


class AssistantSendMessageResponse(BaseModel):
    message: AssistantMessageResponse
    approval_request: AssistantApprovalResponse | None = None


class AgentRunResponse(ORMModel):
    id: uuid.UUID
    workflow_name: str
    run_type: str
    status: AgentRunStatus
    model_provider: str | None
    model_name: str | None
    input_json: dict[str, Any]
    output_json: dict[str, Any] | None
    error_message: str | None
    tokens_used: int | None
    started_at: datetime
    completed_at: datetime | None


class KnowledgeReindexResponse(BaseModel):
    public_indexed: int
    private_indexed: int
    skipped_ocr_required: int
    vector_backend: str
    embedding_model: str

