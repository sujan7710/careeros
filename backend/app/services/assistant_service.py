"""Conversation persistence, ownership enforcement, and Redis-backed assistant rate limiting."""

import time
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.core.exceptions import NotFoundError
from app.models.assistant import AssistantApproval, AssistantConversation, AssistantMessage
from app.models.audit import AgentRun
from app.models.auth import User
from app.services.assistant_graph import CareerAssistantGraph
from app.services.llm_provider import LLMProvider

_RATE_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
local count = redis.call('ZCARD', key)
if count >= limit then
  return 0
end
redis.call('ZADD', key, now, ARGV[4])
redis.call('EXPIRE', key, window + 5)
return 1
"""


class AssistantRateLimiter:
    """Per-user sliding-window rate limiter using atomic Redis Lua with local fallback."""

    def __init__(self) -> None:
        self._local: dict[str, list[float]] = {}

    def check_or_raise(self, user_id: uuid.UUID, settings: Settings | None = None) -> None:
        cfg = settings or get_settings()
        limit = cfg.assistant_rate_limit_per_minute
        window = 60.0
        now = time.time()
        key = f"careeros:assistant:rl:{user_id}"

        try:
            import redis
            r = redis.from_url(cfg.redis_url, socket_connect_timeout=0.5, socket_timeout=0.5)
            allowed = r.eval(_RATE_LUA, 1, key, now, window, limit, f"{now}:{uuid.uuid4().hex[:8]}")
            if int(allowed) == 0:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Assistant message rate limit exceeded. Please wait before retrying.",
                    headers={"Retry-After": "60"},
                )
            return
        except HTTPException:
            raise
        except Exception:
            # Local fallback in dev/test when Redis is momentarily unreachable
            bucket = [t for t in self._local.get(key, []) if now - t < window]
            if len(bucket) >= limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Assistant message rate limit exceeded. Please wait before retrying.",
                    headers={"Retry-After": "60"},
                )
            bucket.append(now)
            self._local[key] = bucket


assistant_rate_limiter = AssistantRateLimiter()


class AssistantService:
    def __init__(self, db: Session, *, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()

    def create_conversation(self, user: User, *, title: str | None = None) -> AssistantConversation:
        conv = AssistantConversation(
            user_id=user.id,
            title=(title or "").strip()[:200] or "New Career Chat",
        )
        self.db.add(conv)
        self.db.commit()
        self.db.refresh(conv)
        return conv

    def list_conversations(
        self, user: User, *, limit: int = 30, offset: int = 0
    ) -> tuple[list[AssistantConversation], int]:
        total = int(
            self.db.scalar(
                select(func.count(AssistantConversation.id)).where(
                    AssistantConversation.user_id == user.id
                )
            )
            or 0
        )
        rows = list(
            self.db.scalars(
                select(AssistantConversation)
                .where(AssistantConversation.user_id == user.id)
                .order_by(AssistantConversation.updated_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return rows, total

    def get_conversation(self, user: User, conversation_id: uuid.UUID) -> AssistantConversation:
        conv = self.db.scalars(
            select(AssistantConversation)
            .where(
                AssistantConversation.id == conversation_id,
                AssistantConversation.user_id == user.id,
            )
            .options(
                selectinload(AssistantConversation.messages),
                selectinload(AssistantConversation.approvals),
            )
        ).first()
        if conv is None:
            raise NotFoundError(f"Conversation {conversation_id} was not found.")
        return conv

    def delete_conversation(self, user: User, conversation_id: uuid.UUID) -> None:
        conv = self.get_conversation(user, conversation_id)
        self.db.delete(conv)
        self.db.commit()

    def list_messages(self, user: User, conversation_id: uuid.UUID) -> list[AssistantMessage]:
        self.get_conversation(user, conversation_id)
        return list(
            self.db.scalars(
                select(AssistantMessage)
                .where(
                    AssistantMessage.conversation_id == conversation_id,
                    AssistantMessage.user_id == user.id,
                )
                .order_by(AssistantMessage.created_at)
            ).all()
        )

    def send_message(
        self,
        user: User,
        conversation_id: uuid.UUID,
        content: str,
        *,
        provider: LLMProvider | None = None,
    ) -> tuple[AssistantMessage, AssistantApproval | None]:
        self.get_conversation(user, conversation_id)
        graph = CareerAssistantGraph(self.db, user, settings=self.settings, provider=provider)
        state = graph.invoke(conversation_id=conversation_id, user_message=content)
        msg_id = uuid.UUID(state["assistant_message_id"])
        assistant_msg = self.db.get(AssistantMessage, msg_id)
        approval = None
        if state.get("created_approval_id"):
            approval = self.db.get(AssistantApproval, uuid.UUID(state["created_approval_id"]))
        assert assistant_msg is not None
        return assistant_msg, approval

    def get_run(self, user: User, run_id: uuid.UUID) -> AgentRun:
        run = self.db.scalars(
            select(AgentRun).where(
                AgentRun.id == run_id,
                AgentRun.triggered_by == str(user.id),
            )
        ).first()
        if run is None:
            raise NotFoundError(f"Agent run {run_id} was not found.")
        return run

