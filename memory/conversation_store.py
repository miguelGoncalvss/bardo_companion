"""SQLite-backed persistent conversation repository with v0.1 JSON migration support."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import selectinload

from ai.schemas import ChatMessage, GenerationStats, Source, ToolCall
from core.context import Conversation
from memory.database import ConversationRecord, DatabaseManager, MessageRecord

logger = logging.getLogger(__name__)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


# Message columns an in-place update may change.
_EDITABLE_COLUMNS = (
    "content",
    "tool_calls_json",
    "tool_name",
    "stats_json",
    "thinking",
    "images_json",
    "sources_json",
    "files_json",
)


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
                existing = existing_by_id.get(conv.id)
                if existing is not None:
                    rec = existing
                else:
                    rec = ConversationRecord(
                        id=conv.id,
                        title=conv.title,
                        summary=conv.summary or None,
                        summary_upto=conv.summary_upto,
                        created_at=_ensure_utc(conv.created_at),
                        updated_at=_ensure_utc(conv.updated_at),
                    )
                    session.add(rec)
                rec.workspace = conv.workspace or None
                if existing is not None:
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

    # ----- incremental API (used by ContextManager) -------------------------

    def load_index(self) -> list[Conversation]:
        """Conversations without their messages (loaded on demand), newest first."""
        with self._db.session() as session:
            counts = (
                select(MessageRecord.conversation_id, func.count(MessageRecord.id).label("n"))
                .group_by(MessageRecord.conversation_id)
                .subquery()
            )
            rows = session.execute(
                select(ConversationRecord, counts.c.n)
                .outerjoin(counts, counts.c.conversation_id == ConversationRecord.id)
                .order_by(ConversationRecord.updated_at.desc())
            ).all()
            conversations = []
            for rec, count in rows:
                conv = self._conversation_meta(rec)
                conv.message_count = int(count or 0)
                conv.messages_loaded = False
                conversations.append(conv)
            return conversations

    def load_messages(self, conversation_id: str) -> list[ChatMessage]:
        with self._db.session() as session:
            records = session.scalars(
                select(MessageRecord)
                .where(MessageRecord.conversation_id == conversation_id)
                .order_by(MessageRecord.id.asc())
            ).all()
            return [self._message_to_domain(m) for m in records]

    def append_message(self, conv: Conversation, message: ChatMessage) -> None:
        """Insert one message (and create/update its conversation row)."""
        with self._db.session() as session:
            rec = session.get(ConversationRecord, conv.id)
            if rec is None:
                rec = ConversationRecord(id=conv.id, created_at=_ensure_utc(conv.created_at))
                session.add(rec)
            self._apply_meta(rec, conv)
            record = self._to_message_record(conv.id, message)
            session.add(record)
            session.flush()
            message.record_id = record.id

    def update_message(self, message: ChatMessage) -> None:
        if message.record_id is None:
            return
        with self._db.session() as session:
            record = session.get(MessageRecord, message.record_id)
            if record is None:
                return
            fresh = self._to_message_record(record.conversation_id, message)
            for column in _EDITABLE_COLUMNS:
                setattr(record, column, getattr(fresh, column))

    def update_conversation(self, conv: Conversation) -> None:
        """Title / summary / timestamps. Empty conversations are never created."""
        with self._db.session() as session:
            rec = session.get(ConversationRecord, conv.id)
            if rec is not None:
                self._apply_meta(rec, conv)

    def delete_conversation(self, conversation_id: str) -> None:
        with self._db.session() as session:
            session.execute(delete(MessageRecord).where(MessageRecord.conversation_id == conversation_id))
            session.execute(delete(ConversationRecord).where(ConversationRecord.id == conversation_id))

    def search_ids(self, text: str, limit: int = 200) -> set[str]:
        """Ids of conversations whose title or any message contains ``text`` (case-insensitive)."""
        pattern = f"%{text.strip()}%"
        with self._db.session() as session:
            by_title = session.scalars(
                select(ConversationRecord.id).where(ConversationRecord.title.ilike(pattern)).limit(limit)
            ).all()
            by_message = session.scalars(
                select(MessageRecord.conversation_id)
                .where(MessageRecord.role.in_(("user", "assistant")), MessageRecord.content.ilike(pattern))
                .distinct()
                .limit(limit)
            ).all()
        return set(by_title) | set(by_message)

    def delete_messages(self, conv: Conversation, record_ids: list[int]) -> None:
        """Remove stored messages (regenerate / edit) and refresh the conversation row."""
        with self._db.session() as session:
            if record_ids:
                session.execute(delete(MessageRecord).where(MessageRecord.id.in_(record_ids)))
            rec = session.get(ConversationRecord, conv.id)
            if rec is not None:
                self._apply_meta(rec, conv)

    # Clearing empties the conversation; empty conversations are not kept.
    clear_conversation = delete_conversation

    @staticmethod
    def _apply_meta(rec: ConversationRecord, conv: Conversation) -> None:
        rec.title = conv.title
        rec.summary = conv.summary or None
        rec.summary_upto = conv.summary_upto
        rec.pinned = conv.pinned
        rec.workspace = conv.workspace or None
        rec.updated_at = _ensure_utc(conv.updated_at)

    @staticmethod
    def _conversation_meta(rec: ConversationRecord) -> Conversation:
        return Conversation(
            id=rec.id,
            title=rec.title,
            summary=rec.summary or "",
            summary_upto=rec.summary_upto or 0,
            pinned=bool(rec.pinned),
            workspace=rec.workspace or "",
            created_at=_ensure_utc(rec.created_at),
            updated_at=_ensure_utc(rec.updated_at),
        )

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
            images_json=json.dumps(msg.images, ensure_ascii=False) if msg.images else None,
            sources_json=json.dumps([s.model_dump() for s in msg.sources], ensure_ascii=False) if msg.sources else None,
            files_json=json.dumps(msg.files, ensure_ascii=False) if msg.files else None,
        )

    @staticmethod
    def _message_to_domain(m: MessageRecord) -> ChatMessage:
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
        images: list[str] = []
        if m.images_json:
            try:
                images = [str(p) for p in json.loads(m.images_json)]
            except Exception as exc:
                logger.warning("Ignoring malformed images_json in message %s: %s", m.id, exc)
        sources: list[Source] = []
        if m.sources_json:
            try:
                sources = [Source.model_validate(item) for item in json.loads(m.sources_json)]
            except Exception as exc:
                logger.warning("Ignoring malformed sources_json in message %s: %s", m.id, exc)
        files: list[str] = []
        if m.files_json:
            try:
                files = [str(p) for p in json.loads(m.files_json)]
            except Exception as exc:
                logger.warning("Ignoring malformed files_json in message %s: %s", m.id, exc)
        return ChatMessage(
            files=files,
            sources=sources,
            role=m.role,  # type: ignore[arg-type]
            content=m.content,
            timestamp=_ensure_utc(m.timestamp),
            tool_calls=tool_calls,
            tool_name=m.tool_name,
            stats=stats,
            thinking=m.thinking or "",
            images=images,
            record_id=m.id,
        )

    @classmethod
    def _to_domain(cls, rec: ConversationRecord) -> Conversation:
        conv = cls._conversation_meta(rec)
        conv.messages = [cls._message_to_domain(m) for m in rec.messages]
        conv.message_count = len(conv.messages)
        return conv
