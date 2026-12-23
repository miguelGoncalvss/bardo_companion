"""Local knowledge base: index folders of documents and search them by meaning + keywords.

Indexing is incremental (only new/changed files are re-read and re-embedded; deleted
files are dropped). Vectors are stored as float32 bytes in SQLite and kept in an
in-memory matrix for fast search. Without an embedder the search is keyword-only.
"""

from __future__ import annotations

import array
import logging
import math
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select

from knowledge.documents import PAGE_MARK, chunk_text, iter_supported_files, read_text, strip_page_marks
from knowledge.embedder import Embedder, cosine_many, cosine_rows, unit_rows
from memory.database import (
    DatabaseManager,
    KnowledgeChunkRecord,
    KnowledgeDocumentRecord,
    MessageEmbeddingRecord,
    MessageRecord,
    utc_now,
)
from memory.long_term import _tokenize

logger = logging.getLogger(__name__)

# Reciprocal-rank fusion constant: how much a top position counts against a lower one.
RRF_K = 60

ProgressCallback = Callable[[int, int, str], None]  # done, total, current file


def _pack(vector: list[float]) -> bytes:
    return array.array("f", vector).tobytes()


def _unpack(blob: bytes) -> list[float]:
    values = array.array("f")
    values.frombytes(blob)
    return values.tolist()


@dataclass
class SearchHit:
    path: str
    title: str
    text: str
    score: float
    ordinal: int = 0
    page: int | None = None  # PDF page the passage starts on (documents indexed with page marks)


@dataclass
class IndexReport:
    scanned: int = 0
    indexed: int = 0
    unchanged: int = 0
    removed: int = 0
    failed: int = 0
    chunks: int = 0
    cancelled: bool = False
    errors: list[str] = field(default_factory=list)


@dataclass
class KnowledgeStats:
    documents: int
    chunks: int
    last_indexed: datetime | None


def _inside(path: str, roots: list[Path]) -> bool:
    """Whether ``path`` (a resolved path string) is inside one of ``roots``."""
    candidate = Path(path)
    return any(candidate.is_relative_to(root) for root in roots)


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _too_big(roots: list[Path]) -> list[Path]:
    """Supported files the size limit leaves out (so the queue can say why)."""
    from knowledge.documents import MAX_FILE_BYTES, SUPPORTED_EXTENSIONS

    found: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            supported = path.suffix.lower() in SUPPORTED_EXTENSIONS and not path.is_symlink() and path.is_file()
            if supported and _size(path) > MAX_FILE_BYTES:
                found.append(path)
    return found


class KnowledgeBase:
    """Indexes user-chosen folders and answers semantic/keyword searches over them."""

    # Below this cosine a passage only counts if it also shares keywords with the query.
    MIN_SIMILARITY = 0.5

    def __init__(self, db: DatabaseManager, embedder: Embedder | None = None) -> None:
        self._db = db
        self._embedder = embedder
        self._lock = threading.Lock()
        self._cache: tuple[list[int], Any] | None = None  # passage ids and their unit_rows matrix
        # Passage ids, which passages hold each word (positions in the ids), words per passage.
        self._kw_cache: tuple[list[int], dict[str, array.array], array.array] | None = None

    def _min_similarity(self) -> float:
        return getattr(self._embedder, "floor", self.MIN_SIMILARITY)

    def set_embedder(self, embedder: Embedder | None) -> None:
        self._embedder = embedder
        self._cache = None
        self._kw_cache = None

    # ----- indexing --------------------------------------------------------

    def index(
        self,
        directories: list[str],
        progress: ProgressCallback | None = None,
        cancel: threading.Event | None = None,
        events=None,
    ) -> IndexReport:
        """(Re)index ``directories``; returns what changed.

        ``events(kind, file_name, detail)`` reports each file for the indexing queue:
        "queue" (detail: [(name, bytes)…] in order), "skipped" (bytes: over the size
        limit), "unchanged", "start", "ocr" ((page, pages)), "embed" ((batch, batches)),
        "done" (chunks) and "failed" (error).
        """
        report = IndexReport()

        def notify(kind: str, name: str, detail: object = None) -> None:
            if events is not None:
                events(kind, name, detail)

        roots = [Path(d).expanduser().resolve() for d in directories if d.strip()]
        # A folder inside another listed folder must not index its files twice.
        unique: dict[str, Path] = {}
        for root in roots:
            if root.is_dir():
                for path in iter_supported_files(root):
                    unique.setdefault(str(path.resolve()), path)
        files = list(unique.values())
        report.scanned = len(files)
        notify("queue", "", [(p.name, _size(p)) for p in files])
        for big in _too_big(roots):
            notify("skipped", big.name, _size(big))
        model = self._embedder.model if self._embedder else None

        with self._db.session() as session:
            known = {d.path: d for d in session.scalars(select(KnowledgeDocumentRecord)).all()}

        seen: set[str] = set()
        for done, path in enumerate(files, start=1):
            if cancel is not None and cancel.is_set():
                report.cancelled = True
                break
            key = str(path.resolve())
            seen.add(key)
            if progress:
                progress(done, len(files), path.name)
            try:
                stat = path.stat()
            except OSError:
                continue
            existing = known.get(key)
            if (
                existing is not None
                and existing.mtime == stat.st_mtime
                and existing.size_bytes == stat.st_size
                and existing.embedding_model == model
            ):
                report.unchanged += 1
                notify("unchanged", path.name)
                continue
            notify("start", path.name)
            ocr_progress = self._ocr_progress(progress, done, len(files), path.name)

            def on_page(page: int, pages: int, _name: str = path.name, _forward=ocr_progress) -> None:
                if _forward is not None:
                    _forward(page, pages)
                notify("ocr", _name, (page, pages))

            try:
                text = read_text(path, ocr=True, on_page=on_page, cancel=cancel, page_marks=True)
                if cancel is not None and cancel.is_set():
                    report.cancelled = True  # pages read so far stay in the OCR cache
                    break
                chunks = chunk_text(text)
                vectors = (
                    self._embed(chunks, lambda i, n, _name=path.name: notify("embed", _name, (i, n)))
                    if self._embedder and chunks
                    else []
                )
            except Exception as exc:
                report.failed += 1
                report.errors.append(f"{path.name}: {exc}")
                logger.warning("Failed indexing %s: %s", path, exc)
                notify("failed", path.name, str(exc))
                continue
            self._store_document(key, path, stat.st_size, stat.st_mtime, model, chunks, vectors)
            report.indexed += 1
            report.chunks += len(chunks)
            notify("done", path.name, len(chunks))

        if not report.cancelled:
            # Only documents whose file is gone (deleted, moved, or no longer readable
            # inside a listed folder) leave the index here. Documents of a folder that is
            # no longer listed stay until the user removes that folder (remove_folder),
            # so editing the folder list never silently throws away hours of indexing.
            stale = [
                record
                for path_key, record in known.items()
                if path_key not in seen and (not Path(path_key).exists() or _inside(path_key, roots))
            ]
            report.removed += self._delete_documents(stale)
        self._cache = None
        self._kw_cache = None
        return report

    def _embed(self, chunks, on_batch) -> list[list[float]]:
        """Embed chunk texts, with per-batch progress when the embedder offers it."""
        assert self._embedder is not None
        texts = [c.text for c in chunks]
        try:
            return self._embedder.embed_documents(texts, on_batch=on_batch)
        except TypeError:  # an embedder without progress (tests, plugins)
            return self._embedder.embed_documents(texts)

    def documents_in(self, folder: str, keep: list[str] | None = None) -> int:
        """How many indexed documents live under ``folder`` (and not under ``keep``)."""
        return len(self._records_in(folder, keep))

    def remove_folder(self, folder: str, keep: list[str] | None = None) -> int:
        """Drop the documents under ``folder`` from the index, except those still under a
        folder in ``keep``; returns how many were removed."""
        removed = self._delete_documents(self._records_in(folder, keep))
        self._cache = None
        self._kw_cache = None
        return removed

    def _records_in(self, folder: str, keep: list[str] | None) -> list[KnowledgeDocumentRecord]:
        root = [Path(folder).expanduser().resolve()]
        kept = [Path(d).expanduser().resolve() for d in keep or [] if d.strip()]
        with self._db.session() as session:
            records = session.scalars(select(KnowledgeDocumentRecord)).all()
            return [r for r in records if _inside(r.path, root) and not _inside(r.path, kept)]

    def _delete_documents(self, records: list[KnowledgeDocumentRecord]) -> int:
        if not records:
            return 0
        ids = [record.id for record in records]
        with self._db.session() as session:
            session.execute(delete(KnowledgeChunkRecord).where(KnowledgeChunkRecord.document_id.in_(ids)))
            session.execute(delete(KnowledgeDocumentRecord).where(KnowledgeDocumentRecord.id.in_(ids)))
        return len(ids)

    @staticmethod
    def _ocr_progress(progress: ProgressCallback | None, done: int, total: int, name: str):
        """Per-page progress for scanned PDFs: "book.pdf · OCR 120/572"."""
        if progress is None:
            return None
        return lambda page, pages: progress(done, total, f"{name} · OCR {page}/{pages}")

    def _store_document(self, key, path, size, mtime, model, chunks, vectors) -> None:
        with self._db.session() as session:
            record = session.scalar(select(KnowledgeDocumentRecord).where(KnowledgeDocumentRecord.path == key))
            if record is None:
                record = KnowledgeDocumentRecord(path=key)
                session.add(record)
                session.flush()
            else:
                session.execute(delete(KnowledgeChunkRecord).where(KnowledgeChunkRecord.document_id == record.id))
            record.title = path.name
            record.size_bytes = size
            record.mtime = mtime
            record.chunk_count = len(chunks)
            record.embedding_model = model
            record.indexed_at = utc_now()
            for i, chunk in enumerate(chunks):
                session.add(
                    KnowledgeChunkRecord(
                        document_id=record.id,
                        ordinal=chunk.ordinal,
                        text=chunk.text,
                        embedding=_pack(vectors[i]) if i < len(vectors) else None,
                    )
                )

    def index_file(self, path: Path) -> int:
        """(Re)index a single file now (e.g. a note just saved); returns its chunk count."""
        stat = path.stat()
        chunks = chunk_text(read_text(path, page_marks=True))
        vectors = self._embedder.embed_documents([c.text for c in chunks]) if self._embedder and chunks else []
        model = self._embedder.model if self._embedder else None
        self._store_document(str(path.resolve()), path, stat.st_size, stat.st_mtime, model, chunks, vectors)
        self._cache = None
        self._kw_cache = None
        return len(chunks)

    def clear(self) -> None:
        with self._db.session() as session:
            session.execute(delete(KnowledgeChunkRecord))
            session.execute(delete(KnowledgeDocumentRecord))
        self._cache = None
        self._kw_cache = None

    def stats(self) -> KnowledgeStats:
        with self._db.session() as session:
            documents = session.scalar(select(func.count(KnowledgeDocumentRecord.id))) or 0
            chunks = session.scalar(select(func.count(KnowledgeChunkRecord.id))) or 0
            last = session.scalar(select(func.max(KnowledgeDocumentRecord.indexed_at)))
        return KnowledgeStats(int(documents), int(chunks), last)

    def documents(self, limit: int = 200) -> list[tuple[str, str, int]]:
        """(title, path, chunk_count) of indexed documents, newest first."""
        with self._db.session() as session:
            rows = session.scalars(
                select(KnowledgeDocumentRecord).order_by(KnowledgeDocumentRecord.indexed_at.desc()).limit(limit)
            ).all()
            return [(r.title, r.path, r.chunk_count) for r in rows]

    # ----- search ------------------------------------------------------------

    def _vector_cache(self) -> tuple[list[int], Any]:
        with self._lock:
            if self._cache is None:
                with self._db.session() as session:
                    rows = session.execute(
                        select(KnowledgeChunkRecord.id, KnowledgeChunkRecord.embedding).where(
                            KnowledgeChunkRecord.embedding.is_not(None)
                        )
                    ).all()
                self._cache = ([r[0] for r in rows], unit_rows([r[1] for r in rows]) if rows else [])
            return self._cache

    def search(self, query: str, max_results: int = 5, document: str | None = None) -> list[SearchHit]:
        """Best passages for ``query``: meaning (embeddings) and exact words, fused by rank.

        Each kind of search brings its own candidates (a passage with the exact name or term
        is found even when its embedding is not among the closest) and the two rankings are
        combined with reciprocal-rank fusion. ``document`` limits the search to documents
        whose name contains it.
        """
        query_tokens = _tokenize(query)
        similarities: dict[int, float] = {}
        if self._embedder is not None:
            try:
                ids, matrix = self._vector_cache()
                if ids:
                    sims = cosine_rows(self._embedder.embed_query(query), matrix)
                    similarities = dict(zip(ids, sims, strict=True))
            except Exception as exc:
                logger.warning("Semantic knowledge search unavailable, using keywords only: %s", exc)
        keyword_scores = self._keyword_scores(query_tokens)
        pool = max_results * 8

        with self._db.session() as session:
            allowed: set[int] | None = None
            if document:
                doc_ids = select(KnowledgeDocumentRecord.id).where(
                    func.lower(KnowledgeDocumentRecord.title).contains(document.strip().lower())
                )
                allowed = set(
                    session.scalars(
                        select(KnowledgeChunkRecord.id).where(KnowledgeChunkRecord.document_id.in_(doc_ids))
                    ).all()
                )

            def ranked(scores: dict[int, float]) -> list[int]:
                items = scores.items() if allowed is None else ((i, v) for i, v in scores.items() if i in allowed)
                return [i for i, _ in sorted(items, key=lambda kv: kv[1], reverse=True)[:pool]]

            semantic = ranked(similarities)
            lexical = ranked(keyword_scores)
            fused: dict[int, float] = {}
            for ranking in (semantic, lexical):
                for position, chunk_id in enumerate(ranking):
                    fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (RRF_K + position)
            if allowed is not None and not fused:
                fused = {i: 0.0 for i in list(allowed)[:pool]}  # a document with no match: its start
            if not fused:
                return []
            chunks = {
                c.id: c
                for c in session.scalars(select(KnowledgeChunkRecord).where(KnowledgeChunkRecord.id.in_(list(fused))))
            }
            scored: list[tuple[float, float, KnowledgeChunkRecord]] = []
            for chunk_id, rank_score in fused.items():
                chunk = chunks.get(chunk_id)
                if chunk is None:
                    continue
                overlap = len(query_tokens & _tokenize(chunk.text)) if query_tokens else 0
                similarity = similarities.get(chunk.id, 0.0)
                if similarity < self._min_similarity() and overlap == 0 and not document:
                    continue
                if not similarities and overlap == 0 and not document:
                    continue
                scored.append((rank_score, similarity + min(0.15, 0.04 * overlap), chunk))
            scored.sort(key=lambda item: item[0], reverse=True)
            return [
                SearchHit(
                    path=chunk.document.path,
                    title=chunk.document.title,
                    text=strip_page_marks(chunk.text),
                    score=round(score, 3),
                    ordinal=chunk.ordinal,
                    page=self._page_of(session, chunk),
                )
                for _rank, score, chunk in scored[:max_results]
            ]

    def confident(self, hits: list[SearchHit]) -> bool:
        """Whether the best passage is really about the query (the embedder's measured "match")."""
        if not hits:
            return False
        if self._embedder is None:
            return True  # keyword hits share words with the query by construction
        return max(h.score for h in hits) >= getattr(self._embedder, "match", 0.58)

    def _keyword_scores(self, query_tokens: set[str]) -> dict[int, float]:
        """IDF-weighted word matches per chunk (rare words count more), length-normalised."""
        if not query_tokens:
            return {}
        ids, postings, lengths = self._keyword_cache()
        total = len(ids) or 1
        average = (sum(lengths) / total) if lengths else 1.0
        found: dict[int, float] = {}
        for token in query_tokens:
            positions = postings.get(token)
            if not positions:
                continue
            idf = math.log(1 + (total - len(positions) + 0.5) / (len(positions) + 0.5))
            for position in positions:
                found[position] = found.get(position, 0.0) + idf
        scores: dict[int, float] = {}
        for position, weight in found.items():
            norm = 0.25 + 0.75 * lengths[position] / average  # BM25-style length normalisation (b = 0.75)
            scores[ids[position]] = weight * 2.2 / (1 + 1.2 * norm)
        return scores

    def _keyword_cache(self) -> tuple[list[int], dict[str, array.array], array.array]:
        with self._lock:
            if self._kw_cache is None:
                with self._db.session() as session:
                    rows = session.execute(select(KnowledgeChunkRecord.id, KnowledgeChunkRecord.text)).all()
                postings: dict[str, array.array] = {}
                lengths = array.array("I")
                for position, (_id, text) in enumerate(rows):
                    tokens = _tokenize(text)
                    lengths.append(len(tokens))
                    for token in tokens:
                        postings.setdefault(token, array.array("I")).append(position)
                self._kw_cache = ([r[0] for r in rows], postings, lengths)
            return self._kw_cache

    def neighbour_text(self, path: str, ordinal: int, chars: int = 350) -> str:
        """Start of the passage that follows ``ordinal`` (to finish a sentence cut at the edge)."""
        with self._db.session() as session:
            text = session.scalar(
                select(KnowledgeChunkRecord.text)
                .join(KnowledgeDocumentRecord)
                .where(KnowledgeDocumentRecord.path == path, KnowledgeChunkRecord.ordinal == ordinal + 1)
            )
        return strip_page_marks(text or "")[:chars]

    # How far back to look for the page mark of a passage that starts mid-page.
    PAGE_LOOKBACK = 40

    def _page_of(self, session, chunk: KnowledgeChunkRecord) -> int | None:
        """Page where a passage starts, from the "[[p.N]]" marks in it or before it."""
        first = PAGE_MARK.match(chunk.text)
        if first:
            return int(first.group(1))
        earlier = session.scalars(
            select(KnowledgeChunkRecord.text)
            .where(
                KnowledgeChunkRecord.document_id == chunk.document_id,
                KnowledgeChunkRecord.ordinal < chunk.ordinal,
            )
            .order_by(KnowledgeChunkRecord.ordinal.desc())
            .limit(self.PAGE_LOOKBACK)
        ).all()
        for text in earlier:
            marks = PAGE_MARK.findall(text)
            if marks:
                return int(marks[-1])
        inside = PAGE_MARK.search(chunk.text)
        return max(1, int(inside.group(1)) - 1) if inside else None

    # ----- past conversations ---------------------------------------------------

    def search_conversations(self, query: str, max_results: int = 5) -> list[dict[str, str | float]]:
        """Messages from earlier chats related to ``query`` (embeds new messages lazily)."""
        query_tokens = _tokenize(query)
        with self._db.session() as session:
            messages = session.scalars(select(MessageRecord).where(MessageRecord.role.in_(("user", "assistant")))).all()
            if not messages:
                return []
            similarities: dict[int, float] = {}
            if self._embedder is not None:
                try:
                    model = self._embedder.model
                    stored = {
                        e.message_id: e
                        for e in session.scalars(
                            select(MessageEmbeddingRecord).where(MessageEmbeddingRecord.model == model)
                        ).all()
                    }
                    missing = [m for m in messages if m.id not in stored and m.content.strip()]
                    if missing:
                        vectors = self._embedder.embed_documents([m.content[:2000] for m in missing])
                        for message, vector in zip(missing, vectors, strict=True):
                            record = MessageEmbeddingRecord(message_id=message.id, model=model, vector=_pack(vector))
                            session.merge(record)
                            stored[message.id] = record
                    ids = [m.id for m in messages if m.id in stored]
                    sims = cosine_many(self._embedder.embed_query(query), [_unpack(stored[i].vector) for i in ids])
                    similarities = dict(zip(ids, sims, strict=True))
                except Exception as exc:
                    logger.warning("Semantic conversation search unavailable, using keywords only: %s", exc)
            scored = []
            for message in messages:
                overlap = len(query_tokens & _tokenize(message.content)) if query_tokens else 0
                similarity = similarities.get(message.id, 0.0)
                if (similarity < self._min_similarity() or not similarities) and overlap == 0:
                    continue
                scored.append((similarity + min(0.15, 0.04 * overlap), message))
            scored.sort(key=lambda pair: pair[0], reverse=True)
            return [
                {
                    "conversation": m.conversation.title or m.conversation_id,
                    "role": m.role,
                    "date": m.timestamp.date().isoformat(),
                    "text": m.content[:600],
                    "score": round(score, 3),
                }
                for score, m in scored[:max_results]
            ]
