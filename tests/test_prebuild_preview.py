"""Unit tests for pre-build visualization, delta preview, and confirmation (GH#30)."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest
from click.testing import CliRunner

import qrag.cli as commands
import qrag.embedder as embedder
from qrag.database import (
    get_build_meta,
    init_code_db,
    init_docs_db,
    load_manifest,
    set_build_meta,
    upsert_manifest_row,
)


def _patch_fast_build(monkeypatch, code_files: list[Path], doc_files: list[Path]):
    """Stub build dependencies, device detection, file discovery, and producers."""
    commands.save_global({"active_versions": []})
    monkeypatch.setattr(commands, "_ensure_build_deps", lambda: None)
    monkeypatch.setattr(embedder, "resolve_device", lambda device: "cpu")
    monkeypatch.setattr(
        commands,
        "_detect_input_type",
        lambda directory: (list(code_files), list(doc_files)),
    )

    def _noop_code_producer(files, workers, q, errors):
        for root, rel in files:
            q.put((commands._KIND_CODE, [], 0.0, root, rel, None))

    def _noop_doc_producer(files, workers, q, errors):
        for root, rel in files:
            q.put((commands._KIND_DOC, ([], []), 0.0, root, rel, None))

    monkeypatch.setattr(commands, "_run_code_producer", _noop_code_producer)
    monkeypatch.setattr(commands, "_run_doc_producer", _noop_doc_producer)


# ---------------------------------------------------------------------------
# build_meta storage helpers
# ---------------------------------------------------------------------------


def test_build_meta_round_trip_and_missing_db(tmp_path):
    code_db = tmp_path / "code.db"
    docs_db = tmp_path / "docs.db"

    assert get_build_meta(code_db, "last_built_at") is None

    init_code_db(code_db)
    init_docs_db(docs_db)

    assert get_build_meta(code_db, "last_built_at") is None
    set_build_meta(code_db, "last_built_at", "2025-06-20T09:14:00Z")
    set_build_meta(docs_db, "last_built_at", "2025-06-20T09:15:00Z")

    assert get_build_meta(code_db, "last_built_at") == "2025-06-20T09:14:00Z"
    assert get_build_meta(docs_db, "last_built_at") == "2025-06-20T09:15:00Z"

    # Overwriting updates in place
    set_build_meta(code_db, "last_built_at", "2025-06-21T10:00:00Z")
    assert get_build_meta(code_db, "last_built_at") == "2025-06-21T10:00:00Z"


def test_legacy_db_without_build_meta_falls_back_to_mtime(tmp_path):
    legacy_db = tmp_path / "code.db"
    db = sqlite3.connect(str(legacy_db))
    db.execute("CREATE TABLE dummy (id INTEGER PRIMARY KEY)")
    db.commit()
    db.close()

    assert load_manifest(legacy_db) == {}
    assert get_build_meta(legacy_db, "last_built_at") is None
    ts = commands._format_last_built(legacy_db)
    assert ts.endswith(" UTC")
    assert len(ts) == len("2025-06-20 09:14 UTC")


# ---------------------------------------------------------------------------
# Step 1 — Existing DB snapshot display
# ---------------------------------------------------------------------------


def test_existing_db_snapshot_displays_both_dbs(isolated_qrag, tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    c_file = source / "main.c"
    d_file = source / "guide.html"
    c_file.write_text("int main(void) { return 0; }\n")
    d_file.write_text("<h1>Guide</h1>\n")

    out_dir = isolated_qrag / "mydb"
    code_db = out_dir / "code.db"
    docs_db = out_dir / "docs.db"
    init_code_db(code_db)
    init_docs_db(docs_db)

    root = str(source.resolve())
    upsert_manifest_row(code_db, "main.c", root, c_file.stat().st_mtime, commands._sha256(c_file))
    upsert_manifest_row(code_db, "other.c", root, 100.0, "deadbeef")
    upsert_manifest_row(docs_db, "guide.html", root, d_file.stat().st_mtime, commands._sha256(d_file))
    set_build_meta(code_db, "last_built_at", "2025-06-20T09:14:00Z")
    set_build_meta(docs_db, "last_built_at", "2025-06-20T09:14:00Z")

    _patch_fast_build(monkeypatch, [c_file], [d_file])
    result = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "mydb", "--yes"],
    )
    assert result.exit_code == 0, result.output
    assert "Existing database:" in result.output
    assert "Database" in result.output
    assert "Size" in result.output
    assert "Files indexed" in result.output
    assert "Last built" in result.output
    assert "code.db" in result.output
    assert "docs.db" in result.output
    assert "2025-06-20 09:14 UTC" in result.output


def test_fresh_build_omits_existing_db_snapshot_but_shows_delta(isolated_qrag, tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    c_file = source / "a.c"
    c_file.write_text("int a(void) { return 1; }\n")

    _patch_fast_build(monkeypatch, [c_file], [])
    result = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "fresh", "--yes"],
    )
    assert result.exit_code == 0, result.output
    assert "Existing database:" not in result.output
    assert "Delta analysis:" in result.output
    assert "1 new" in result.output
    assert "1 file to process" in result.output


# ---------------------------------------------------------------------------
# Step 2 — Delta preview counts
# ---------------------------------------------------------------------------


def test_delta_preview_counts_unchanged_changed_new_deleted(isolated_qrag, tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()

    # Code files: 1 unchanged, 1 mtime-touched unchanged, 1 changed, 2 new, 1 deleted
    unchanged_c = source / "unchanged.c"
    touched_c = source / "touched.c"
    changed_c = source / "changed.c"
    new_c1 = source / "new1.c"
    new_c2 = source / "new2.c"
    for p, body in [
        (unchanged_c, "int u(void) { return 0; }\n"),
        (touched_c, "int t(void) { return 0; }\n"),
        (changed_c, "int c(void) { return 1; }\n"),
        (new_c1, "int n1(void) { return 1; }\n"),
        (new_c2, "int n2(void) { return 2; }\n"),
    ]:
        p.write_text(body)

    # Doc files: 1 unchanged, 1 changed, 1 new, 2 deleted
    unchanged_d = source / "unchanged.html"
    changed_d = source / "changed.html"
    new_d = source / "new.html"
    unchanged_d.write_text("<p>same</p>")
    changed_d.write_text("<p>v1</p>")
    new_d.write_text("<p>new</p>")

    out_dir = isolated_qrag / "delta-test"
    code_db = out_dir / "code.db"
    docs_db = out_dir / "docs.db"
    init_code_db(code_db)
    init_docs_db(docs_db)

    root = str(source.resolve())
    # Populate manifest representing previous build
    upsert_manifest_row(code_db, "unchanged.c", root, unchanged_c.stat().st_mtime, commands._sha256(unchanged_c))
    # touched.c has stale mtime in manifest, same sha256 -> should count as unchanged
    upsert_manifest_row(code_db, "touched.c", root, touched_c.stat().st_mtime - 50, commands._sha256(touched_c))
    # changed.c has stale mtime AND different sha256 -> changed
    upsert_manifest_row(code_db, "changed.c", root, changed_c.stat().st_mtime - 50, "oldsha256")
    # deleted.c only exists in manifest -> deleted
    upsert_manifest_row(code_db, "deleted.c", root, 100.0, "delsha")

    upsert_manifest_row(docs_db, "unchanged.html", root, unchanged_d.stat().st_mtime, commands._sha256(unchanged_d))
    upsert_manifest_row(docs_db, "changed.html", root, changed_d.stat().st_mtime - 50, "olddocsha")
    upsert_manifest_row(docs_db, "old1.html", root, 100.0, "d1")
    upsert_manifest_row(docs_db, "old2.html", root, 100.0, "d2")

    _patch_fast_build(
        monkeypatch,
        [unchanged_c, touched_c, changed_c, new_c1, new_c2],
        [unchanged_d, changed_d, new_d],
    )

    result = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "delta-test", "--yes"],
    )
    assert result.exit_code == 0, result.output

    # Code: 2 unchanged, 1 changed, 2 new, 1 deleted (3 to process)
    # Docs: 1 unchanged, 1 changed, 1 new, 2 deleted (2 to process)
    # Total: 5 files to process
    out = result.output
    assert "Delta analysis:" in out
    code_line = next(line for line in out.splitlines() if line.strip().startswith("Code:"))
    docs_line = next(line for line in out.splitlines() if line.strip().startswith("Docs:"))
    assert "2 unchanged" in code_line
    assert "1 changed" in code_line
    assert "2 new" in code_line
    assert "1 deleted" in code_line

    assert "1 unchanged" in docs_line
    assert "1 changed" in docs_line
    assert "1 new" in docs_line
    assert "2 deleted" in docs_line

    assert "→ 5 files to process" in out


# ---------------------------------------------------------------------------
# Step 3 — Confirm before proceed (abort, default, proceed, --yes, --no-preview)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("user_input", ["n\n", "\n"])
def test_confirmation_abort_and_default_no_leaves_db_untouched(
    isolated_qrag, tmp_path, monkeypatch, user_input,
):
    source = tmp_path / "input"
    source.mkdir()
    c_file = source / "new.c"
    c_file.write_text("int x(void) { return 1; }\n")

    # Pre-create existing DB with a file that would be deleted if build ran
    out_dir = isolated_qrag / "abort-db"
    code_db = out_dir / "code.db"
    init_code_db(code_db)
    root = str(source.resolve())
    upsert_manifest_row(code_db, "removed.c", root, 100.0, "keepme")
    set_build_meta(code_db, "last_built_at", "2025-06-20T09:14:00Z")

    _patch_fast_build(monkeypatch, [c_file], [])
    result = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "abort-db"],
        input=user_input,
    )
    assert result.exit_code == 0, result.output
    assert "Proceed with build? [y/N]:" in result.output
    assert "Aborted." in result.output
    assert "✓" not in result.output

    # Verify DB and manifest were NOT mutated before/during abort
    manifest = load_manifest(code_db)
    assert (root, "removed.c") in manifest
    assert (root, "new.c") not in manifest
    assert get_build_meta(code_db, "last_built_at") == "2025-06-20T09:14:00Z"


def test_confirmation_abort_on_fresh_build_creates_nothing(isolated_qrag, tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    c_file = source / "a.c"
    c_file.write_text("int a(void) { return 0; }\n")

    _patch_fast_build(monkeypatch, [c_file], [])
    result = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "never-created"],
        input="n\n",
    )
    assert result.exit_code == 0, result.output
    assert "Aborted." in result.output
    assert not (isolated_qrag / "never-created").exists()


def test_confirmation_proceed_with_y_builds_and_records_meta(isolated_qrag, tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    c_file = source / "a.c"
    c_file.write_text("int a(void) { return 0; }\n")

    _patch_fast_build(monkeypatch, [c_file], [])
    result = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "proceed-db"],
        input="y\n",
    )
    assert result.exit_code == 0, result.output
    assert "Proceed with build? [y/N]:" in result.output
    assert "✓" in result.output
    assert "proceed-db" in commands.load_global()["active_versions"]

    code_db = isolated_qrag / "proceed-db" / "code.db"
    assert code_db.exists()
    ts = get_build_meta(code_db, "last_built_at")
    assert ts is not None and ts.endswith("Z")


def test_confirmation_required_even_when_nothing_changed(isolated_qrag, tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    c_file = source / "a.c"
    c_file.write_text("int a(void) { return 0; }\n")

    out_dir = isolated_qrag / "noop-db"
    code_db = out_dir / "code.db"
    init_code_db(code_db)
    root = str(source.resolve())
    upsert_manifest_row(code_db, "a.c", root, c_file.stat().st_mtime, commands._sha256(c_file))

    _patch_fast_build(monkeypatch, [c_file], [])
    result = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "noop-db"],
        input="n\n",
    )
    assert result.exit_code == 0, result.output
    assert "→ 0 files to process" in result.output
    assert "Proceed with build? [y/N]:" in result.output
    assert "Aborted." in result.output


def test_yes_flag_bypasses_confirmation_but_shows_preview(isolated_qrag, tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    c_file = source / "a.c"
    c_file.write_text("int a(void) { return 0; }\n")

    out_dir = isolated_qrag / "yes-db"
    init_code_db(out_dir / "code.db")

    _patch_fast_build(monkeypatch, [c_file], [])
    result = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "yes-db", "--yes"],
    )
    assert result.exit_code == 0, result.output
    assert "Existing database:" in result.output
    assert "Delta analysis:" in result.output
    assert "Proceed with build?" not in result.output
    assert "✓" in result.output


def test_no_preview_skips_snapshot_and_delta_but_still_confirms(isolated_qrag, tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    c_file = source / "a.c"
    c_file.write_text("int a(void) { return 0; }\n")

    out_dir = isolated_qrag / "noprev-db"
    init_code_db(out_dir / "code.db")

    _patch_fast_build(monkeypatch, [c_file], [])
    result = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "noprev-db", "--no-preview"],
        input="y\n",
    )
    assert result.exit_code == 0, result.output
    assert "Existing database:" not in result.output
    assert "Delta analysis:" not in result.output
    assert "Proceed with build? [y/N]:" in result.output
    assert "✓" in result.output


def test_no_preview_with_yes_skips_preview_and_confirmation(isolated_qrag, tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    c_file = source / "a.c"
    c_file.write_text("int a(void) { return 0; }\n")

    out_dir = isolated_qrag / "minimal-db"
    init_code_db(out_dir / "code.db")

    _patch_fast_build(monkeypatch, [c_file], [])
    result = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "minimal-db", "--no-preview", "--yes"],
    )
    assert result.exit_code == 0, result.output
    assert "Existing database:" not in result.output
    assert "Delta analysis:" not in result.output
    assert "Proceed with build?" not in result.output
    assert "✓" in result.output


def test_non_interactive_eof_without_yes_exits_nonzero(isolated_qrag, tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    c_file = source / "a.c"
    c_file.write_text("int a(void) { return 0; }\n")

    _patch_fast_build(monkeypatch, [c_file], [])
    result = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "eof-db"],
    )
    assert result.exit_code == 1, result.output
    assert "--yes" in result.output
    assert not (isolated_qrag / "eof-db").exists()


def test_force_abort_preserves_existing_db(isolated_qrag, tmp_path, monkeypatch):
    source = tmp_path / "input"
    source.mkdir()
    c_file = source / "a.c"
    c_file.write_text("int a(void) { return 0; }\n")

    out_dir = isolated_qrag / "force-db"
    code_db = out_dir / "code.db"
    init_code_db(code_db)
    root = str(source.resolve())
    upsert_manifest_row(code_db, "existing.c", root, 100.0, "keepme")

    _patch_fast_build(monkeypatch, [c_file], [])
    result = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "force-db", "--force"],
        input="n\n",
    )
    assert result.exit_code == 0, result.output
    assert "Existing database:" in result.output
    assert "Warning: --force will permanently delete:" in result.output
    assert result.output.count("Proceed with build? [y/N]:") == 1
    assert "Aborted." in result.output
    assert code_db.exists()
    assert (root, "existing.c") in load_manifest(code_db)


def test_snapshot_plain_text_fallback_without_rich(isolated_qrag, tmp_path, monkeypatch):
    import sys

    source = tmp_path / "input"
    source.mkdir()
    c_file = source / "a.c"
    c_file.write_text("int a(void) { return 0; }\n")

    out_dir = isolated_qrag / "fallback-db"
    code_db = out_dir / "code.db"
    init_code_db(code_db)
    set_build_meta(code_db, "last_built_at", "2025-06-20T09:14:00Z")

    monkeypatch.setitem(sys.modules, "rich.table", None)
    _patch_fast_build(monkeypatch, [c_file], [])

    result = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "fallback-db", "--yes"],
    )
    assert result.exit_code == 0, result.output
    assert "Existing database:" in result.output
    assert "code.db" in result.output
    assert "2025-06-20 09:14 UTC" in result.output
    assert "Delta analysis:" in result.output

