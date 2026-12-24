"""Unit tests for registers.py, table-preserving doc_parser.py, and qrag.api."""
from types import SimpleNamespace

import pytest

from qrag import api
from qrag.config import save_global
from qrag.database import init_code_db, init_docs_db, insert_code_chunks_batch, insert_doc_pages_batch, insert_doc_sections_batch
from qrag.doc_parser import DocPage, DocSection, _split_section, parse_html, parse_pdf_with_pages
from qrag.embedder import EMBEDDING_DIM
from qrag.registers import (
    decode_register_value,
    extract_registers_from_chunks,
    normalize_text_for_fts,
    parse_int_literal,
    split_address_candidates,
)


def test_parse_int_literal_variants():
    assert parse_int_literal("0x4300_0030U") == 0x43000030
    assert parse_int_literal("(0x00000030UL)") == 0x30
    assert parse_int_literal("30h") == 0x30
    assert parse_int_literal("16U") == 16
    assert parse_int_literal("not_a_number") is None


def test_split_address_candidates():
    cands = split_address_candidates(0x43000030)
    assert ("0x43000000", "0x30") in cands


def test_normalize_text_for_fts():
    norm = normalize_text_for_fts("Base: 0x4300_0000 Offset: 30h")
    assert "0x43000000" in norm
    assert "0x30" in norm


def _chunk(symbol_name, file_path, line_start, line_end, code_text, chunk_type, language="c"):
    return SimpleNamespace(
        symbol_name=symbol_name,
        file_path=file_path,
        line_start=line_start,
        line_end=line_end,
        code_text=code_text,
        chunk_type=chunk_type,
        language=language,
    )


def test_extract_registers_from_c_macros_and_structs():
    chunks = [
        _chunk("ECC_BASE_ADDR", "ecc.h", 1, 1, "#define ECC_BASE_ADDR 0x40000000U", "macro", "c"),
        _chunk("ECC_CTRL_REG", "ecc.h", 2, 2, "#define ECC_CTRL_REG (ECC_BASE_ADDR + 0x04U)", "macro", "c"),
        _chunk("ECC_CTRL_EN_MASK", "ecc.h", 3, 3, "#define ECC_CTRL_EN_MASK (0x00000001U)", "macro", "c"),
        _chunk(
            "ECC_Regs",
            "ecc.h",
            10,
            15,
            "typedef struct {\n  volatile uint32_t ctrl;\n  volatile uint32_t reserved[2];\n  volatile uint32_t status;\n} ECC_Regs;",
            "struct",
            "c",
        ),
    ]
    entries = extract_registers_from_chunks(chunks)
    by_name = {e.register_name: e for e in entries}

    assert by_name["ECC_CTRL_REG"].base_address == "0x40000000"
    assert by_name["ECC_CTRL_REG"].offset == "0x4"
    assert by_name["ECC_CTRL_REG"].full_address == "0x40000004"
    assert by_name["ECC_Regs.ctrl"].offset == "0x0"
    assert by_name["ECC_Regs.status"].offset == "0xc"


def test_decode_register_value_handles_masks_and_bit_ranges():
    fields = decode_register_value(
        0x0086013B,
        [
            {"name": "HFOSC0_CLK", "mask": "0x00000007", "shift": "0"},
            {"name": "PRIMARY_BOOT", "bits": "[6:3]"},
            {"name": "MAIN_BOOTMODE", "bits": "[23:16]"},
        ],
    )
    by_name = {f["name"]: f for f in fields}
    assert by_name["HFOSC0_CLK"]["raw_value"] == 3
    assert by_name["PRIMARY_BOOT"]["raw_value"] == 7
    assert by_name["MAIN_BOOTMODE"]["hex_value"] == "0x86"


def test_split_section_preserves_markdown_table_headers():
    header = "| Bits | Field | Description |\n| --- | --- | --- |"
    rows = [f"| [{i}] | FIELD_{i} | " + ("word " * 25) + "|" for i in range(30)]
    sec = DocSection(
        source_path="trm.pdf",
        doc_type="pdf",
        chapter=5,
        section=4,
        subsection="",
        title="Table 5-4",
        content=header + "\n" + "\n".join(rows),
        page_range="120",
        feature_tags="BOOT",
    )
    parts = _split_section(sec)
    assert len(parts) >= 2
    for part in parts:
        assert part.content.startswith("| Bits | Field | Description |")


def test_parse_html_extracts_tables_as_markdown(tmp_path):
    pytest.importorskip("bs4")
    html_file = tmp_path / "reg.html"
    html_file.write_text(
        """
        <html><body>
        <h1>1 Boot</h1>
        <table>
          <tr><th>Bits</th><th>Field</th><th>Reset</th></tr>
          <tr><td>2:0</td><td>HFOSC0_CLK</td><td>0x3</td></tr>
          <tr><td>6:3</td><td>PRIMARY_BOOT</td><td>0x7</td></tr>
        </table>
        </body></html>
        """,
        encoding="utf-8",
    )
    sections = parse_html(html_file)
    assert len(sections) == 1
    assert "| Bits | Field | Reset |" in sections[0].content
    assert "| 6:3 | PRIMARY_BOOT | 0x7 |" in sections[0].content


def test_parse_pdf_with_pages_preserves_tables_and_pages(tmp_path):
    fitz = pytest.importorskip("fitz")
    pdf_path = tmp_path / "trm.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 60), "5.1 WKUP_DEVSTAT Register", fontsize=16)
    page.insert_text((72, 90), "Base: 0x4300_0000  Offset: 30h", fontsize=10)
    # Draw a 2x2 grid table
    shape = page.new_shape()
    shape.draw_rect(fitz.Rect(72, 110, 420, 170))
    shape.draw_line((72, 140), (420, 140))
    shape.draw_line((200, 110), (200, 170))
    shape.finish(color=(0, 0, 0))
    shape.commit()
    page.insert_text((80, 130), "Bits", fontsize=11)
    page.insert_text((210, 130), "Field", fontsize=11)
    page.insert_text((80, 160), "6:3", fontsize=10)
    page.insert_text((210, 160), "PRIMARY_BOOT", fontsize=10)
    doc.save(str(pdf_path))
    doc.close()

    sections, pages = parse_pdf_with_pages(pdf_path)
    assert len(pages) == 1
    assert pages[0].page_number == 1
    assert "PRIMARY_BOOT" in pages[0].content
    assert any("PRIMARY_BOOT" in s.content for s in sections)


def test_qrag_api_non_semantic_calls_do_not_load_embedder(isolated_qrag, monkeypatch):
    import qrag.embedder as embedder

    def _boom(*_a, **_kw):
        raise AssertionError("embed_one should not be called for register/page/symbol lookup")

    monkeypatch.setattr(embedder, "embed_one", _boom)
    monkeypatch.setattr(api, "CACHE_DIR", isolated_qrag)

    vdir = isolated_qrag / "sdk"
    code_db = vdir / "code.db"
    docs_db = vdir / "docs.db"
    init_code_db(code_db)
    init_docs_db(docs_db)
    emb = [0.1] * EMBEDDING_DIM
    insert_code_chunks_batch(
        code_db,
        [_chunk("MY_BASE", "regs.h", 1, 1, "#define MY_BASE 0x43000000U", "macro", "c")],
        [emb],
    )
    insert_doc_sections_batch(
        docs_db,
        [DocSection("trm.pdf", "pdf", 1, 1, "", "DEVSTAT", "Offset 30h", "10", "BOOT", doc_name="trm.pdf")],
        [emb],
    )
    insert_doc_pages_batch(docs_db, [DocPage("trm.pdf", "trm.pdf", 10, "Full page 10 table")])
    save_global({"active_versions": ["sdk"]})

    reg = api.lookup_register("0x43000030")
    assert reg["base_offset_candidates"][0] == {"base_address": "0x43000000", "offset": "0x30"}
    ctx = api.get_page_context("trm.pdf", 10)
    assert ctx is not None and ctx["pages"][0]["content"] == "Full page 10 table"
    sym = api.get_symbol("MY_BASE")
    assert sym is not None and "0x43000000U" in sym["code"]


@pytest.mark.integration
def test_e2e_build_and_decode_register_in_under_3_calls(isolated_qrag, tmp_path, monkeypatch):
    """End-to-end: build C header + TRM PDF, then decode 0x43000030=0x0086013B in 1 MCP call."""
    fitz = pytest.importorskip("fitz")
    pytest.importorskip("tree_sitter_language_pack")
    import json
    from click.testing import CliRunner
    import qrag.mcp_server as mcp_server
    from qrag.cli import cli

    monkeypatch.setattr(mcp_server, "CACHE_DIR", isolated_qrag)
    monkeypatch.setattr(mcp_server, "_session_dbs", None)
    monkeypatch.setattr(mcp_server, "_session_scoped", False)

    src_dir = tmp_path / "sdk"
    src_dir.mkdir()
    (src_dir / "cslr_wkup_ctrl_mmr.h").write_text(
        "#define CSL_WKUP_CTRL_MMR0_CFG0_BASE (0x43000000UL)\n"
        "#define CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT (0x00000030U)\n"
        "#define CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_HFOSC0_CLK_MASK (0x00000007U)\n"
        "#define CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_HFOSC0_CLK_SHIFT (0x00000000U)\n"
        "#define CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_PRIMARY_BOOTMODE_MASK (0x00000078U)\n"
        "#define CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_PRIMARY_BOOTMODE_SHIFT (3U)\n"
        "#define CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_MAIN_BOOTMODE_MASK (0x00FF0000U)\n"
        "#define CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_MAIN_BOOTMODE_SHIFT (16U)\n",
        encoding="utf-8",
    )

    pdf_path = src_dir / "j721s2_trm.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 60), "5.1 WKUP_CTRL_MMR_CFG0_DEVSTAT", fontsize=16)
    page.insert_text((72, 90), "Base: 0x4300_0000 Offset: 30h", fontsize=10)
    page.insert_text((72, 115), "HFOSC0_CLK=25MHz PRIMARY_BOOTMODE=UART MAIN_BOOTMODE", fontsize=10)
    doc.save(str(pdf_path))
    doc.close()

    runner = CliRunner()
    res = runner.invoke(cli, ["build", "-i", str(src_dir), "-o", "j721s2", "--yes"])
    assert res.exit_code == 0, res.output

    # 1 MCP call: lookup_register with address + raw value
    resp = mcp_server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "lookup_register",
                "arguments": {"address": "0x43000030", "value": "0x0086013B"},
            },
        }
    )
    payload = json.loads(resp["result"]["content"][0]["text"])
    decoded = {f["name"]: f for f in payload["decoded_value"]["fields"]}
    assert decoded["CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_HFOSC0_CLK"]["raw_value"] == 3
    assert decoded["CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_PRIMARY_BOOTMODE"]["raw_value"] == 7
    assert decoded["CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_MAIN_BOOTMODE"]["hex_value"] == "0x86"
    assert payload["doc_hits"][0]["doc_name"] == "j721s2_trm.pdf"

    # Also verify CLI --json register & page subcommands
    cli_reg = runner.invoke(cli, ["search", "register", "--address", "0x43000030", "--value", "0x0086013B", "--json"])
    assert cli_reg.exit_code == 0, cli_reg.output
    assert "0x86" in cli_reg.output

    cli_page = runner.invoke(cli, ["search", "page", "j721s2_trm.pdf", "1", "--json"])
    assert cli_page.exit_code == 0, cli_page.output
    assert "PRIMARY_BOOTMODE=UART" in cli_page.output
