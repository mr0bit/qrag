from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

import sqlite_vec

from .embedder import EMBEDDING_DIM, to_blob
from .registers import (
    extract_registers_from_chunks,
    format_hex,
    normalize_text_for_fts,
    offset_query_variants,
    parse_int_literal,
    split_address_candidates,
)

DOC_SNIPPET_LIMIT = 1500
CODE_SNIPPET_LIMIT = 800
_RRF_K = 60

_STOP_WORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "do", "does", "for",
    "from", "how", "in", "is", "it", "of", "on", "or", "the", "to", "what",
    "where", "which", "with",
})
_FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_EXACT_HW_TOKEN_RE = re.compile(r"(?:^0[xX][0-9a-fA-F_]+$|^[0-9a-fA-F]+[hH]$|^[A-Z][A-Z0-9_]{2,}$)")


_MANIFEST_MIGRATIONS: list[tuple[str, str]] = [
    # (column, type)
    ("status",      "TEXT"),
    ("reason",      "TEXT"),
    ("chunk_count", "INTEGER"),
    ("error_ratio", "REAL"),
]
_MIGRATED_MANIFEST_PATHS: set[Path] = set()


def _migrate_manifest_if_needed(db: sqlite3.Connection, db_path: Path) -> None:
    """Apply `_MANIFEST_MIGRATIONS` at most once per DB path per process."""
    key = db_path.resolve()
    if key in _MIGRATED_MANIFEST_PATHS:
        return
    if not _has_table(db, "file_manifest"):
        return
    for col, col_type in _MANIFEST_MIGRATIONS:
        try:
            db.execute(f"ALTER TABLE file_manifest ADD COLUMN {col} {col_type}")
            db.commit()
        except sqlite3.OperationalError:
            pass  # column already exists
    _MIGRATED_MANIFEST_PATHS.add(key)


def _open(db_path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(str(db_path))
    db.enable_load_extension(True)
    sqlite_vec.load(db)
    db.enable_load_extension(False)
    db.row_factory = sqlite3.Row
    _migrate_manifest_if_needed(db, db_path)
    return db


def _has_table(db: sqlite3.Connection, table_name: str) -> bool:
    row = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _truncate_snippet(text: str, limit: int) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    return text[:limit].rstrip() + "...", True


def _build_fts_queries(query_text: str) -> tuple[str | None, str | None, bool]:
    """Return `(and_query, or_query, has_exact_hw_tokens)` sanitized for FTS5."""
    normalized = normalize_text_for_fts(query_text)
    raw_tokens = _FTS_TOKEN_RE.findall(normalized)
    if not raw_tokens:
        return None, None, False

    has_exact = any(_EXACT_HW_TOKEN_RE.match(tok) for tok in raw_tokens)
    filtered = [tok for tok in raw_tokens if tok.lower() not in _STOP_WORDS]
    tokens = list(dict.fromkeys(filtered or raw_tokens))

    quoted = [f'"{tok}"' for tok in tokens]
    if len(quoted) == 1:
        return quoted[0], quoted[0], has_exact
    and_expr = " AND ".join(quoted) if len(quoted) <= 6 else None
    or_expr = " OR ".join(quoted)
    return and_expr, or_expr, has_exact


def _fts_search_ids(
    db: sqlite3.Connection, fts_table: str, query_text: str, limit: int
) -> list[tuple[int, float]]:
    """Run sanitized FTS5 BM25 query and return `[(rowid, bm25_score), ...]`."""
    and_expr, or_expr, _ = _build_fts_queries(query_text)
    if not or_expr:
        return []

    seen: dict[int, float] = {}
    ordered: list[tuple[int, float]] = []

    for expr in (and_expr, or_expr):
        if not expr or len(ordered) >= limit:
            continue
        try:
            rows = db.execute(
                f"SELECT rowid, bm25({fts_table}) AS score FROM {fts_table} "
                f"WHERE {fts_table} MATCH ? ORDER BY score LIMIT ?",
                (expr, limit),
            ).fetchall()
        except sqlite3.OperationalError:
            continue
        for r in rows:
            rid = r["rowid"]
            if rid not in seen:
                seen[rid] = float(r["score"])
                ordered.append((rid, float(r["score"])))
        if len(ordered) >= limit:
            break

    return ordered[:limit]


_CODE_MIGRATIONS: list[tuple[str, str, str]] = [
    # (table, column, type)
    ("code_chunks", "language",    "TEXT"),
    ("symbols",     "language",    "TEXT"),
    ("code_chunks", "file_name",   "TEXT"),
    ("code_chunks", "parent_name", "TEXT"),
    ("code_chunks", "call_depth",  "INTEGER"),
    ("code_chunks", "chunk_index", "INTEGER"),
]


def _ensure_code_fts_and_registers(db: sqlite3.Connection) -> None:
    """Create `registers` and lazily backfill `fts_code` for legacy code.db files."""
    try:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS registers (
                id            INTEGER PRIMARY KEY,
                register_name TEXT NOT NULL,
                module        TEXT DEFAULT '',
                base_address  TEXT DEFAULT '',
                offset        TEXT DEFAULT '',
                full_address  TEXT DEFAULT '',
                mask          TEXT DEFAULT '',
                shift         TEXT DEFAULT '',
                file_path     TEXT NOT NULL,
                line_number   INTEGER NOT NULL,
                description   TEXT DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_registers_addr ON registers (full_address);
            CREATE INDEX IF NOT EXISTS idx_registers_offset ON registers (offset);
            CREATE INDEX IF NOT EXISTS idx_registers_name ON registers (register_name);
            CREATE INDEX IF NOT EXISTS idx_registers_file ON registers (file_path);
        """)
        if not _has_table(db, "fts_code"):
            db.execute(
                "CREATE VIRTUAL TABLE fts_code USING fts5("
                "symbol_name, file_name, code_text, tokenize='unicode61')"
            )
            rows = db.execute(
                "SELECT id, symbol_name, file_name, code_text FROM code_chunks"
            ).fetchall()
            if rows:
                db.executemany(
                    "INSERT INTO fts_code (rowid, symbol_name, file_name, code_text) VALUES (?,?,?,?)",
                    [
                        (
                            r["id"],
                            r["symbol_name"] or "",
                            r["file_name"] or "",
                            normalize_text_for_fts(r["code_text"] or ""),
                        )
                        for r in rows
                    ],
                )
        db.commit()
    except sqlite3.OperationalError:
        pass


def _open_code(db_path: Path) -> sqlite3.Connection:
    """Open a code DB and migrate schema if needed."""
    db = _open(db_path)
    for table, col, col_type in _CODE_MIGRATIONS:
        try:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}")
            db.commit()
        except sqlite3.OperationalError:
            pass  # column already exists
    _ensure_code_fts_and_registers(db)
    return db


def init_code_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = _open(db_path)
    try:
        db.executescript(f"""
            CREATE TABLE IF NOT EXISTS code_chunks (
                id          INTEGER PRIMARY KEY,
                symbol_name TEXT,
                file_path   TEXT,
                file_name   TEXT,
                line_start  INTEGER,
                line_end    INTEGER,
                code_text   TEXT,
                type        TEXT,
                language    TEXT,
                parent_name TEXT,
                call_depth  INTEGER DEFAULT 0,
                chunk_index INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS symbols (
                id          INTEGER PRIMARY KEY,
                name        TEXT UNIQUE,
                type        TEXT,
                language    TEXT,
                file_path   TEXT,
                line_number INTEGER,
                chunk_id    INTEGER REFERENCES code_chunks(id)
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS vec_code USING vec0(
                chunk_id INTEGER,
                embedding float[{EMBEDDING_DIM}] distance_metric=cosine
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS fts_code USING fts5(
                symbol_name,
                file_name,
                code_text,
                tokenize='unicode61'
            );
            CREATE TABLE IF NOT EXISTS registers (
                id            INTEGER PRIMARY KEY,
                register_name TEXT NOT NULL,
                module        TEXT DEFAULT '',
                base_address  TEXT DEFAULT '',
                offset        TEXT DEFAULT '',
                full_address  TEXT DEFAULT '',
                mask          TEXT DEFAULT '',
                shift         TEXT DEFAULT '',
                file_path     TEXT NOT NULL,
                line_number   INTEGER NOT NULL,
                description   TEXT DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_registers_addr ON registers (full_address);
            CREATE INDEX IF NOT EXISTS idx_registers_offset ON registers (offset);
            CREATE INDEX IF NOT EXISTS idx_registers_name ON registers (register_name);
            CREATE INDEX IF NOT EXISTS idx_registers_file ON registers (file_path);
            CREATE TABLE IF NOT EXISTS file_manifest (
                rel_path    TEXT NOT NULL,
                input_root  TEXT NOT NULL,
                mtime       REAL NOT NULL,
                sha256      TEXT NOT NULL,
                status      TEXT,
                reason      TEXT,
                chunk_count INTEGER,
                error_ratio REAL,
                PRIMARY KEY (rel_path, input_root)
            );
            CREATE TABLE IF NOT EXISTS build_meta (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)
        db.commit()
    finally:
        db.close()


def delete_chunks_for_file(db_path: Path, file_path: str) -> None:
    """Remove all chunks, FTS entries, registers, and vectors belonging to a file."""
    db = _open_code(db_path)
    try:
        rows = db.execute(
            "SELECT id FROM code_chunks WHERE file_path = ?", (file_path,)
        ).fetchall()
        ids = [r["id"] for r in rows]
        if ids:
            placeholders = ",".join("?" * len(ids))
            db.execute(f"DELETE FROM vec_code WHERE chunk_id IN ({placeholders})", ids)
            if _has_table(db, "fts_code"):
                db.execute(f"DELETE FROM fts_code WHERE rowid IN ({placeholders})", ids)
            db.execute(f"DELETE FROM symbols WHERE chunk_id IN ({placeholders})", ids)
            db.execute(f"DELETE FROM code_chunks WHERE id IN ({placeholders})", ids)
        if _has_table(db, "registers"):
            db.execute("DELETE FROM registers WHERE file_path = ?", (file_path,))
        db.commit()
    finally:
        db.close()


def _insert_registers(db: sqlite3.Connection, entries: list) -> None:
    if not entries or not _has_table(db, "registers"):
        return
    db.executemany(
        """
        INSERT INTO registers
          (register_name, module, base_address, offset, full_address,
           mask, shift, file_path, line_number, description)
        VALUES (?,?,?,?,?,?,?,?,?,?)
        """,
        [
            (
                e.register_name,
                e.module,
                e.base_address,
                e.offset,
                e.full_address,
                e.mask,
                e.shift,
                e.file_path,
                e.line_number,
                e.description,
            )
            for e in entries
        ],
    )


_SUBCHUNK_NAME_RE = re.compile(r"#\d+$")

_SYMBOL_UPSERT_SQL = """
INSERT INTO symbols (name, type, language, file_path, line_number, chunk_id)
VALUES (?,?,?,?,?,?)
ON CONFLICT(name) DO UPDATE SET
    type = excluded.type,
    language = excluded.language,
    file_path = excluded.file_path,
    line_number = excluded.line_number,
    chunk_id = excluded.chunk_id
WHERE ? >= (CASE symbols.type
              WHEN 'text' THEN 0
              WHEN 'prototype' THEN 1
              ELSE 2
            END)
"""


def _symbol_rank(chunk_type: str, symbol_name: str = "") -> int:
    """Return upsert priority: definition (2) > prototype (1) > sub-chunk / text (0)."""
    if chunk_type == "text":
        return 0
    if chunk_type == "prototype":
        return 1
    if symbol_name and _SUBCHUNK_NAME_RE.search(symbol_name):
        return 0
    return 2


def insert_code_chunk(
    db_path: Path,
    symbol_name: str,
    file_path: str,
    line_start: int,
    line_end: int,
    code_text: str,
    chunk_type: str,
    embedding: list[float],
    language: str = "",
    parent_name: str = "",
    call_depth: int = 0,
    chunk_index: int = 0,
) -> int:
    from pathlib import Path as _Path
    from types import SimpleNamespace

    file_name = _Path(file_path).name
    db = _open_code(db_path)
    try:
        cur = db.execute(
            """
            INSERT INTO code_chunks
              (symbol_name, file_path, file_name, line_start, line_end, code_text,
               type, language, parent_name, call_depth, chunk_index)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (symbol_name, file_path, file_name, line_start, line_end, code_text,
             chunk_type, language, parent_name, call_depth, chunk_index),
        )
        chunk_id = cur.lastrowid

        db.execute(
            _SYMBOL_UPSERT_SQL,
            (symbol_name, chunk_type, language, file_path, line_start, chunk_id,
             _symbol_rank(chunk_type, symbol_name)),
        )

        db.execute(
            "INSERT INTO vec_code (chunk_id, embedding) VALUES (?, ?)",
            (chunk_id, to_blob(embedding)),
        )
        if _has_table(db, "fts_code"):
            db.execute(
                "INSERT INTO fts_code (rowid, symbol_name, file_name, code_text) VALUES (?, ?, ?, ?)",
                (chunk_id, symbol_name, file_name, normalize_text_for_fts(code_text)),
            )

        reg_entries = extract_registers_from_chunks([
            SimpleNamespace(
                symbol_name=symbol_name,
                file_path=file_path,
                line_start=line_start,
                line_end=line_end,
                code_text=code_text,
                chunk_type=chunk_type,
                language=language or "c",
            )
        ])
        _insert_registers(db, reg_entries)

        db.commit()
    finally:
        db.close()
    return chunk_id


def insert_code_chunks_batch(
    db_path: Path,
    chunks: list,
    embeddings: list[list[float]],
) -> None:
    """Insert a batch of CodeChunk objects, embeddings, FTS5 entries, and registers."""
    from pathlib import Path as _Path
    db = _open_code(db_path)
    try:
        has_fts = _has_table(db, "fts_code")
        for chunk, emb in zip(chunks, embeddings):
            lang = getattr(chunk, "language", "")
            file_name = _Path(chunk.file_path).name
            parent_name = getattr(chunk, "parent_name", "")
            call_depth = getattr(chunk, "call_depth", 0)
            chunk_index = getattr(chunk, "chunk_index", 0)
            cur = db.execute(
                """
                INSERT INTO code_chunks
                  (symbol_name, file_path, file_name, line_start, line_end, code_text,
                   type, language, parent_name, call_depth, chunk_index)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                (chunk.symbol_name, chunk.file_path, file_name,
                 chunk.line_start, chunk.line_end, chunk.code_text,
                 chunk.chunk_type, lang, parent_name, call_depth, chunk_index),
            )
            chunk_id = cur.lastrowid
            db.execute(
                _SYMBOL_UPSERT_SQL,
                (chunk.symbol_name, chunk.chunk_type, lang, chunk.file_path, chunk.line_start, chunk_id,
                 _symbol_rank(chunk.chunk_type, chunk.symbol_name)),
            )
            db.execute(
                "INSERT INTO vec_code (chunk_id, embedding) VALUES (?,?)",
                (chunk_id, to_blob(emb)),
            )
            if has_fts:
                db.execute(
                    "INSERT INTO fts_code (rowid, symbol_name, file_name, code_text) VALUES (?,?,?,?)",
                    (chunk_id, chunk.symbol_name, file_name, normalize_text_for_fts(chunk.code_text)),
                )
        _insert_registers(db, extract_registers_from_chunks(chunks))
        db.commit()
    finally:
        db.close()


_DOCS_MIGRATIONS: list[tuple[str, str]] = [
    # (column, type)
    ("doc_name",      "TEXT"),
    ("doc_revision",  "TEXT"),
    ("doc_status",    "TEXT"),
    ("word_count",    "INTEGER"),
    ("fig_table_refs","TEXT"),
]


def _ensure_docs_fts_and_pages(db: sqlite3.Connection) -> None:
    """Create `doc_pages` and lazily backfill `fts_docs` for legacy docs.db files."""
    try:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS doc_pages (
                id          INTEGER PRIMARY KEY,
                source_path TEXT NOT NULL,
                doc_name    TEXT NOT NULL,
                page_number INTEGER NOT NULL,
                content     TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_doc_pages_lookup
                ON doc_pages (doc_name, page_number);
            CREATE INDEX IF NOT EXISTS idx_doc_pages_source
                ON doc_pages (source_path);
        """)
        if not _has_table(db, "fts_docs"):
            db.execute(
                "CREATE VIRTUAL TABLE fts_docs USING fts5("
                "title, content, feature_tags, doc_name, tokenize='unicode61')"
            )
            rows = db.execute(
                "SELECT id, title, content, feature_tags, doc_name FROM doc_sections"
            ).fetchall()
            if rows:
                db.executemany(
                    "INSERT INTO fts_docs (rowid, title, content, feature_tags, doc_name) "
                    "VALUES (?,?,?,?,?)",
                    [
                        (
                            r["id"],
                            r["title"] or "",
                            normalize_text_for_fts(r["content"] or ""),
                            r["feature_tags"] or "",
                            r["doc_name"] or "",
                        )
                        for r in rows
                    ],
                )
        db.commit()
    except sqlite3.OperationalError:
        pass


def _open_docs(db_path: Path) -> sqlite3.Connection:
    """Open a docs DB and migrate schema if needed."""
    db = _open(db_path)
    for col, col_type in _DOCS_MIGRATIONS:
        try:
            db.execute(f"ALTER TABLE doc_sections ADD COLUMN {col} {col_type}")
            db.commit()
        except sqlite3.OperationalError:
            pass  # column already exists
    _ensure_docs_fts_and_pages(db)
    return db


def insert_doc_sections_batch(
    db_path: Path,
    sections: list,
    embeddings: list[list[float]],
) -> None:
    """Insert a batch of DocSection objects, embeddings, and FTS5 entries."""
    db = _open_docs(db_path)
    try:
        has_fts = _has_table(db, "fts_docs")
        for sec, emb in zip(sections, embeddings):
            doc_name = getattr(sec, "doc_name", "")
            cur = db.execute(
                """
                INSERT INTO doc_sections
                  (source_path, doc_type, chapter, section, subsection,
                   title, content, page_range, feature_tags,
                   doc_name, doc_revision, doc_status, word_count, fig_table_refs)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (sec.source_path, sec.doc_type, sec.chapter, sec.section, sec.subsection,
                 sec.title, sec.content, sec.page_range, sec.feature_tags,
                 doc_name, getattr(sec, "doc_revision", ""),
                 getattr(sec, "doc_status", ""), getattr(sec, "word_count", 0),
                 getattr(sec, "fig_table_refs", "")),
            )
            section_id = cur.lastrowid
            db.execute(
                "INSERT INTO vec_docs (section_id, embedding) VALUES (?,?)",
                (section_id, to_blob(emb)),
            )
            if has_fts:
                db.execute(
                    "INSERT INTO fts_docs (rowid, title, content, feature_tags, doc_name) "
                    "VALUES (?,?,?,?,?)",
                    (
                        section_id,
                        sec.title or "",
                        normalize_text_for_fts(sec.content or ""),
                        sec.feature_tags or "",
                        doc_name,
                    ),
                )
        db.commit()
    finally:
        db.close()


def insert_doc_pages_batch(db_path: Path, pages: list) -> None:
    """Insert a batch of DocPage objects into `doc_pages` in a single transaction."""
    if not pages:
        return
    db = _open_docs(db_path)
    try:
        if not _has_table(db, "doc_pages"):
            return
        db.executemany(
            "INSERT INTO doc_pages (source_path, doc_name, page_number, content) VALUES (?,?,?,?)",
            [(p.source_path, p.doc_name, p.page_number, p.content) for p in pages],
        )
        db.commit()
    finally:
        db.close()


def upsert_manifest_rows_batch(
    db_path: Path,
    rows: list[tuple[str, str, float, str]],
) -> None:
    """Upsert many manifest rows in a single transaction, preserving outcome columns.

    Each row is (rel_path, input_root, mtime, sha256).
    """
    if not rows:
        return
    db = _open(db_path)
    try:
        db.executemany(
            "INSERT INTO file_manifest (rel_path, input_root, mtime, sha256) VALUES (?,?,?,?) "
            "ON CONFLICT(rel_path, input_root) DO UPDATE SET "
            "mtime = excluded.mtime, sha256 = excluded.sha256",
            rows,
        )
        db.commit()
    finally:
        db.close()


def get_symbol(db_path: Path, name: str) -> dict | None:
    db = _open_code(db_path)
    try:
        row = db.execute(
            """
            SELECT c.symbol_name, c.type, c.language, c.file_path, c.line_start, c.line_end, c.code_text
            FROM symbols s
            JOIN code_chunks c ON c.id = s.chunk_id
            WHERE s.name = ?
            """,
            (name,),
        ).fetchone()
    finally:
        db.close()
    if row is None:
        return None
    return dict(row)


def list_symbols(db_path: Path, pattern: str = "", limit: int = 200) -> list[dict[str, Any]]:
    db = _open_code(db_path)
    try:
        if pattern:
            rows = db.execute(
                """
                SELECT name, type, language, file_path, line_number
                FROM symbols
                WHERE name LIKE ?
                ORDER BY name
                LIMIT ?
                """,
                (f"%{pattern}%", limit),
            ).fetchall()
        else:
            rows = db.execute(
                """
                SELECT name, type, language, file_path, line_number
                FROM symbols
                ORDER BY name
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
    finally:
        db.close()

    results = []
    for row in rows:
        results.append({
            "name": row["name"],
            "type": row["type"],
            "language": row["language"] or "",
            "file": row["file_path"],
            "line": row["line_number"],
        })
    return results


def init_docs_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = _open(db_path)
    try:
        db.executescript(f"""
            CREATE TABLE IF NOT EXISTS doc_sections (
                id            INTEGER PRIMARY KEY,
                source_path   TEXT,
                doc_type      TEXT,
                chapter       INTEGER,
                section       INTEGER,
                subsection    TEXT,
                title         TEXT,
                content       TEXT,
                page_range    TEXT,
                feature_tags  TEXT,
                doc_name      TEXT,
                doc_revision  TEXT,
                doc_status    TEXT,
                word_count    INTEGER,
                fig_table_refs TEXT
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS vec_docs USING vec0(
                section_id INTEGER,
                embedding float[{EMBEDDING_DIM}] distance_metric=cosine
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS fts_docs USING fts5(
                title,
                content,
                feature_tags,
                doc_name,
                tokenize='unicode61'
            );
            CREATE TABLE IF NOT EXISTS doc_pages (
                id          INTEGER PRIMARY KEY,
                source_path TEXT NOT NULL,
                doc_name    TEXT NOT NULL,
                page_number INTEGER NOT NULL,
                content     TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_doc_pages_lookup
                ON doc_pages (doc_name, page_number);
            CREATE INDEX IF NOT EXISTS idx_doc_pages_source
                ON doc_pages (source_path);
            CREATE TABLE IF NOT EXISTS file_manifest (
                rel_path    TEXT NOT NULL,
                input_root  TEXT NOT NULL,
                mtime       REAL NOT NULL,
                sha256      TEXT NOT NULL,
                status      TEXT,
                reason      TEXT,
                chunk_count INTEGER,
                error_ratio REAL,
                PRIMARY KEY (rel_path, input_root)
            );
            CREATE TABLE IF NOT EXISTS build_meta (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)
        db.commit()
    finally:
        db.close()


def load_manifest(db_path: Path) -> dict[tuple[str, str], tuple[float, str]]:
    """Return {(input_root, rel_path): (mtime, sha256)} for all rows in file_manifest."""
    if not db_path.exists():
        return {}
    db = _open(db_path)
    try:
        if not _has_table(db, "file_manifest"):
            return {}
        rows = db.execute(
            "SELECT input_root, rel_path, mtime, sha256 FROM file_manifest"
        ).fetchall()
    finally:
        db.close()
    return {(r["input_root"], r["rel_path"]): (r["mtime"], r["sha256"]) for r in rows}


def set_build_meta(db_path: Path, key: str, value: str) -> None:
    """Store a key/value entry in `build_meta` (creating the table if needed)."""
    db = _open(db_path)
    try:
        db.execute(
            "CREATE TABLE IF NOT EXISTS build_meta ("
            "key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        db.execute(
            "INSERT OR REPLACE INTO build_meta (key, value) VALUES (?, ?)",
            (key, value),
        )
        db.commit()
    finally:
        db.close()


def get_build_meta(db_path: Path, key: str) -> str | None:
    """Return a value from `build_meta`, or None if DB, table, or key is missing."""
    if not db_path.exists():
        return None
    db = _open(db_path)
    try:
        if not _has_table(db, "build_meta"):
            return None
        row = db.execute(
            "SELECT value FROM build_meta WHERE key = ?",
            (key,),
        ).fetchone()
        return row["value"] if row is not None else None
    finally:
        db.close()


def load_failed_paths(db_path: Path) -> set[tuple[str, str]]:
    """Return {(input_root, rel_path)} for rows with status 'unreadable' or 'parse_failed'."""
    if not db_path.exists():
        return set()
    db = _open(db_path)
    try:
        if not _has_table(db, "file_manifest"):
            return set()
        rows = db.execute(
            "SELECT input_root, rel_path FROM file_manifest "
            "WHERE status IN ('unreadable', 'parse_failed')"
        ).fetchall()
    finally:
        db.close()
    return {(r["input_root"], r["rel_path"]) for r in rows}


def upsert_manifest_row(
    db_path: Path, rel_path: str, input_root: str, mtime: float, sha256: str
) -> None:
    db = _open(db_path)
    try:
        db.execute(
            "INSERT INTO file_manifest (rel_path, input_root, mtime, sha256) VALUES (?,?,?,?) "
            "ON CONFLICT(rel_path, input_root) DO UPDATE SET "
            "mtime = excluded.mtime, sha256 = excluded.sha256",
            (rel_path, input_root, mtime, sha256),
        )
        db.commit()
    finally:
        db.close()


def delete_manifest_row(db_path: Path, rel_path: str, input_root: str) -> None:
    db = _open(db_path)
    try:
        db.execute(
            "DELETE FROM file_manifest WHERE rel_path = ? AND input_root = ?",
            (rel_path, input_root),
        )
        db.commit()
    finally:
        db.close()


def delete_sections_for_source(db_path: Path, source_path: str) -> None:
    """Remove all doc_sections, FTS entries, doc_pages, and vectors for a source file."""
    db = _open_docs(db_path)
    try:
        rows = db.execute(
            "SELECT id FROM doc_sections WHERE source_path = ?", (source_path,)
        ).fetchall()
        ids = [r["id"] for r in rows]
        if ids:
            placeholders = ",".join("?" * len(ids))
            db.execute(f"DELETE FROM vec_docs WHERE section_id IN ({placeholders})", ids)
            if _has_table(db, "fts_docs"):
                db.execute(f"DELETE FROM fts_docs WHERE rowid IN ({placeholders})", ids)
            db.execute(f"DELETE FROM doc_sections WHERE id IN ({placeholders})", ids)
        if _has_table(db, "doc_pages"):
            db.execute("DELETE FROM doc_pages WHERE source_path = ?", (source_path,))
        db.commit()
    finally:
        db.close()


def insert_doc_section(
    db_path: Path,
    source_path: str,
    doc_type: str,
    chapter: int,
    section: int,
    subsection: str,
    title: str,
    content: str,
    page_range: str,
    feature_tags: str,
    embedding: list[float],
    doc_name: str = "",
    doc_revision: str = "",
    doc_status: str = "",
    word_count: int = 0,
    fig_table_refs: str = "",
) -> int:
    db = _open_docs(db_path)
    try:
        cur = db.execute(
            """
            INSERT INTO doc_sections
              (source_path, doc_type, chapter, section, subsection,
               title, content, page_range, feature_tags,
               doc_name, doc_revision, doc_status, word_count, fig_table_refs)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (source_path, doc_type, chapter, section, subsection,
             title, content, page_range, feature_tags,
             doc_name, doc_revision, doc_status, word_count, fig_table_refs),
        )
        section_id = cur.lastrowid
        db.execute(
            "INSERT INTO vec_docs (section_id, embedding) VALUES (?, ?)",
            (section_id, to_blob(embedding)),
        )
        if _has_table(db, "fts_docs"):
            db.execute(
                "INSERT INTO fts_docs (rowid, title, content, feature_tags, doc_name) "
                "VALUES (?, ?, ?, ?, ?)",
                (section_id, title or "", normalize_text_for_fts(content or ""), feature_tags or "", doc_name),
            )
        db.commit()
    finally:
        db.close()
    return section_id


def _rrf_fuse(
    vec_hits: list[tuple[int, float]],
    fts_hits: list[tuple[int, float]],
    top_k: int,
    has_exact_tokens: bool,
) -> list[dict[str, Any]]:
    """Fuse dense vector and FTS5 BM25 ranked IDs via Reciprocal Rank Fusion."""
    w_vec = 1.0
    w_lex = 1.35 if has_exact_tokens else 1.0
    max_rrf = (w_vec + w_lex) / (_RRF_K + 1)

    vec_rank: dict[int, tuple[int, float]] = {
        rid: (idx + 1, max(0.0, 1.0 - dist))
        for idx, (rid, dist) in enumerate(vec_hits)
    }
    fts_rank: dict[int, tuple[int, float]] = {
        rid: (idx + 1, -bm25_val)
        for idx, (rid, bm25_val) in enumerate(fts_hits)
    }

    fused: list[dict[str, Any]] = []
    for rid in set(vec_rank) | set(fts_rank):
        vr = vec_rank.get(rid)
        fr = fts_rank.get(rid)
        rrf = (w_vec / (_RRF_K + vr[0]) if vr else 0.0) + (w_lex / (_RRF_K + fr[0]) if fr else 0.0)
        norm_score = min(1.0, rrf / max_rrf)
        if vr and fr:
            match_type = "hybrid"
        elif fr:
            match_type = "lexical"
        else:
            match_type = "semantic"
        fused.append({
            "id": rid,
            "score": round(norm_score, 4),
            "semantic_score": round(vr[1], 4) if vr else None,
            "lexical_score": round(fr[1], 4) if fr else None,
            "match_type": match_type,
        })

    fused.sort(key=lambda item: item["score"], reverse=True)
    return fused[:top_k]


def search_docs(
    db_path: Path,
    query_embedding: list[float],
    top_k: int = 5,
    query_text: str = "",
) -> list[dict[str, Any]]:
    db = _open_docs(db_path)
    try:
        use_hybrid = bool(query_text.strip()) and _has_table(db, "fts_docs")
        candidate_k = max(top_k * 4, 30) if use_hybrid else top_k

        vec_rows = db.execute(
            """
            SELECT section_id, distance
            FROM vec_docs
            WHERE embedding MATCH ?
              AND k = ?
            ORDER BY distance
            """,
            (to_blob(query_embedding), candidate_k),
        ).fetchall()
        vec_hits = [(r["section_id"], float(r["distance"])) for r in vec_rows]

        if use_hybrid:
            _, _, has_exact = _build_fts_queries(query_text)
            fts_hits = _fts_search_ids(db, "fts_docs", query_text, candidate_k)
            ranked = _rrf_fuse(vec_hits, fts_hits, top_k=top_k, has_exact_tokens=has_exact)
        else:
            ranked = [
                {
                    "id": rid,
                    "score": round(max(0.0, 1.0 - dist), 4),
                    "semantic_score": round(max(0.0, 1.0 - dist), 4),
                    "lexical_score": None,
                    "match_type": "semantic",
                }
                for rid, dist in vec_hits[:top_k]
            ]

        if not ranked:
            return []

        ids = [r["id"] for r in ranked]
        placeholders = ",".join("?" * len(ids))
        row_map = {
            r["id"]: r
            for r in db.execute(
                f"""
                SELECT
                    id, source_path, doc_type, doc_name, doc_revision, doc_status,
                    chapter, section, subsection, title,
                    content, page_range, feature_tags,
                    word_count, fig_table_refs
                FROM doc_sections
                WHERE id IN ({placeholders})
                """,
                ids,
            ).fetchall()
        }
    finally:
        db.close()

    results = []
    for item in ranked:
        row = row_map.get(item["id"])
        if row is None:
            continue
        tags = row["feature_tags"] or ""
        refs = row["fig_table_refs"] or ""
        snippet, is_truncated = _truncate_snippet(row["content"] or "", DOC_SNIPPET_LIMIT)
        entry = {
            "source_path": row["source_path"] or "",
            "doc_name": row["doc_name"] or "",
            "doc_revision": row["doc_revision"] or "",
            "doc_status": row["doc_status"] or "",
            "doc_type": row["doc_type"],
            "chapter": row["chapter"],
            "section": row["section"],
            "subsection": row["subsection"] or "",
            "title": row["title"],
            "content": snippet,
            "truncated": is_truncated,
            "page_range": row["page_range"] or "",
            "feature_tags": [t for t in tags.split(",") if t] if tags else [],
            "word_count": row["word_count"] or 0,
            "fig_table_refs": [r for r in refs.split(",") if r] if refs else [],
            "similarity_score": item["score"],
            "match_type": item["match_type"],
        }
        if item["lexical_score"] is not None:
            entry["lexical_score"] = item["lexical_score"]
        results.append(entry)
    return results


def search_code(
    db_path: Path,
    query_embedding: list[float],
    top_k: int = 5,
    query_text: str = "",
) -> list[dict[str, Any]]:
    db = _open_code(db_path)
    try:
        use_hybrid = bool(query_text.strip()) and _has_table(db, "fts_code")
        candidate_k = max(top_k * 4, 30) if use_hybrid else top_k * 3

        vec_rows = db.execute(
            """
            SELECT chunk_id, distance
            FROM vec_code
            WHERE embedding MATCH ?
              AND k = ?
            ORDER BY distance
            """,
            (to_blob(query_embedding), candidate_k),
        ).fetchall()
        vec_hits = [(r["chunk_id"], float(r["distance"])) for r in vec_rows]

        if use_hybrid:
            _, _, has_exact = _build_fts_queries(query_text)
            fts_hits = _fts_search_ids(db, "fts_code", query_text, candidate_k)
            ranked = _rrf_fuse(vec_hits, fts_hits, top_k=candidate_k, has_exact_tokens=has_exact)
        else:
            ranked = [
                {
                    "id": rid,
                    "score": round(max(0.0, 1.0 - dist), 4),
                    "semantic_score": round(max(0.0, 1.0 - dist), 4),
                    "lexical_score": None,
                    "match_type": "semantic",
                }
                for rid, dist in vec_hits
            ]

        if not ranked:
            return []

        ids = [r["id"] for r in ranked]
        placeholders = ",".join("?" * len(ids))
        row_map = {
            r["id"]: r
            for r in db.execute(
                f"""
                SELECT
                    id, symbol_name, file_path, file_name,
                    line_start, line_end, code_text, type,
                    language, parent_name, call_depth, chunk_index
                FROM code_chunks
                WHERE id IN ({placeholders})
                """,
                ids,
            ).fetchall()
        }
    finally:
        db.close()

    results = []
    for item in ranked:
        row = row_map.get(item["id"])
        if row is None or row["type"] == "text":
            continue
        snippet, is_truncated = _truncate_snippet(row["code_text"] or "", CODE_SNIPPET_LIMIT)
        entry = {
            "symbol_name": row["symbol_name"],
            "file_path": row["file_path"],
            "file_name": row["file_name"] or "",
            "line_start": row["line_start"],
            "line_end": row["line_end"],
            "code_snippet": snippet,
            "truncated": is_truncated,
            "type": row["type"],
            "language": row["language"] or "",
            "parent_name": row["parent_name"] or "",
            "call_depth": row["call_depth"] or 0,
            "chunk_index": row["chunk_index"] or 0,
            "similarity_score": item["score"],
            "match_type": item["match_type"],
        }
        if item["lexical_score"] is not None:
            entry["lexical_score"] = item["lexical_score"]
        results.append(entry)
        if len(results) >= top_k:
            break
    return results


def _parse_page_range(page_range: str) -> tuple[int, int] | None:
    if not page_range:
        return None
    parts = [p.strip() for p in page_range.split("-") if p.strip().isdigit()]
    if len(parts) == 1:
        p = int(parts[0])
        return p, p
    if len(parts) >= 2:
        return int(parts[0]), int(parts[1])
    return None


def get_page_context(
    db_path: Path,
    doc_name: str,
    page_number: int,
    padding_pages: int = 0,
) -> dict[str, Any] | None:
    """Retrieve contiguous page text (or doc_sections fallback) around `page_number`."""
    pad = max(0, min(int(padding_pages), 5))
    start_p = max(1, int(page_number) - pad)
    end_p = int(page_number) + pad

    db = _open_docs(db_path)
    try:
        if _has_table(db, "doc_pages"):
            rows = db.execute(
                """
                SELECT source_path, doc_name, page_number, content
                FROM doc_pages
                WHERE doc_name = ? AND page_number BETWEEN ? AND ?
                ORDER BY page_number ASC
                """,
                (doc_name, start_p, end_p),
            ).fetchall()
            if not rows:
                like_pat = f"%{doc_name}%"
                rows = db.execute(
                    """
                    SELECT source_path, doc_name, page_number, content
                    FROM doc_pages
                    WHERE (doc_name LIKE ? OR source_path LIKE ?)
                      AND page_number BETWEEN ? AND ?
                    ORDER BY page_number ASC
                    """,
                    (like_pat, like_pat, start_p, end_p),
                ).fetchall()
            if rows:
                return {
                    "doc_name": rows[0]["doc_name"],
                    "source_path": rows[0]["source_path"],
                    "requested_page": int(page_number),
                    "padding_pages": pad,
                    "fallback_used": False,
                    "pages": [
                        {"page_number": r["page_number"], "content": r["content"]}
                        for r in rows
                    ],
                }

        # Fallback for legacy docs.db files built without doc_pages
        sec_rows = db.execute(
            """
            SELECT source_path, doc_name, title, content, page_range
            FROM doc_sections
            WHERE doc_name = ? OR doc_name LIKE ? OR source_path LIKE ?
            ORDER BY id ASC
            """,
            (doc_name, f"%{doc_name}%", f"%{doc_name}%"),
        ).fetchall()
    finally:
        db.close()

    matched_sections = []
    for r in sec_rows:
        pr = _parse_page_range(r["page_range"] or "")
        if pr is not None and pr[0] <= end_p and pr[1] >= start_p:
            matched_sections.append(r)

    if not matched_sections:
        return None

    return {
        "doc_name": matched_sections[0]["doc_name"] or doc_name,
        "source_path": matched_sections[0]["source_path"] or "",
        "requested_page": int(page_number),
        "padding_pages": pad,
        "fallback_used": True,
        "pages": [
            {
                "page_range": r["page_range"],
                "title": r["title"],
                "content": r["content"],
            }
            for r in matched_sections
        ],
    }


def lookup_register_in_code_db(
    db_path: Path,
    *,
    address: str | None = None,
    register_name: str | None = None,
    base_address: str | None = None,
    offset: str | None = None,
    soc: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Query structured `registers` and fallback FTS5/code_chunks for a register/address."""
    addr_int = parse_int_literal(address)
    base_int = parse_int_literal(base_address)
    off_int = parse_int_literal(offset)

    if addr_int is not None and base_int is None and off_int is None:
        addr_hex = format_hex(addr_int, 8)
        candidates = split_address_candidates(addr_int)
    else:
        addr_hex = format_hex(addr_int, 8) if addr_int is not None else ""
        if base_int is not None and off_int is not None:
            candidates = [(format_hex(base_int, 8), format_hex(off_int))]
            if not addr_hex:
                addr_hex = format_hex(base_int + off_int, 8)
        else:
            candidates = []

    db = _open_code(db_path)
    try:
        reg_matches: list[dict[str, Any]] = []
        bitfields: list[dict[str, Any]] = []
        seen_ids: set[int] = set()

        if _has_table(db, "registers"):
            def _add_rows(rows):
                for r in rows:
                    if r["id"] not in seen_ids:
                        seen_ids.add(r["id"])
                        reg_matches.append(dict(r))

            if addr_hex:
                _add_rows(
                    db.execute(
                        "SELECT * FROM registers WHERE full_address = ? LIMIT ?",
                        (addr_hex, limit),
                    ).fetchall()
                )
            for cand_base, cand_off in candidates:
                _add_rows(
                    db.execute(
                        "SELECT * FROM registers WHERE base_address = ? AND offset = ? LIMIT ?",
                        (cand_base, cand_off, limit),
                    ).fetchall()
                )
                _add_rows(
                    db.execute(
                        "SELECT * FROM registers WHERE offset = ? AND mask = '' LIMIT ?",
                        (cand_off, limit),
                    ).fetchall()
                )
            if off_int is not None:
                _add_rows(
                    db.execute(
                        "SELECT * FROM registers WHERE offset = ? AND mask = '' LIMIT ?",
                        (format_hex(off_int), limit),
                    ).fetchall()
                )
            if base_int is not None:
                _add_rows(
                    db.execute(
                        "SELECT * FROM registers WHERE base_address = ? LIMIT ?",
                        (format_hex(base_int, 8), limit),
                    ).fetchall()
                )
            if register_name:
                _add_rows(
                    db.execute(
                        "SELECT * FROM registers WHERE register_name LIKE ? AND mask = '' LIMIT ?",
                        (f"%{register_name}%", limit),
                    ).fetchall()
                )

            if soc:
                soc_lower = soc.lower()
                soc_filtered = [
                    m for m in reg_matches
                    if soc_lower in (m.get("file_path") or "").lower()
                    or soc_lower in (m.get("register_name") or "").lower()
                ]
                if soc_filtered:
                    reg_matches = soc_filtered

            # Gather bitfield masks attached to matched registers
            reg_names_for_bf = [
                m["register_name"] for m in reg_matches if not m.get("mask")
            ]
            if register_name:
                reg_names_for_bf.append(register_name)
            seen_bf: set[int] = set()
            for rn in dict.fromkeys(reg_names_for_bf):
                if not rn:
                    continue
                bf_rows = db.execute(
                    """
                    SELECT * FROM registers
                    WHERE mask != '' AND (module = ? OR register_name LIKE ?)
                    ORDER BY CAST(shift AS INTEGER) ASC, id ASC
                    LIMIT 64
                    """,
                    (rn, f"{rn}_%"),
                ).fetchall()
                for b in bf_rows:
                    if b["id"] not in seen_bf:
                        seen_bf.add(b["id"])
                        bitfields.append({
                            "name": b["register_name"],
                            "bits": b["description"],
                            "mask": b["mask"],
                            "shift": b["shift"],
                            "file_path": b["file_path"],
                            "line_number": b["line_number"],
                        })

        # Fallback / supplement via FTS5 on code_chunks
        code_hits: list[dict[str, Any]] = []
        if _has_table(db, "fts_code"):
            terms: list[str] = []
            if register_name:
                terms.append(register_name)
            if addr_hex:
                terms.append(addr_hex)
            if off_int is not None:
                terms.extend(offset_query_variants(off_int)[:3])
            elif candidates:
                cand_off_int = parse_int_literal(candidates[0][1])
                if cand_off_int is not None:
                    terms.extend(offset_query_variants(cand_off_int)[:3])
                terms.append(candidates[0][0])

            if terms:
                q_str = " ".join(dict.fromkeys(terms))
                fts_ids = _fts_search_ids(db, "fts_code", q_str, 8)
                if fts_ids:
                    ids = [rid for rid, _ in fts_ids]
                    placeholders = ",".join("?" * len(ids))
                    rows = {
                        r["id"]: r
                        for r in db.execute(
                            f"SELECT id, symbol_name, file_path, line_start, line_end, code_text, type "
                            f"FROM code_chunks WHERE id IN ({placeholders})",
                            ids,
                        ).fetchall()
                    }
                    for rid, bm25_s in fts_ids:
                        r = rows.get(rid)
                        if r is not None:
                            snip, _ = _truncate_snippet(r["code_text"] or "", CODE_SNIPPET_LIMIT)
                            code_hits.append({
                                "symbol_name": r["symbol_name"],
                                "file_path": r["file_path"],
                                "line_start": r["line_start"],
                                "line_end": r["line_end"],
                                "type": r["type"],
                                "code_snippet": snip,
                                "lexical_score": round(-bm25_s, 4),
                            })
    finally:
        db.close()

    return {
        "registers": reg_matches[:limit],
        "bitfields": bitfields,
        "code_hits": code_hits,
    }


def lookup_register_in_docs_db(
    db_path: Path,
    *,
    address: str | None = None,
    register_name: str | None = None,
    base_address: str | None = None,
    offset: str | None = None,
    soc: str | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Lexical lookup in docs.db using register name and base+offset variants."""
    addr_int = parse_int_literal(address)
    base_int = parse_int_literal(base_address)
    off_int = parse_int_literal(offset)

    terms: list[str] = []
    if register_name:
        terms.append(register_name)
    if soc:
        terms.append(soc)
    if addr_int is not None:
        terms.append(format_hex(addr_int, 8))
        if base_int is None and off_int is None:
            for cand_base, cand_off in split_address_candidates(addr_int)[:1]:
                terms.append(cand_base)
                c_off_i = parse_int_literal(cand_off)
                if c_off_i is not None:
                    terms.extend(offset_query_variants(c_off_i)[:3])
    if base_int is not None:
        terms.append(format_hex(base_int, 8))
    if off_int is not None:
        terms.extend(offset_query_variants(off_int)[:3])

    if not terms:
        return []

    db = _open_docs(db_path)
    try:
        if not _has_table(db, "fts_docs"):
            return []
        q_str = " ".join(dict.fromkeys(terms))
        fts_ids = _fts_search_ids(db, "fts_docs", q_str, limit)
        if not fts_ids:
            return []
        ids = [rid for rid, _ in fts_ids]
        placeholders = ",".join("?" * len(ids))
        row_map = {
            r["id"]: r
            for r in db.execute(
                f"SELECT id, source_path, doc_name, title, content, page_range "
                f"FROM doc_sections WHERE id IN ({placeholders})",
                ids,
            ).fetchall()
        }
    finally:
        db.close()

    results = []
    for rid, bm25_s in fts_ids:
        r = row_map.get(rid)
        if r is None:
            continue
        snip, truncated = _truncate_snippet(r["content"] or "", DOC_SNIPPET_LIMIT)
        results.append({
            "doc_name": r["doc_name"] or "",
            "source_path": r["source_path"] or "",
            "title": r["title"] or "",
            "page_range": r["page_range"] or "",
            "content": snip,
            "truncated": truncated,
            "lexical_score": round(-bm25_s, 4),
        })
    return results
