"""Unit tests for Live QRAG two-speed indexing (Fast Pass FTS5 + DeepParser)."""

from __future__ import annotations

import hashlib
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from qrag import live_indexer
from qrag.doc_parser import DocPage, DocSection
from qrag.embedder import EMBEDDING_DIM
from qrag.live_indexer import (
    PARSER_TIER_DEEP,
    PARSER_TIER_FAST,
    DeepParseResult,
    DeepParser,
    QragPdfDeepParser,
    index_pdf_two_speed,
    run_deep_pass,
    run_fast_pass,
    search_micro_db_fts,
)
from qrag.live_storage import LiveRegistry, ensure_micro_db_migrations, open_live_db


def _write_pdf(path: Path, data: bytes = b"%PDF-1.4 sample live pdf\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _fake_embed(texts: list[str] | tuple[str, ...]) -> list[list[float]]:
    vectors: list[list[float]] = []
    for i, _ in enumerate(texts):
        vec = [0.0] * EMBEDDING_DIM
        vec[i % EMBEDDING_DIM] = 1.0
        vectors.append(vec)
    return vectors


class _FakeDeepParser:
    name = "fake-deep-parser"

    def __init__(
        self,
        sections: list[DocSection],
        pages: list[DocPage] | None = None,
        *,
        on_parse=None,
    ) -> None:
        self._sections = sections
        self._pages = pages or []
        self._on_parse = on_parse

    def parse(self, path: Path) -> DeepParseResult:
        if self._on_parse is not None:
            self._on_parse(path)
        return DeepParseResult(sections=list(self._sections), pages=list(self._pages))


# ---------------------------------------------------------------------------
# Fast Pass (FTS5) tests
# ---------------------------------------------------------------------------


def test_fast_pass_indexes_fts5_and_updates_progress(isolated_qrag, tmp_path):
    data = b"%PDF-1.4 fast pass doc"
    pdf = _write_pdf(tmp_path / "manual.pdf", data)
    expected_sha = _sha(data)
    reg = LiveRegistry()

    pages = [
        (1, "UART0_CTRL register enables asynchronous serial transmission."),
        (2, "   \n  "),  # whitespace-only page skipped from chunks
        (3, "DMA channel 4 transfers packets from SRAM to Ethernet MAC."),
    ]
    progress_events: list[tuple[int, int]] = []

    res = run_fast_pass(
        pdf,
        reg,
        page_extractor=lambda _p: pages,
        batch_size=2,
        on_progress=lambda done, total: progress_events.append((done, total)),
    )

    assert res.sha256 == expected_sha
    assert res.source_path == str(pdf.resolve())
    assert res.page_count == 3
    assert res.pages_done == 3
    assert res.chunk_count == 2
    assert res.build_tier == "fast_ready"
    assert progress_events == [(2, 3), (3, 3)]

    rec = reg.get(expected_sha)
    assert rec is not None
    assert rec.build_tier == "fast_ready"
    assert rec.pages_done == 3
    assert rec.page_count == 3

    # FTS5 searchable with full provenance
    hits = search_micro_db_fts(res.micro_db_path, "UART0_CTRL")
    assert len(hits) == 1
    hit = hits[0]
    assert hit.source_path == str(pdf.resolve())
    assert hit.sha256 == expected_sha
    assert hit.page_num == 1
    assert hit.page_range == "1"
    assert hit.parser_tier == PARSER_TIER_FAST
    assert hit.doc_name == "manual.pdf"


def test_fast_pass_is_idempotent(isolated_qrag, tmp_path):
    pdf = _write_pdf(tmp_path / "idem.pdf", b"%PDF-1.4 idem")
    reg = LiveRegistry()
    pages = [(1, "Alpha register"), (2, "Beta timer")]

    r1 = run_fast_pass(pdf, reg, page_extractor=lambda _p: pages)
    r2 = run_fast_pass(pdf, reg, page_extractor=lambda _p: pages)

    assert r1.chunk_count == 2
    assert r2.chunk_count == 2
    conn = open_live_db(r2.micro_db_path, load_vec=False)
    try:
        cnt = conn.execute("SELECT COUNT(*) FROM doc_sections").fetchone()[0]
        fts_cnt = conn.execute("SELECT COUNT(*) FROM fts_docs").fetchone()[0]
        page_cnt = conn.execute("SELECT COUNT(*) FROM doc_pages").fetchone()[0]
        assert cnt == 2
        assert fts_cnt == 2
        assert page_cnt == 2
    finally:
        conn.close()


def test_fast_pass_failure_sets_failed_tier_and_records_error(isolated_qrag, tmp_path):
    data = b"%PDF-1.4 broken fast"
    pdf = _write_pdf(tmp_path / "broken.pdf", data)
    reg = LiveRegistry()

    def _boom(_p: Path):
        raise RuntimeError("corrupt xref table")

    with pytest.raises(RuntimeError, match="corrupt xref table"):
        run_fast_pass(pdf, reg, page_extractor=_boom)

    rec = reg.get(_sha(data))
    assert rec is not None
    assert rec.build_tier == "failed"

    conn = open_live_db(reg.micro_db_path(rec.sha256), load_vec=False)
    try:
        row = conn.execute(
            "SELECT value FROM build_meta WHERE key = 'last_error'"
        ).fetchone()
        assert row is not None
        assert "corrupt xref table" in row["value"]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# DeepParser protocol & default implementation
# ---------------------------------------------------------------------------


def test_deep_parser_protocol_compliance(monkeypatch, tmp_path):
    default_parser = QragPdfDeepParser()
    assert isinstance(default_parser, DeepParser)
    assert isinstance(_FakeDeepParser([]), DeepParser)

    fake_sec = DocSection(
        source_path=str(tmp_path / "x.pdf"),
        doc_type="pdf",
        chapter=1,
        section=2,
        subsection="",
        title="1.2 Clock Tree",
        content="PLL generates 480 MHz system clock.",
        page_range="10-12",
        feature_tags="PLL",
        doc_name="x.pdf",
    )
    fake_page = DocPage(
        source_path=str(tmp_path / "x.pdf"),
        doc_name="x.pdf",
        page_number=10,
        content="PLL generates 480 MHz system clock.",
    )
    monkeypatch.setattr(
        live_indexer,
        "parse_pdf_with_pages",
        lambda _path: ([fake_sec], [fake_page]),
    )
    result = default_parser.parse(tmp_path / "x.pdf")
    assert isinstance(result, DeepParseResult)
    assert result.sections == [fake_sec]
    assert result.pages == [fake_page]


# ---------------------------------------------------------------------------
# Atomic chunk upgrade & concurrency (no SQLITE_BUSY)
# ---------------------------------------------------------------------------


def test_deep_pass_atomic_upgrade_and_provenance_without_sqlite_busy(isolated_qrag, tmp_path):
    data = b"%PDF-1.4 upgrade test"
    pdf = _write_pdf(tmp_path / "soc.pdf", data)
    expected_sha = _sha(data)
    reg = LiveRegistry()

    fast = run_fast_pass(
        pdf,
        reg,
        page_extractor=lambda _p: [
            (1, "Fast page one mentions SPI_CFG register."),
            (2, "Fast page two mentions I2C_STATUS register."),
        ],
    )
    assert fast.build_tier == "fast_ready"

    observed_tiers_during_parse: list[str] = []
    stop_reader = threading.Event()
    reader_errors: list[Exception] = []
    seen_snapshots: set[tuple[str, ...]] = set()
    read_count = 0

    def _reader_loop():
        nonlocal read_count
        while not stop_reader.is_set():
            try:
                conn = open_live_db(fast.micro_db_path, load_vec=False)
                try:
                    rows = conn.execute(
                        "SELECT parser_tier FROM doc_sections ORDER BY id"
                    ).fetchall()
                    snap = tuple(r["parser_tier"] for r in rows)
                    seen_snapshots.add(snap)
                    read_count += 1
                finally:
                    conn.close()
            except Exception as exc:
                reader_errors.append(exc)
            time.sleep(0.005)

    def _slow_parse(_path: Path):
        rec_now = reg.get(expected_sha)
        assert rec_now is not None
        observed_tiers_during_parse.append(rec_now.build_tier)
        time.sleep(0.05)

    deep_sections = [
        DocSection(
            source_path=str(pdf.resolve()),
            doc_type="pdf",
            chapter=3,
            section=1,
            subsection="",
            title="3.1 SPI Controller",
            content="Detailed SPI_CFG bitfield table and clock divider formula.",
            page_range="12-14",
            feature_tags="SPI",
            doc_name="soc.pdf",
        ),
        DocSection(
            source_path=str(pdf.resolve()),
            doc_type="pdf",
            chapter=4,
            section=2,
            subsection="",
            title="4.2 I2C Interrupts",
            content="I2C_STATUS holds NAK and arbitration lost flags.",
            page_range="20",
            feature_tags="I2C",
            doc_name="soc.pdf",
        ),
    ]
    parser = _FakeDeepParser(deep_sections, on_parse=_slow_parse)

    reader_thread = threading.Thread(target=_reader_loop, daemon=True)
    reader_thread.start()
    try:
        deep = run_deep_pass(pdf, reg, parser=parser, embed_fn=_fake_embed)
    finally:
        stop_reader.set()
        reader_thread.join(timeout=2.0)

    assert not reader_errors, f"Concurrent reader encountered errors: {reader_errors}"
    assert read_count > 0
    # Every snapshot must be purely fast OR purely deep (never empty / mixed / partial).
    for snap in seen_snapshots:
        assert snap in {("fast", "fast"), ("deep", "deep")}

    assert observed_tiers_during_parse == ["deep_indexing"]
    assert deep.build_tier == "ready"
    assert deep.chunk_count == 2
    assert deep.parser_name == "fake-deep-parser"

    rec_after = reg.get(expected_sha)
    assert rec_after is not None
    assert rec_after.build_tier == "ready"

    # Deep provenance & FTS5 searchability
    hits = search_micro_db_fts(deep.micro_db_path, "SPI_CFG")
    assert len(hits) == 1
    assert hits[0].source_path == str(pdf.resolve())
    assert hits[0].sha256 == expected_sha
    assert hits[0].page_num == 12
    assert hits[0].page_range == "12-14"
    assert hits[0].parser_tier == PARSER_TIER_DEEP

    # Fast-pass rows replaced and vector table populated
    conn = open_live_db(deep.micro_db_path, load_vec=True)
    try:
        tiers = {
            r["parser_tier"]
            for r in conn.execute("SELECT parser_tier FROM doc_sections").fetchall()
        }
        assert tiers == {PARSER_TIER_DEEP}
        vec_count = conn.execute("SELECT COUNT(*) FROM vec_docs").fetchone()[0]
        assert vec_count == 2
        meta = {
            r["key"]: r["value"]
            for r in conn.execute("SELECT key, value FROM build_meta").fetchall()
        }
        assert meta["parser_tier"] == PARSER_TIER_DEEP
        assert meta["deep_parser"] == "fake-deep-parser"
        assert meta["chunk_count"] == "2"
    finally:
        conn.close()


def test_deep_pass_failure_preserves_fast_chunks_and_sets_failed(isolated_qrag, tmp_path):
    data = b"%PDF-1.4 fail deep"
    pdf = _write_pdf(tmp_path / "faildeep.pdf", data)
    reg = LiveRegistry()

    fast = run_fast_pass(
        pdf,
        reg,
        page_extractor=lambda _p: [(1, "Fast content remains searchable after deep error.")],
    )

    class _FailingParser:
        name = "boom-parser"

        def parse(self, path: Path) -> DeepParseResult:
            raise RuntimeError("parser crashed")

    with pytest.raises(RuntimeError, match="parser crashed"):
        run_deep_pass(pdf, reg, parser=_FailingParser(), embed_fn=_fake_embed)

    rec = reg.get(_sha(data))
    assert rec is not None
    assert rec.build_tier == "failed"

    hits = search_micro_db_fts(fast.micro_db_path, "searchable")
    assert len(hits) == 1
    assert hits[0].parser_tier == PARSER_TIER_FAST


def test_deep_pass_embedding_count_mismatch_fails_safely(isolated_qrag, tmp_path):
    data = b"%PDF-1.4 mismatch"
    pdf = _write_pdf(tmp_path / "mismatch.pdf", data)
    reg = LiveRegistry()
    run_fast_pass(pdf, reg, page_extractor=lambda _p: [(1, "Keep me.")])

    sec = DocSection(
        source_path=str(pdf.resolve()),
        doc_type="pdf",
        chapter=1,
        section=1,
        subsection="",
        title="Title",
        content="Body",
        page_range="1",
        feature_tags="",
        doc_name="mismatch.pdf",
    )
    with pytest.raises(ValueError, match="returned 0 vectors"):
        run_deep_pass(
            pdf,
            reg,
            parser=_FakeDeepParser([sec]),
            embed_fn=lambda _texts: [],
        )

    rec = reg.get(_sha(data))
    assert rec is not None
    assert rec.build_tier == "failed"
    hits = search_micro_db_fts(reg.micro_db_path(rec.sha256), "Keep")
    assert len(hits) == 1


def test_legacy_micro_db_migration_adds_provenance_columns(tmp_path):
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(
            """
            CREATE TABLE doc_sections (
                id INTEGER PRIMARY KEY,
                source_path TEXT,
                title TEXT,
                content TEXT
            )
            """
        )
        conn.commit()
        ensure_micro_db_migrations(conn)
        cols = {
            r["name"] for r in conn.execute("PRAGMA table_info(doc_sections)").fetchall()
        }
        assert {"sha256", "page_num", "parser_tier"} <= cols
    finally:
        conn.close()


def test_index_pdf_two_speed_convenience(isolated_qrag, tmp_path):
    pdf = _write_pdf(tmp_path / "combo.pdf", b"%PDF-1.4 combo")
    reg = LiveRegistry()
    sec = DocSection(
        source_path=str(pdf.resolve()),
        doc_type="pdf",
        chapter=1,
        section=0,
        subsection="",
        title="Overview",
        content="Combined two-speed indexing flow.",
        page_range="1",
        feature_tags="",
        doc_name="combo.pdf",
    )
    fast, deep = index_pdf_two_speed(
        pdf,
        reg,
        page_extractor=lambda _p: [(1, "Fast overview text.")],
        parser=_FakeDeepParser([sec]),
        embed_fn=_fake_embed,
    )
    assert fast.build_tier == "fast_ready"
    assert deep.build_tier == "ready"
    assert fast.sha256 == deep.sha256


def test_real_pymupdf_two_speed_smoke(isolated_qrag, tmp_path):
    fitz = pytest.importorskip("fitz")
    pdf_path = tmp_path / "real.pdf"
    doc = fitz.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "1.1 Power Management", fontsize=16)
    p1.insert_text((72, 110), "PMU_CTRL controls deep sleep wake sources.", fontsize=11)
    p2 = doc.new_page()
    p2.insert_text((72, 72), "1.2 Watchdog Timer", fontsize=16)
    p2.insert_text((72, 110), "WDT_LOAD sets the countdown reload value.", fontsize=11)
    doc.save(str(pdf_path))
    doc.close()

    reg = LiveRegistry()
    fast = run_fast_pass(pdf_path, reg)
    assert fast.build_tier == "fast_ready"
    assert fast.page_count == 2
    assert len(search_micro_db_fts(fast.micro_db_path, "PMU_CTRL")) == 1

    deep = run_deep_pass(pdf_path, reg, embed_fn=_fake_embed)
    assert deep.build_tier == "ready"
    assert deep.parser_name == "qrag-pymupdf"
    hits = search_micro_db_fts(deep.micro_db_path, "WDT_LOAD")
    assert len(hits) == 1
    assert hits[0].parser_tier == PARSER_TIER_DEEP
    assert hits[0].sha256 == fast.sha256
