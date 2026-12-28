"""Unit tests for chunker.py — token-split logic.

Skipped automatically when tree-sitter-language-pack is not installed
(i.e. base install without the [build] extras).
"""
from pathlib import Path

import pytest

pytest.importorskip("tree_sitter_language_pack", reason="requires qrag[build] extras")

from qrag.chunker import CodeChunk, ParseInfo, _split_large_chunk, _token_count, chunk_code_file

FIXTURE_C = Path(__file__).parent / "fixtures" / "sample.c"


def _make_chunk(text: str, name: str = "bigfunc") -> CodeChunk:
    return CodeChunk(
        symbol_name=name,
        file_path="test.c",
        line_start=1,
        line_end=text.count("\n") + 1,
        code_text=text,
        chunk_type="function",
        language="c",
    )


def test_token_count_basic():
    assert _token_count("a b c") == 3
    assert _token_count("") == 0


def test_token_count_trims_whitespace():
    assert _token_count("  hello  world  ") == 2


def test_split_single_chunk_when_small():
    chunk = _make_chunk("int foo() { return 0; }")
    result = _split_large_chunk(chunk)
    assert len(result) == 1
    assert result[0].symbol_name == "bigfunc#0"


def test_split_large_chunk_produces_multiple():
    lines = [f"int x{i} = {i}; /* tok tok tok tok tok tok tok tok */" for i in range(70)]
    text = "\n".join(lines)
    chunk = _make_chunk(text)
    assert _token_count(text) > 512, "fixture must exceed MAX_TOKENS"
    parts = _split_large_chunk(chunk)
    assert len(parts) >= 2


def test_split_sub_chunks_named_sequentially():
    lines = ["a b c d e f g h i j k l m n o p q r" for _ in range(60)]
    chunk = _make_chunk("\n".join(lines), name="myfunc")
    parts = _split_large_chunk(chunk)
    for i, p in enumerate(parts):
        assert p.symbol_name == f"myfunc#{i}"


def test_split_overlap_present():
    """Last lines of chunk N must appear in the start of chunk N+1."""
    lines = [f"int var_{i} = {i}; /* fill fill fill fill fill fill fill */" for i in range(70)]
    text = "\n".join(lines)
    chunk = _make_chunk(text)
    parts = _split_large_chunk(chunk)
    assert len(parts) >= 2, "need at least 2 parts to test overlap"
    last_of_first = set(parts[0].code_text.splitlines()[-5:])
    first_of_second = set(parts[1].code_text.splitlines()[:20])
    assert last_of_first & first_of_second, "no overlap found between consecutive sub-chunks"


def test_chunk_code_file_returns_functions():
    chunks, info = chunk_code_file(FIXTURE_C)
    assert isinstance(info, ParseInfo)
    assert info.error_ratio == 0.0
    assert not info.had_error
    names = {c.symbol_name for c in chunks}
    assert "enable_ecc" in names
    assert "sram_init" in names
    assert "disable_ecc" in names


def test_chunk_code_file_returns_macros():
    chunks, _ = chunk_code_file(FIXTURE_C)
    names = {c.symbol_name for c in chunks}
    assert "ECC_BASE_ADDR" in names


def test_chunk_code_file_returns_structs():
    chunks, _ = chunk_code_file(FIXTURE_C)
    struct_chunks = [c for c in chunks if c.chunk_type == "struct"]
    assert len(struct_chunks) >= 1


def test_chunk_code_file_all_types_present():
    chunks, _ = chunk_code_file(FIXTURE_C)
    types = {c.chunk_type for c in chunks}
    assert "function" in types
    assert "macro" in types
    assert "struct" in types


def test_chunk_code_file_line_numbers_are_positive():
    chunks, _ = chunk_code_file(FIXTURE_C)
    for c in chunks:
        assert c.line_start >= 1
        assert c.line_end >= c.line_start


def test_chunk_code_file_code_text_is_str():
    """Regression: GH#23 — tree-sitter-language-pack >=1.0 changed parse(bytes) to
    parse(str), causing 'bytes' object is not an instance of 'str' TypeError.
    All CodeChunk.code_text values must be str, never bytes."""
    chunks, _ = chunk_code_file(FIXTURE_C)
    for c in chunks:
        assert isinstance(c.code_text, str), (
            f"code_text for {c.symbol_name!r} is {type(c.code_text).__name__}, expected str"
        )


# ---------------------------------------------------------------------------
# Issue #81: parse-health metrics, C declaration rule, text fallback
# ---------------------------------------------------------------------------


def test_prototype_only_header(tmp_path):
    hdr = tmp_path / "hal_uart.h"
    hdr.write_text(
        "int HAL_UART_Init(UART_HandleTypeDef*);\n"
        "char *HAL_UART_GetName(void);\n"
        "extern void HAL_UART_Reset(int channel);\n"
    )
    chunks, info = chunk_code_file(hdr)
    assert info.error_ratio == 0.0
    assert not info.had_error
    by_name = {c.symbol_name: c for c in chunks}
    assert {"HAL_UART_Init", "HAL_UART_GetName", "HAL_UART_Reset"} <= set(by_name)
    for name in ("HAL_UART_Init", "HAL_UART_GetName", "HAL_UART_Reset"):
        assert by_name[name].chunk_type == "prototype"


def test_globals_only_c_file(tmp_path):
    src = tmp_path / "globals.c"
    src.write_text(
        "uint32_t g_SystemCoreClock = 16000000;\n"
        "extern int g_flag;\n"
        "static const uint8_t g_lut[4] = {1, 2, 3, 4};\n"
        "int (*g_callback)(int);\n"
    )
    chunks, info = chunk_code_file(src)
    assert info.error_ratio == 0.0
    assert not info.had_error
    by_name = {c.symbol_name: c for c in chunks}
    assert {"g_SystemCoreClock", "g_flag", "g_lut", "g_callback"} <= set(by_name)
    for name in ("g_SystemCoreClock", "g_flag", "g_lut", "g_callback"):
        assert by_name[name].chunk_type == "constant"


def test_multiple_declarators_distinct_chunk_index(tmp_path):
    src = tmp_path / "multi.c"
    src.write_text("int a, b, c;\n")
    chunks, info = chunk_code_file(src)
    assert info.error_ratio == 0.0
    assert not info.had_error
    assert len(chunks) == 3
    assert [c.symbol_name for c in chunks] == ["a", "b", "c"]
    assert [c.chunk_index for c in chunks] == [0, 1, 2]
    assert {c.chunk_type for c in chunks} == {"constant"}
    assert len({(c.line_start, c.line_end) for c in chunks}) == 1


def test_function_locals_excluded(tmp_path):
    src = tmp_path / "locals.c"
    src.write_text(
        "int compute(int param) {\n"
        "    int local_a = 1;\n"
        "    static int local_b = 2;\n"
        "    return param + local_a + local_b;\n"
        "}\n"
    )
    chunks, info = chunk_code_file(src)
    assert info.error_ratio == 0.0
    assert not info.had_error
    names = {c.symbol_name for c in chunks}
    assert names == {"compute"}
    assert "local_a" not in names
    assert "local_b" not in names


def test_extern_c_wrapper_prototypes_found(tmp_path):
    hdr = tmp_path / "api.hpp"
    hdr.write_text(
        'extern "C" {\n'
        "    int c_api_open(void);\n"
        "    extern int c_api_version;\n"
        "}\n"
    )
    chunks, info = chunk_code_file(hdr)
    assert info.error_ratio == 0.0
    assert not info.had_error
    by_name = {c.symbol_name: c for c in chunks}
    assert by_name["c_api_open"].chunk_type == "prototype"
    assert by_name["c_api_version"].chunk_type == "constant"


def test_parse_error_ratio_malformed_vs_clean(tmp_path):
    bad = tmp_path / "bad.c"
    bad.write_text("int foo( { {{{ ;;;")
    bad_chunks, bad_info = chunk_code_file(bad)
    assert bad_info.had_error is True
    assert bad_info.error_ratio > 0.5
    # Malformed zero-chunk files must NOT emit text fallback chunks.
    assert bad_chunks == []

    fn_bad = tmp_path / "fn_bad.c"
    fn_bad.write_text("int foo(void) { int x = ; return ; }\n")
    _, fn_bad_info = chunk_code_file(fn_bad)
    assert fn_bad_info.had_error is True

    clean = tmp_path / "clean.c"
    clean.write_text("int foo(void) { return 0; }\n")
    _, clean_info = chunk_code_file(clean)
    assert clean_info.had_error is False
    assert clean_info.error_ratio == 0.0


def test_umbrella_header_text_fallback(tmp_path):
    hdr = tmp_path / "umbrella.h"
    hdr.write_text(
        '#include "a.h"\n'
        '#include "b.h"\n'
        '#include "c.h"\n'
    )
    chunks, info = chunk_code_file(hdr)
    assert info.error_ratio == 0.0
    assert not info.had_error
    assert len(chunks) == 1
    assert chunks[0].chunk_type == "text"
    assert chunks[0].symbol_name == "umbrella.h:1-3"

    disabled_chunks, disabled_info = chunk_code_file(hdr, text_fallback=False)
    assert disabled_info.error_ratio == 0.0
    assert not disabled_info.had_error
    assert disabled_chunks == []


def test_umbrella_header_text_fallback_splits_large_file(tmp_path):
    hdr = tmp_path / "big_umbrella.h"
    lines = [f'#include "vendor/driver/module_{i}/inc/header_{i}.h" /* tok tok tok tok tok */' for i in range(90)]
    hdr.write_text("\n".join(lines))
    chunks, info = chunk_code_file(hdr)
    assert not info.had_error
    assert len(chunks) >= 2
    assert {c.chunk_type for c in chunks} == {"text"}
    names = [c.symbol_name for c in chunks]
    assert len(names) == len(set(names)), "text fallback symbol names must be unique"
    for c in chunks:
        assert c.symbol_name == f"big_umbrella.h:{c.line_start}-{c.line_end}"


def test_build_cli_no_text_fallback_flag(isolated_qrag, tmp_path, monkeypatch):
    from click.testing import CliRunner
    from qrag import cli as commands
    from qrag import embedder

    source = tmp_path / "src"
    source.mkdir()
    hdr = source / "umbrella.h"
    hdr.write_text('#include "a.h"\n')

    commands.save_global({"active_versions": []})
    monkeypatch.setattr(commands, "_ensure_build_deps", lambda: None)
    monkeypatch.setattr(embedder, "resolve_device", lambda device: "cpu")
    monkeypatch.setattr(commands, "_detect_input_type", lambda directory: ([hdr], []))

    seen_flags: list[bool] = []

    def fake_code_producer(files, workers, q, errors, *, text_fallback=True):
        seen_flags.append(text_fallback)
        for root, rel in files:
            q.put((commands._KIND_CODE, [], 0.0, root, rel, None))

    monkeypatch.setattr(commands, "_run_code_producer", fake_code_producer)

    res_default = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "tf-default", "--yes"],
    )
    assert res_default.exit_code == 0, res_default.output

    res_disabled = CliRunner().invoke(
        commands.cli,
        ["build", "-i", str(source), "-o", "tf-off", "--yes", "--no-text-fallback"],
    )
    assert res_disabled.exit_code == 0, res_disabled.output
    assert seen_flags == [True, False]
