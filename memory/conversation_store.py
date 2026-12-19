"""SQLite-backed persistent conversation repository with v0.1 JSON migration support."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ai.schemas import ChatMessage, GenerationStats, ToolCall
from core.context import Conversation
from memory.database import ConversationRecord, DatabaseManager, MessageRecord

logger = logging.getLogger(__name__)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _stats_json(msg: ChatMessage) -> str | None:
    return msg.stats.model_dump_json(exclude_none=True) if msg.stats is not None else None


class SQLiteConversationRepository:
    """Persists conversations and messages in SQLite via SQLAlchemy."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def load_all(self) -> list[Conversation]:
        """Load all persisted conversations ordered by most recently updated."""
        with self._db.session() as session:
            stmt = (
                select(ConversationRecord)
                .options(selectinload(ConversationRecord.messages))
                .order_by(ConversationRecord.updated_at.desc())
            )
            records = session.scalars(stmt).all()
            return [self._to_domain(rec) for rec in records]

    def save_all(self, conversations: list[Conversation]) -> None:
        """Synchronize the full list of conversations into SQLite."""
        incoming_ids = {conv.id for conv in conversations}
        with self._db.session() as session:
            existing_records = session.scalars(
                select(ConversationRecord).options(selectinload(ConversationRecord.messages))
            ).all()
            existing_by_id = {rec.id: rec for rec in existing_records}

            # Remove conversations no longer present
            for rec_id, rec in existing_by_id.items():
                if rec_id not in incoming_ids:
                    session.delete(rec)

            # Upsert incoming conversations
            for conv in conversations:
                rec = existing_by_id.get(conv.id)
                if rec is None:
                    rec = ConversationRecord(
                        id=conv.id,
                        title=conv.title,
                        summary=conv.summary or None,
                        summary_upto=conv.summary_upto,
                        created_at=_ensure_utc(conv.created_at),
                        updated_at=_ensure_utc(conv.updated_at),
                    )
                    session.add(rec)
                else:
                    rec.title = conv.title
                    rec.summary = conv.summary or None
                    rec.summary_upto = conv.summary_upto
                    rec.created_at = _ensure_utc(conv.created_at)
                    rec.updated_at = _ensure_utc(conv.updated_at)

                # Sync messages cleanly when count or contents changed
                if len(rec.messages) != len(conv.messages) or any(
                    r.content != m.content
                    or r.role != m.role
                    or r.stats_json != _stats_json(m)
                    or (r.thinking or "") != m.thinking
                    for r, m in zip(rec.messages, conv.messages, strict=False)
                ):
                    rec.messages.clear()
                    session.flush()
                    for msg in conv.messages:
                        rec.messages.append(self._to_message_record(conv.id, msg))

    def count_conversations(self) -> int:
        """Return the number of persisted conversations."""
        with self._db.session() as session:
            return len(session.scalars(select(ConversationRecord.id)).all())

    def migrate_from_json(self, json_path: Path) -> int:
        """Import legacy v0.1 JSON conversations if SQLite currently has none."""
        if not json_path.exists():
            return 0
        if self.count_conversations() > 0:
            return 0

        try:
            raw = json.loads(json_path.read_text(encoding="utf-8"))
            if not isinstance(raw, list) or not raw:
                return 0
            conversations = [Conversation.model_validate(item) for item in raw]
            non_empty = [c for c in conversations if c.messages]
            if not non_empty:
                return 0
            self.save_all(non_empty)
            logger.info("Migrated %d conversation(s) from %s into SQLite.", len(non_empty), json_path)
            return len(non_empty)
        except Exception as exc:
            logger.warning("Failed migrating legacy conversations from %s: %s", json_path, exc)
            return 0

    @staticmethod
    def _to_message_record(conversation_id: str, msg: ChatMessage) -> MessageRecord:
        tool_calls_json = (
            json.dumps([tc.model_dump(mode="json") for tc in msg.tool_calls], ensure_ascii=False)
            if msg.tool_calls
            else None
        )
        return MessageRecord(
            conversation_id=conversation_id,
            role=msg.role,
            content=msg.content,
            tool_calls_json=tool_calls_json,
            tool_name=msg.tool_name,
            timestamp=_ensure_utc(msg.timestamp),
            stats_json=_stats_json(msg),
            thinking=msg.thinking or None,
        )

    @staticmethod
    def _to_domain(rec: ConversationRecord) -> Conversation:
        messages: list[ChatMessage] = []
        for m in rec.messages:
            tool_calls: list[ToolCall] = []
            if m.tool_calls_json:
                try:
                    raw_calls = json.loads(m.tool_calls_json)
                    tool_calls = [ToolCall.model_validate(tc) for tc in raw_calls]
                except Exception as exc:
                    logger.warning("Ignoring malformed tool_calls_json in message %s: %s", m.id, exc)
            stats: GenerationStats | None = None
            if m.stats_json:
                try:
                    stats = GenerationStats.model_validate_json(m.stats_json)
                except Exception as exc:
                    logger.warning("Ignoring malformed stats_json in message %s: %s", m.id, exc)
            messages.append(
                ChatMessage(
                    role=m.role,  # type: ignore[arg-type]
                    content=m.content,
                    timestamp=_ensure_utc(m.timestamp),
                    tool_calls=tool_calls,
                    tool_name=m.tool_name,
                    stats=stats,
                    thinking=m.thinking or "",
                )
            )
        return Conversation(
            id=rec.id,
            title=rec.title,
            summary=rec.summary or "",
            summary_upto=rec.summary_upto or 0,
            created_at=_ensure_utc(rec.created_at),
            updated_at=_ensure_utc(rec.updated_at),
            messages=messages,
        )
