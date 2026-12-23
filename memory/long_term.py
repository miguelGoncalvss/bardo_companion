"""Long-term persistent memory engine backed by SQLite.

Stores user preferences, explicitly requested information, and important facts while
avoiding saving ordinary chat chatter. Retrieval is structured to plug in vector
embeddings cleanly in future versions.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from knowledge.embedder import Embedder, cosine_many
from memory.database import DatabaseManager, LongTermMemoryRecord, utc_now

logger = logging.getLogger(__name__)

MemoryCategory = Literal["explicit", "preference", "fact", "context"]
MemorySource = Literal["explicit_user", "manual_ui", "assistant_note"]

VALID_CATEGORIES: tuple[MemoryCategory, ...] = ("explicit", "preference", "fact", "context")

# Patterns matching ONLY explicit user instructions to remember something (PT-BR & EN-US).
_EXPLICIT_PATTERNS: list[re.Pattern[str]] = [
    # Portuguese
    re.compile(
        r"^\s*(?:bardo[\s,:-]+)?(?:por favor[\s,]+)?(?:lembre(?:-se)?|lembra)\s+"
        r"(?:(?:em|na)\s+(?:sua\s+)?mem[oó]ria[\s,:-]*)?(?:de\s+que|que|de|:|,)?\s*(.+)$",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"^\s*(?:bardo[\s,:-]+)?(?:por favor[\s,]+)?(?:guarde|salve|salva|guarda)\s+"
        r"(?:isso\s+)?(?:em|na)\s+(?:sua\s+)?mem[oó]ria\s*(?:de\s+que|que|:|-|,)?\s*(.+)$",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"^\s*(?:bardo[\s,:-]+)?(?:por favor[\s,]+)?(?:memorize|memoriza|anote|anota)\s+"
        r"(?:(?:isso\s+)?(?:em|na)\s+(?:sua\s+)?mem[oó]ria[\s,:-]*)?(?:de\s+que|que|:|-|,)?\s*(.+)$",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"^\s*(?:bardo[\s,:-]+)?(?:por favor[\s,]+)?n[aã]o\s+(?:se\s+)?esque[cç]a\s+"
        r"(?:de\s+que|que|de|:|,)\s*(.+)$",
        re.IGNORECASE | re.DOTALL,
    ),
    # English
    re.compile(
        r"^\s*(?:bardo[\s,:-]+)?(?:please[\s,]+)?remember\s+(?:in\s+(?:your\s+)?memory[\s,:-]*)?(?:that|:|,)\s*(.+)$",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"^\s*(?:bardo[\s,:-]+)?(?:please[\s,]+)?(?:save|store)\s+(?:this\s+)?(?:to|in)\s+(?:your\s+)?memory\s*(?:that|:|-|,)?\s*(.+)$",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"^\s*(?:bardo[\s,:-]+)?(?:please[\s,]+)?(?:don'?t|do\s+not)\s+forget\s+(?:that|:|,)\s*(.+)$",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"^\s*(?:bardo[\s,:-]+)?(?:please[\s,]+)?(?:keep\s+in\s+mind|note)\s+(?:in\s+(?:your\s+)?memory[\s,:-]*)?(?:that|:|,)\s*(.+)$",
        re.IGNORECASE | re.DOTALL,
    ),
]

_PREFERENCE_HINTS = re.compile(
    r"\b(prefiro|prefer[eo]?|gosto\s+de|meu\s+favorit[oa]|minha\s+favorit[oa]|"
    r"i\s+prefer|i\s+like|my\s+favorite|always\s+use|sempre\s+use)\b",
    re.IGNORECASE,
)

# Personal statements worth offering to remember (not explicit "remember that…" requests).
_SUGGEST_PREFERENCE = re.compile(
    r"\b(prefiro|gosto\s+(?:muito\s+)?de|n[aã]o\s+gosto\s+de|odeio|adoro|"
    r"meu\s+\w+\s+favorit[oa]|minha\s+\w+\s+favorit[oa]|"
    r"i\s+prefer|i\s+(?:really\s+)?like|i\s+love|i\s+hate|i\s+don'?t\s+like|my\s+favou?rite)\b",
    re.IGNORECASE,
)
_SUGGEST_FACT = re.compile(
    r"\b(meu\s+nome\s+[eé]|me\s+chamo|(?:eu\s+)?moro\s+(?:em|no|na)|trabalho\s+(?:com|como|na|no)|"
    r"sou\s+(?:al[eé]rgic[oa]|desenvolvedor[a]?|programador[a]?|estudante|professor[a]?|vegetarian[oa]|vegan[oa])|"
    r"tenho\s+alergia|meu\s+anivers[aá]rio|"
    r"my\s+name\s+is|i\s+live\s+in|i\s+work\s+(?:as|at|with)|i'?m\s+allergic|my\s+birthday)\b",
    re.IGNORECASE,
)

_STOPWORDS = {
    # PT
    "a", "o", "os", "as", "de", "do", "da", "dos", "das", "em", "no", "na", "nos", "nas",
    "um", "uma", "uns", "umas", "que", "e", "ou", "para", "por", "com", "sem", "se", "eu",
    "voce", "ele", "ela", "meu", "minha", "seu", "sua", "isso", "isto", "esse", "essa",
    "como", "qual", "quais", "sobre", "mais", "muito", "esta", "este", "sao", "ser", "ter",
    # EN
    "the", "an", "and", "or", "to", "of", "in", "on", "for", "with", "at", "by",
    "from", "is", "are", "was", "were", "be", "been", "my", "your", "me", "you", "it",
    "this", "that", "what", "how", "about", "can", "does", "have", "has",
}


def _normalize_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.strip().lower())
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(without_accents.split())


def _tokenize(text: str) -> set[str]:
    norm = _normalize_text(text)
    tokens = re.findall(r"[a-z0-9_]+", norm)
    return {t for t in tokens if len(t) >= 2 and t not in _STOPWORDS}


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class MemoryItem(BaseModel):
    """Domain model representing a stored long-term memory."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    category: MemoryCategory = "explicit"
    content: str
    source: MemorySource = "explicit_user"
    importance: int = Field(default=4, ge=1, le=5)
    tags: list[str] = Field(default_factory=list)
    source_conversation_id: str | None = None
    embedding: list[float] | None = None
    embedding_model: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    last_accessed_at: datetime | None = None
    access_count: int = 0


class LongTermMemory:
    """Persistent long-term memory store with explicit-memory capture and relevance retrieval."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def add_memory(
        self,
        content: str,
        category: MemoryCategory = "explicit",
        importance: int = 4,
        source: MemorySource = "explicit_user",
        tags: list[str] | None = None,
        conversation_id: str | None = None,
    ) -> MemoryItem:
        """Store a new long-term memory or refresh an existing identical memory."""
        cleaned = " ".join(content.strip().split())
        if not cleaned:
            raise ValueError("Memory content cannot be empty.")

        clamped_importance = max(1, min(5, int(importance)))
        normalized = _normalize_text(cleaned)
        clean_tags = sorted({t.strip().lower() for t in (tags or []) if t.strip()})
        now = utc_now()

        with self._db.session() as session:
            existing = session.scalar(
                select(LongTermMemoryRecord).where(
                    LongTermMemoryRecord.normalized_content == normalized
                )
            )
            if existing is not None:
                existing.content = cleaned
                existing.category = category
                existing.importance = max(existing.importance, clamped_importance)
                existing.updated_at = now
                if clean_tags:
                    old_tags = set(self._parse_tags(existing.tags_json))
                    existing.tags_json = json.dumps(sorted(old_tags | set(clean_tags)), ensure_ascii=False)
                session.flush()
                logger.info("Updated existing long-term memory %s", existing.id)
                return self._to_domain(existing)

            record = LongTermMemoryRecord(
                id=uuid.uuid4().hex[:12],
                category=category,
                content=cleaned,
                normalized_content=normalized,
                source=source,
                importance=clamped_importance,
                tags_json=json.dumps(clean_tags, ensure_ascii=False),
                source_conversation_id=conversation_id,
                created_at=now,
                updated_at=now,
            )
            session.add(record)
            session.flush()
            logger.info("Saved new long-term memory %s (category=%s)", record.id, category)
            return self._to_domain(record)

    def get_memory(self, memory_id: str) -> MemoryItem | None:
        with self._db.session() as session:
            rec = session.get(LongTermMemoryRecord, memory_id)
            return self._to_domain(rec) if rec is not None else None

    def list_memories(
        self,
        category: MemoryCategory | None = None,
        search_query: str | None = None,
        limit: int = 200,
    ) -> list[MemoryItem]:
        """List stored long-term memories with optional category and substring filters."""
        with self._db.session() as session:
            stmt = select(LongTermMemoryRecord)
            if category is not None:
                stmt = stmt.where(LongTermMemoryRecord.category == category)
            stmt = stmt.order_by(
                LongTermMemoryRecord.importance.desc(),
                LongTermMemoryRecord.updated_at.desc(),
            )
            records = session.scalars(stmt).all()

        items = [self._to_domain(r) for r in records]
        if search_query and search_query.strip():
            needle = _normalize_text(search_query)
            items = [
                item
                for item in items
                if needle in _normalize_text(item.content)
                or any(needle in _normalize_text(tag) for tag in item.tags)
            ]
        return items[: max(1, limit)]

    def count_memories(self) -> int:
        with self._db.session() as session:
            return len(session.scalars(select(LongTermMemoryRecord.id)).all())

    def update_memory(self, memory_id: str, content: str, importance: int, tags: list[str]) -> MemoryItem | None:
        """Rewrite a memory the user corrected; None when it no longer exists."""
        cleaned = " ".join(content.split())
        if not cleaned:
            raise ValueError("Memory content cannot be empty.")
        normalized = _normalize_text(cleaned)
        with self._db.session() as session:
            record = session.get(LongTermMemoryRecord, memory_id)
            if record is None:
                return None
            same = select(LongTermMemoryRecord).where(
                LongTermMemoryRecord.normalized_content == normalized, LongTermMemoryRecord.id != memory_id
            )
            for twin in session.scalars(same).all():  # it now says what another one said
                session.delete(twin)
            session.flush()
            if record.normalized_content != normalized:
                record.content, record.normalized_content = cleaned, normalized
                record.embedding_json, record.embedding_model = None, None
            record.importance = max(1, min(5, int(importance)))
            record.tags_json = json.dumps(sorted({t.strip().lower() for t in tags if t.strip()}), ensure_ascii=False)
            record.updated_at = utc_now()
            session.flush()
            return self._to_domain(record)

    @staticmethod
    def plain(text: str) -> str:
        """Lower case without accents, as memories are compared."""
        return _normalize_text(text)

    def delete_memory(self, memory_id: str) -> bool:
        """Delete an individual long-term memory by ID."""
        with self._db.session() as session:
            rec = session.get(LongTermMemoryRecord, memory_id)
            if rec is None:
                return False
            session.delete(rec)
            logger.info("Deleted long-term memory %s", memory_id)
            return True

    def merge_memories(self, keep_id: str, remove_ids: list[str]) -> MemoryItem | None:
        """Fold duplicates into ``keep_id``: highest importance, all tags, summed use counts."""
        with self._db.session() as session:
            keep = session.get(LongTermMemoryRecord, keep_id)
            if keep is None:
                return None
            tags = set(self._parse_tags(keep.tags_json))
            for rec_id in remove_ids:
                other = session.get(LongTermMemoryRecord, rec_id)
                if other is None or other.id == keep_id:
                    continue
                keep.importance = max(keep.importance, other.importance)
                keep.access_count += other.access_count
                tags |= set(self._parse_tags(other.tags_json))
                session.delete(other)
            keep.tags_json = json.dumps(sorted(tags), ensure_ascii=False)
            keep.updated_at = utc_now()
            session.flush()
            logger.info("Merged %d duplicate memories into %s", len(remove_ids), keep_id)
            return self._to_domain(keep)

    def clear_all(self) -> int:
        """Delete all stored long-term memories and return count removed."""
        with self._db.session() as session:
            records = session.scalars(select(LongTermMemoryRecord)).all()
            count = len(records)
            for rec in records:
                session.delete(rec)
            return count

    # Cosine above which a memory counts as "about" the query, and the weight that turns
    # similarity into score points (defaults; calibrated per model in knowledge/embedder.py — scores bunch up
    # between ~0.45 and ~0.75).
    # Defaults; the embedder's own calibrated cut-offs are used when it provides them.
    SEMANTIC_FLOOR = 0.5
    SEMANTIC_MATCH = 0.58
    SEMANTIC_WEIGHT = 20.0

    def retrieve_relevant(
        self,
        query: str,
        max_items: int = 8,
        embedder: Embedder | None = None,
    ) -> list[MemoryItem]:
        """Retrieve the long-term memories most relevant to a user prompt.

        Hybrid scoring: meaning (embedding cosine, when an ``embedder`` is available),
        shared keywords, importance and category. Any embedding failure falls back to
        keywords only, so recall never breaks because Ollama's embedding model is missing.
        """
        if max_items <= 0:
            return []

        query_tokens = _tokenize(query)
        now = utc_now()

        with self._db.session() as session:
            records = session.scalars(select(LongTermMemoryRecord)).all()
            if not records:
                return []

            if len(records) <= max_items:
                # They all fit: nothing to choose, so no waiting for the embedding model.
                everything = sorted(
                    records, key=lambda r: (r.importance, _ensure_utc(r.updated_at) or now), reverse=True
                )
                for rec in everything:
                    rec.last_accessed_at = now
                    rec.access_count += 1
                return [self._to_domain(rec) for rec in everything]

            # A cold model takes up to half a minute to load; words alone do for one message.
            usable = embedder if embedder is not None and embedder.ready() else None
            similarities = self._semantic_similarities(query, records, usable) if usable else {}
            floor = getattr(embedder, "floor", self.SEMANTIC_FLOOR)
            match = getattr(embedder, "match", self.SEMANTIC_MATCH)

            scored: list[tuple[float, LongTermMemoryRecord]] = []
            for rec in records:
                mem_tokens = _tokenize(rec.content)
                overlap = len(query_tokens & mem_tokens) if query_tokens else 0
                category_boost = 1.25 if rec.category in ("explicit", "preference") else 0.7
                similarity = similarities.get(rec.id, 0.0)
                semantic_bonus = max(0.0, similarity - floor) * self.SEMANTIC_WEIGHT
                score = (overlap * 3.0) + (rec.importance * 0.65) + category_boost + semantic_bonus
                # Include memories that match the query (words or meaning) or are high-priority profile facts
                if (
                    overlap > 0
                    or similarity >= match
                    or rec.importance >= 4
                    or rec.category in ("explicit", "preference")
                ):
                    scored.append((score, rec))

            scored.sort(
                key=lambda pair: (pair[0], _ensure_utc(pair[1].updated_at) or now),
                reverse=True,
            )
            chosen = [rec for _score, rec in scored[:max_items]]
            for rec in chosen:
                rec.last_accessed_at = now
                rec.access_count += 1

            return [self._to_domain(rec) for rec in chosen]

    @staticmethod
    def _semantic_similarities(
        query: str,
        records: Sequence[LongTermMemoryRecord],
        embedder: Embedder,
    ) -> dict[str, float]:
        """Cosine similarity per memory id; embeds (and stores) any missing vectors first."""
        try:
            stale = [r for r in records if not r.embedding_json or r.embedding_model != embedder.model]
            if stale:
                vectors = embedder.embed_documents([r.content for r in stale])
                for rec, vector in zip(stale, vectors, strict=True):
                    rec.embedding_json = json.dumps(vector)
                    rec.embedding_model = embedder.model
            query_vector = embedder.embed_query(query)
            matrix = [json.loads(r.embedding_json or "[]") for r in records]
            return {rec.id: sim for rec, sim in zip(records, cosine_many(query_vector, matrix), strict=True)}
        except Exception as exc:
            logger.warning("Semantic memory search unavailable, using keywords only: %s", exc)
            return {}

    @staticmethod
    def detect_explicit_memory_request(user_text: str) -> tuple[str, MemoryCategory] | None:
        """Detect explicit requests to remember information in Portuguese or English.

        Returns (extracted_content, category) or None for ordinary conversational messages.
        """
        text = user_text.strip()
        if not text:
            return None

        for pattern in _EXPLICIT_PATTERNS:
            match = pattern.match(text)
            if match:
                extracted = match.group(1).strip().strip(" \"'“”")
                # Trim trailing punctuation cleanly only if trivial, keep full meaning
                extracted = extracted.rstrip()
                if len(extracted) < 3:
                    return None
                category: MemoryCategory = (
                    "preference" if _PREFERENCE_HINTS.search(extracted) else "explicit"
                )
                return extracted, category
        return None

    def suggest_memory(self, user_text: str) -> tuple[str, MemoryCategory] | None:
        """A personal preference/fact in an ordinary message, worth offering to remember.

        Returns (sentence, category) or None: questions, explicit "remember that…"
        requests (saved automatically elsewhere) and already stored facts are skipped.
        """
        text = " ".join(user_text.split())
        if not text or self.detect_explicit_memory_request(text) is not None:
            return None
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
            candidate = sentence.strip().strip(" \"'“”")
            if len(candidate) < 8 or candidate.endswith("?") or len(candidate) > 220:
                continue
            category: MemoryCategory | None = None
            if _SUGGEST_PREFERENCE.search(candidate):
                category = "preference"
            elif _SUGGEST_FACT.search(candidate):
                category = "fact"
            if category is None:
                continue
            normalized = _normalize_text(candidate.rstrip(".!"))
            with self._db.session() as session:
                exists = session.scalar(
                    select(LongTermMemoryRecord.id).where(LongTermMemoryRecord.normalized_content == normalized)
                )
            if exists is None:
                return candidate.rstrip(".!"), category
        return None

    @staticmethod
    def format_for_prompt(memories: list[MemoryItem]) -> str:
        """Format recalled memories cleanly for system prompt injection."""
        if not memories:
            return ""
        lines = [
            "Stored long-term user memories (use naturally when helpful, "
            "do not mention storage internals unless asked):"
        ]
        for mem in memories:
            lines.append(f"- [{mem.category}] {mem.content}")
        return "\n".join(lines)

    @staticmethod
    def _parse_tags(raw: str) -> list[str]:
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                return [str(x) for x in data]
        except Exception:
            pass
        return []

    @classmethod
    def _to_domain(cls, rec: LongTermMemoryRecord) -> MemoryItem:
        embedding: list[float] | None = None
        if rec.embedding_json:
            try:
                parsed = json.loads(rec.embedding_json)
                if isinstance(parsed, list):
                    embedding = [float(v) for v in parsed]
            except Exception:
                embedding = None

        category: MemoryCategory = (
            rec.category if rec.category in VALID_CATEGORIES else "explicit"  # type: ignore[assignment]
        )
        source: MemorySource = (
            rec.source
            if rec.source in ("explicit_user", "manual_ui", "assistant_note")
            else "explicit_user"  # type: ignore[assignment]
        )
        return MemoryItem(
            id=rec.id,
            category=category,
            content=rec.content,
            source=source,
            importance=rec.importance,
            tags=cls._parse_tags(rec.tags_json),
            source_conversation_id=rec.source_conversation_id,
            embedding=embedding,
            embedding_model=rec.embedding_model,
            created_at=_ensure_utc(rec.created_at) or utc_now(),
            updated_at=_ensure_utc(rec.updated_at) or utc_now(),
            last_accessed_at=_ensure_utc(rec.last_accessed_at),
            access_count=rec.access_count,
        )
