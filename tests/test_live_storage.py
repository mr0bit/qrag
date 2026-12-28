"""Unit tests for Live QRAG content-addressed micro-DB storage and registry."""

from __future__ import annotations

import hashlib
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from qrag import config, live_storage
from qrag.live_storage import (
    BUILD_TIERS,
    DEFAULT_TTL_DAYS,
    PROMOTION_HIT_THRESHOLD,
    PROMOTION_SESSION_THRESHOLD,
    LiveDocRecord,
    LiveRegistry,
    compute_file_sha256,
    init_micro_db,
    micro_db_path,
    open_live_db,
    validate_build_tier,
    validate_sha256,
)


def _write_pdf(path: Path, data: bytes = b"%PDF-1.4 sample content\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Paths & QRAG_HOME integration
# ---------------------------------------------------------------------------


def test_live_paths_honor_qrag_home(tmp_path, monkeypatch):
    home = tmp_path / "custom-qrag"
    # Preceding tests may have reloaded qrag.config with a different QRAG_HOME.
    monkeypatch.setattr(config, "CACHE_DIR", config._INITIAL_CACHE_DIR)
    monkeypatch.setenv("QRAG_HOME", str(home))
    assert config.live_cache_dir() == home / "cache"
    assert config.live_registry_path() == home / "cache" / "registry.db"


def test_live_paths_honor_isolated_qrag(isolated_qrag):
    assert config.live_cache_dir() == isolated_qrag / "cache"
    assert config.live_registry_path() == isolated_qrag / "cache" / "registry.db"


def test_validate_sha256_accepts_and_lowercases():
    digest = _sha(b"hello").upper()
    assert validate_sha256(digest) == digest.lower()


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "abc123",
        "z" * 64,
        "../" + "a" * 61,
        "a" * 63,
        "a" * 65,
    ],
)
def test_validate_sha256_rejects_invalid(bad):
    with pytest.raises(ValueError):
        validate_sha256(bad)


def test_micro_db_path_uses_cache_dir_and_sha256(isolated_qrag):
    digest = _sha(b"doc")
    assert micro_db_path(digest) == isolated_qrag / "cache" / f"{digest}.db"


# ---------------------------------------------------------------------------
# WAL mode & micro-DB schema
# ---------------------------------------------------------------------------


def test_registry_and_micro_db_use_wal_mode(isolated_qrag, tmp_path):
    pdf = _write_pdf(tmp_path / "manual.pdf", b"%PDF-1.4 wal test")
    reg = LiveRegistry()
    rec = reg.register_file(pdf, page_count=25)

    reg_conn = open_live_db(reg.registry_path, load_vec=False)
    try:
        mode = reg_conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"
    finally:
        reg_conn.close()

    micro_conn = reg.open_micro_db(rec.sha256)
    try:
        mode = micro_conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"
        tables = {
            r[0]
            for r in micro_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"doc_pages", "doc_sections", "fts_docs", "vec_docs", "build_meta"} <= tables
    finally:
        micro_conn.close()


def test_wal_allows_concurrent_read_during_uncommitted_write(tmp_path):
    digest = _sha(b"concurrent")
    db_path = init_micro_db(digest, cache_dir=tmp_path / "cache")

    writer = open_live_db(db_path, load_vec=True)
    reader = open_live_db(db_path, load_vec=True)
    try:
        writer.execute(
            "INSERT INTO doc_pages (source_path, doc_name, page_number, content) "
            "VALUES (?, ?, ?, ?)",
            ("/tmp/a.pdf", "a.pdf", 1, "committed page"),
        )
        writer.commit()

        # Start an uncommitted write transaction.
        writer.execute("BEGIN IMMEDIATE")
        writer.execute(
            "INSERT INTO doc_pages (source_path, doc_name, page_number, content) "
            "VALUES (?, ?, ?, ?)",
            ("/tmp/a.pdf", "a.pdf", 2, "uncommitted page"),
        )

        # Concurrent reader sees committed snapshot without SQLITE_BUSY.
        rows = reader.execute("SELECT page_number, content FROM doc_pages").fetchall()
        assert [(r["page_number"], r["content"]) for r in rows] == [(1, "committed page")]

        writer.commit()
        rows_after = reader.execute(
            "SELECT page_number, content FROM doc_pages ORDER BY page_number"
        ).fetchall()
        assert len(rows_after) == 2
    finally:
        writer.close()
        reader.close()


# ---------------------------------------------------------------------------
# Content-addressed storage & CRUD
# ---------------------------------------------------------------------------


def test_register_file_creates_content_addressed_micro_db(isolated_qrag, tmp_path):
    data = b"%PDF-1.4 datasheet bytes"
    pdf = _write_pdf(tmp_path / "ds.pdf", data)
    expected_sha = _sha(data)

    reg = LiveRegistry()
    rec = reg.register_file(pdf, page_count=42, build_tier="queued")

    assert rec.sha256 == expected_sha
    assert rec.source_path == str(pdf.resolve())
    assert rec.size_bytes == len(data)
    assert rec.page_count == 42
    assert rec.build_tier == "queued"
    assert rec.pages_done == 0
    assert rec.hit_count == 0
    assert rec.session_ids == []
    assert rec.last_hit_at is None
    assert rec.ttl_expires_at
    assert reg.micro_db_path(expected_sha).exists()


def test_get_list_filter_and_delete(isolated_qrag, tmp_path):
    pdf1 = _write_pdf(tmp_path / "a.pdf", b"%PDF-1.4 alpha")
    pdf2 = _write_pdf(tmp_path / "b.pdf", b"%PDF-1.4 beta")

    reg = LiveRegistry()
    r1 = reg.register_file(pdf1, page_count=10, build_tier="queued")
    r2 = reg.register_file(pdf2, page_count=20, build_tier="fast_ready")

    assert reg.get(r1.sha256) == r1
    assert reg.get_by_source_path(pdf2) == r2
    assert len(reg.list_docs()) == 2
    assert [d.sha256 for d in reg.list_docs(build_tier="fast_ready")] == [r2.sha256]

    db_file = reg.micro_db_path(r1.sha256)
    assert db_file.exists()
    assert reg.delete(r1.sha256, remove_micro_db=True) is True
    assert reg.delete(r1.sha256, remove_micro_db=True) is False
    assert reg.get(r1.sha256) is None
    assert not db_file.exists()


def test_build_tier_validation_and_db_check_constraint(isolated_qrag, tmp_path):
    pdf = _write_pdf(tmp_path / "tiers.pdf", b"%PDF-1.4 tiers")
    reg = LiveRegistry()
    rec = reg.register_file(pdf)

    for tier in BUILD_TIERS:
        updated = reg.update_progress(rec.sha256, build_tier=tier, pages_done=3, page_count=10)
        assert updated.build_tier == tier
        assert updated.pages_done == 3
        assert updated.page_count == 10

    with pytest.raises(ValueError):
        validate_build_tier("bogus")

    with pytest.raises(ValueError):
        reg.update_progress(rec.sha256, build_tier="bogus")

    # Enforce CHECK constraint directly in SQLite as well.
    conn = open_live_db(reg.registry_path, load_vec=False)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "UPDATE live_docs SET build_tier = 'invalid' WHERE sha256 = ?",
                (rec.sha256,),
            )
    finally:
        conn.close()


def test_update_progress_missing_sha_raises_key_error(isolated_qrag):
    reg = LiveRegistry()
    with pytest.raises(KeyError):
        reg.update_progress(_sha(b"missing"), build_tier="ready")


def test_reregister_identical_bytes_preserves_state_and_hits(isolated_qrag, tmp_path):
    data = b"%PDF-1.4 same content"
    pdf = _write_pdf(tmp_path / "same.pdf", data)
    reg = LiveRegistry()
    rec = reg.register_file(pdf, page_count=50)
    reg.update_progress(rec.sha256, build_tier="ready", pages_done=50)
    reg.record_hit(rec.sha256, session_id="sess-1")

    # Copy identical bytes to a new path and re-register.
    pdf_copy = _write_pdf(tmp_path / "same_copy.pdf", data)
    rec2 = reg.register_file(pdf_copy)

    assert rec2.sha256 == rec.sha256
    assert rec2.source_path == str(pdf_copy.resolve())
    assert rec2.build_tier == "ready"
    assert rec2.pages_done == 50
    assert rec2.hit_count == 1
    assert rec2.session_ids == ["sess-1"]
    assert rec2.last_hit_at is not None


# ---------------------------------------------------------------------------
# Fast size + mtime sync detection
# ---------------------------------------------------------------------------


def test_check_sync_new_and_missing(isolated_qrag, tmp_path):
    reg = LiveRegistry()
    pdf = _write_pdf(tmp_path / "new.pdf", b"%PDF-1.4 new")
    res_new = reg.check_sync(pdf)
    assert res_new.status == "new"
    assert not res_new.needs_resync

    missing = tmp_path / "does_not_exist.pdf"
    res_missing = reg.check_sync(missing)
    assert res_missing.status == "missing_file"
    assert res_missing.prompt is not None


def test_check_sync_in_sync_skips_hashing(isolated_qrag, tmp_path, monkeypatch):
    pdf = _write_pdf(tmp_path / "fast.pdf", b"%PDF-1.4 fast check")
    reg = LiveRegistry()
    reg.register_file(pdf)

    def _boom(_path):
        raise AssertionError("compute_file_sha256 should not be called on fast path")

    monkeypatch.setattr(live_storage, "compute_file_sha256", _boom)
    res = reg.check_sync(pdf, verify_hash=False)
    assert res.status == "in_sync"
    assert not res.needs_resync
    assert res.prompt is None


def test_check_sync_detects_mtime_and_size_drift(isolated_qrag, tmp_path):
    pdf = _write_pdf(tmp_path / "drift.pdf", b"%PDF-1.4 v1")
    reg = LiveRegistry()
    reg.register_file(pdf)

    # Bump mtime without changing content.
    st = pdf.stat()
    os.utime(pdf, (st.st_atime + 10, st.st_mtime + 10))
    res_mtime = reg.check_sync(pdf)
    assert res_mtime.status == "out_of_sync"
    assert res_mtime.needs_resync
    assert "Re-sync" in (res_mtime.prompt or "")

    # Verify hash confirms content is actually unchanged.
    res_verified = reg.check_sync(pdf, verify_hash=True)
    assert res_verified.status == "in_sync"
    assert not res_verified.needs_resync

    # Modify file bytes -> hash_changed.
    pdf.write_bytes(b"%PDF-1.4 v2 modified content")
    res_changed = reg.check_sync(pdf, verify_hash=True)
    assert res_changed.status == "hash_changed"
    assert res_changed.needs_resync
    assert res_changed.actual_sha256 == compute_file_sha256(pdf)
    assert "Re-sync" in (res_changed.prompt or "")


# ---------------------------------------------------------------------------
# Hit/session tracking, TTL, and promotion thresholds
# ---------------------------------------------------------------------------


def test_record_hit_tracks_counts_sessions_and_refreshes_ttl(isolated_qrag, tmp_path):
    pdf = _write_pdf(tmp_path / "hits.pdf", b"%PDF-1.4 hits")
    reg = LiveRegistry()
    t0 = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    rec = reg.register_file(pdf, now=t0, ttl_days=DEFAULT_TTL_DAYS)

    t1 = t0 + timedelta(days=2)
    r1 = reg.record_hit(rec.sha256, session_id="s1", now=t1)
    assert r1.hit_count == 1
    assert r1.session_ids == ["s1"]
    assert r1.last_hit_at == t1.isoformat()
    assert r1.ttl_expires_at == (t1 + timedelta(days=DEFAULT_TTL_DAYS)).isoformat()

    # Same session ID is deduplicated; None does not pollute session_ids.
    t2 = t1 + timedelta(hours=1)
    r2 = reg.record_hit(rec.sha256, session_id="s1", now=t2)
    assert r2.hit_count == 2
    assert r2.session_ids == ["s1"]

    r3 = reg.record_hit(rec.sha256, session_id=None, now=t2)
    assert r3.hit_count == 3
    assert r3.session_ids == ["s1"]

    r4 = reg.record_hit(rec.sha256, session_id="s2", now=t2)
    assert r4.hit_count == 4
    assert r4.session_ids == ["s1", "s2"]


def test_ttl_expiry_and_promotion_candidates(isolated_qrag, tmp_path):
    pdf_old = _write_pdf(tmp_path / "old.pdf", b"%PDF-1.4 old")
    pdf_fresh = _write_pdf(tmp_path / "fresh.pdf", b"%PDF-1.4 fresh")
    reg = LiveRegistry()

    t0 = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    old_rec = reg.register_file(pdf_old, now=t0, ttl_days=7)
    fresh_rec = reg.register_file(pdf_fresh, now=t0 + timedelta(days=5), ttl_days=7)

    check_time = t0 + timedelta(days=8)
    assert old_rec.is_expired(now=check_time) is True
    assert fresh_rec.is_expired(now=check_time) is False
    expired = reg.list_expired(now=check_time)
    assert [d.sha256 for d in expired] == [old_rec.sha256]

    # Hit-based promotion (>= 10 hits)
    for _ in range(PROMOTION_HIT_THRESHOLD):
        reg.record_hit(old_rec.sha256, session_id="solo")
    # Session-based promotion (>= 3 distinct sessions)
    for idx in range(PROMOTION_SESSION_THRESHOLD):
        reg.record_hit(fresh_rec.sha256, session_id=f"sess-{idx}")

    candidates = {d.sha256 for d in reg.list_promotion_candidates()}
    assert candidates == {old_rec.sha256, fresh_rec.sha256}


def test_record_to_dict_contains_all_required_fields():
    rec = LiveDocRecord(
        sha256=_sha(b"x"),
        source_path="/tmp/x.pdf",
        size_bytes=123,
        mtime=1000.0,
    )
    d = rec.to_dict()
    assert set(d.keys()) == {
        "sha256",
        "source_path",
        "size_bytes",
        "mtime",
        "page_count",
        "build_tier",
        "pages_done",
        "hit_count",
        "session_ids",
        "last_hit_at",
        "ttl_expires_at",
    }
