"""Unit tests for the on-demand Live QRAG daemon (`qrag live serve`)."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path

import pytest
from click.testing import CliRunner

from qrag import config
from qrag.cli import cli
from qrag.live_daemon import (
    DaemonAuthError,
    DaemonClient,
    DaemonError,
    DaemonLockInfo,
    LiveDaemon,
    LiveDaemonServer,
    LiveJobStore,
    ensure_daemon_running,
    read_lockfile,
    remove_lockfile,
    resolve_max_workers,
    stop_daemon,
    write_lockfile,
)
from qrag.live_storage import LiveRegistry, open_live_db


def _write_pdf(path: Path, data: bytes = b"%PDF-1.4 sample\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _wait_until(predicate, *, timeout: float = 5.0, interval: float = 0.02) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


# ---------------------------------------------------------------------------
# Config paths & worker count resolution
# ---------------------------------------------------------------------------


def test_daemon_lock_paths_honor_qrag_home(tmp_path, monkeypatch):
    home = tmp_path / "custom-qrag"
    monkeypatch.setattr(config, "CACHE_DIR", config._INITIAL_CACHE_DIR)
    monkeypatch.setenv("QRAG_HOME", str(home))
    assert config.live_daemon_lock_path() == home / "cache" / "daemon.lock"
    assert config.live_daemon_start_lock_path() == home / "cache" / "daemon.start.lock"


def test_resolve_max_workers(monkeypatch):
    monkeypatch.setenv("QRAG_LIVE_MAX_WORKERS", "3")
    assert resolve_max_workers() == 3
    assert resolve_max_workers(1) == 1
    with pytest.raises(ValueError):
        resolve_max_workers(0)
    monkeypatch.setenv("QRAG_LIVE_MAX_WORKERS", "0")
    with pytest.raises(ValueError):
        resolve_max_workers()


# ---------------------------------------------------------------------------
# Job store deduplication by (source_path, sha256)
# ---------------------------------------------------------------------------


def test_job_store_deduplicates_by_path_and_sha256(isolated_qrag, tmp_path):
    pdf_a = _write_pdf(tmp_path / "a.pdf", b"%PDF-1.4 alpha")
    pdf_b = _write_pdf(tmp_path / "b.pdf", b"%PDF-1.4 alpha")  # same bytes, different path
    sha_a = _sha(b"%PDF-1.4 alpha")
    sha_other = _sha(b"%PDF-1.4 beta")

    store = LiveJobStore()
    job1, dedup1 = store.enqueue(pdf_a, sha_a, page_count=10, session_id="s1")
    assert dedup1 is False
    assert job1.state == "queued"
    assert job1.session_ids == ["s1"]

    # Repeated enqueue with same (source_path, sha256) deduplicates & merges session_id.
    job2, dedup2 = store.enqueue(pdf_a, sha_a, session_id="s2")
    assert dedup2 is True
    assert job2.job_id == job1.job_id
    assert job2.session_ids == ["s1", "s2"]

    # Different path with same sha256 is a distinct (source_path, sha256) key.
    job3, dedup3 = store.enqueue(pdf_b, sha_a)
    assert dedup3 is False
    assert job3.job_id != job1.job_id

    # Same path with different sha256 is also a distinct key.
    job4, dedup4 = store.enqueue(pdf_a, sha_other)
    assert dedup4 is False
    assert job4.job_id not in {job1.job_id, job3.job_id}

    # Complete job1: subsequent enqueue without force deduplicates; force=True creates a new job.
    claimed = store.claim_next()
    assert claimed is not None and claimed.job_id == job1.job_id
    store.mark_completed(job1.job_id, pages_done=10, page_count=10)

    job5, dedup5 = store.enqueue(pdf_a, sha_a, session_id="s3")
    assert dedup5 is True
    assert job5.job_id == job1.job_id
    assert "s3" in job5.session_ids

    job6, dedup6 = store.enqueue(pdf_a, sha_a, force=True)
    assert dedup6 is False
    assert job6.job_id != job1.job_id


def test_job_store_concurrent_enqueue_creates_single_job(isolated_qrag, tmp_path):
    pdf = _write_pdf(tmp_path / "shared.pdf", b"%PDF-1.4 heavy manual")
    sha = _sha(b"%PDF-1.4 heavy manual")
    store = LiveJobStore()

    barrier = threading.Barrier(8)
    results: list[tuple[str, bool]] = []
    lock = threading.Lock()

    def _submit(idx: int) -> None:
        barrier.wait()
        job, dedup = store.enqueue(pdf, sha, session_id=f"sess-{idx}")
        with lock:
            results.append((job.job_id, dedup))

    threads = [threading.Thread(target=_submit, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5.0)

    job_ids = {jid for jid, _ in results}
    assert len(job_ids) == 1
    assert sum(1 for _, d in results if not d) == 1
    assert sum(1 for _, d in results if d) == 7
    stored = store.get(next(iter(job_ids)))
    assert stored is not None
    assert len(stored.session_ids) == 8


# ---------------------------------------------------------------------------
# Bounded worker pool & job lifecycle
# ---------------------------------------------------------------------------


def test_daemon_enforces_bounded_worker_concurrency(isolated_qrag, tmp_path):
    active_lock = threading.Lock()
    active_now = 0
    peak_active = 0
    completed_ids: list[str] = []

    def handler(job, report_progress):
        nonlocal active_now, peak_active
        with active_lock:
            active_now += 1
            peak_active = max(peak_active, active_now)
        try:
            report_progress(1, 2, None)
            time.sleep(0.08)
            report_progress(2, 2, None)
            with active_lock:
                completed_ids.append(job.job_id)
        finally:
            with active_lock:
                active_now -= 1

    daemon = LiveDaemon(max_workers=2, idle_timeout_s=60.0, job_handler=handler)
    daemon.start()
    try:
        for i in range(6):
            data = f"%PDF-1.4 doc-{i}".encode()
            pdf = _write_pdf(tmp_path / f"doc-{i}.pdf", data)
            daemon.submit(pdf, sha256=_sha(data), page_count=2)

        assert _wait_until(lambda: len(completed_ids) == 6, timeout=10.0)
        assert peak_active <= 2
        assert peak_active >= 2  # pool actually ran jobs in parallel
        counts = daemon.job_store.count_by_state()
        assert counts["completed"] == 6
        assert counts["failed"] == 0
    finally:
        daemon.stop()


def test_daemon_records_failure_and_registry_state(isolated_qrag, tmp_path):
    data = b"%PDF-1.4 corrupt"
    pdf = _write_pdf(tmp_path / "corrupt.pdf", data)
    reg = LiveRegistry()
    rec = reg.register_file(pdf, page_count=12, build_tier="queued")

    def failing_handler(_job, _report_progress):
        raise RuntimeError("boom during parse")

    daemon = LiveDaemon(registry=reg, max_workers=1, job_handler=failing_handler)
    daemon.start()
    try:
        job, _ = daemon.submit(pdf, sha256=rec.sha256, page_count=12)
        assert _wait_until(
            lambda: (daemon.job_store.get(job.job_id) or job).state == "failed"
        )
        failed = daemon.job_store.get(job.job_id)
        assert failed is not None
        assert failed.error == "boom during parse"
        assert failed.worker_pid is None
        updated_rec = reg.get(rec.sha256)
        assert updated_rec is not None
        assert updated_rec.build_tier == "failed"
    finally:
        daemon.stop()


def test_job_store_cancel_only_queued(isolated_qrag, tmp_path):
    pdf = _write_pdf(tmp_path / "cancel.pdf", b"%PDF-1.4 cancel")
    sha = _sha(b"%PDF-1.4 cancel")
    store = LiveJobStore()
    job, _ = store.enqueue(pdf, sha)
    cancelled = store.cancel(job.job_id)
    assert cancelled.state == "cancelled"

    job2, _ = store.enqueue(pdf, sha)
    store.claim_next()
    with pytest.raises(ValueError):
        store.cancel(job2.job_id)


# ---------------------------------------------------------------------------
# Crash recovery of stale running jobs
# ---------------------------------------------------------------------------


def test_recover_stale_jobs_requeues_dead_worker_and_resumes(isolated_qrag, tmp_path):
    data = b"%PDF-1.4 interrupted"
    pdf = _write_pdf(tmp_path / "interrupted.pdf", data)
    sha = _sha(data)
    store = LiveJobStore()
    job, _ = store.enqueue(pdf, sha, page_count=5)

    # Simulate a crashed daemon leaving the job stuck in 'running' with a dead PID.
    claimed = store.claim_next(worker_pid=999_999_999)
    assert claimed is not None and claimed.state == "running"

    ran: list[str] = []

    def handler(j, report_progress):
        report_progress(5, 5, None)
        ran.append(j.job_id)

    daemon = LiveDaemon(
        job_store=store,
        max_workers=1,
        job_handler=handler,
        recover_on_start=True,
    )
    daemon.start()
    try:
        assert daemon.recovered_count == 1
        assert _wait_until(lambda: len(ran) == 1)
        assert ran == [job.job_id]
        finished = store.get(job.job_id)
        assert finished is not None
        assert finished.state == "completed"
        assert finished.attempts == 2
        assert finished.worker_pid is None
    finally:
        daemon.stop()


def test_job_store_active_unique_index_enforced_by_sqlite(isolated_qrag, tmp_path):
    import sqlite3

    pdf = _write_pdf(tmp_path / "conflict.pdf", b"%PDF-1.4 conflict")
    sha = _sha(b"%PDF-1.4 conflict")
    store = LiveJobStore()
    job1, _ = store.enqueue(pdf, sha)

    # SQLite partial unique index prevents duplicate queued/running rows directly.
    db = open_live_db(store.db_path, load_vec=False)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                """
                INSERT INTO live_jobs (
                    job_id, source_path, sha256, state, page_count, pages_done,
                    attempts, worker_pid, session_ids, error,
                    created_at, updated_at, started_at, finished_at
                ) VALUES (?, ?, ?, 'running', 0, 0, 1, 999999, '[]', NULL,
                          '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00',
                          '2026-01-01T00:00:00+00:00', NULL)
                """,
                ("stale-running-id", job1.source_path, sha),
            )
    finally:
        db.close()

    assert store.get(job1.job_id).state == "queued"


# ---------------------------------------------------------------------------
# IPC server, token auth, lockfile lifecycle & idle shutdown
# ---------------------------------------------------------------------------


def test_ipc_server_lockfile_auth_and_commands(isolated_qrag, tmp_path):
    data = b"%PDF-1.4 ipc doc"
    pdf = _write_pdf(tmp_path / "ipc.pdf", data)
    sha = _sha(data)

    daemon = LiveDaemon(max_workers=1, idle_timeout_s=60.0)
    server = LiveDaemonServer(daemon)
    info = server.start()
    try:
        assert server.lock_path.exists()
        assert read_lockfile(server.lock_path) == info

        # Wrong token is rejected.
        bad_client = DaemonClient(
            DaemonLockInfo(pid=info.pid, host=info.host, port=info.port, token="wrong")
        )
        with pytest.raises(DaemonAuthError):
            bad_client.ping()

        client = DaemonClient.from_lockfile(server.lock_path)
        assert client is not None
        summary = client.ping()
        assert summary["pid"] == os.getpid()
        assert summary["max_workers"] == 1

        res1 = client.submit(pdf, sha256=sha, session_id="s1")
        res2 = client.submit(pdf, sha256=sha, session_id="s2")
        assert res1["deduplicated"] is False
        assert res2["deduplicated"] is True
        assert res2["job"]["job_id"] == res1["job"]["job_id"]

        assert _wait_until(
            lambda: (client.status(sha256=sha)["job"] or {}).get("state") == "completed"
        )
        jobs = client.list_jobs(state="completed")
        assert len(jobs) == 1
        assert jobs[0]["sha256"] == sha

        # remove_lockfile with mismatched token must leave the lockfile intact.
        assert remove_lockfile(server.lock_path, expected_token="other") is False
        assert server.lock_path.exists()
    finally:
        server.stop()

    assert not server.lock_path.exists()


def test_server_idle_shutdown_removes_lockfile(isolated_qrag):
    daemon = LiveDaemon(max_workers=1, idle_timeout_s=0.25)
    server = LiveDaemonServer(daemon)
    server.start()
    assert server.lock_path.exists()

    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    t.join(timeout=3.0)
    assert not t.is_alive()
    assert not server.lock_path.exists()


def test_server_waits_for_active_job_before_idle_shutdown(isolated_qrag, tmp_path):
    pdf = _write_pdf(tmp_path / "slow.pdf", b"%PDF-1.4 slow")
    release = threading.Event()
    finished = threading.Event()

    def handler(_job, _report_progress):
        release.wait(timeout=3.0)
        finished.set()

    daemon = LiveDaemon(max_workers=1, idle_timeout_s=0.2, job_handler=handler)
    server = LiveDaemonServer(daemon)
    server.start()
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()

    client = DaemonClient.from_lockfile(server.lock_path)
    assert client is not None
    client.submit(pdf, sha256=_sha(b"%PDF-1.4 slow"))

    # Stay alive longer than idle_timeout_s while the job is running.
    time.sleep(0.35)
    assert t.is_alive()

    release.set()
    assert finished.wait(timeout=2.0)
    t.join(timeout=3.0)
    assert not t.is_alive()
    assert not server.lock_path.exists()


def test_ensure_daemon_running_replaces_stale_lockfile_and_calls_spawn(isolated_qrag):
    lock_path = config.live_daemon_lock_path()
    # Write a stale lockfile pointing to an unreachable port.
    write_lockfile(
        DaemonLockInfo(pid=999_999_999, host="127.0.0.1", port=1, token="stale"),
        lock_path,
    )
    server_holder: list[LiveDaemonServer] = []
    spawn_calls = 0

    def fake_spawn(**_kwargs):
        nonlocal spawn_calls
        spawn_calls += 1
        srv = LiveDaemonServer(LiveDaemon(max_workers=1, idle_timeout_s=30.0))
        srv.start()
        server_holder.append(srv)
        return None

    try:
        client = ensure_daemon_running(spawn_fn=fake_spawn, start_timeout_s=5.0)
        assert spawn_calls == 1
        assert client.ping()["pid"] == os.getpid()

        # Second call reuses the live daemon without spawning again.
        client2 = ensure_daemon_running(spawn_fn=fake_spawn, start_timeout_s=5.0)
        assert spawn_calls == 1
        assert client2.lock_info.port == client.lock_info.port
    finally:
        for srv in server_holder:
            srv.stop()


def test_ensure_daemon_running_times_out_if_never_ready(isolated_qrag):
    with pytest.raises(DaemonError):
        ensure_daemon_running(spawn_fn=lambda **_kw: None, start_timeout_s=0.2)


# ---------------------------------------------------------------------------
# CLI integration (`qrag live ...`)
# ---------------------------------------------------------------------------


def test_cli_live_commands_with_running_server(isolated_qrag, tmp_path):
    runner = CliRunner()
    pdf = _write_pdf(tmp_path / "cli.pdf", b"%PDF-1.4 cli doc")

    # When stopped, --no-autostart reports not running cleanly.
    res = runner.invoke(cli, ["live", "status", "--no-autostart"])
    assert res.exit_code == 0
    assert "not running" in res.output.lower()

    res_err = runner.invoke(cli, ["live", "enqueue", str(pdf), "--no-autostart"])
    assert res_err.exit_code != 0

    # Start in-process server and exercise enqueue -> dedup -> status -> stop.
    server = LiveDaemonServer(LiveDaemon(max_workers=1, idle_timeout_s=60.0))
    server.start()
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        enq1 = runner.invoke(cli, ["live", "enqueue", str(pdf), "--json"])
        assert enq1.exit_code == 0, enq1.output
        payload1 = json.loads(enq1.output)
        assert payload1["deduplicated"] is False

        enq2 = runner.invoke(cli, ["live", "enqueue", str(pdf), "--json"])
        assert enq2.exit_code == 0, enq2.output
        payload2 = json.loads(enq2.output)
        assert payload2["deduplicated"] is True
        assert payload2["job"]["job_id"] == payload1["job"]["job_id"]

        st = runner.invoke(cli, ["live", "status", "--path", str(pdf), "--json"])
        assert st.exit_code == 0, st.output
        st_payload = json.loads(st.output)
        assert st_payload["job"]["job_id"] == payload1["job"]["job_id"]

        stopped = runner.invoke(cli, ["live", "stop"])
        assert stopped.exit_code == 0, stopped.output
        assert "stopped" in stopped.output.lower()
    finally:
        server.request_shutdown()
        t.join(timeout=5.0)
        assert not server.lock_path.exists()
