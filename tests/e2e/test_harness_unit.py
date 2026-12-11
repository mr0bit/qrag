"""Offline unit tests for the E2E harness (no live agy CLI calls)."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.e2e.agents.base import AgentRunResult, TokenUsage
from tests.e2e.evaluator import (
    VERDICT_AGENT_OR_FORMAT_FAIL,
    VERDICT_FAKE_PASS,
    VERDICT_PASS_OVER_BUDGET,
    VERDICT_REAL_PASS,
    VERDICT_RETRIEVAL_MISS,
    evaluate_case,
    match_field,
)
from tests.e2e.guardrail_hook import evaluate_tool_call, parse_guardrail_log
from tests.e2e.mcp_spy import McpCallRecord, McpTraceSummary, parse_mcp_trace
from tests.e2e.reporter import (
    REPO_ROOT,
    REPORTS_ROOT,
    CaseReportBundle,
    RunMetadata,
    build_summary_dict,
    scrub_sandbox_paths,
    write_comparison_report,
    write_version_report,
)
from tests.e2e.sandbox import CanaryReport, DevCanary, FileFingerprint


def _sample_case() -> dict:
    return {
        "id": "case_unit_01",
        "title": "Unit test case",
        "input_files": ["pdfs/kestrel_x9_trm_registers.pdf"],
        "prompt": "Look up KESTREL_PMU_FAULT_STAT.",
        "schema": {
            "type": "object",
            "properties": {"found": {"type": "boolean"}, "addr": {"type": "string"}},
            "required": ["found", "addr"],
        },
        "expected": {
            "found": {"matcher": "exact", "value": True},
            "addr": {"matcher": "hex_equal", "value": "0x7A4001C8"},
        },
        "provenance_tokens": ["KESTREL_PMU_FAULT_STAT", "01C8"],
        "budgets": {"max_mcp_calls": 3, "max_round_trips": 3, "max_wall_ms": 5000},
    }


def _sample_trace(text: str = "KESTREL_PMU_FAULT_STAT at 0x7A40_01C8", calls: int = 1) -> McpTraceSummary:
    recs = [
        McpCallRecord(
            seq=i + 1,
            timestamp_mono=1.0 + i,
            tool_name="search_docs",
            arguments={"query": "KESTREL_PMU_FAULT_STAT"},
            batch_subcalls=0,
            latency_ms=12.5,
            payload_bytes=len(text.encode("utf-8")),
            payload_chars=len(text),
            truncated=False,
            is_error=False,
            is_empty=False,
            response_text=text,
        )
        for i in range(calls)
    ]
    return McpTraceSummary(
        cold_start_ms=45.0,
        tools_list_bytes=1200,
        tools_list_chars=1200,
        total_calls=calls,
        unique_tools=["search_docs"] if calls else [],
        total_payload_bytes=sum(r.payload_bytes for r in recs),
        total_payload_chars=sum(r.payload_chars for r in recs),
        total_server_ms=sum(r.latency_ms for r in recs),
        calls=recs,
    )


def test_typed_matchers():
    assert match_field("hex_equal", "0x7A4001C8", "0x7a40_01c8U")
    assert match_field("hex_equal", "0x38", "38h")
    assert not match_field("hex_equal", "0x38", "0x39")
    assert match_field("numeric_tolerance", 1.0472, 1.0470, tolerance=0.0005)
    assert not match_field("numeric_tolerance", 1.0472, 1.0500, tolerance=0.0005)
    assert match_field("table_row_set", [{"a": 1}, {"a": 2}], [{"a": 2}, {"a": 1}])
    assert match_field("not_found_refusal", False, False)
    assert not match_field("not_found_refusal", False, True)


def test_evaluator_all_five_verdicts():
    case = _sample_case()
    ok_out = {"found": True, "addr": "0x7A40_01C8"}

    # 1. REAL_PASS
    ev_real = evaluate_case(
        case,
        AgentRunResult(status="SUCCESS", structured_output=ok_out, raw_response="", wall_ms=1000, round_trips=2, retries=0),
        _sample_trace(),
    )
    assert ev_real.verdict == VERDICT_REAL_PASS

    # 2. PASS_OVER_BUDGET
    ev_budget = evaluate_case(
        case,
        AgentRunResult(status="SUCCESS", structured_output=ok_out, raw_response="", wall_ms=9000, round_trips=2, retries=0),
        _sample_trace(),
    )
    assert ev_budget.verdict == VERDICT_PASS_OVER_BUDGET

    # 3. FAKE_PASS (missing provenance)
    ev_fake_prov = evaluate_case(
        case,
        AgentRunResult(status="SUCCESS", structured_output=ok_out, raw_response="", wall_ms=1000, round_trips=2, retries=0),
        _sample_trace(text="unrelated document text"),
    )
    assert ev_fake_prov.verdict == VERDICT_FAKE_PASS

    # 3b. FAKE_PASS (non-SUT tool call)
    ev_fake_tool = evaluate_case(
        case,
        AgentRunResult(
            status="SUCCESS",
            structured_output=ok_out,
            raw_response="",
            wall_ms=1000,
            round_trips=2,
            retries=0,
            non_sut_tool_calls=["read_file"],
        ),
        _sample_trace(),
    )
    assert ev_fake_tool.verdict == VERDICT_FAKE_PASS

    # 4. RETRIEVAL_MISS (even if a tool was attempted, a failed match is RETRIEVAL_MISS, not FAKE_PASS)
    ev_miss = evaluate_case(
        case,
        AgentRunResult(
            status="SUCCESS",
            structured_output={"found": True, "addr": "0xDEADBEEF"},
            raw_response="",
            wall_ms=1000,
            round_trips=2,
            retries=0,
            non_sut_tool_calls=["read_file"],
        ),
        _sample_trace(),
    )
    assert ev_miss.verdict == VERDICT_RETRIEVAL_MISS

    # 5. AGENT_OR_FORMAT_FAIL
    ev_fmt = evaluate_case(
        case,
        AgentRunResult(status="ERROR", structured_output=None, raw_response="", wall_ms=1000, round_trips=0, retries=0),
        _sample_trace(),
    )
    assert ev_fmt.verdict == VERDICT_AGENT_OR_FORMAT_FAIL


def test_mcp_spy_stdio_proxy_and_trace_parser(tmp_path):
    mock_server = tmp_path / "mock_mcp.py"
    mock_server.write_text(
        "import json, sys\n"
        "for line in sys.stdin:\n"
        "    req = json.loads(line)\n"
        "    m = req.get('method')\n"
        "    if m == 'initialize':\n"
        "        res = {'protocolVersion': '2024-11-05', 'capabilities': {}}\n"
        "    elif m == 'tools/list':\n"
        "        res = {'tools': [{'name': 'batch_query'}]}\n"
        "    else:\n"
        "        res = {'content': [{'type': 'text', 'text': json.dumps({'results': [{'ok': True}], 'truncated': False})}]}\n"
        "    sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': req['id'], 'result': res}) + '\\n')\n"
        "    sys.stdout.flush()\n",
        encoding="utf-8",
    )
    trace_path = tmp_path / "unit.mcp.jsonl"
    reqs = "\n".join([
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}),
        json.dumps({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "batch_query", "arguments": {"queries": [{"tool": "search_docs", "query": "a"}, {"tool": "search_code", "query": "b"}]}},
        }),
    ]) + "\n"

    proc = subprocess.run(
        [sys.executable, "-m", "tests.e2e.mcp_spy", "--target", sys.executable, "--target-arg", str(mock_server), "--log", str(trace_path)],
        input=reqs,
        capture_output=True,
        text=True,
        check=True,
    )
    assert len(proc.stdout.strip().splitlines()) == 3

    summary = parse_mcp_trace(trace_path)
    assert summary.cold_start_ms is not None
    assert summary.tools_list_bytes > 0
    assert summary.total_calls == 1
    assert summary.total_batch_subcalls == 2
    assert summary.unique_tools == ["batch_query"]
    assert summary.error_count == 0
    assert summary.truncated_count == 0


def test_reporter_path_scrubbing_and_determinism(tmp_path):
    raw = r"C:\Users\islam\AppData\Local\Temp\qrag-e2e\057b49a5-deadbeef\qrag_home\db"
    assert scrub_sandbox_paths(raw) == r"<SANDBOX>\qrag_home\db"

    # JSON-escaped double-backslash temp and repo paths
    escaped_sandbox = r'{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\2976a0c0-8b0a7f25\\stage_docs\\main\\doc.pdf"}'
    scrubbed_sb = scrub_sandbox_paths(escaped_sandbox)
    assert "qrag-e2e" not in scrubbed_sb
    assert "acp-temp" not in scrubbed_sb
    assert "<SANDBOX>" in scrubbed_sb

    escaped_repo = json.dumps({"file_path": str(REPO_ROOT / "tests" / "e2e" / "inputs" / "code" / "kestrel_soc_x9_regs.h")})
    scrubbed_repo = scrub_sandbox_paths(escaped_repo)
    assert str(REPO_ROOT).replace("\\", "\\\\") not in scrubbed_repo
    assert "<REPO>" in scrubbed_repo

    case = _sample_case()
    trace = _sample_trace(text=f"Found in {raw} and {escaped_repo}")
    agent_res = AgentRunResult(
        status="SUCCESS",
        structured_output={"found": True, "addr": "0x7A4001C8"},
        raw_response="",
        wall_ms=1234.5,
        round_trips=2,
        retries=0,
        tokens=TokenUsage(input_tokens=100, output_tokens=20, total_tokens=120),
        isolation_mode="Shadow Home",
    )
    ev = evaluate_case(case, agent_res, trace)
    bundle = CaseReportBundle(
        case_spec=case,
        case_yaml_rel="tests/e2e/cases/02_registers_bitfields.yaml",
        agent_res=agent_res,
        trace=trace,
        evaluation=ev,
    )
    canary = CanaryReport(ok=True, before=[], after=[])
    meta = RunMetadata(
        label="unit-v1",
        ref="main",
        commit_sha="057b49a549e0b64ff3554ecab92a474f69c4e0b3",
        qrag_version="0.2.0",
        model="gemini-4-hydrogen-medium",
        effort="medium",
        inputs_sha256="abc123",
        input_file_hashes={"pdfs/kestrel_x9_trm_registers.pdf": "def456"},
        isolation_mode="Shadow Home",
        canary=canary,
    )
    # Write under REPORTS_ROOT / "_unit_tmp" so relative links to repo inputs/cases resolve on disk
    tmp_reports = REPORTS_ROOT / "_unit_tmp"
    try:
        vdir = write_version_report([bundle], meta, reports_root=tmp_reports, update_latest=True)
        assert (vdir / "SUMMARY.md").is_file()
        assert (vdir / "summary.json").is_file()
        case_md_ver = vdir / "cases" / "case_unit_01.md"
        case_md_latest = tmp_reports / "latest" / "cases" / "case_unit_01.md"
        assert case_md_ver.is_file()
        assert case_md_latest.is_file()
        assert "057b49a5-deadbeef" not in case_md_ver.read_text(encoding="utf-8")

        # Verify every Markdown file link in both versioned and latest reports resolves on disk
        link_re = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
        for md_path in (case_md_ver, case_md_latest, vdir / "SUMMARY.md", tmp_reports / "latest" / "SUMMARY.md"):
            for target in link_re.findall(md_path.read_text(encoding="utf-8")):
                resolved = (md_path.parent / target).resolve()
                assert resolved.exists(), f"Broken link {target} in {md_path} -> {resolved}"

        s = build_summary_dict([bundle], meta)
        comp = write_comparison_report(s, s, "unit_a_vs_b", reports_root=tmp_reports)
        assert comp.is_file()
    finally:
        import shutil
        shutil.rmtree(tmp_reports, ignore_errors=True)


def test_dev_canary_detects_mutation_and_absent_files(tmp_path):
    existing = tmp_path / "cfg.json"
    missing = tmp_path / "missing.json"
    existing.write_text('{"a": 1}', encoding="utf-8")

    canary = DevCanary(paths=(existing, missing))
    before = canary.snapshot_before()
    assert before[0].exists is True
    assert before[1].exists is False
    assert canary.verify_after().ok is True

    existing.write_text('{"a": 2}', encoding="utf-8")
    rep = canary.verify_after()
    assert rep.ok is False
    assert len(rep.violations) == 1


def test_generate_fixtures_determinism():
    pytest.importorskip("fitz")
    pytest.importorskip("yaml")
    from tests.e2e.inputs.generate_fixtures import MANIFEST_PATH, generate_all

    m1 = generate_all()
    m2 = generate_all()
    assert m1["inputs_sha256"] == m2["inputs_sha256"]
    assert MANIFEST_PATH.is_file()


def test_guardrail_hook_blocks_escape_and_allows_workspace(tmp_path):
    run_root = tmp_path / "run-123"
    ws = run_root / "agent-workspace"
    ws.mkdir(parents=True)
    log_path = run_root / "traces" / "case_guard.guardrail.jsonl"

    # Allowed: SKILL.md inside agent-workspace and qrag MCP tool
    ok_read = evaluate_tool_call(
        {"tool_name": "read_file", "tool_input": {"path": ".agents/skills/qrag/SKILL.md"}},
        workspace=ws,
        run_root=run_root,
    )
    assert ok_read["decision"] == "allow"

    ok_mcp = evaluate_tool_call(
        {"tool_name": "mcp_qrag_search_docs", "tool_input": {"query": "KESTREL"}},
        workspace=ws,
        run_root=run_root,
    )
    assert ok_mcp["decision"] == "allow"

    # Allowed: Antigravity camelCase protojson toolCall for call_mcp_tool(ServerName="qrag") & MCP schema JSON
    ok_call_mcp = evaluate_tool_call(
        {"toolCall": {"name": "call_mcp_tool", "args": {"ServerName": "qrag", "ToolName": "search_docs", "Arguments": {"query": "KESTREL"}}}},
        workspace=ws,
        run_root=run_root,
    )
    assert ok_call_mcp["decision"] == "allow"

    ok_schema_read = evaluate_tool_call(
        {"toolCall": {"name": "read_file", "args": {"Path": str(run_root / "agy_home" / ".gemini" / "antigravity-cli" / "mcp" / "qrag" / "search_docs.json")}}},
        workspace=ws,
        run_root=run_root,
    )
    assert ok_schema_read["decision"] == "allow"

    ok_spill_read = evaluate_tool_call(
        {"toolCall": {"name": "read_file", "args": {"Path": str(run_root / "agy_home" / ".gemini" / "antigravity-cli" / "brain" / "conv-1" / ".system_generated" / "steps" / "8" / "output.txt")}}},
        workspace=ws,
        run_root=run_root,
    )
    assert ok_spill_read["decision"] == "allow"

    # Denied: call_mcp_tool to any other ServerName (e.g. shadcn)
    bad_call_mcp = evaluate_tool_call(
        {"toolCall": {"name": "call_mcp_tool", "args": {"ServerName": "shadcn", "ToolName": "list_items"}}},
        workspace=ws,
        run_root=run_root,
    )
    assert bad_call_mcp["decision"] == "deny"

    # Blocked: dev repo, host .qrag, sandbox qrag_home, relative .. traversal, raw fixture PDF, run_command
    for payload in (
        {"tool_name": "read_file", "tool_input": {"path": r"C:\Users\islam\.qrag\config.json"}},
        {"tool_name": "read_file", "tool_input": {"path": r"D:\p\secret\file.txt"}},
        {"tool_name": "read_file", "tool_input": {"path": r"C:\Users\islam\orca\workspaces\qrag\e2e-harness\tests\e2e\inputs\pdfs\kestrel_x9_trm_registers.pdf"}},
        {"tool_name": "read_file", "tool_input": {"path": str(run_root / "qrag_home" / ".qrag" / "kestrel-main" / "code.db")}},
        {"tool_name": "read_file", "tool_input": {"path": "../qrag_home/.qrag/config.json"}},
        {"tool_name": "run_command", "tool_input": {"CommandLine": "dir"}},
    ):
        res = evaluate_tool_call(payload, workspace=ws, run_root=run_root)
        assert res["decision"] == "deny"
        assert "Path guardrail violation" in res["reason"]

    # Verify CLI hook invocation logs to *.guardrail.jsonl and parse_guardrail_log reads it
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "tests.e2e.guardrail_hook",
            "--workspace",
            str(ws),
            "--run-root",
            str(run_root),
            "--log",
            str(log_path),
        ],
        input=json.dumps({"tool_name": "read_file", "tool_input": {"path": r"C:\Users\islam\.qrag\config.json"}}),
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(proc.stdout.strip())
    assert out["decision"] == "deny"
    audit = parse_guardrail_log(log_path)
    assert audit.total_checks == 1
    assert len(audit.violations) == 1
