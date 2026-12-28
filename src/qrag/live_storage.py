"""Content-addressed per-PDF micro-DB storage and metadata registry for Live QRAG.

Stores each indexed PDF in ``<QRAG_HOME>/cache/<sha256>.db`` (default
``~/.qrag/cache/<sha256>.db``) and tracks per-document metadata, sync state,
hit/session counters, and TTL expiration in ``<QRAG_HOME>/cache/registry.db``.

All SQLite connections opened through this module enable WAL mode
(``PRAGMA journal_mode=WAL``) and a busy timeout so concurrent readers never hit
``SQLITE_BUSY`` while background workers write.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import sqlite_vec

from .config import live_cache_dir, live_registry_path
from .embedder import EMBEDDING_DIM

BUILD_TIERS: tuple[str, ...] = (
    "queued",
    "fast_ready",
    "deep_indexing",
    "ready",
    "failed",
)
DEFAULT_TTL_DAYS = 7
PROMOTION_HIT_THRESHOLD = 10
PROMOTION_SESSION_THRESHOLD = 3
WAL_BUSY_TIMEOUT_MS = 5000

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_HASH_CHUNK_SIZE = 65536
_MTIME_TOLERANCE_S = 1e-6


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _fmt_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _parse_iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _default_ttl(now: datetime | None = None, ttl_days: int = DEFAULT_TTL_DAYS) -> str:
    base = now if now is not None else _utc_now()
    return _fmt_iso(base + timedelta(days=ttl_days))


def _normalize_path(path: str | Path) -> str:
    return str(Path(path).expanduser().resolve())


def validate_sha256(sha256: str) -> str:
    """Normalize and validate a 64-character hexadecimal SHA-256 digest."""
    digest = sha256.strip().lower()
    if not _SHA256_RE.match(digest):
        raise ValueError(f"Invalid SHA-256 digest: {sha256!r}")
    return digest


def validate_build_tier(build_tier: str) -> str:
    """Validate that *build_tier* is one of the allowed Live QRAG states."""
    if build_tier not in BUILD_TIERS:
        allowed = ", ".join(BUILD_TIERS)
        raise ValueError(f"Invalid build_tier {build_tier!r}; expected one of: {allowed}")
    return build_tier


def compute_file_sha256(path: str | Path, chunk_size: int = _HASH_CHUNK_SIZE) -> str:
    """Compute the lowercase hex SHA-256 digest of *path*'s bytes."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def stat_file(path: str | Path) -> tuple[int, float]:
    """Return ``(size_bytes, mtime)`` for *path*."""
    st = os.stat(path)
    return st.st_size, st.st_mtime


def micro_db_path(sha256: str, cache_dir: Path | None = None) -> Path:
    """Return ``<cache_dir>/<sha256>.db`` (default ``<QRAG_HOME>/cache/<sha256>.db``)."""
    digest = validate_sha256(sha256)
    base = cache_dir if cache_dir is not None else live_cache_dir()
    return base / f"{digest}.db"


def open_live_db(
    db_path: Path,
    *,
    load_vec: bool = True,
    busy_timeout_ms: int = WAL_BUSY_TIMEOUT_MS,
) -> sqlite3.Connection:
    """Open a Live QRAG SQLite database configured in WAL mode.

    Configures ``journal_mode=WAL``, ``synchronous=NORMAL``, and
    ``busy_timeout`` so concurrent reads succeed without ``SQLITE_BUSY`` during
    background writes. Loads the ``sqlite-vec`` extension when *load_vec* is
    ``True``.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(db_path), timeout=busy_timeout_ms / 1000.0)
    db.row_factory = sqlite3.Row
    db.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    if load_vec:
        db.enable_load_extension(True)
        sqlite_vec.load(db)
        db.enable_load_extension(False)
    return db


_MICRO_DB_MIGRATIONS: tuple[tuple[str, str], ...] = (
    ("sha256", "TEXT"),
    ("page_num", "INTEGER"),
    ("parser_tier", "TEXT"),
)


def ensure_micro_db_migrations(db: sqlite3.Connection) -> None:
    """Ensure provenance columns exist on ``doc_sections`` for older micro-DBs."""
    existing_cols = {
        row["name"]
        for row in db.execute("PRAGMA table_info(doc_sections)").fetchall()
    }
    for col_name, col_type in _MICRO_DB_MIGRATIONS:
        if col_name not in existing_cols:
            db.execute(f"ALTER TABLE doc_sections ADD COLUMN {col_name} {col_type}")


def init_micro_db(sha256: str, cache_dir: Path | None = None) -> Path:
    """Create/initialize a content-addressed per-PDF micro-DB in WAL mode."""
    db_path = micro_db_path(sha256, cache_dir=cache_dir)
    db = open_live_db(db_path, load_vec=True)
    try:
        db.executescript(f"""
            CREATE TABLE IF NOT EXISTS doc_sections (
                id             INTEGER PRIMARY KEY,
                source_path    TEXT,
                doc_type       TEXT,
                chapter        INTEGER,
                section        INTEGER,
                subsection     TEXT,
                title          TEXT,
                content        TEXT,
                page_range     TEXT,
                feature_tags   TEXT,
                doc_name       TEXT,
                doc_revision   TEXT,
                doc_status     TEXT,
                word_count     INTEGER,
                fig_table_refs TEXT,
                sha256         TEXT,
                page_num       INTEGER,
                parser_tier    TEXT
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
            CREATE TABLE IF NOT EXISTS build_meta (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
        """)
        ensure_micro_db_migrations(db)
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_doc_sections_tier "
            "ON doc_sections (parser_tier)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_doc_sections_page_num "
            "ON doc_sections (page_num)"
        )
        db.commit()
    finally:
        db.close()
    return db_path


@dataclass
class LiveDocRecord:
    """Metadata row stored in the Live QRAG registry."""

    sha256: str
    source_path: str
    size_bytes: int
    mtime: float
    page_count: int = 0
    build_tier: str = "queued"
    pages_done: int = 0
    hit_count: int = 0
    session_ids: list[str] = field(default_factory=list)
    last_hit_at: str | None = None
    ttl_expires_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "sha256": self.sha256,
            "source_path": self.source_path,
            "size_bytes": self.size_bytes,
            "mtime": self.mtime,
            "page_count": self.page_count,
            "build_tier": self.build_tier,
            "pages_done": self.pages_done,
            "hit_count": self.hit_count,
            "session_ids": list(self.session_ids),
            "last_hit_at": self.last_hit_at,
            "ttl_expires_at": self.ttl_expires_at,
        }

    def is_expired(self, now: datetime | None = None) -> bool:
        if not self.ttl_expires_at:
            return False
        ref = now if now is not None else _utc_now()
        return _parse_iso(self.ttl_expires_at) <= ref

    def needs_promotion(
        self,
        hit_threshold: int = PROMOTION_HIT_THRESHOLD,
        session_threshold: int = PROMOTION_SESSION_THRESHOLD,
    ) -> bool:
        return (
            self.hit_count >= hit_threshold
            or len(self.session_ids) >= session_threshold
        )


@dataclass
class SyncCheckResult:
    """Result of comparing a PDF on disk against the Live QRAG registry."""

    status: str  # "in_sync" | "out_of_sync" | "new" | "missing_file" | "hash_changed"
    source_path: str
    size_bytes: int | None = None
    mtime: float | None = None
    expected_sha256: str | None = None
    actual_sha256: str | None = None
    record: LiveDocRecord | None = None
    prompt: str | None = None

    @property
    def needs_resync(self) -> bool:
        return self.status in ("out_of_sync", "hash_changed")


def _row_to_record(row: sqlite3.Row) -> LiveDocRecord:
    raw_sessions = row["session_ids"] or "[]"
    sessions = json.loads(raw_sessions)
    return LiveDocRecord(
        sha256=row["sha256"],
        source_path=row["source_path"],
        size_bytes=row["size_bytes"],
        mtime=row["mtime"],
        page_count=row["page_count"],
        build_tier=row["build_tier"],
        pages_done=row["pages_done"],
        hit_count=row["hit_count"],
        session_ids=list(sessions),
        last_hit_at=row["last_hit_at"],
        ttl_expires_at=row["ttl_expires_at"],
    )


class LiveRegistry:
    """SQLite WAL registry tracking content-addressed live PDF micro-DBs."""

    def __init__(
        self,
        registry_path: Path | None = None,
        cache_dir: Path | None = None,
    ) -> None:
        self.cache_dir = Path(cache_dir) if cache_dir is not None else live_cache_dir()
        if registry_path is not None:
            self.registry_path = Path(registry_path)
        elif cache_dir is not None:
            self.registry_path = self.cache_dir / "registry.db"
        else:
            self.registry_path = live_registry_path()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        return open_live_db(self.registry_path, load_vec=False)

    def _init_schema(self) -> None:
        tiers_sql = ", ".join(f"'{t}'" for t in BUILD_TIERS)
        db = self._connect()
        try:
            db.executescript(f"""
                CREATE TABLE IF NOT EXISTS live_docs (
                    sha256         TEXT PRIMARY KEY,
                    source_path    TEXT NOT NULL,
                    size_bytes     INTEGER NOT NULL,
                    mtime          REAL NOT NULL,
                    page_count     INTEGER NOT NULL DEFAULT 0,
                    build_tier     TEXT NOT NULL DEFAULT 'queued'
                                   CHECK (build_tier IN ({tiers_sql})),
                    pages_done     INTEGER NOT NULL DEFAULT 0,
                    hit_count      INTEGER NOT NULL DEFAULT 0,
                    session_ids    TEXT NOT NULL DEFAULT '[]',
                    last_hit_at    TEXT,
                    ttl_expires_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_live_docs_source_path
                    ON live_docs (source_path);
                CREATE INDEX IF NOT EXISTS idx_live_docs_tier
                    ON live_docs (build_tier);
                CREATE INDEX IF NOT EXISTS idx_live_docs_ttl
                    ON live_docs (ttl_expires_at);
            """)
            db.commit()
        finally:
            db.close()

    def micro_db_path(self, sha256: str) -> Path:
        return micro_db_path(sha256, cache_dir=self.cache_dir)

    def init_micro_db(self, sha256: str) -> Path:
        return init_micro_db(sha256, cache_dir=self.cache_dir)

    def open_micro_db(self, sha256: str, *, load_vec: bool = True) -> sqlite3.Connection:
        return open_live_db(self.micro_db_path(sha256), load_vec=load_vec)

    def upsert(self, record: LiveDocRecord) -> LiveDocRecord:
        """Insert or replace a registry metadata row."""
        digest = validate_sha256(record.sha256)
        tier = validate_build_tier(record.build_tier)
        ttl = record.ttl_expires_at or _default_ttl()
        sessions = list(dict.fromkeys(record.session_ids))
        normalized = LiveDocRecord(
            sha256=digest,
            source_path=_normalize_path(record.source_path),
            size_bytes=int(record.size_bytes),
            mtime=float(record.mtime),
            page_count=int(record.page_count),
            build_tier=tier,
            pages_done=int(record.pages_done),
            hit_count=int(record.hit_count),
            session_ids=sessions,
            last_hit_at=record.last_hit_at,
            ttl_expires_at=ttl,
        )
        db = self._connect()
        try:
            db.execute(
                """
                INSERT OR REPLACE INTO live_docs (
                    sha256, source_path, size_bytes, mtime, page_count,
                    build_tier, pages_done, hit_count, session_ids,
                    last_hit_at, ttl_expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    normalized.sha256,
                    normalized.source_path,
                    normalized.size_bytes,
                    normalized.mtime,
                    normalized.page_count,
                    normalized.build_tier,
                    normalized.pages_done,
                    normalized.hit_count,
                    json.dumps(normalized.session_ids),
                    normalized.last_hit_at,
                    normalized.ttl_expires_at,
                ),
            )
            db.commit()
        finally:
            db.close()
        return normalized

    def register_file(
        self,
        path: str | Path,
        *,
        page_count: int = 0,
        build_tier: str = "queued",
        ttl_days: int = DEFAULT_TTL_DAYS,
        init_db: bool = True,
        now: datetime | None = None,
    ) -> LiveDocRecord:
        """Hash *path*, optionally initialize its WAL micro-DB, and upsert registry metadata."""
        resolved = Path(path).expanduser().resolve()
        size_bytes, mtime = stat_file(resolved)
        digest = compute_file_sha256(resolved)
        validate_build_tier(build_tier)

        if init_db:
            self.init_micro_db(digest)

        existing = self.get(digest)
        ttl_expires_at = _default_ttl(now=now, ttl_days=ttl_days)
        if existing is not None:
            record = LiveDocRecord(
                sha256=digest,
                source_path=str(resolved),
                size_bytes=size_bytes,
                mtime=mtime,
                page_count=page_count if page_count else existing.page_count,
                build_tier=existing.build_tier,
                pages_done=existing.pages_done,
                hit_count=existing.hit_count,
                session_ids=list(existing.session_ids),
                last_hit_at=existing.last_hit_at,
                ttl_expires_at=ttl_expires_at,
            )
        else:
            record = LiveDocRecord(
                sha256=digest,
                source_path=str(resolved),
                size_bytes=size_bytes,
                mtime=mtime,
                page_count=page_count,
                build_tier=build_tier,
                pages_done=0,
                hit_count=0,
                session_ids=[],
                last_hit_at=None,
                ttl_expires_at=ttl_expires_at,
            )
        return self.upsert(record)

    def get(self, sha256: str) -> LiveDocRecord | None:
        digest = validate_sha256(sha256)
        db = self._connect()
        try:
            row = db.execute(
                "SELECT * FROM live_docs WHERE sha256 = ?", (digest,)
            ).fetchone()
            return _row_to_record(row) if row is not None else None
        finally:
            db.close()

    def get_by_source_path(self, source_path: str | Path) -> LiveDocRecord | None:
        norm = _normalize_path(source_path)
        db = self._connect()
        try:
            row = db.execute(
                """
                SELECT * FROM live_docs
                WHERE source_path = ?
                ORDER BY COALESCE(last_hit_at, '') DESC, mtime DESC
                LIMIT 1
                """,
                (norm,),
            ).fetchone()
            return _row_to_record(row) if row is not None else None
        finally:
            db.close()

    def list_docs(self, *, build_tier: str | None = None) -> list[LiveDocRecord]:
        db = self._connect()
        try:
            if build_tier is not None:
                validate_build_tier(build_tier)
                rows = db.execute(
                    "SELECT * FROM live_docs WHERE build_tier = ? ORDER BY COALESCE(last_hit_at, '') DESC, sha256 ASC",
                    (build_tier,),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM live_docs ORDER BY COALESCE(last_hit_at, '') DESC, sha256 ASC"
                ).fetchall()
            return [_row_to_record(r) for r in rows]
        finally:
            db.close()

    def update_progress(
        self,
        sha256: str,
        *,
        build_tier: str | None = None,
        pages_done: int | None = None,
        page_count: int | None = None,
    ) -> LiveDocRecord:
        """Update build state and/or page progress for an existing doc."""
        digest = validate_sha256(sha256)
        if build_tier is not None:
            validate_build_tier(build_tier)
        db = self._connect()
        try:
            row = db.execute(
                "SELECT * FROM live_docs WHERE sha256 = ?", (digest,)
            ).fetchone()
            if row is None:
                raise KeyError(f"Live doc not found in registry: {digest}")
            new_tier = build_tier if build_tier is not None else row["build_tier"]
            new_done = pages_done if pages_done is not None else row["pages_done"]
            new_total = page_count if page_count is not None else row["page_count"]
            db.execute(
                """
                UPDATE live_docs
                SET build_tier = ?, pages_done = ?, page_count = ?
                WHERE sha256 = ?
                """,
                (new_tier, int(new_done), int(new_total), digest),
            )
            db.commit()
            updated = db.execute(
                "SELECT * FROM live_docs WHERE sha256 = ?", (digest,)
            ).fetchone()
            return _row_to_record(updated)
        finally:
            db.close()

    def record_hit(
        self,
        sha256: str,
        *,
        session_id: str | None = None,
        ttl_days: int = DEFAULT_TTL_DAYS,
        now: datetime | None = None,
    ) -> LiveDocRecord:
        """Increment hit count, track distinct session ID, and refresh TTL."""
        digest = validate_sha256(sha256)
        ref = now if now is not None else _utc_now()
        hit_ts = _fmt_iso(ref)
        ttl_ts = _default_ttl(now=ref, ttl_days=ttl_days)

        db = self._connect()
        try:
            row = db.execute(
                "SELECT * FROM live_docs WHERE sha256 = ?", (digest,)
            ).fetchone()
            if row is None:
                raise KeyError(f"Live doc not found in registry: {digest}")
            sessions = json.loads(row["session_ids"] or "[]")
            if session_id and session_id not in sessions:
                sessions.append(session_id)
            new_hits = int(row["hit_count"]) + 1
            db.execute(
                """
                UPDATE live_docs
                SET hit_count = ?, session_ids = ?, last_hit_at = ?, ttl_expires_at = ?
                WHERE sha256 = ?
                """,
                (new_hits, json.dumps(sessions), hit_ts, ttl_ts, digest),
            )
            db.commit()
            updated = db.execute(
                "SELECT * FROM live_docs WHERE sha256 = ?", (digest,)
            ).fetchone()
            return _row_to_record(updated)
        finally:
            db.close()

    def delete(self, sha256: str, *, remove_micro_db: bool = True) -> bool:
        """Remove a document from the registry and optionally delete its micro-DB."""
        digest = validate_sha256(sha256)
        db = self._connect()
        try:
            cur = db.execute("DELETE FROM live_docs WHERE sha256 = ?", (digest,))
            db.commit()
            existed = cur.rowcount > 0
        finally:
            db.close()

        if remove_micro_db:
            base = self.micro_db_path(digest)
            for candidate in (
                base,
                base.with_name(base.name + "-wal"),
                base.with_name(base.name + "-shm"),
            ):
                if candidate.exists():
                    candidate.unlink()
        return existed

    def list_expired(self, now: datetime | None = None) -> list[LiveDocRecord]:
        """Return all registered docs whose ``ttl_expires_at`` has passed."""
        ref = now if now is not None else _utc_now()
        return [doc for doc in self.list_docs() if doc.is_expired(now=ref)]

    def list_promotion_candidates(
        self,
        hit_threshold: int = PROMOTION_HIT_THRESHOLD,
        session_threshold: int = PROMOTION_SESSION_THRESHOLD,
    ) -> list[LiveDocRecord]:
        """Return docs meeting hit or distinct-session promotion thresholds."""
        return [
            doc
            for doc in self.list_docs()
            if doc.needs_promotion(
                hit_threshold=hit_threshold,
                session_threshold=session_threshold,
            )
        ]

    def check_sync(
        self,
        path: str | Path,
        *,
        verify_hash: bool = False,
    ) -> SyncCheckResult:
        """Check whether *path* is in sync with the registry.

        Performs a fast ``size + mtime`` pre-check first and only reads the full
        file to compute SHA-256 when *verify_hash* is ``True``.
        """
        resolved = Path(path).expanduser().resolve()
        norm = str(resolved)
        if not resolved.exists():
            record = self.get_by_source_path(norm)
            return SyncCheckResult(
                status="missing_file",
                source_path=norm,
                expected_sha256=record.sha256 if record else None,
                record=record,
                prompt=f"File not found: '{norm}'.",
            )

        size_bytes, mtime = stat_file(resolved)
        record = self.get_by_source_path(norm)
        if record is None:
            actual = compute_file_sha256(resolved) if verify_hash else None
            return SyncCheckResult(
                status="new",
                source_path=norm,
                size_bytes=size_bytes,
                mtime=mtime,
                actual_sha256=actual,
            )

        size_match = size_bytes == record.size_bytes
        mtime_match = abs(mtime - record.mtime) <= _MTIME_TOLERANCE_S

        if size_match and mtime_match and not verify_hash:
            return SyncCheckResult(
                status="in_sync",
                source_path=norm,
                size_bytes=size_bytes,
                mtime=mtime,
                expected_sha256=record.sha256,
                record=record,
            )

        if not verify_hash:
            return SyncCheckResult(
                status="out_of_sync",
                source_path=norm,
                size_bytes=size_bytes,
                mtime=mtime,
                expected_sha256=record.sha256,
                record=record,
                prompt=(
                    f"PDF '{resolved.name}' appears modified "
                    f"(size/mtime mismatch vs cached {record.sha256[:12]}). "
                    "Re-sync to update the live cache."
                ),
            )

        actual = compute_file_sha256(resolved)
        if actual == record.sha256:
            return SyncCheckResult(
                status="in_sync",
                source_path=norm,
                size_bytes=size_bytes,
                mtime=mtime,
                expected_sha256=record.sha256,
                actual_sha256=actual,
                record=record,
            )

        return SyncCheckResult(
            status="hash_changed",
            source_path=norm,
            size_bytes=size_bytes,
            mtime=mtime,
            expected_sha256=record.sha256,
            actual_sha256=actual,
            record=record,
            prompt=(
                f"PDF '{resolved.name}' content changed "
                f"({record.sha256[:12]} -> {actual[:12]}). "
                "Re-sync to update the live cache."
            ),
        )
