"""Two-speed indexing for Live QRAG: instant Fast Pass (FTS5) + pluggable DeepParser.

Phase 1 architecture:
- **Fast Pass:** Lightweight page-by-page text extraction into SQLite FTS5 inside the
  content-addressed per-PDF micro-DB, updating ``pages_done`` / ``page_count`` and
  transitioning ``build_tier`` to ``fast_ready``.
- **Deep Pass:** Runs a pluggable :class:`DeepParser` (default: :class:`QragPdfDeepParser`
  wrapping QRAG's existing PyMuPDF parser) and generates embeddings outside any write
  lock, then atomically replaces fast-pass chunks inside a single WAL-mode transaction
  and transitions ``build_tier`` to ``ready`` (or ``failed`` on error).
- **Provenance:** Every chunk written to ``doc_sections`` records ``source_path``,
  ``sha256``, ``page_num``, and ``parser_tier`` (``"fast"`` or ``"deep"``).
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Protocol, Sequence, runtime_checkable

from .database import _fts_search_ids
from .doc_parser import DocPage, DocSection, parse_pdf_with_pages
from .embedder import to_blob
from .live_storage import LiveRegistry, ensure_micro_db_migrations, open_live_db
from .registers import normalize_text_for_fts

PARSER_TIER_FAST = "fast"
PARSER_TIER_DEEP = "deep"

FAST_PASS_BATCH_SIZE = 25
DEFAULT_EMBED_BATCH_SIZE = 64

_FIRST_PAGE_RE = re.compile(r"^\s*(\d+)")

PageExtractor = Callable[[Path], Iterable[tuple[int, str]]]
EmbedFn = Callable[[Sequence[str]], list[list[float]]]
ProgressCallback = Callable[[int, int], None]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_first_page_num(page_range: str | None) -> int | None:
    """Extract the starting 1-based page number from a ``page_range`` string."""
    if not page_range:
        return None
    m = _FIRST_PAGE_RE.match(str(page_range))
    return int(m.group(1)) if m else None


def _extract_pdf_pages_fast(path: Path) -> list[tuple[int, str]]:
    """Lightweight page-by-page text extraction using PyMuPDF ``get_text('text')``.

    Avoids expensive font-span dict analysis and table detection so the Fast Pass
    finishes in seconds and populates FTS5 immediately.
    """
    import fitz  # PyMuPDF

    doc = fitz.open(str(path))
    try:
        pages: list[tuple[int, str]] = []
        for idx, page in enumerate(doc, start=1):
            pages.append((idx, page.get_text("text") or ""))
        return pages
    finally:
        doc.close()


def _default_embed_fn(texts: Sequence[str]) -> list[list[float]]:
    from .embedder import embed

    return embed(texts)


def _set_meta(db: sqlite3.Connection, items: dict[str, str]) -> None:
    db.executemany(
        "INSERT OR REPLACE INTO build_meta (key, value) VALUES (?, ?)",
        list(items.items()),
    )


@dataclass
class DeepParseResult:
    """Output produced by a :class:`DeepParser` implementation."""

    sections: list[DocSection]
    pages: list[DocPage] = field(default_factory=list)


@runtime_checkable
class DeepParser(Protocol):
    """Protocol for pluggable deep PDF parsers.

    Phase 1 ships :class:`QragPdfDeepParser` (wrapping QRAG's existing PyMuPDF
    parser). Phase 2 can plug in optional heavy parsers (e.g. Docling) without
    changing the Live QRAG indexing pipeline.
    """

    name: str

    def parse(self, path: Path) -> DeepParseResult:
        """Parse *path* into structured :class:`DocSection` chunks and optional pages."""
        ...


class QragPdfDeepParser:
    """Default Phase 1 :class:`DeepParser` backed by QRAG's existing PDF parser."""

    name: str = "qrag-pymupdf"

    def parse(self, path: Path) -> DeepParseResult:
        sections, pages = parse_pdf_with_pages(path)
        return DeepParseResult(sections=sections, pages=pages)


@dataclass
class FastPassResult:
    """Summary returned after completing the Fast Pass for a PDF."""

    sha256: str
    source_path: str
    page_count: int
    pages_done: int
    chunk_count: int
    build_tier: str
    micro_db_path: Path


@dataclass
class DeepPassResult:
    """Summary returned after completing the Deep Pass for a PDF."""

    sha256: str
    source_path: str
    page_count: int
    pages_done: int
    chunk_count: int
    build_tier: str
    parser_name: str
    micro_db_path: Path


@dataclass
class IndexSearchHit:
    """Single FTS5 search hit returned from a Live QRAG micro-DB with provenance."""

    section_id: int
    title: str
    content: str
    score: float
    source_path: str
    sha256: str
    page_num: int | None
    page_range: str
    parser_tier: str
    doc_name: str
    feature_tags: str


def _embed_sections(
    sections: Sequence[DocSection],
    embed_fn: EmbedFn,
    batch_size: int,
) -> list[list[float]]:
    if not sections:
        return []
    step = max(1, int(batch_size))
    embeddings: list[list[float]] = []
    for start in range(0, len(sections), step):
        batch = sections[start : start + step]
        texts = [
            f"{sec.title}\n{sec.content}".strip() if sec.title else sec.content
            for sec in batch
        ]
        batch_embs = embed_fn(texts)
        if len(batch_embs) != len(batch):
            raise ValueError(
                f"Embedder returned {len(batch_embs)} vectors for {len(batch)} sections"
            )
        embeddings.extend(batch_embs)
    return embeddings


def _best_effort_record_error(db_path: Path, message: str) -> None:
    try:
        db = open_live_db(db_path, load_vec=False)
        try:
            _set_meta(db, {"last_error": message, "failed_at": _utc_now_iso()})
            db.commit()
        finally:
            db.close()
    except Exception:
        pass


def _replace_fast_rows(db: sqlite3.Connection) -> None:
    """Remove previously indexed fast-pass rows so re-running Fast Pass is idempotent."""
    rows = db.execute(
        "SELECT id FROM doc_sections WHERE parser_tier = ?",
        (PARSER_TIER_FAST,),
    ).fetchall()
    ids = [r["id"] for r in rows]
    if ids:
        placeholders = ",".join("?" * len(ids))
        db.execute(f"DELETE FROM fts_docs WHERE rowid IN ({placeholders})", ids)
        db.execute(f"DELETE FROM vec_docs WHERE section_id IN ({placeholders})", ids)
        db.execute(f"DELETE FROM doc_sections WHERE id IN ({placeholders})", ids)
    has_deep = db.execute(
        "SELECT 1 FROM doc_sections WHERE parser_tier = ? LIMIT 1",
        (PARSER_TIER_DEEP,),
    ).fetchone()
    if has_deep is None:
        db.execute("DELETE FROM doc_pages")


def _insert_fast_batch(
    db: sqlite3.Connection,
    batch: Sequence[tuple[int, str]],
    *,
    source_path: str,
    doc_name: str,
    sha256: str,
) -> int:
    inserted = 0
    for page_num, raw_text in batch:
        text = (raw_text or "").strip()
        if not text:
            continue
        title = f"Page {page_num}"
        cur = db.execute(
            """
            INSERT INTO doc_sections (
                source_path, doc_type, chapter, section, subsection,
                title, content, page_range, feature_tags,
                doc_name, doc_revision, doc_status, word_count, fig_table_refs,
                sha256, page_num, parser_tier
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                source_path,
                "pdf",
                0,
                0,
                "",
                title,
                text,
                str(page_num),
                "",
                doc_name,
                "",
                "",
                len(text.split()),
                "",
                sha256,
                int(page_num),
                PARSER_TIER_FAST,
            ),
        )
        section_id = cur.lastrowid
        db.execute(
            "INSERT INTO fts_docs (rowid, title, content, feature_tags, doc_name) "
            "VALUES (?, ?, ?, ?, ?)",
            (section_id, title, normalize_text_for_fts(text), "", doc_name),
        )
        db.execute(
            "INSERT INTO doc_pages (source_path, doc_name, page_number, content) "
            "VALUES (?, ?, ?, ?)",
            (source_path, doc_name, int(page_num), text),
        )
        inserted += 1
    return inserted


def run_fast_pass(
    path: str | Path,
    registry: LiveRegistry,
    *,
    page_extractor: PageExtractor | None = None,
    batch_size: int = FAST_PASS_BATCH_SIZE,
    on_progress: ProgressCallback | None = None,
) -> FastPassResult:
    """Run the lightweight Fast Pass for *path* and populate FTS5 in its micro-DB.

    Registers *path* in *registry* (initializing its WAL micro-DB if needed),
    extracts page-by-page text into ``doc_sections`` + ``fts_docs`` + ``doc_pages``
    with full provenance (``source_path``, ``sha256``, ``page_num``,
    ``parser_tier='fast'``), updates ``pages_done`` / ``page_count``, and
    transitions ``build_tier`` to ``fast_ready`` (or ``failed`` on error).
    """
    resolved = Path(path).expanduser().resolve()
    source_path = str(resolved)
    doc_name = resolved.name

    record = registry.register_file(resolved, init_db=True)
    sha256 = record.sha256
    db_path = registry.micro_db_path(sha256)

    extractor = page_extractor if page_extractor is not None else _extract_pdf_pages_fast
    step = max(1, int(batch_size))

    try:
        extracted = extractor(resolved)
        known_total: int | None = None
        if isinstance(extracted, Sequence):
            known_total = len(extracted)
            registry.update_progress(
                sha256,
                pages_done=0,
                page_count=known_total,
            )

        db = open_live_db(db_path, load_vec=True)
        pages_done = 0
        chunk_count = 0
        batch: list[tuple[int, str]] = []
        try:
            ensure_micro_db_migrations(db)
            db.execute("BEGIN IMMEDIATE")
            _replace_fast_rows(db)
            db.commit()

            for page_num, text in extracted:
                batch.append((int(page_num), text))
                if len(batch) >= step:
                    db.execute("BEGIN IMMEDIATE")
                    chunk_count += _insert_fast_batch(
                        db,
                        batch,
                        source_path=source_path,
                        doc_name=doc_name,
                        sha256=sha256,
                    )
                    db.commit()
                    pages_done += len(batch)
                    batch.clear()
                    registry.update_progress(
                        sha256,
                        pages_done=pages_done,
                        page_count=known_total if known_total is not None else pages_done,
                    )
                    if on_progress is not None:
                        on_progress(
                            pages_done,
                            known_total if known_total is not None else pages_done,
                        )

            if batch:
                db.execute("BEGIN IMMEDIATE")
                chunk_count += _insert_fast_batch(
                    db,
                    batch,
                    source_path=source_path,
                    doc_name=doc_name,
                    sha256=sha256,
                )
                db.commit()
                pages_done += len(batch)
                batch.clear()

            page_count = known_total if known_total is not None else pages_done
            db.execute("BEGIN IMMEDIATE")
            _set_meta(
                db,
                {
                    "sha256": sha256,
                    "source_path": source_path,
                    "parser_tier": PARSER_TIER_FAST,
                    "page_count": str(page_count),
                    "fast_chunk_count": str(chunk_count),
                    "fast_pass_at": _utc_now_iso(),
                },
            )
            db.commit()
        except Exception:
            if db.in_transaction:
                db.rollback()
            raise
        finally:
            db.close()

        updated = registry.update_progress(
            sha256,
            build_tier="fast_ready",
            pages_done=pages_done,
            page_count=page_count,
        )
        if on_progress is not None:
            on_progress(pages_done, page_count)

        return FastPassResult(
            sha256=sha256,
            source_path=source_path,
            page_count=updated.page_count,
            pages_done=updated.pages_done,
            chunk_count=chunk_count,
            build_tier=updated.build_tier,
            micro_db_path=db_path,
        )
    except Exception as exc:
        _best_effort_record_error(db_path, str(exc))
        registry.update_progress(sha256, build_tier="failed")
        raise


def run_deep_pass(
    path: str | Path,
    registry: LiveRegistry,
    *,
    parser: DeepParser | None = None,
    embed_fn: EmbedFn | None = None,
    embed_batch_size: int = DEFAULT_EMBED_BATCH_SIZE,
) -> DeepPassResult:
    """Run the pluggable Deep Pass and atomically upgrade the WAL micro-DB.

    1. Transitions ``build_tier`` to ``deep_indexing``.
    2. Runs *parser* (default: :class:`QragPdfDeepParser`) and computes embeddings
       outside any SQLite write transaction so concurrent readers never block.
    3. Replaces fast-pass chunks in ``doc_sections``, ``fts_docs``, and ``vec_docs``
       inside a single ``BEGIN IMMEDIATE ... COMMIT`` transaction with provenance
       (``source_path``, ``sha256``, ``page_num``, ``parser_tier='deep'``).
    4. Transitions ``build_tier`` to ``ready`` (or ``failed`` on error).
    """
    resolved = Path(path).expanduser().resolve()
    source_path = str(resolved)
    doc_name = resolved.name

    record = registry.register_file(resolved, init_db=True)
    sha256 = record.sha256
    db_path = registry.micro_db_path(sha256)

    active_parser: DeepParser = parser if parser is not None else QragPdfDeepParser()
    active_embed: EmbedFn = embed_fn if embed_fn is not None else _default_embed_fn

    registry.update_progress(sha256, build_tier="deep_indexing")

    try:
        # Execute parsing and embedding OUTSIDE any DB write transaction so
        # concurrent readers continue hitting fast-pass results without blocking.
        parse_result = active_parser.parse(resolved)
        sections = list(parse_result.sections)
        pages = list(parse_result.pages)
        embeddings = _embed_sections(sections, active_embed, embed_batch_size)

        page_count = record.page_count
        if pages:
            page_count = max(page_count, max(p.page_number for p in pages), len(pages))
        elif sections:
            parsed_nums = [
                n for sec in sections if (n := _parse_first_page_num(sec.page_range)) is not None
            ]
            if parsed_nums:
                page_count = max(page_count, max(parsed_nums))

        db = open_live_db(db_path, load_vec=True)
        try:
            ensure_micro_db_migrations(db)
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM vec_docs")
            db.execute("DELETE FROM fts_docs")
            db.execute("DELETE FROM doc_sections")
            if pages:
                db.execute("DELETE FROM doc_pages")
                db.executemany(
                    "INSERT INTO doc_pages (source_path, doc_name, page_number, content) "
                    "VALUES (?, ?, ?, ?)",
                    [
                        (
                            source_path,
                            p.doc_name or doc_name,
                            int(p.page_number),
                            p.content,
                        )
                        for p in pages
                    ],
                )

            for sec, emb in zip(sections, embeddings):
                sec_doc_name = sec.doc_name or doc_name
                word_count = sec.word_count if sec.word_count else len((sec.content or "").split())
                page_num = _parse_first_page_num(sec.page_range)
                cur = db.execute(
                    """
                    INSERT INTO doc_sections (
                        source_path, doc_type, chapter, section, subsection,
                        title, content, page_range, feature_tags,
                        doc_name, doc_revision, doc_status, word_count, fig_table_refs,
                        sha256, page_num, parser_tier
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        source_path,
                        sec.doc_type or "pdf",
                        int(sec.chapter),
                        int(sec.section),
                        sec.subsection or "",
                        sec.title or "",
                        sec.content or "",
                        sec.page_range or "",
                        sec.feature_tags or "",
                        sec_doc_name,
                        sec.doc_revision or "",
                        sec.doc_status or "",
                        int(word_count),
                        sec.fig_table_refs or "",
                        sha256,
                        page_num,
                        PARSER_TIER_DEEP,
                    ),
                )
                section_id = cur.lastrowid
                db.execute(
                    "INSERT INTO vec_docs (section_id, embedding) VALUES (?, ?)",
                    (section_id, to_blob(emb)),
                )
                db.execute(
                    "INSERT INTO fts_docs (rowid, title, content, feature_tags, doc_name) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        section_id,
                        sec.title or "",
                        normalize_text_for_fts(sec.content or ""),
                        sec.feature_tags or "",
                        sec_doc_name,
                    ),
                )

            _set_meta(
                db,
                {
                    "sha256": sha256,
                    "source_path": source_path,
                    "parser_tier": PARSER_TIER_DEEP,
                    "deep_parser": active_parser.name,
                    "page_count": str(page_count),
                    "chunk_count": str(len(sections)),
                    "deep_pass_at": _utc_now_iso(),
                },
            )
            db.commit()
        except Exception:
            if db.in_transaction:
                db.rollback()
            raise
        finally:
            db.close()

        updated = registry.update_progress(
            sha256,
            build_tier="ready",
            pages_done=page_count,
            page_count=page_count,
        )
        return DeepPassResult(
            sha256=sha256,
            source_path=source_path,
            page_count=updated.page_count,
            pages_done=updated.pages_done,
            chunk_count=len(sections),
            build_tier=updated.build_tier,
            parser_name=active_parser.name,
            micro_db_path=db_path,
        )
    except Exception as exc:
        _best_effort_record_error(db_path, str(exc))
        registry.update_progress(sha256, build_tier="failed")
        raise


def index_pdf_two_speed(
    path: str | Path,
    registry: LiveRegistry,
    *,
    page_extractor: PageExtractor | None = None,
    parser: DeepParser | None = None,
    embed_fn: EmbedFn | None = None,
    fast_batch_size: int = FAST_PASS_BATCH_SIZE,
    embed_batch_size: int = DEFAULT_EMBED_BATCH_SIZE,
    on_progress: ProgressCallback | None = None,
) -> tuple[FastPassResult, DeepPassResult]:
    """Convenience helper running Fast Pass immediately followed by Deep Pass."""
    fast = run_fast_pass(
        path,
        registry,
        page_extractor=page_extractor,
        batch_size=fast_batch_size,
        on_progress=on_progress,
    )
    deep = run_deep_pass(
        path,
        registry,
        parser=parser,
        embed_fn=embed_fn,
        embed_batch_size=embed_batch_size,
    )
    return fast, deep


def search_micro_db_fts(
    db_path: Path,
    query: str,
    *,
    limit: int = 10,
) -> list[IndexSearchHit]:
    """Run an FTS5 BM25 search against a Live QRAG micro-DB and return provenance hits."""
    db = open_live_db(db_path, load_vec=False)
    try:
        matches = _fts_search_ids(db, "fts_docs", query, limit)
        if not matches:
            return []
        ids = [rid for rid, _ in matches]
        score_map = {rid: score for rid, score in matches}
        placeholders = ",".join("?" * len(ids))
        rows = db.execute(
            f"""
            SELECT id, title, content, source_path, sha256, page_num,
                   page_range, parser_tier, doc_name, feature_tags
            FROM doc_sections
            WHERE id IN ({placeholders})
            """,
            ids,
        ).fetchall()
        row_map = {r["id"]: r for r in rows}
        hits: list[IndexSearchHit] = []
        for rid in ids:
            row = row_map.get(rid)
            if row is None:
                continue
            hits.append(
                IndexSearchHit(
                    section_id=row["id"],
                    title=row["title"] or "",
                    content=row["content"] or "",
                    score=score_map[rid],
                    source_path=row["source_path"] or "",
                    sha256=row["sha256"] or "",
                    page_num=row["page_num"],
                    page_range=row["page_range"] or "",
                    parser_tier=row["parser_tier"] or "",
                    doc_name=row["doc_name"] or "",
                    feature_tags=row["feature_tags"] or "",
                )
            )
        return hits
    finally:
        db.close()
