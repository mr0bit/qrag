"""Unit tests for mcp_server.py session-scoped database selection (AD-17)."""
import json

import pytest

import qrag.mcp_server as mcp_server
from qrag.config import save_global


@pytest.fixture
def scoped_env(isolated_qrag, monkeypatch):
    """Point mcp_server at the isolated cache dir and reset session state."""
    monkeypatch.setattr(mcp_server, "CACHE_DIR", isolated_qrag)
    monkeypatch.setattr(mcp_server, "_session_dbs", None)
    monkeypatch.setattr(mcp_server, "_session_scoped", False)
    return isolated_qrag


def _make_version(cache_dir, version, code=True, docs=True):
    d = cache_dir / version
    d.mkdir(parents=True, exist_ok=True)
    if code:
        (d / "code.db").write_bytes(b"x" * 10)
    if docs:
        (d / "docs.db").write_bytes(b"y" * 20)


def _set_global_active(versions):
    save_global({"active_versions": versions})


# ---------------------------------------------------------------------------
# list_databases_impl
# ---------------------------------------------------------------------------


def test_list_databases_reports_global_active_only(scoped_env):
    _make_version(scoped_env, "v1")
    _make_version(scoped_env, "v2", docs=False)
    _make_version(scoped_env, "unrelated")  # downloaded but not globally active
    _set_global_active(["v1", "v2"])

    result = mcp_server.list_databases_impl()

    assert isinstance(result, dict)
    names = {r["version"] for r in result["databases"]}
    assert names == {"v1", "v2"}
    v2 = next(r for r in result["databases"] if r["version"] == "v2")
    assert v2["has_code"] is True
    assert v2["has_docs"] is False


@pytest.mark.parametrize("arguments", [{}, None, []])
def test_tools_call_list_databases_handles_empty_arguments(scoped_env, arguments):
    _make_version(scoped_env, "v1")
    _set_global_active(["v1"])

    response = mcp_server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "list_databases", "arguments": arguments},
        }
    )

    assert "result" in response
    payload = json.loads(response["result"]["content"][0]["text"])
    assert isinstance(payload, dict)
    assert len(payload["databases"]) == 1
    assert payload["databases"][0]["version"] == "v1"


def test_tools_call_rejects_non_object_arguments(scoped_env):
    response = mcp_server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "list_databases", "arguments": ["bad"]},
        }
    )
    assert response["error"]["code"] == -32602


# ---------------------------------------------------------------------------
# set_active_databases_impl
# ---------------------------------------------------------------------------


def test_set_active_databases_narrows_effective_versions(scoped_env):
    _make_version(scoped_env, "v1")
    _make_version(scoped_env, "v2")
    _set_global_active(["v1", "v2"])

    result = mcp_server.set_active_databases_impl(["v1"])

    assert result == {"active_databases": ["v1"]}
    assert mcp_server._effective_versions() == ["v1"]
    assert mcp_server._session_scoped is True


def test_set_active_databases_rejects_empty_list(scoped_env):
    _set_global_active(["v1"])
    with pytest.raises(ValueError):
        mcp_server.set_active_databases_impl([])


def test_set_active_databases_rejects_unknown_version(scoped_env):
    _set_global_active(["v1"])
    with pytest.raises(ValueError):
        mcp_server.set_active_databases_impl(["v1", "does-not-exist"])
    # rejected call must not mutate session state
    assert mcp_server._session_dbs is None


# ---------------------------------------------------------------------------
# reset_active_databases_impl
# ---------------------------------------------------------------------------


def test_reset_active_databases_reverts_to_full_global_set(scoped_env):
    _make_version(scoped_env, "v1")
    _make_version(scoped_env, "v2")
    _set_global_active(["v1", "v2"])
    mcp_server.set_active_databases_impl(["v1"])

    result = mcp_server.reset_active_databases_impl()

    assert result == {"active_databases": ["v1", "v2"]}
    assert mcp_server._effective_versions() == ["v1", "v2"]


# ---------------------------------------------------------------------------
# _scope_meta: excluded_active_dbs + scope_hint
# ---------------------------------------------------------------------------


def test_scope_meta_excludes_narrowed_out_versions(scoped_env):
    _set_global_active(["v1", "v2", "v3"])
    mcp_server.set_active_databases_impl(["v1"])

    meta = mcp_server._scope_meta()

    assert meta["excluded_active_dbs"] == ["v2", "v3"]
    assert "scope_hint" not in meta  # already scoped, no nudge


def test_scope_meta_hints_when_unscoped_and_multiple_dbs(scoped_env):
    _set_global_active(["v1", "v2"])

    meta = mcp_server._scope_meta()

    assert "scope_hint" in meta
    assert "excluded_active_dbs" not in meta


def test_scope_meta_no_hint_for_single_global_db(scoped_env):
    _set_global_active(["v1"])

    meta = mcp_server._scope_meta()

    assert meta == {}


# ---------------------------------------------------------------------------
# handle_request wiring for the new tools
# ---------------------------------------------------------------------------


def test_tools_list_includes_new_scoping_tools(scoped_env):
    response = mcp_server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    names = {t["name"] for t in response["result"]["tools"]}
    assert {
        "list_databases",
        "set_active_databases",
        "reset_active_databases",
        "lookup_register",
        "get_page_context",
        "batch_query",
    } <= names


def test_tools_call_set_active_databases_via_handle_request(scoped_env):
    _make_version(scoped_env, "v1")
    _set_global_active(["v1"])

    response = mcp_server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "set_active_databases", "arguments": {"versions": ["v1"]}},
        }
    )

    payload = json.loads(response["result"]["content"][0]["text"])
    assert payload == {"active_databases": ["v1"]}


def test_tools_call_unknown_version_surfaces_as_jsonrpc_error(scoped_env):
    _set_global_active(["v1"])

    response = mcp_server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "set_active_databases", "arguments": {"versions": ["ghost"]}},
        }
    )

    assert "error" in response
    assert response["error"]["code"] == -32603


# ---------------------------------------------------------------------------
# Hardware register lookup, page context, list_symbols & batch_query
# ---------------------------------------------------------------------------


def _seed_hardware_dbs(cache_dir, version="j721s2"):
    from types import SimpleNamespace

    from qrag.database import (
        init_code_db,
        init_docs_db,
        insert_code_chunks_batch,
        insert_doc_pages_batch,
        insert_doc_sections_batch,
    )
    from qrag.doc_parser import DocPage, DocSection
    from qrag.embedder import EMBEDDING_DIM

    vdir = cache_dir / version
    code_db = vdir / "code.db"
    docs_db = vdir / "docs.db"
    init_code_db(code_db)
    init_docs_db(docs_db)

    emb = [0.1] * EMBEDDING_DIM
    chunks = [
        SimpleNamespace(
            symbol_name="CSL_WKUP_CTRL_MMR0_CFG0_BASE",
            file_path="include/cslr_wkup_ctrl_mmr.h",
            line_start=10,
            line_end=10,
            code_text="#define CSL_WKUP_CTRL_MMR0_CFG0_BASE (0x43000000UL)",
            chunk_type="macro",
            language="c",
        ),
        SimpleNamespace(
            symbol_name="CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT",
            file_path="include/cslr_wkup_ctrl_mmr.h",
            line_start=20,
            line_end=20,
            code_text="#define CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT (0x00000030U)",
            chunk_type="macro",
            language="c",
        ),
        SimpleNamespace(
            symbol_name="CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_HFOSC0_CLK_MASK",
            file_path="include/cslr_wkup_ctrl_mmr.h",
            line_start=21,
            line_end=21,
            code_text="#define CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_HFOSC0_CLK_MASK (0x00000007U)",
            chunk_type="macro",
            language="c",
        ),
        SimpleNamespace(
            symbol_name="CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_HFOSC0_CLK_SHIFT",
            file_path="include/cslr_wkup_ctrl_mmr.h",
            line_start=22,
            line_end=22,
            code_text="#define CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_HFOSC0_CLK_SHIFT (0x00000000U)",
            chunk_type="macro",
            language="c",
        ),
        SimpleNamespace(
            symbol_name="CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_MAIN_BOOTMODE_MASK",
            file_path="include/cslr_wkup_ctrl_mmr.h",
            line_start=25,
            line_end=25,
            code_text="#define CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_MAIN_BOOTMODE_MASK (0x00FF0000U)",
            chunk_type="macro",
            language="c",
        ),
        SimpleNamespace(
            symbol_name="CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_MAIN_BOOTMODE_SHIFT",
            file_path="include/cslr_wkup_ctrl_mmr.h",
            line_start=26,
            line_end=26,
            code_text="#define CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_MAIN_BOOTMODE_SHIFT (16U)",
            chunk_type="macro",
            language="c",
        ),
    ]
    insert_code_chunks_batch(code_db, chunks, [emb] * len(chunks))

    sec = DocSection(
        source_path="docs/j721s2_trm.pdf",
        doc_type="pdf",
        chapter=5,
        section=1,
        subsection="1",
        title="5.1.1 WKUP_CTRL_MMR_CFG0_DEVSTAT Register",
        content="Base: 0x4300_0000 Offset: 30h\n| Bits | Field | Description |\n| --- | --- | --- |\n| 2:0 | HFOSC0_CLK | 3=25 MHz |",
        page_range="120",
        feature_tags="WKUP,DEVSTAT",
        doc_name="j721s2_trm.pdf",
    )
    insert_doc_sections_batch(docs_db, [sec], [emb])
    insert_doc_pages_batch(
        docs_db,
        [
            DocPage("docs/j721s2_trm.pdf", "j721s2_trm.pdf", 119, "Page 119 intro"),
            DocPage("docs/j721s2_trm.pdf", "j721s2_trm.pdf", 120, "Table 5-4 Full DEVSTAT table B0..B15"),
            DocPage("docs/j721s2_trm.pdf", "j721s2_trm.pdf", 121, "Page 121 continuation"),
        ],
    )


def test_lookup_register_decodes_address_and_value_in_one_call(scoped_env):
    _seed_hardware_dbs(scoped_env)
    _set_global_active(["j721s2"])

    response = mcp_server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {
                "name": "lookup_register",
                "arguments": {"address": "0x43000030", "value": "0x0086013B"},
            },
        }
    )

    payload = json.loads(response["result"]["content"][0]["text"])
    assert payload["base_offset_candidates"][0] == {
        "base_address": "0x43000000",
        "offset": "0x30",
    }
    reg_names = {r["register_name"] for r in payload["registers"]}
    assert "CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT" in reg_names
    assert payload["doc_hits"][0]["doc_name"] == "j721s2_trm.pdf"

    decoded = {f["name"]: f for f in payload["decoded_value"]["fields"]}
    assert decoded["CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_HFOSC0_CLK"]["raw_value"] == 3
    assert decoded["CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT_MAIN_BOOTMODE"]["hex_value"] == "0x86"


def test_get_page_context_returns_contiguous_pages_with_padding(scoped_env):
    _seed_hardware_dbs(scoped_env)
    _set_global_active(["j721s2"])

    response = mcp_server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "get_page_context",
                "arguments": {"doc_name": "j721s2_trm.pdf", "page_number": 120, "padding_pages": 1},
            },
        }
    )
    payload = json.loads(response["result"]["content"][0]["text"])
    assert payload["fallback_used"] is False
    assert [p["page_number"] for p in payload["pages"]] == [119, 120, 121]
    assert "Table 5-4 Full DEVSTAT table" in payload["pages"][1]["content"]


def test_list_symbols_returns_all_distinct_symbols(scoped_env):
    _seed_hardware_dbs(scoped_env)
    _set_global_active(["j721s2"])

    res = mcp_server.list_symbols_impl()
    names = {s["name"] for s in res["symbols"]}
    assert "CSL_WKUP_CTRL_MMR0_CFG0_BASE" in names
    assert "CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT" in names
    assert len(res["symbols"]) >= 6


def test_batch_query_executes_multiple_tools_in_one_call(scoped_env):
    _seed_hardware_dbs(scoped_env)
    _set_global_active(["j721s2"])

    response = mcp_server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {
                "name": "batch_query",
                "arguments": {
                    "queries": [
                        {"tool": "lookup_register", "args": {"address": "0x43000030"}},
                        {"tool": "get_page_context", "args": {"doc_name": "j721s2_trm.pdf", "page_number": 120}},
                        {"tool": "get_symbol_definition", "args": {"symbol": "CSL_WKUP_CTRL_MMR_CFG0_DEVSTAT"}},
                    ]
                },
            },
        }
    )
    payload = json.loads(response["result"]["content"][0]["text"])
    assert len(payload["results"]) == 3
    assert payload["results"][0]["tool"] == "lookup_register"
    assert payload["results"][1]["result"]["pages"][0]["page_number"] == 120
    assert "0x00000030U" in payload["results"][2]["result"]["code"]
