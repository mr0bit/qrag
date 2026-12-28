"""Unit tests for database.py — sqlite-vec BLOB round-trip and symbol upsert."""
import sqlite3

from types import SimpleNamespace

import pytest
import sqlite_vec

from qrag.database import (
    delete_chunks_for_file,
    delete_manifest_row,
    delete_sections_for_source,
    get_page_context,
    get_symbol,
    init_code_db,
    init_docs_db,
    insert_code_chunk,
    insert_code_chunks_batch,
    insert_doc_pages_batch,
    insert_doc_section,
    list_symbols,
    load_failed_paths,
    load_manifest,
    search_code,
    search_docs,
    upsert_manifest_row,
    upsert_manifest_rows_batch,
)
from qrag.doc_parser import DocPage
from qrag.embedder import EMBEDDING_DIM, from_blob, to_blob


def _fake_embedding(val: float = 0.1) -> list[float]:
    return [val] * EMBEDDING_DIM


# ---------------------------------------------------------------------------
# BLOB round-trip
# ---------------------------------------------------------------------------


def test_to_blob_round_trip():
    emb = _fake_embedding(0.5)
    blob = to_blob(emb)
    recovered = from_blob(blob)
    assert len(recovered) == EMBEDDING_DIM
    assert all(abs(a - b) < 1e-6 for a, b in zip(emb, recovered))


def test_to_blob_byte_length():
    blob = to_blob(_fake_embedding())
    assert len(blob) == EMBEDDING_DIM * 4


def test_blob_survives_zero_values():
    emb = [0.0] * EMBEDDING_DIM
    assert from_blob(to_blob(emb)) == emb


# ---------------------------------------------------------------------------
# Schema initialisation
# ---------------------------------------------------------------------------


def test_init_creates_tables(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    assert db_path.exists()
    db = sqlite3.connect(str(db_path))
    db.enable_load_extension(True)
    sqlite_vec.load(db)
    db.enable_load_extension(False)
    tables = {row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()}
    assert "code_chunks" in tables
    assert "symbols" in tables
    db.close()


# ---------------------------------------------------------------------------
# Insert and lookup
# ---------------------------------------------------------------------------


def test_insert_and_get_symbol(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    insert_code_chunk(
        db_path,
        symbol_name="my_func",
        file_path="foo.c",
        line_start=1,
        line_end=5,
        code_text="int my_func() { return 42; }",
        chunk_type="function",
        embedding=_fake_embedding(),
    )
    result = get_symbol(db_path, "my_func")
    assert result is not None
    assert result["symbol_name"] == "my_func"
    assert result["type"] == "function"
    assert "my_func" in result["code_text"]


def test_get_symbol_returns_none_for_missing(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    assert get_symbol(db_path, "no_such_symbol") is None


# ---------------------------------------------------------------------------
# Symbol upsert on re-run
# ---------------------------------------------------------------------------


def test_symbol_upsert_on_rerun(tmp_path):
    """Re-running prepare on the same file keeps exactly one copy of each symbol."""
    db_path = tmp_path / "code.db"
    init_code_db(db_path)

    def _insert():
        delete_chunks_for_file(db_path, "foo.c")
        insert_code_chunk(
            db_path,
            symbol_name="my_func",
            file_path="foo.c",
            line_start=1,
            line_end=5,
            code_text="int my_func() { return 42; }",
            chunk_type="function",
            embedding=_fake_embedding(),
        )

    _insert()
    _insert()
    _insert()

    syms = list_symbols(db_path)
    assert sum(1 for s in syms if s["name"] == "my_func") == 1


def test_upsert_preserves_other_files(tmp_path):
    """Deleting file A's chunks must not remove file B's chunks."""
    db_path = tmp_path / "code.db"
    init_code_db(db_path)

    for fname, sym in [("a.c", "func_a"), ("b.c", "func_b")]:
        insert_code_chunk(
            db_path, sym, fname, 1, 2,
            f"void {sym}() {{}}", "function", _fake_embedding(),
        )

    delete_chunks_for_file(db_path, "a.c")
    insert_code_chunk(
        db_path, "func_a", "a.c", 1, 2, "void func_a() {}", "function", _fake_embedding(),
    )

    names = {s["name"] for s in list_symbols(db_path)}
    assert "func_a" in names
    assert "func_b" in names


# ---------------------------------------------------------------------------
# list_symbols filtering
# ---------------------------------------------------------------------------


def test_list_symbols_pattern_filter(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)

    for name in ["ecc_enable", "ecc_disable", "sram_init"]:
        insert_code_chunk(
            db_path, name, "test.c", 1, 2,
            f"void {name}() {{}}", "function", _fake_embedding(),
        )

    ecc_syms = list_symbols(db_path, pattern="ecc")
    assert len(ecc_syms) == 2
    assert all("ecc" in s["name"] for s in ecc_syms)


def test_list_symbols_no_filter_returns_all(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)

    for name in ["alpha", "beta", "gamma"]:
        insert_code_chunk(
            db_path, name, "test.c", 1, 2,
            f"void {name}() {{}}", "function", _fake_embedding(),
        )

    assert len(list_symbols(db_path)) == 3


# ---------------------------------------------------------------------------
# search_code ranking
# ---------------------------------------------------------------------------


def test_search_code_top_result_matches_query(tmp_path):
    """Symbol whose embedding matches the query should rank first."""
    db_path = tmp_path / "code.db"
    init_code_db(db_path)

    emb_a = [1.0] + [0.0] * (EMBEDDING_DIM - 1)
    emb_b = [0.0, 1.0] + [0.0] * (EMBEDDING_DIM - 2)

    insert_code_chunk(db_path, "func_a", "a.c", 1, 2, "void func_a(){}", "function", emb_a)
    insert_code_chunk(db_path, "func_b", "b.c", 1, 2, "void func_b(){}", "function", emb_b)

    results = search_code(db_path, emb_a, top_k=2)
    assert len(results) >= 1
    assert results[0]["symbol_name"] == "func_a"


# ---------------------------------------------------------------------------
# file_manifest table
# ---------------------------------------------------------------------------


def test_file_manifest_table_created(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    db = sqlite3.connect(str(db_path))
    tables = {row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()}
    db.close()
    assert "file_manifest" in tables


def test_manifest_empty_on_fresh_db(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    assert load_manifest(db_path) == {}


def test_upsert_and_load_manifest(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    upsert_manifest_row(db_path, "src/foo.c", "/root", 1234567.0, "abc123")
    m = load_manifest(db_path)
    assert ("/root", "src/foo.c") in m
    mtime, sha = m[("/root", "src/foo.c")]
    assert mtime == 1234567.0
    assert sha == "abc123"


def test_upsert_manifest_overwrites_row(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    upsert_manifest_row(db_path, "foo.c", "/root", 100.0, "old_sha")
    upsert_manifest_row(db_path, "foo.c", "/root", 200.0, "new_sha")
    m = load_manifest(db_path)
    assert len(m) == 1
    assert m[("/root", "foo.c")] == (200.0, "new_sha")


def test_delete_manifest_row(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    upsert_manifest_row(db_path, "foo.c", "/root", 100.0, "abc")
    upsert_manifest_row(db_path, "bar.c", "/root", 200.0, "def")
    delete_manifest_row(db_path, "foo.c", "/root")
    m = load_manifest(db_path)
    assert ("/root", "foo.c") not in m
    assert ("/root", "bar.c") in m


def test_manifest_keys_include_both_root_and_rel(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    upsert_manifest_row(db_path, "foo.c", "/rootA", 1.0, "sha1")
    upsert_manifest_row(db_path, "foo.c", "/rootB", 2.0, "sha2")
    m = load_manifest(db_path)
    assert len(m) == 2
    assert ("/rootA", "foo.c") in m
    assert ("/rootB", "foo.c") in m


# ---------------------------------------------------------------------------
# Hybrid BM25 + Vector RRF search, hex normalization, and legacy migration
# ---------------------------------------------------------------------------


def test_hybrid_search_code_ranks_exact_hex_above_semantic_noise(tmp_path):
    """Exact hex literal in query_text must outrank closer dense-vector decoys."""
    db_path = tmp_path / "code.db"
    init_code_db(db_path)

    emb_query = [1.0] + [0.0] * (EMBEDDING_DIM - 1)
    emb_far = [0.0, 1.0] + [0.0] * (EMBEDDING_DIM - 2)

    insert_code_chunk(
        db_path,
        "CSITX_MAGIC_NUMBER",
        "csitx.h",
        1,
        1,
        "#define CSITX_MAGIC_NUMBER 0xdeadbeefU",
        "macro",
        emb_query,
    )
    insert_code_chunk(
        db_path,
        "WKUP_DEVSTAT",
        "mmr.h",
        2,
        2,
        "#define WKUP_DEVSTAT 0x43000030U",
        "macro",
        emb_far,
    )

    results = search_code(db_path, emb_query, top_k=2, query_text="0x43000030")
    assert results[0]["symbol_name"] == "WKUP_DEVSTAT"
    assert results[0]["match_type"] in ("lexical", "hybrid")


def test_hybrid_search_docs_normalizes_hex_underscores_and_sanitizes(tmp_path):
    db_path = tmp_path / "docs.db"
    init_docs_db(db_path)

    emb_query = [1.0] + [0.0] * (EMBEDDING_DIM - 1)
    emb_far = [0.0, 1.0] + [0.0] * (EMBEDDING_DIM - 2)

    insert_doc_section(
        db_path, "trm.pdf", "pdf", 1, 1, "", "Unrelated DMA", "DMA magic number", "10", "DMA", emb_query
    )
    insert_doc_section(
        db_path,
        "trm.pdf",
        "pdf",
        5,
        1,
        "",
        "WKUP_DEVSTAT",
        "Base: 0x4300_0000 Offset: 30h MCU_BOOTMODE[9:0]",
        "120",
        "WKUP",
        emb_far,
    )

    results = search_docs(
        db_path, emb_query, top_k=2, query_text='0x43000000 MCU_BOOTMODE[9:0] "OR NOT'
    )
    assert results[0]["title"] == "WKUP_DEVSTAT"
    assert results[0]["truncated"] is False


def test_legacy_db_without_fts_is_auto_migrated_on_open(tmp_path):
    """Opening an older code.db/docs.db without FTS5 tables lazily creates and populates them."""
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    emb = [1.0] + [0.0] * (EMBEDDING_DIM - 1)
    insert_code_chunk(db_path, "legacy_sym", "old.c", 1, 2, "int legacy_sym() { return 0x43000030; }", "function", emb)

    conn = sqlite3.connect(str(db_path))
    conn.execute("DROP TABLE fts_code")
    conn.commit()
    conn.close()

    results = search_code(db_path, [0.0, 1.0] + [0.0] * (EMBEDDING_DIM - 2), top_k=5, query_text="0x43000030")
    assert len(results) == 1
    assert results[0]["symbol_name"] == "legacy_sym"


def test_doc_pages_insert_delete_and_fallback(tmp_path):
    db_path = tmp_path / "docs.db"
    init_docs_db(db_path)
    emb = _fake_embedding()
    insert_doc_section(
        db_path, "doc.pdf", "pdf", 1, 1, "", "Table 5-4", "Long content " * 200, "5", "BOOT", emb, doc_name="doc.pdf"
    )
    insert_doc_pages_batch(
        db_path,
        [
            DocPage("doc.pdf", "doc.pdf", 4, "Page four"),
            DocPage("doc.pdf", "doc.pdf", 5, "Page five full table"),
        ],
    )

    hits = search_docs(db_path, emb, top_k=1)
    assert hits[0]["truncated"] is True
    assert hits[0]["content"].endswith("...")

    ctx = get_page_context(db_path, "doc.pdf", 5, padding_pages=1)
    assert ctx is not None
    assert ctx["fallback_used"] is False
    assert [p["page_number"] for p in ctx["pages"]] == [4, 5]

    delete_sections_for_source(db_path, "doc.pdf")
    assert get_page_context(db_path, "doc.pdf", 5) is None


# ---------------------------------------------------------------------------
# file_manifest outcome columns, migration, touch-preservation, load_failed_paths
# ---------------------------------------------------------------------------


_OUTCOME_COLS = {"status": "TEXT", "reason": "TEXT", "chunk_count": "INTEGER", "error_ratio": "REAL"}


def _manifest_columns(db_path) -> dict[str, str]:
    conn = sqlite3.connect(str(db_path))
    try:
        return {row[1]: row[2] for row in conn.execute("PRAGMA table_info(file_manifest)").fetchall()}
    finally:
        conn.close()


@pytest.mark.parametrize("init_fn,name", [(init_code_db, "code.db"), (init_docs_db, "docs.db")])
def test_new_db_has_manifest_outcome_columns(tmp_path, init_fn, name):
    db_path = tmp_path / name
    init_fn(db_path)
    cols = _manifest_columns(db_path)
    for col, col_type in _OUTCOME_COLS.items():
        assert cols.get(col) == col_type


def test_old_4col_manifest_migrates_via_open(tmp_path):
    """Opening a legacy 4-column file_manifest adds outcome columns with NULL defaults."""
    db_path = tmp_path / "legacy_code.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE file_manifest (
            rel_path   TEXT NOT NULL,
            input_root TEXT NOT NULL,
            mtime      REAL NOT NULL,
            sha256     TEXT NOT NULL,
            PRIMARY KEY (rel_path, input_root)
        )
        """
    )
    conn.execute(
        "INSERT INTO file_manifest (rel_path, input_root, mtime, sha256) VALUES (?, ?, ?, ?)",
        ("old.c", "/root", 42.0, "deadbeef"),
    )
    conn.commit()
    conn.close()

    m = load_manifest(db_path)
    assert m == {("/root", "old.c"): (42.0, "deadbeef")}

    cols = _manifest_columns(db_path)
    for col, col_type in _OUTCOME_COLS.items():
        assert cols.get(col) == col_type

    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute(
            "SELECT status, reason, chunk_count, error_ratio FROM file_manifest WHERE rel_path = 'old.c'"
        ).fetchone()
    finally:
        conn.close()
    assert row == (None, None, None, None)


def test_legacy_4col_insert_against_new_schema(tmp_path):
    """A legacy 4-column INSERT still succeeds against the new 8-column schema."""
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "INSERT INTO file_manifest (rel_path, input_root, mtime, sha256) VALUES (?, ?, ?, ?)",
        ("legacy.c", "/root", 10.0, "abc"),
    )
    conn.commit()
    row = conn.execute(
        "SELECT mtime, sha256, status, reason, chunk_count, error_ratio "
        "FROM file_manifest WHERE rel_path = 'legacy.c'"
    ).fetchone()
    conn.close()
    assert row == (10.0, "abc", None, None, None, None)


def test_upsert_manifest_preserves_outcome_columns_on_touch(tmp_path):
    """Same-sha new-mtime updates must not erase status, reason, chunk_count, or error_ratio."""
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "INSERT INTO file_manifest "
        "(rel_path, input_root, mtime, sha256, status, reason, chunk_count, error_ratio) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("broken.c", "/root", 100.0, "same_sha", "parse_failed", "syntax error", 0, 0.75),
    )
    conn.execute(
        "INSERT INTO file_manifest "
        "(rel_path, input_root, mtime, sha256, status, reason, chunk_count, error_ratio) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("broken_batch.c", "/root", 100.0, "same_sha_b", "unreadable", "permission denied", 0, None),
    )
    conn.commit()
    conn.close()

    upsert_manifest_row(db_path, "broken.c", "/root", 250.0, "same_sha")
    upsert_manifest_rows_batch(db_path, [("broken_batch.c", "/root", 300.0, "same_sha_b")])

    conn = sqlite3.connect(str(db_path))
    row1 = conn.execute(
        "SELECT mtime, sha256, status, reason, chunk_count, error_ratio "
        "FROM file_manifest WHERE rel_path = 'broken.c'"
    ).fetchone()
    row2 = conn.execute(
        "SELECT mtime, sha256, status, reason, chunk_count, error_ratio "
        "FROM file_manifest WHERE rel_path = 'broken_batch.c'"
    ).fetchone()
    conn.close()

    assert row1 == (250.0, "same_sha", "parse_failed", "syntax error", 0, 0.75)
    assert row2 == (300.0, "same_sha_b", "unreadable", "permission denied", 0, None)


def test_manifest_migration_idempotent_and_cached(tmp_path, monkeypatch):
    """Migration runs at most once per DB path per process."""
    import qrag.database as db_mod

    db_path = tmp_path / "cached.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE file_manifest (
            rel_path   TEXT NOT NULL,
            input_root TEXT NOT NULL,
            mtime      REAL NOT NULL,
            sha256     TEXT NOT NULL,
            PRIMARY KEY (rel_path, input_root)
        )
        """
    )
    conn.commit()
    conn.close()

    assert db_path.resolve() not in db_mod._MIGRATED_MANIFEST_PATHS
    load_manifest(db_path)
    assert db_path.resolve() in db_mod._MIGRATED_MANIFEST_PATHS

    # Second open must short-circuit before running ALTER TABLEs again.
    called = []
    orig_has_table = db_mod._has_table

    def spy_has_table(db, table_name):
        called.append(table_name)
        return orig_has_table(db, table_name)

    monkeypatch.setattr(db_mod, "_has_table", spy_has_table)
    upsert_manifest_row(db_path, "a.c", "/root", 1.0, "sha1")
    delete_manifest_row(db_path, "a.c", "/root")
    assert called == []


def test_load_failed_paths(tmp_path):
    """load_failed_paths returns only 'unreadable' and 'parse_failed' rows."""
    missing = tmp_path / "does_not_exist.db"
    assert load_failed_paths(missing) == set()

    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    conn = sqlite3.connect(str(db_path))
    rows = [
        ("ok.c", "/r", 1.0, "s1", "ok"),
        ("ok_text.c", "/r", 1.0, "s2", "ok_text"),
        ("nosym.c", "/r", 1.0, "s3", "no_symbols"),
        ("empty.c", "/r", 1.0, "s4", "empty"),
        ("unsup.bin", "/r", 1.0, "s5", "unsupported"),
        ("legacy.c", "/r", 1.0, "s6", None),
        ("bad_read.c", "/r", 1.0, "s7", "unreadable"),
        ("bad_parse.c", "/r", 1.0, "s8", "parse_failed"),
    ]
    conn.executemany(
        "INSERT INTO file_manifest (rel_path, input_root, mtime, sha256, status) VALUES (?,?,?,?,?)",
        rows,
    )
    conn.commit()
    conn.close()

    assert load_failed_paths(db_path) == {
        ("/r", "bad_read.c"),
        ("/r", "bad_parse.c"),
    }
    # load_manifest return shape remains unchanged: {(root, rel): (mtime, sha)}
    manifest = load_manifest(db_path)
    assert manifest[("/r", "bad_parse.c")] == (1.0, "s8")


# ---------------------------------------------------------------------------
# Rank-aware symbols upsert and search_code text over-fetch (Issue #80 / H5)
# ---------------------------------------------------------------------------


def _make_chunk(
    symbol_name: str,
    file_path: str,
    chunk_type: str,
    code_text: str,
    line_start: int = 1,
    chunk_index: int = 0,
) -> SimpleNamespace:
    return SimpleNamespace(
        symbol_name=symbol_name,
        file_path=file_path,
        line_start=line_start,
        line_end=line_start + 1,
        code_text=code_text,
        chunk_type=chunk_type,
        language="c",
        parent_name="",
        call_depth=0,
        chunk_index=chunk_index,
    )


def test_symbol_upsert_prototype_then_definition_batch(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    proto = _make_chunk("HAL_UART_Init", "hal_uart.h", "prototype", "void HAL_UART_Init(void);")
    defn = _make_chunk("HAL_UART_Init", "hal_uart.c", "function", "void HAL_UART_Init(void) { /* impl */ }")

    insert_code_chunks_batch(db_path, [proto], [_fake_embedding()])
    insert_code_chunks_batch(db_path, [defn], [_fake_embedding()])

    sym = get_symbol(db_path, "HAL_UART_Init")
    assert sym is not None
    assert sym["type"] == "function"
    assert sym["file_path"] == "hal_uart.c"
    assert "impl" in sym["code_text"]


def test_symbol_upsert_definition_then_prototype_batch(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    defn = _make_chunk("HAL_UART_Init", "hal_uart.c", "function", "void HAL_UART_Init(void) { /* impl */ }")
    proto = _make_chunk("HAL_UART_Init", "hal_uart.h", "prototype", "void HAL_UART_Init(void);")

    insert_code_chunks_batch(db_path, [defn], [_fake_embedding()])
    insert_code_chunks_batch(db_path, [proto], [_fake_embedding()])

    sym = get_symbol(db_path, "HAL_UART_Init")
    assert sym is not None
    assert sym["type"] == "function"
    assert sym["file_path"] == "hal_uart.c"
    assert "impl" in sym["code_text"]


def test_symbol_upsert_definition_then_prototype_single(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    insert_code_chunk(
        db_path, "HAL_SPI_Init", "hal_spi.c", 10, 15,
        "void HAL_SPI_Init(void) { /* impl */ }", "function", _fake_embedding(), language="c",
    )
    insert_code_chunk(
        db_path, "HAL_SPI_Init", "hal_spi.h", 3, 3,
        "void HAL_SPI_Init(void);", "prototype", _fake_embedding(), language="c",
    )

    sym = get_symbol(db_path, "HAL_SPI_Init")
    assert sym is not None
    assert sym["type"] == "function"
    assert sym["file_path"] == "hal_spi.c"


def test_symbol_upsert_header_only_prototype_returned(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    proto = _make_chunk("VENDOR_Init", "vendor.h", "prototype", "int VENDOR_Init(void);")
    insert_code_chunks_batch(db_path, [proto], [_fake_embedding()])

    sym = get_symbol(db_path, "VENDOR_Init")
    assert sym is not None
    assert sym["type"] == "prototype"
    assert sym["file_path"] == "vendor.h"


def test_symbol_upsert_equal_rank_last_wins(tmp_path):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    first = _make_chunk("dup_fn", "a.c", "function", "void dup_fn() { /* first */ }")
    second = _make_chunk("dup_fn", "b.c", "function", "void dup_fn() { /* second */ }")
    insert_code_chunks_batch(db_path, [first], [_fake_embedding()])
    insert_code_chunks_batch(db_path, [second], [_fake_embedding()])

    sym = get_symbol(db_path, "dup_fn")
    assert sym is not None
    assert sym["file_path"] == "b.c"
    assert "second" in sym["code_text"]


@pytest.mark.parametrize("subchunk_type", ["text", "function"])
def test_symbol_upsert_subchunk_does_not_displace_real_symbol_h5(tmp_path, subchunk_type):
    db_path = tmp_path / "code.db"
    init_code_db(db_path)
    real = _make_chunk("func#0", "real.c", "function", "int func_real() { return 1; }")
    sub = _make_chunk("func#0", "big.c", subchunk_type, "// sub-chunk part 0", chunk_index=0)

    insert_code_chunks_batch(db_path, [real], [_fake_embedding()])
    insert_code_chunks_batch(db_path, [sub], [_fake_embedding()])

    sym = get_symbol(db_path, "func#0")
    assert sym is not None
    assert sym["file_path"] == "real.c"
    assert sym["type"] == "function"
    assert "func_real" in sym["code_text"]


def test_search_code_overfetches_and_filters_text_chunks(tmp_path):
    """search_code must still return top_k non-text results when text chunks are closer."""
    db_path = tmp_path / "code.db"
    init_code_db(db_path)

    query_emb = [1.0] + [0.0] * (EMBEDDING_DIM - 1)
    close_emb = [0.99] + [0.01] + [0.0] * (EMBEDDING_DIM - 2)
    sym_emb_1 = [0.95] + [0.05] + [0.0] * (EMBEDDING_DIM - 2)
    sym_emb_2 = [0.90] + [0.10] + [0.0] * (EMBEDDING_DIM - 2)
    sym_emb_3 = [0.85] + [0.15] + [0.0] * (EMBEDDING_DIM - 2)

    chunks = [
        _make_chunk("readme_0", "notes.txt", "text", "uart init prose 0"),
        _make_chunk("readme_1", "notes.txt", "text", "uart init prose 1"),
        _make_chunk("readme_2", "notes.txt", "text", "uart init prose 2"),
        _make_chunk("uart_init_a", "uart.c", "function", "void uart_init_a() {}"),
        _make_chunk("uart_init_b", "uart.c", "function", "void uart_init_b() {}"),
        _make_chunk("uart_init_c", "uart.c", "function", "void uart_init_c() {}"),
    ]
    embeddings = [close_emb, close_emb, close_emb, sym_emb_1, sym_emb_2, sym_emb_3]
    insert_code_chunks_batch(db_path, chunks, embeddings)

    # Vector-only search: top_k=2 -> 3 text chunks would have filled k=2 without over-fetch
    vec_results = search_code(db_path, query_emb, top_k=2)
    assert len(vec_results) == 2
    assert all(r["type"] != "text" for r in vec_results)
    assert [r["symbol_name"] for r in vec_results] == ["uart_init_a", "uart_init_b"]

    # Hybrid search: top_k=2
    hybrid_results = search_code(db_path, query_emb, top_k=2, query_text="uart init")
    assert len(hybrid_results) == 2
    assert all(r["type"] != "text" for r in hybrid_results)
