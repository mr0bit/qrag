"""Unit tests for database.py — sqlite-vec BLOB round-trip and symbol upsert."""
import sqlite3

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
    insert_doc_pages_batch,
    insert_doc_section,
    list_symbols,
    load_manifest,
    search_code,
    search_docs,
    upsert_manifest_row,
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
