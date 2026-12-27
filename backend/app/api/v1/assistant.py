"""Authenticated AI Career Assistant, approvals, runs, and RAG reindex API endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.models.auth import User
from app.schemas.assistant import (
    AgentRunResponse,
    AssistantApprovalResponse,
    AssistantMessageCreateRequest,
    AssistantMessageResponse,
    AssistantSendMessageResponse,
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationSummaryResponse,
    KnowledgeReindexResponse,
)
from app.services.approval_service import ApprovalService
from app.services.assistant_service import AssistantService, assistant_rate_limiter
from app.services.rag_service import CareerKnowledgeService

router = APIRouter(prefix="/assistant", tags=["AI Career Assistant"])


@router.post("/conversations", response_model=ConversationSummaryResponse, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreateRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationSummaryResponse:
    conv = AssistantService(db).create_conversation(current_user, title=(payload.title if payload else None))
    return ConversationSummaryResponse.model_validate(conv)


@router.get("/conversations", response_model=ConversationListResponse)
def list_conversations(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationListResponse:
    rows, total = AssistantService(db).list_conversations(current_user, limit=limit, offset=offset)
    return ConversationListResponse(
        items=[ConversationSummaryResponse.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailResponse)
def get_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    conv = AssistantService(db).get_conversation(current_user, conversation_id)
    return ConversationDetailResponse.model_validate(conv)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    AssistantService(db).delete_conversation(current_user, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/conversations/{conversation_id}/messages", response_model=list[AssistantMessageResponse])
def list_conversation_messages(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AssistantMessageResponse]:
    rows = AssistantService(db).list_messages(current_user, conversation_id)
    return [AssistantMessageResponse.model_validate(r) for r in rows]


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=AssistantSendMessageResponse,
    status_code=status.HTTP_201_CREATED,
)
def send_message(
    conversation_id: uuid.UUID,
    payload: AssistantMessageCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AssistantSendMessageResponse:
    assistant_rate_limiter.check_or_raise(current_user.id, settings)
    msg, approval = AssistantService(db, settings=settings).send_message(
        current_user, conversation_id, payload.content
    )
    return AssistantSendMessageResponse(
        message=AssistantMessageResponse.model_validate(msg),
        approval_request=AssistantApprovalResponse.model_validate(approval) if approval else None,
    )


@router.get("/runs/{run_id}", response_model=AgentRunResponse)
def get_agent_run(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AgentRunResponse:
    run = AssistantService(db).get_run(current_user, run_id)
    return AgentRunResponse.model_validate(run)


@router.post("/approvals/{approval_id}/approve", response_model=AssistantApprovalResponse)
def approve_action(
    approval_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssistantApprovalResponse:
    row = ApprovalService(db).approve_and_execute(current_user, approval_id)
    return AssistantApprovalResponse.model_validate(row)


@router.post("/approvals/{approval_id}/reject", response_model=AssistantApprovalResponse)
def reject_action(
    approval_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssistantApprovalResponse:
    row = ApprovalService(db).reject(current_user, approval_id)
    return AssistantApprovalResponse.model_validate(row)


@router.post("/knowledge/reindex", response_model=KnowledgeReindexResponse)
def reindex_knowledge(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> KnowledgeReindexResponse:
    rag = CareerKnowledgeService(db, settings=settings)
    counts = rag.reindex_for_user(current_user)
    return KnowledgeReindexResponse(
        **counts,
        vector_backend="postgresql_json_cosine (pgvector unavailable in postgres:16-alpine)",
        embedding_model=rag.embedder.model_name,
    )

