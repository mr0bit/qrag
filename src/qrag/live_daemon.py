"""On-demand local Live QRAG daemon (`qrag live serve`).

Provides:
- Cross-platform localhost TCP JSON-line IPC authenticated with a random token
  stored in ``<QRAG_HOME>/cache/daemon.lock``.
- Atomic start-lock (`daemon.start.lock`) so concurrent CLI/MCP callers spawn
  at most one daemon process on demand.
- Persistent SQLite WAL job queue (`live_jobs` table in `registry.db`) with
  ``(source_path, sha256)`` deduplication and crash/restart recovery of stale
  running jobs.
- Bounded background worker pool (`ThreadPoolExecutor`) so heavy PDF builds do
  not starve host CPU/RAM.
- Clean idle shutdown after ``idle_timeout_s`` with no queued or active jobs.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import secrets
import signal
import socket
import socketserver
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .config import (
    live_cache_dir,
    live_daemon_lock_path,
    live_daemon_start_lock_path,
    live_registry_path,
)
from .live_storage import (
    LiveRegistry,
    _normalize_path,
    compute_file_sha256,
    open_live_db,
    validate_sha256,
)

logger = logging.getLogger("qrag.live_daemon")

JOB_STATES: tuple[str, ...] = (
    "queued",
    "running",
    "completed",
    "failed",
    "cancelled",
)
ACTIVE_JOB_STATES: tuple[str, ...] = ("queued", "running")

DEFAULT_HOST = "127.0.0.1"
DEFAULT_MAX_WORKERS = max(1, min(2, (os.cpu_count() or 2) // 2))
DEFAULT_IDLE_TIMEOUT_S = 300.0
DEFAULT_START_TIMEOUT_S = 10.0
DEFAULT_REQUEST_TIMEOUT_S = 10.0
DEFAULT_START_LOCK_STALE_S = 30.0
_POLL_INTERVAL_S = 0.05
_MAX_REQUEST_BYTES = 1024 * 1024  # 1 MiB


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_job_state(state: str) -> str:
    """Validate that *state* is an allowed Live QRAG daemon job state."""
    if state not in JOB_STATES:
        allowed = ", ".join(JOB_STATES)
        raise ValueError(f"Invalid job state {state!r}; expected one of: {allowed}")
    return state


def resolve_max_workers(max_workers: int | None = None) -> int:
    """Resolve worker pool size from argument, env var, or default."""
    if max_workers is not None:
        if max_workers < 1:
            raise ValueError(f"max_workers must be >= 1, got {max_workers}")
        return int(max_workers)
    env_val = os.getenv("QRAG_LIVE_MAX_WORKERS")
    if env_val:
        parsed = int(env_val)
        if parsed < 1:
            raise ValueError(f"QRAG_LIVE_MAX_WORKERS must be >= 1, got {parsed}")
        return parsed
    return DEFAULT_MAX_WORKERS


def is_pid_alive(pid: int | None) -> bool:
    """Return True if *pid* refers to a currently running process."""
    if pid is None or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid)
        )
        if not handle:
            # Error 5 (ACCESS_DENIED) means the process exists.
            return ctypes.windll.kernel32.GetLastError() == 5
        try:
            exit_code = ctypes.c_ulong()
            ok = ctypes.windll.kernel32.GetExitCodeProcess(
                handle, ctypes.byref(exit_code)
            )
            if not ok:
                return False
            return exit_code.value == STILL_ACTIVE
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    else:
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False
        return True


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class DaemonError(RuntimeError):
    """Base error raised by the Live QRAG daemon or IPC client."""


class DaemonUnavailableError(DaemonError):
    """Raised when the daemon lockfile is missing or IPC connection fails."""


class DaemonAuthError(DaemonError):
    """Raised when an IPC request fails token authentication."""


# ---------------------------------------------------------------------------
# Lockfile
# ---------------------------------------------------------------------------


@dataclass
class DaemonLockInfo:
    """Contents persisted to ``<QRAG_HOME>/cache/daemon.lock``."""

    pid: int
    host: str
    port: int
    token: str
    started_at: str = field(default_factory=_utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pid": self.pid,
            "host": self.host,
            "port": self.port,
            "token": self.token,
            "started_at": self.started_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DaemonLockInfo":
        return cls(
            pid=int(data["pid"]),
            host=str(data["host"]),
            port=int(data["port"]),
            token=str(data["token"]),
            started_at=str(data.get("started_at", "")),
        )


def read_lockfile(lock_path: Path | None = None) -> DaemonLockInfo | None:
    """Read and parse the daemon lockfile, returning ``None`` if absent or corrupt."""
    path = Path(lock_path) if lock_path is not None else live_daemon_lock_path()
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return DaemonLockInfo.from_dict(data)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def write_lockfile(info: DaemonLockInfo, lock_path: Path | None = None) -> Path:
    """Atomically write *info* to the daemon lockfile."""
    path = Path(lock_path) if lock_path is not None else live_daemon_lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    payload = json.dumps(info.to_dict(), indent=2)
    try:
        fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(str(tmp_path), str(path))
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise
    return path


def remove_lockfile(
    lock_path: Path | None = None,
    *,
    expected_token: str | None = None,
) -> bool:
    """Remove the daemon lockfile, optionally only if its token matches."""
    path = Path(lock_path) if lock_path is not None else live_daemon_lock_path()
    if not path.exists():
        return False
    if expected_token is not None:
        current = read_lockfile(path)
        if current is None or not hmac.compare_digest(current.token, expected_token):
            return False
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False


class _StartLock:
    """Cross-platform atomic file lock used to serialize daemon auto-start."""

    def __init__(
        self,
        path: Path,
        *,
        timeout_s: float = DEFAULT_START_TIMEOUT_S,
        stale_s: float = DEFAULT_START_LOCK_STALE_S,
    ) -> None:
        self.path = path
        self.timeout_s = timeout_s
        self.stale_s = stale_s
        self._acquired = False

    def __enter__(self) -> "_StartLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.timeout_s
        while True:
            try:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps({"pid": os.getpid(), "ts": time.time()}))
                self._acquired = True
                return self
            except FileExistsError:
                if self._try_clear_stale():
                    continue
                if time.monotonic() >= deadline:
                    raise DaemonError(
                        f"Timed out waiting for daemon start lock: {self.path}"
                    )
                time.sleep(_POLL_INTERVAL_S)

    def _try_clear_stale(self) -> bool:
        try:
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw)
            pid = int(data.get("pid", -1))
            ts = float(data.get("ts", 0.0))
        except (OSError, ValueError, TypeError):
            try:
                age = time.time() - self.path.stat().st_mtime
            except OSError:
                return True
            if age >= self.stale_s:
                try:
                    self.path.unlink()
                    return True
                except OSError:
                    return False
            return False

        if not is_pid_alive(pid) or (time.time() - ts) >= self.stale_s:
            try:
                self.path.unlink()
                return True
            except OSError:
                return False
        return False

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._acquired:
            try:
                self.path.unlink()
            except OSError:
                pass
            self._acquired = False


# ---------------------------------------------------------------------------
# Persistent job store (SQLite WAL)
# ---------------------------------------------------------------------------


@dataclass
class LiveJob:
    """Persistent job record managed by the Live QRAG daemon."""

    job_id: str
    source_path: str
    sha256: str
    state: str = "queued"
    page_count: int = 0
    pages_done: int = 0
    attempts: int = 0
    worker_pid: int | None = None
    session_ids: list[str] = field(default_factory=list)
    error: str | None = None
    created_at: str = ""
    updated_at: str = ""
    started_at: str | None = None
    finished_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "source_path": self.source_path,
            "sha256": self.sha256,
            "state": self.state,
            "page_count": self.page_count,
            "pages_done": self.pages_done,
            "attempts": self.attempts,
            "worker_pid": self.worker_pid,
            "session_ids": list(self.session_ids),
            "error": self.error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


def _row_to_job(row: sqlite3.Row) -> LiveJob:
    sessions = json.loads(row["session_ids"] or "[]")
    return LiveJob(
        job_id=row["job_id"],
        source_path=row["source_path"],
        sha256=row["sha256"],
        state=row["state"],
        page_count=int(row["page_count"]),
        pages_done=int(row["pages_done"]),
        attempts=int(row["attempts"]),
        worker_pid=row["worker_pid"],
        session_ids=list(sessions),
        error=row["error"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
    )


class LiveJobStore:
    """SQLite WAL-backed job queue with ``(source_path, sha256)`` deduplication."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else live_registry_path()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        return open_live_db(self.db_path, load_vec=False)

    def _init_schema(self) -> None:
        states_sql = ", ".join(f"'{s}'" for s in JOB_STATES)
        db = self._connect()
        try:
            db.executescript(f"""
                CREATE TABLE IF NOT EXISTS live_jobs (
                    job_id      TEXT PRIMARY KEY,
                    source_path TEXT NOT NULL,
                    sha256      TEXT NOT NULL,
                    state       TEXT NOT NULL
                                CHECK (state IN ({states_sql})),
                    page_count  INTEGER NOT NULL DEFAULT 0,
                    pages_done  INTEGER NOT NULL DEFAULT 0,
                    attempts    INTEGER NOT NULL DEFAULT 0,
                    worker_pid  INTEGER,
                    session_ids TEXT NOT NULL DEFAULT '[]',
                    error       TEXT,
                    created_at  TEXT NOT NULL,
                    updated_at  TEXT NOT NULL,
                    started_at  TEXT,
                    finished_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_live_jobs_key_state
                    ON live_jobs (source_path, sha256, state);
                CREATE INDEX IF NOT EXISTS idx_live_jobs_state
                    ON live_jobs (state, created_at);
                CREATE UNIQUE INDEX IF NOT EXISTS idx_live_jobs_active_unique
                    ON live_jobs (source_path, sha256)
                    WHERE state IN ('queued', 'running');
            """)
            db.commit()
        finally:
            db.close()

    def enqueue(
        self,
        source_path: str | Path,
        sha256: str,
        *,
        page_count: int = 0,
        session_id: str | None = None,
        force: bool = False,
    ) -> tuple[LiveJob, bool]:
        """Enqueue a job deduplicated by ``(source_path, sha256)``.

        Returns ``(job, deduplicated)``. When an identical ``(source_path, sha256)``
        job is already ``queued`` or ``running``, or ``completed`` (unless
        ``force=True``), no duplicate row is created and ``deduplicated`` is
        ``True``.
        """
        norm_path = _normalize_path(source_path)
        digest = validate_sha256(sha256)
        now = _utc_now_iso()

        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                """
                SELECT * FROM live_jobs
                WHERE source_path = ? AND sha256 = ? AND state IN ('queued', 'running')
                LIMIT 1
                """,
                (norm_path, digest),
            ).fetchone()

            if existing is None and not force:
                existing = db.execute(
                    """
                    SELECT * FROM live_jobs
                    WHERE source_path = ? AND sha256 = ? AND state = 'completed'
                    ORDER BY finished_at DESC, updated_at DESC
                    LIMIT 1
                    """,
                    (norm_path, digest),
                ).fetchone()

            if existing is not None:
                sessions = json.loads(existing["session_ids"] or "[]")
                changed = False
                if session_id and session_id not in sessions:
                    sessions.append(session_id)
                    changed = True
                new_page_count = existing["page_count"]
                if page_count and not existing["page_count"]:
                    new_page_count = int(page_count)
                    changed = True
                if changed:
                    db.execute(
                        """
                        UPDATE live_jobs
                        SET session_ids = ?, page_count = ?, updated_at = ?
                        WHERE job_id = ?
                        """,
                        (json.dumps(sessions), new_page_count, now, existing["job_id"]),
                    )
                db.commit()
                updated = db.execute(
                    "SELECT * FROM live_jobs WHERE job_id = ?", (existing["job_id"],)
                ).fetchone()
                return _row_to_job(updated), True

            job_id = uuid.uuid4().hex
            sessions = [session_id] if session_id else []
            db.execute(
                """
                INSERT INTO live_jobs (
                    job_id, source_path, sha256, state, page_count, pages_done,
                    attempts, worker_pid, session_ids, error,
                    created_at, updated_at, started_at, finished_at
                ) VALUES (?, ?, ?, 'queued', ?, 0, 0, NULL, ?, NULL, ?, ?, NULL, NULL)
                """,
                (
                    job_id,
                    norm_path,
                    digest,
                    int(page_count),
                    json.dumps(sessions),
                    now,
                    now,
                ),
            )
            db.commit()
            row = db.execute(
                "SELECT * FROM live_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            return _row_to_job(row), False
        finally:
            db.close()

    def get(self, job_id: str) -> LiveJob | None:
        db = self._connect()
        try:
            row = db.execute(
                "SELECT * FROM live_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            return _row_to_job(row) if row is not None else None
        finally:
            db.close()

    def get_latest(
        self,
        *,
        sha256: str | None = None,
        source_path: str | Path | None = None,
    ) -> LiveJob | None:
        clauses: list[str] = []
        params: list[Any] = []
        if sha256 is not None:
            clauses.append("sha256 = ?")
            params.append(validate_sha256(sha256))
        if source_path is not None:
            clauses.append("source_path = ?")
            params.append(_normalize_path(source_path))
        if not clauses:
            return None
        where = " AND ".join(clauses)
        db = self._connect()
        try:
            row = db.execute(
                f"""
                SELECT * FROM live_jobs
                WHERE {where}
                ORDER BY updated_at DESC, created_at DESC
                LIMIT 1
                """,
                params,
            ).fetchone()
            return _row_to_job(row) if row is not None else None
        finally:
            db.close()

    def list_jobs(self, *, state: str | None = None) -> list[LiveJob]:
        db = self._connect()
        try:
            if state is not None:
                validate_job_state(state)
                rows = db.execute(
                    """
                    SELECT * FROM live_jobs
                    WHERE state = ?
                    ORDER BY created_at ASC, job_id ASC
                    """,
                    (state,),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM live_jobs ORDER BY created_at ASC, job_id ASC"
                ).fetchall()
            return [_row_to_job(r) for r in rows]
        finally:
            db.close()

    def claim_next(self, *, worker_pid: int | None = None) -> LiveJob | None:
        """Atomically transition the oldest queued job to ``running``."""
        pid = os.getpid() if worker_pid is None else int(worker_pid)
        now = _utc_now_iso()
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """
                SELECT * FROM live_jobs
                WHERE state = 'queued'
                ORDER BY created_at ASC, job_id ASC
                LIMIT 1
                """
            ).fetchone()
            if row is None:
                db.commit()
                return None
            db.execute(
                """
                UPDATE live_jobs
                SET state = 'running',
                    worker_pid = ?,
                    attempts = attempts + 1,
                    started_at = ?,
                    updated_at = ?,
                    error = NULL
                WHERE job_id = ?
                """,
                (pid, now, now, row["job_id"]),
            )
            db.commit()
            updated = db.execute(
                "SELECT * FROM live_jobs WHERE job_id = ?", (row["job_id"],)
            ).fetchone()
            return _row_to_job(updated)
        finally:
            db.close()

    def update_progress(
        self,
        job_id: str,
        *,
        pages_done: int | None = None,
        page_count: int | None = None,
    ) -> LiveJob:
        now = _utc_now_iso()
        db = self._connect()
        try:
            row = db.execute(
                "SELECT * FROM live_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"Job not found: {job_id}")
            new_done = row["pages_done"] if pages_done is None else int(pages_done)
            new_total = row["page_count"] if page_count is None else int(page_count)
            db.execute(
                """
                UPDATE live_jobs
                SET pages_done = ?, page_count = ?, updated_at = ?
                WHERE job_id = ?
                """,
                (new_done, new_total, now, job_id),
            )
            db.commit()
            updated = db.execute(
                "SELECT * FROM live_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            return _row_to_job(updated)
        finally:
            db.close()

    def mark_completed(
        self,
        job_id: str,
        *,
        pages_done: int | None = None,
        page_count: int | None = None,
    ) -> LiveJob:
        now = _utc_now_iso()
        db = self._connect()
        try:
            row = db.execute(
                "SELECT * FROM live_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"Job not found: {job_id}")
            new_total = row["page_count"] if page_count is None else int(page_count)
            if pages_done is not None:
                new_done = int(pages_done)
            elif new_total:
                new_done = new_total
            else:
                new_done = row["pages_done"]
            db.execute(
                """
                UPDATE live_jobs
                SET state = 'completed',
                    pages_done = ?,
                    page_count = ?,
                    worker_pid = NULL,
                    error = NULL,
                    updated_at = ?,
                    finished_at = ?
                WHERE job_id = ?
                """,
                (new_done, new_total, now, now, job_id),
            )
            db.commit()
            updated = db.execute(
                "SELECT * FROM live_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            return _row_to_job(updated)
        finally:
            db.close()

    def mark_failed(self, job_id: str, error: str) -> LiveJob:
        now = _utc_now_iso()
        db = self._connect()
        try:
            row = db.execute(
                "SELECT * FROM live_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"Job not found: {job_id}")
            db.execute(
                """
                UPDATE live_jobs
                SET state = 'failed',
                    worker_pid = NULL,
                    error = ?,
                    updated_at = ?,
                    finished_at = ?
                WHERE job_id = ?
                """,
                (str(error), now, now, job_id),
            )
            db.commit()
            updated = db.execute(
                "SELECT * FROM live_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            return _row_to_job(updated)
        finally:
            db.close()

    def cancel(self, job_id: str) -> LiveJob:
        """Cancel a queued job. Raises ``ValueError`` if it is not queued."""
        now = _utc_now_iso()
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM live_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            if row is None:
                db.commit()
                raise KeyError(f"Job not found: {job_id}")
            if row["state"] != "queued":
                db.commit()
                raise ValueError(
                    f"Cannot cancel job {job_id!r} in state {row['state']!r}; only queued jobs can be cancelled"
                )
            db.execute(
                """
                UPDATE live_jobs
                SET state = 'cancelled',
                    worker_pid = NULL,
                    updated_at = ?,
                    finished_at = ?
                WHERE job_id = ?
                """,
                (now, now, job_id),
            )
            db.commit()
            updated = db.execute(
                "SELECT * FROM live_jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
            return _row_to_job(updated)
        finally:
            db.close()

    def recover_stale_jobs(
        self,
        *,
        force_all_running: bool = False,
        current_pid: int | None = None,
    ) -> list[LiveJob]:
        """Re-queue stale ``running`` jobs left behind by crashes or restarts.

        When *force_all_running* is ``True``, every ``running`` row is reset to
        ``queued`` (appropriate when a newly started daemon takes ownership of
        the single-daemon lockfile). Otherwise, a ``running`` row is recovered
        only if its ``worker_pid`` is missing or no longer alive (and not equal
        to *current_pid*).
        """
        my_pid = os.getpid() if current_pid is None else int(current_pid)
        now = _utc_now_iso()
        recovered_ids: list[str] = []

        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT * FROM live_jobs WHERE state = 'running'"
            ).fetchall()
            for row in rows:
                wpid = row["worker_pid"]
                is_stale = force_all_running or (
                    wpid is None or (int(wpid) != my_pid and not is_pid_alive(int(wpid)))
                )
                if not is_stale:
                    continue
                # If a queued row already exists for the same (source_path, sha256),
                # avoid violating the active-unique partial index by failing the stale one.
                conflict = db.execute(
                    """
                    SELECT 1 FROM live_jobs
                    WHERE source_path = ? AND sha256 = ? AND state = 'queued' AND job_id != ?
                    LIMIT 1
                    """,
                    (row["source_path"], row["sha256"], row["job_id"]),
                ).fetchone()
                if conflict is not None:
                    db.execute(
                        """
                        UPDATE live_jobs
                        SET state = 'cancelled',
                            worker_pid = NULL,
                            error = 'Superseded during stale job recovery',
                            updated_at = ?,
                            finished_at = ?
                        WHERE job_id = ?
                        """,
                        (now, now, row["job_id"]),
                    )
                else:
                    db.execute(
                        """
                        UPDATE live_jobs
                        SET state = 'queued',
                            worker_pid = NULL,
                            started_at = NULL,
                            updated_at = ?
                        WHERE job_id = ?
                        """,
                        (now, row["job_id"]),
                    )
                    recovered_ids.append(row["job_id"])
            db.commit()
            if not recovered_ids:
                return []
            placeholders = ", ".join("?" for _ in recovered_ids)
            updated = db.execute(
                f"SELECT * FROM live_jobs WHERE job_id IN ({placeholders})",
                recovered_ids,
            ).fetchall()
            return [_row_to_job(r) for r in updated]
        finally:
            db.close()

    def count_by_state(self) -> dict[str, int]:
        counts = {s: 0 for s in JOB_STATES}
        db = self._connect()
        try:
            rows = db.execute(
                "SELECT state, COUNT(*) AS n FROM live_jobs GROUP BY state"
            ).fetchall()
            for row in rows:
                counts[row["state"]] = int(row["n"])
            return counts
        finally:
            db.close()


# ---------------------------------------------------------------------------
# Default job handler
# ---------------------------------------------------------------------------

ProgressCallback = Callable[[int, int, str | None], None]
JobHandler = Callable[[LiveJob, ProgressCallback], None]


def default_job_handler(
    job: LiveJob,
    report_progress: ProgressCallback,
    registry: LiveRegistry | None = None,
) -> None:
    """Default Phase-1 job handler: register PDF micro-DB and mark ready."""
    reg = registry if registry is not None else LiveRegistry()
    path = Path(job.source_path)
    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {job.source_path}")
    rec = reg.register_file(path, page_count=job.page_count, build_tier="queued")
    reg.update_progress(rec.sha256, build_tier="deep_indexing", page_count=rec.page_count)
    report_progress(rec.page_count, rec.page_count, "deep_indexing")
    reg.update_progress(
        rec.sha256,
        build_tier="ready",
        pages_done=rec.page_count,
        page_count=rec.page_count,
    )


# ---------------------------------------------------------------------------
# Daemon core (scheduler + bounded worker pool + idle tracking)
# ---------------------------------------------------------------------------


class LiveDaemon:
    """Coordinates the persistent job queue, bounded workers, and idle timer."""

    def __init__(
        self,
        *,
        registry: LiveRegistry | None = None,
        job_store: LiveJobStore | None = None,
        max_workers: int | None = None,
        idle_timeout_s: float = DEFAULT_IDLE_TIMEOUT_S,
        job_handler: JobHandler | None = None,
        recover_on_start: bool = True,
    ) -> None:
        self.registry = registry if registry is not None else LiveRegistry()
        self.job_store = (
            job_store
            if job_store is not None
            else LiveJobStore(db_path=self.registry.registry_path)
        )
        self.max_workers = resolve_max_workers(max_workers)
        self.idle_timeout_s = float(idle_timeout_s)
        self._handler: JobHandler = (
            job_handler
            if job_handler is not None
            else lambda job, cb: default_job_handler(job, cb, registry=self.registry)
        )
        self._lock = threading.Lock()
        self._wakeup = threading.Event()
        self._stop_event = threading.Event()
        self._started_at = time.monotonic()
        self._last_activity = self._started_at
        self._executor: ThreadPoolExecutor | None = None
        self._active_futures: dict[str, Future[None]] = {}
        self._dispatch_thread: threading.Thread | None = None
        self._started = False
        self._recover_on_start = recover_on_start
        self.recovered_count = 0

    def touch(self) -> None:
        """Reset the idle timer."""
        with self._lock:
            self._last_activity = time.monotonic()

    def start(self) -> None:
        """Recover stale jobs (if enabled) and start the bounded worker pool."""
        with self._lock:
            if self._started:
                return
            self._started = True
            self._stop_event.clear()
            self._executor = ThreadPoolExecutor(
                max_workers=self.max_workers,
                thread_name_prefix="qrag-live-worker",
            )
        if self._recover_on_start:
            recovered = self.job_store.recover_stale_jobs(force_all_running=True)
            self.recovered_count = len(recovered)
            if recovered:
                logger.info("Recovered %d stale running job(s)", len(recovered))
        self._dispatch_thread = threading.Thread(
            target=self._dispatch_loop,
            name="qrag-live-dispatcher",
            daemon=True,
        )
        self._dispatch_thread.start()
        self._wakeup.set()

    def stop(self, *, wait: bool = True, timeout: float = 5.0) -> None:
        """Stop dispatching new jobs and shut down the worker pool."""
        self._stop_event.set()
        self._wakeup.set()
        if self._dispatch_thread is not None:
            self._dispatch_thread.join(timeout=timeout)
            self._dispatch_thread = None
        with self._lock:
            executor = self._executor
            self._executor = None
        if executor is not None:
            executor.shutdown(wait=wait, cancel_futures=not wait)
        with self._lock:
            self._started = False

    def submit(
        self,
        source_path: str | Path,
        sha256: str | None = None,
        *,
        page_count: int = 0,
        session_id: str | None = None,
        force: bool = False,
    ) -> tuple[LiveJob, bool]:
        """Submit a build job, deduplicating on ``(source_path, sha256)``."""
        self.touch()
        resolved = Path(source_path).expanduser().resolve()
        digest = (
            validate_sha256(sha256)
            if sha256 is not None
            else compute_file_sha256(resolved)
        )
        job, dedup = self.job_store.enqueue(
            resolved,
            digest,
            page_count=page_count,
            session_id=session_id,
            force=force,
        )
        if not dedup:
            self._wakeup.set()
        return job, dedup

    def cancel(self, job_id: str) -> LiveJob:
        self.touch()
        return self.job_store.cancel(job_id)

    def status_summary(self) -> dict[str, Any]:
        counts = self.job_store.count_by_state()
        with self._lock:
            active_in_pool = len(self._active_futures)
            idle_for = time.monotonic() - self._last_activity
            uptime = time.monotonic() - self._started_at
        return {
            "pid": os.getpid(),
            "uptime_s": round(uptime, 3),
            "idle_for_s": round(idle_for, 3),
            "idle_timeout_s": self.idle_timeout_s,
            "max_workers": self.max_workers,
            "active_jobs": active_in_pool,
            "queued_jobs": counts.get("queued", 0),
            "running_jobs": counts.get("running", 0),
            "completed_jobs": counts.get("completed", 0),
            "failed_jobs": counts.get("failed", 0),
            "cancelled_jobs": counts.get("cancelled", 0),
            "recovered_jobs": self.recovered_count,
        }

    def is_idle_expired(self) -> bool:
        """Return True when no jobs are active/queued and idle timeout elapsed."""
        if self.idle_timeout_s <= 0:
            return False
        with self._lock:
            if self._active_futures:
                return False
            idle_for = time.monotonic() - self._last_activity
        if idle_for < self.idle_timeout_s:
            return False
        counts = self.job_store.count_by_state()
        return counts.get("queued", 0) == 0 and counts.get("running", 0) == 0

    def _dispatch_loop(self) -> None:
        while not self._stop_event.is_set():
            dispatched = False
            while not self._stop_event.is_set():
                with self._lock:
                    if self._executor is None or len(self._active_futures) >= self.max_workers:
                        break
                job = self.job_store.claim_next(worker_pid=os.getpid())
                if job is None:
                    break
                dispatched = True
                self.touch()
                with self._lock:
                    executor = self._executor
                    if executor is None:
                        break
                    fut = executor.submit(self._run_job, job)
                    self._active_futures[job.job_id] = fut
                fut.add_done_callback(
                    lambda _f, jid=job.job_id: self._on_job_done(jid)
                )
            if not dispatched:
                self._wakeup.wait(timeout=_POLL_INTERVAL_S)
                self._wakeup.clear()

    def _on_job_done(self, job_id: str) -> None:
        with self._lock:
            self._active_futures.pop(job_id, None)
            self._last_activity = time.monotonic()
        self._wakeup.set()

    def _run_job(self, job: LiveJob) -> None:
        def report_progress(
            pages_done: int,
            page_count: int,
            build_tier: str | None = None,
        ) -> None:
            self.job_store.update_progress(
                job.job_id, pages_done=pages_done, page_count=page_count
            )
            if build_tier is not None:
                try:
                    self.registry.update_progress(
                        job.sha256,
                        build_tier=build_tier,
                        pages_done=pages_done,
                        page_count=page_count,
                    )
                except KeyError:
                    pass
            self.touch()

        try:
            self._handler(job, report_progress)
            latest = self.job_store.get(job.job_id)
            self.job_store.mark_completed(
                job.job_id,
                pages_done=latest.pages_done if latest else job.pages_done,
                page_count=latest.page_count if latest else job.page_count,
            )
        except Exception as exc:
            logger.exception("Live job %s failed for %s", job.job_id, job.source_path)
            self.job_store.mark_failed(job.job_id, str(exc))
            try:
                self.registry.update_progress(job.sha256, build_tier="failed")
            except KeyError:
                pass


# ---------------------------------------------------------------------------
# Localhost TCP JSON-line IPC server
# ---------------------------------------------------------------------------


class _DaemonTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[socketserver.StreamRequestHandler],
        owner: "LiveDaemonServer",
    ) -> None:
        self.owner = owner
        super().__init__(server_address, handler_cls)


class _DaemonRequestHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        owner: LiveDaemonServer = self.server.owner  # type: ignore[attr-defined]
        raw = self.rfile.readline(_MAX_REQUEST_BYTES)
        if not raw:
            return
        try:
            req = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._send({"ok": False, "error": f"Invalid JSON request: {exc}"})
            return

        if not isinstance(req, dict):
            self._send({"ok": False, "error": "Request must be a JSON object"})
            return

        token = str(req.get("token", ""))
        if not hmac.compare_digest(token, owner.token):
            self._send({"ok": False, "error": "Unauthorized: invalid daemon token"})
            return

        cmd = req.get("cmd")
        params = req.get("params") or {}
        if not isinstance(params, dict):
            self._send({"ok": False, "error": "params must be a JSON object"})
            return

        try:
            result = owner.handle_command(str(cmd), params)
        except Exception as exc:
            self._send({"ok": False, "error": str(exc)})
            return
        self._send({"ok": True, "result": result})

    def _send(self, payload: dict[str, Any]) -> None:
        data = (json.dumps(payload) + "\n").encode("utf-8")
        try:
            self.wfile.write(data)
            self.wfile.flush()
        except OSError:
            pass


class LiveDaemonServer:
    """Binds a localhost TCP IPC endpoint and manages lockfile + idle shutdown."""

    def __init__(
        self,
        daemon: LiveDaemon | None = None,
        *,
        host: str = DEFAULT_HOST,
        port: int = 0,
        lock_path: Path | None = None,
        token: str | None = None,
    ) -> None:
        self.daemon = daemon if daemon is not None else LiveDaemon()
        self.host = host
        self.requested_port = int(port)
        self.lock_path = Path(lock_path) if lock_path is not None else live_daemon_lock_path()
        self.token = token or secrets.token_urlsafe(24)
        self._server: _DaemonTCPServer | None = None
        self._serve_thread: threading.Thread | None = None
        self._shutdown_requested = threading.Event()
        self.port: int = 0
        self.lock_info: DaemonLockInfo | None = None

    def start(self) -> DaemonLockInfo:
        """Start daemon worker pool, bind TCP server, and write lockfile."""
        self.daemon.start()
        self._server = _DaemonTCPServer(
            (self.host, self.requested_port), _DaemonRequestHandler, self
        )
        self.port = int(self._server.server_address[1])
        self.lock_info = DaemonLockInfo(
            pid=os.getpid(),
            host=self.host,
            port=self.port,
            token=self.token,
        )
        write_lockfile(self.lock_info, self.lock_path)
        self._serve_thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": _POLL_INTERVAL_S},
            name="qrag-live-ipc",
            daemon=True,
        )
        self._serve_thread.start()
        return self.lock_info

    def serve_forever(self, *, install_signal_handlers: bool = False) -> None:
        """Start if needed and block until shutdown or idle timeout."""
        if self._server is None:
            self.start()

        prev_handlers: dict[int, Any] = {}
        if install_signal_handlers and threading.current_thread() is threading.main_thread():
            for sig_name in ("SIGINT", "SIGTERM"):
                sig = getattr(signal, sig_name, None)
                if sig is not None:
                    prev_handlers[sig] = signal.getsignal(sig)
                    signal.signal(sig, lambda _s, _f: self.request_shutdown())

        try:
            while not self._shutdown_requested.is_set():
                if self.daemon.is_idle_expired():
                    logger.info(
                        "Live daemon idle timeout (%.2fs) reached; shutting down",
                        self.daemon.idle_timeout_s,
                    )
                    break
                self._shutdown_requested.wait(timeout=_POLL_INTERVAL_S)
        finally:
            self.stop()
            for sig, handler in prev_handlers.items():
                signal.signal(sig, handler)

    def request_shutdown(self) -> None:
        self._shutdown_requested.set()

    def stop(self) -> None:
        """Gracefully stop IPC server, worker pool, and remove own lockfile."""
        self._shutdown_requested.set()
        if self._server is not None:
            try:
                self._server.shutdown()
            except Exception:
                pass
            try:
                self._server.server_close()
            except Exception:
                pass
            self._server = None
        if self._serve_thread is not None:
            self._serve_thread.join(timeout=5.0)
            self._serve_thread = None
        self.daemon.stop(wait=True, timeout=5.0)
        remove_lockfile(self.lock_path, expected_token=self.token)

    def handle_command(self, cmd: str, params: dict[str, Any]) -> Any:
        self.daemon.touch()
        if cmd == "ping":
            return self.daemon.status_summary()

        if cmd == "submit":
            source_path = params.get("source_path")
            if not source_path:
                raise ValueError("Missing required parameter: source_path")
            job, dedup = self.daemon.submit(
                source_path,
                sha256=params.get("sha256"),
                page_count=int(params.get("page_count", 0)),
                session_id=params.get("session_id"),
                force=bool(params.get("force", False)),
            )
            return {"job": job.to_dict(), "deduplicated": dedup}

        if cmd == "status":
            job_id = params.get("job_id")
            sha256 = params.get("sha256")
            source_path = params.get("source_path")
            job: LiveJob | None = None
            if job_id:
                job = self.daemon.job_store.get(str(job_id))
            elif sha256 or source_path:
                job = self.daemon.job_store.get_latest(
                    sha256=sha256, source_path=source_path
                )
            return {
                "daemon": self.daemon.status_summary(),
                "job": job.to_dict() if job is not None else None,
            }

        if cmd == "list_jobs":
            state = params.get("state")
            jobs = self.daemon.job_store.list_jobs(state=state)
            return {"jobs": [j.to_dict() for j in jobs]}

        if cmd == "cancel":
            job_id = params.get("job_id")
            if not job_id:
                raise ValueError("Missing required parameter: job_id")
            return {"job": self.daemon.cancel(str(job_id)).to_dict()}

        if cmd == "shutdown":
            self.request_shutdown()
            return {"stopping": True}

        raise ValueError(f"Unknown daemon command: {cmd!r}")


# ---------------------------------------------------------------------------
# IPC client & on-demand auto-start
# ---------------------------------------------------------------------------


class DaemonClient:
    """Thin client for talking to a running `LiveDaemonServer` via IPC."""

    def __init__(
        self,
        lock_info: DaemonLockInfo,
        *,
        timeout_s: float = DEFAULT_REQUEST_TIMEOUT_S,
    ) -> None:
        self.lock_info = lock_info
        self.timeout_s = float(timeout_s)

    @classmethod
    def from_lockfile(
        cls,
        lock_path: Path | None = None,
        *,
        timeout_s: float = DEFAULT_REQUEST_TIMEOUT_S,
    ) -> "DaemonClient | None":
        info = read_lockfile(lock_path)
        if info is None:
            return None
        return cls(info, timeout_s=timeout_s)

    def call(self, cmd: str, params: dict[str, Any] | None = None) -> Any:
        payload = {
            "token": self.lock_info.token,
            "cmd": cmd,
            "params": params or {},
        }
        raw_req = (json.dumps(payload) + "\n").encode("utf-8")
        try:
            with socket.create_connection(
                (self.lock_info.host, self.lock_info.port),
                timeout=self.timeout_s,
            ) as sock:
                sock.settimeout(self.timeout_s)
                sock.sendall(raw_req)
                chunks: list[bytes] = []
                while True:
                    chunk = sock.recv(65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    if b"\n" in chunk:
                        break
        except OSError as exc:
            raise DaemonUnavailableError(
                f"Cannot reach live daemon at {self.lock_info.host}:{self.lock_info.port}: {exc}"
            ) from exc

        line = b"".join(chunks).split(b"\n", 1)[0]
        if not line:
            raise DaemonUnavailableError("Empty response from live daemon")
        resp = json.loads(line.decode("utf-8"))
        if not resp.get("ok"):
            err = str(resp.get("error", "Unknown daemon error"))
            if "Unauthorized" in err:
                raise DaemonAuthError(err)
            raise DaemonError(err)
        return resp.get("result")

    def ping(self) -> dict[str, Any]:
        return self.call("ping")

    def submit(
        self,
        source_path: str | Path,
        *,
        sha256: str | None = None,
        page_count: int = 0,
        session_id: str | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "source_path": _normalize_path(source_path),
            "page_count": int(page_count),
            "force": bool(force),
        }
        if sha256 is not None:
            params["sha256"] = validate_sha256(sha256)
        if session_id is not None:
            params["session_id"] = session_id
        return self.call("submit", params)

    def status(
        self,
        *,
        job_id: str | None = None,
        sha256: str | None = None,
        source_path: str | Path | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if job_id is not None:
            params["job_id"] = job_id
        if sha256 is not None:
            params["sha256"] = validate_sha256(sha256)
        if source_path is not None:
            params["source_path"] = _normalize_path(source_path)
        return self.call("status", params)

    def list_jobs(self, *, state: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {}
        if state is not None:
            params["state"] = validate_job_state(state)
        return self.call("list_jobs", params)["jobs"]

    def cancel(self, job_id: str) -> dict[str, Any]:
        return self.call("cancel", {"job_id": job_id})

    def shutdown(self) -> dict[str, Any]:
        return self.call("shutdown")


def _default_spawn_daemon(
    *,
    max_workers: int | None = None,
    idle_timeout_s: float = DEFAULT_IDLE_TIMEOUT_S,
) -> subprocess.Popen[bytes]:
    cmd = [
        sys.executable,
        "-m",
        "qrag",
        "live",
        "serve",
        "--idle-timeout",
        str(idle_timeout_s),
    ]
    if max_workers is not None:
        cmd.extend(["--max-workers", str(int(max_workers))])

    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "env": os.environ.copy(),
        "close_fds": True,
    }
    if os.name == "nt":
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        DETACHED_PROCESS = 0x00000008
        kwargs["creationflags"] = CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(cmd, **kwargs)


def ensure_daemon_running(
    *,
    lock_path: Path | None = None,
    start_lock_path: Path | None = None,
    max_workers: int | None = None,
    idle_timeout_s: float = DEFAULT_IDLE_TIMEOUT_S,
    start_timeout_s: float = DEFAULT_START_TIMEOUT_S,
    request_timeout_s: float = DEFAULT_REQUEST_TIMEOUT_S,
    spawn_fn: Callable[..., Any] | None = None,
) -> DaemonClient:
    """Return a connected ``DaemonClient``, auto-starting the daemon if needed."""
    lpath = Path(lock_path) if lock_path is not None else live_daemon_lock_path()
    slpath = (
        Path(start_lock_path)
        if start_lock_path is not None
        else live_daemon_start_lock_path()
    )

    client = DaemonClient.from_lockfile(lpath, timeout_s=request_timeout_s)
    if client is not None:
        try:
            client.ping()
            return client
        except DaemonError:
            pass

    with _StartLock(slpath, timeout_s=start_timeout_s):
        # Double-check after acquiring the start lock.
        client = DaemonClient.from_lockfile(lpath, timeout_s=request_timeout_s)
        if client is not None:
            try:
                client.ping()
                return client
            except DaemonError:
                remove_lockfile(lpath, expected_token=client.lock_info.token)

        launcher = spawn_fn if spawn_fn is not None else _default_spawn_daemon
        launcher(max_workers=max_workers, idle_timeout_s=idle_timeout_s)

        deadline = time.monotonic() + start_timeout_s
        while time.monotonic() < deadline:
            client = DaemonClient.from_lockfile(lpath, timeout_s=request_timeout_s)
            if client is not None:
                try:
                    client.ping()
                    return client
                except DaemonError:
                    pass
            time.sleep(_POLL_INTERVAL_S)

    raise DaemonError(
        f"Live QRAG daemon did not become ready within {start_timeout_s:.1f}s "
        f"(lockfile: {lpath})"
    )


def stop_daemon(
    *,
    lock_path: Path | None = None,
    timeout_s: float = 5.0,
) -> bool:
    """Request graceful shutdown of a running daemon. Returns True if stopped."""
    lpath = Path(lock_path) if lock_path is not None else live_daemon_lock_path()
    client = DaemonClient.from_lockfile(lpath, timeout_s=timeout_s)
    if client is None:
        return False
    try:
        client.shutdown()
    except DaemonError:
        if not is_pid_alive(client.lock_info.pid):
            remove_lockfile(lpath, expected_token=client.lock_info.token)
        return False

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if not lpath.exists():
            return True
        time.sleep(_POLL_INTERVAL_S)
    return not lpath.exists()
