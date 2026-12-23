"""SQLAlchemy 2.0 + SQLite schema and database session management for Bardo.

Designed with dedicated embedding metadata columns to support future semantic search
without breaking schema compatibility.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from config.settings import get_default_data_dir
from memory.migrations import apply_migrations

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base for all Bardo SQLite tables."""


class ConversationRecord(Base):
    """Persistent chat conversation header."""

    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    # Added by migration v3.
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_upto: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # migration v5
    workspace: Mapped[str | None] = mapped_column(Text, nullable=True)  # migration v7
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True, nullable=False
    )

    messages: Mapped[list[MessageRecord]] = relationship(
        "MessageRecord",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="MessageRecord.id.asc()",
    )


class MessageRecord(Base):
    """Individual message belonging to a persistent conversation."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    tool_calls_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    tool_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Added by migration v1/v2 (see memory/migrations.py).
    stats_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    thinking: Mapped[str | None] = mapped_column(Text, nullable=True)
    images_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    sources_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # migration v4
    files_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # migration v6
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    conversation: Mapped[ConversationRecord] = relationship(
        "ConversationRecord",
        back_populates="messages",
    )


class LongTermMemoryRecord(Base):
    """Explicitly saved facts, preferences, and persistent knowledge about the user.

    Includes nullable embedding columns to support semantic search in future releases.
    """

    __tablename__ = "long_term_memories"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    category: Mapped[str] = mapped_column(String(32), default="explicit", index=True, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_content: Mapped[str] = mapped_column(Text, index=True, nullable=False)
    source: Mapped[str] = mapped_column(String(64), default="explicit_user", nullable=False)
    importance: Mapped[int] = mapped_column(Integer, default=4, index=True, nullable=False)
    tags_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    source_conversation_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    embedding_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True, nullable=False
    )
    last_accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    access_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class ToolAuditRecord(Base):
    """Persistent audit log entry for every tool execution, denial, or block."""

    __tablename__ = "tool_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tool_name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    arguments_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    conversation_id: Mapped[str | None] = mapped_column(
        String(64),
        index=True,
        nullable=True,
    )
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True, nullable=False
    )


class KnowledgeDocumentRecord(Base):
    """A file indexed into the local knowledge base (v0.5)."""

    __tablename__ = "kb_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    path: Mapped[str] = mapped_column(Text, unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mtime: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    embedding_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    indexed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    chunks: Mapped[list[KnowledgeChunkRecord]] = relationship(
        "KnowledgeChunkRecord",
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="KnowledgeChunkRecord.ordinal.asc()",
    )


class KnowledgeChunkRecord(Base):
    """One searchable passage of an indexed document, with its embedding."""

    __tablename__ = "kb_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("kb_documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    ordinal: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # float32 vector bytes (array('f').tobytes()); None until embedded.
    embedding: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)

    document: Mapped[KnowledgeDocumentRecord] = relationship("KnowledgeDocumentRecord", back_populates="chunks")


class MessageEmbeddingRecord(Base):
    """Embedding of a stored chat message, for searching past conversations."""

    __tablename__ = "message_embeddings"

    message_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True
    )
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    vector: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class ActivityRecord(Base):
    """One entry of the activity feed shown on the Home page (v0.4)."""

    __tablename__ = "activity_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_key: Mapped[str] = mapped_column(String(128), nullable=False)
    state: Mapped[str] = mapped_column(String(32), default="idle", nullable=False)
    params_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    # Local wall-clock time, as displayed.
    timestamp: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class NotebookRecord(Base):
    """A sticky note: words, maybe a task to tick, maybe a time to be reminded of."""

    __tablename__ = "notebook"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    task: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    done: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True, nullable=True)
    repeat: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    color: Mapped[str] = mapped_column(String(16), default="yellow", nullable=False)
    position: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    notified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class PrinterRecord(Base):
    """The user's 3D printer, what its parts cost and how worn they are."""

    __tablename__ = "printers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    life_hours: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    watts: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    display_price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    display_life: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    display_hours: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    film_price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    film_life: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    film_layers: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_hours: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    layer_mm: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    layer_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)


class ResinRecord(Base):
    __tablename__ = "resins"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    color: Mapped[str] = mapped_column(String(16), default="grey", nullable=False)
    price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    bottle_ml: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    stock_ml: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)


class PrintJobRecord(Base):
    """A 3D printing job on its way through the production board."""

    __tablename__ = "print_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    client: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    stage: Mapped[str] = mapped_column(String(16), default="todo", index=True, nullable=False)
    position: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    printer_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    resin_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ml: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    minutes: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    layers: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    pieces: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    price: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    cost: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    counted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    picture: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failures: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class DatabaseManager:
    """Manages SQLite engine lifecycle, schema initialization, and transactional sessions."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        if db_path is None:
            resolved = get_default_data_dir() / "bardo.db"
            self._db_path: Path | None = resolved
            url = f"sqlite:///{resolved.as_posix()}"
        elif str(db_path) == ":memory:":
            self._db_path = None
            url = "sqlite:///:memory:"
        else:
            resolved = Path(db_path)
            resolved.parent.mkdir(parents=True, exist_ok=True)
            self._db_path = resolved
            url = f"sqlite:///{resolved.as_posix()}"

        self._engine: Engine = create_engine(
            url,
            future=True,
            connect_args={"check_same_thread": False},
        )
        event.listen(self._engine, "connect", self._configure_sqlite_connection)
        self._session_factory = sessionmaker(
            bind=self._engine,
            expire_on_commit=False,
            class_=Session,
        )
        self.initialize()

    @staticmethod
    def _configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA journal_mode=WAL;")
        finally:
            cursor.close()

    @property
    def db_path(self) -> Path | None:
        return self._db_path

    def initialize(self) -> None:
        """Create missing tables, then migrate older schemas (adds new columns)."""
        with self._engine.connect() as conn:
            had_tables = bool(
                conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            )
        Base.metadata.create_all(self._engine)
        self.schema_version = apply_migrations(self._engine, self._db_path, fresh=not had_tables)
        logger.info("SQLite memory database initialized (%s)", self._db_path or ":memory:")

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Yield a transactional SQLAlchemy session with automatic commit/rollback."""
        db_session = self._session_factory()
        try:
            yield db_session
            db_session.commit()
        except Exception:
            db_session.rollback()
            raise
        finally:
            db_session.close()

    def close(self) -> None:
        """Dispose database engine and release file handles."""
        self._engine.dispose()
