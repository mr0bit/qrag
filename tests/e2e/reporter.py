"""Human-verifiable, Git-diffable, versioned E2E report generator."""
from __future__ import annotations

import json
import math
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tests.e2e.agents.base import AgentRunResult
from tests.e2e.evaluator import (
    VERDICT_AGENT_OR_FORMAT_FAIL,
    VERDICT_FAKE_PASS,
    VERDICT_PASS_OVER_BUDGET,
    VERDICT_REAL_PASS,
    VERDICT_RETRIEVAL_MISS,
    CaseEvaluation,
)
from tests.e2e.mcp_spy import McpTraceSummary
from tests.e2e.sandbox import CanaryReport


REPO_ROOT = Path(__file__).resolve().parents[2]
E2E_ROOT = Path(__file__).resolve().parent
REPORTS_ROOT = E2E_ROOT / "reports"
_TEMP_PATH_RE = re.compile(
    r"(?:[A-Za-z]:)?(?:\\\\|\\|/)[^\s\"']*?qrag-e2e(?:\\\\|\\|/)[A-Za-z0-9_-]+",
    re.IGNORECASE,
)


def _escape_variants(path_str: str) -> list[str]:
    p = Path(path_str)
    variants = {
        str(p),
        p.as_posix(),
        str(p).replace("\\", "\\\\"),
    }
    return sorted(variants, key=len, reverse=True)


def scrub_sandbox_paths(text: str) -> str:
    """Replace ephemeral sandbox, repo, and host home paths with deterministic tokens."""
    out = _TEMP_PATH_RE.sub("<SANDBOX>", text)
    for variant in _escape_variants(str(REPO_ROOT)):
        out = re.sub(re.escape(variant), "<REPO>", out, flags=re.IGNORECASE)
    for variant in _escape_variants(str(Path.home())):
        out = re.sub(re.escape(variant), "<HOST_HOME>", out, flags=re.IGNORECASE)
    return out


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, math.ceil(0.95 * len(s)) - 1))
    return float(s[idx])


def _avg(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


@dataclass
class CaseReportBundle:
    case_spec: dict[str, Any]
    case_yaml_rel: str
    agent_res: AgentRunResult
    trace: McpTraceSummary
    evaluation: CaseEvaluation


@dataclass
class RunMetadata:
    label: str
    ref: str
    commit_sha: str
    qrag_version: str
    model: str
    effort: str
    inputs_sha256: str
    input_file_hashes: dict[str, str]
    isolation_mode: str
    canary: CanaryReport
    no_mcp: bool = False


def _verdict_badge(verdict: str) -> str:
    badges = {
        VERDICT_REAL_PASS: "REAL_PASS",
        VERDICT_PASS_OVER_BUDGET: "PASS_OVER_BUDGET",
        VERDICT_FAKE_PASS: "FAKE_PASS",
        VERDICT_RETRIEVAL_MISS: "RETRIEVAL_MISS",
        VERDICT_AGENT_OR_FORMAT_FAIL: "AGENT_OR_FORMAT_FAIL",
    }
    return f"`{badges.get(verdict, verdict)}`"


def _render_case_md(bundle: CaseReportBundle, meta: RunMetadata, case_md_path: Path) -> str:
    ev = bundle.evaluation
    ar = bundle.agent_res
    tr = bundle.trace
    spec = bundle.case_spec

    def _rel_link(target: Path) -> str:
        return Path(os.path.relpath(target, case_md_path.parent)).as_posix()

    case_yaml_target = REPO_ROOT / bundle.case_yaml_rel
    lines: list[str] = [
        f"# {ev.case_id} — {ev.title}",
        "",
        f"**Verdict:** {_verdict_badge(ev.verdict)}  ",
        f"**Version Label:** `{meta.label}` (`{meta.commit_sha[:12]}`, `qrag {meta.qrag_version}`)  ",
        f"**Model / Effort:** `{meta.model}` / `{meta.effort}`  ",
        "",
        "## Inputs & Provenance Links",
        "",
        f"- Case Spec: [`{bundle.case_yaml_rel}`]({_rel_link(case_yaml_target)})",
    ]
    for rel in spec.get("input_files", []):
        sha = meta.input_file_hashes.get(rel, "unknown")
        input_target = E2E_ROOT / "inputs" / rel
        lines.append(f"- Input: [`inputs/{rel}`]({_rel_link(input_target)}) (`sha256:{sha[:16]}`)")

    lines.extend([
        "",
        "## Prompt",
        "",
        "```text",
        spec.get("prompt", "").strip(),
        "```",
        "",
        "## Expected vs Actual",
        "",
        "| Field | Expected | Actual | Match | Grounded in MCP? |",
        "| --- | --- | --- | --- | --- |",
    ])
    for fc in ev.field_checks:
        exp_s = json.dumps(fc.expected, ensure_ascii=False)
        act_s = json.dumps(fc.actual, ensure_ascii=False)
        m_s = "PASS" if fc.matched else "FAIL"
        g_s = "YES" if fc.grounded_in_mcp else "NO"
        lines.append(f"| `{fc.field_name}` (`{fc.matcher}`) | `{exp_s}` | `{act_s}` | {m_s} | {g_s} |")

    budget_status = "WITHIN BUDGET" if not ev.budget_exceeded else "OVER BUDGET: " + ", ".join(ev.budget_exceeded)
    lines.extend([
        "",
        "## Profiling",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| MCP Calls | {tr.total_calls} |",
        f"| Unique Tools | {', '.join(tr.unique_tools) if tr.unique_tools else 'none'} |",
        f"| Batch Sub-Calls | {tr.total_batch_subcalls} |",
        f"| Round-Trips | {ar.round_trips} |",
        f"| Retries | {ar.retries} |",
        f"| Payload Bytes / Chars | {tr.total_payload_bytes} B / {tr.total_payload_chars} chars |",
        f"| Truncated / Error / Empty | {tr.truncated_count} / {tr.error_count} / {tr.empty_count} |",
        f"| Input Tokens | {ar.tokens.input_tokens} |",
        f"| Output Tokens | {ar.tokens.output_tokens} |",
        f"| Thinking Tokens | {ar.tokens.thinking_tokens} |",
        f"| Cache Read Tokens | {ar.tokens.cache_read_tokens} |",
        f"| Total Tokens | {ar.tokens.total_tokens} |",
        f"| Wall Time (ms) | {ar.wall_ms:.1f} |",
        f"| Server Time (ms) | {tr.total_server_ms:.1f} |",
        f"| Cold Start (ms) | {tr.cold_start_ms if tr.cold_start_ms is not None else 'n/a'} |",
        f"| tools/list Schema (B/chars) | {tr.tools_list_bytes} / {tr.tools_list_chars} |",
        f"| Budget Status | {budget_status} |",
        "",
        "## Normalized MCP Call Trace",
        "",
    ])

    if not tr.calls:
        lines.append("_No MCP calls recorded._")
    else:
        lines.append("| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for c in tr.calls:
            args_s = scrub_sandbox_paths(json.dumps(c.arguments, ensure_ascii=False, sort_keys=True))
            snippet = scrub_sandbox_paths(c.response_text).replace("\n", " ").replace("|", "\\|")
            if len(snippet) > 160:
                snippet = snippet[:157] + "..."
            lines.append(
                f"| {c.seq} | `{c.tool_name}` | `{args_s}` | {c.latency_ms:.1f} | {c.payload_bytes} | {c.truncated} | `{snippet}` |"
            )

    lines.extend([
        "",
        "## Sandbox & Anti-Cheat Audit",
        "",
        f"- Isolation Mode: `{scrub_sandbox_paths(ar.isolation_mode or meta.isolation_mode)}`",
        f"- Non-SUT Tool Calls: `{ar.non_sut_tool_calls}`",
        f"- Denied Attempts: `{[scrub_sandbox_paths(d) for d in ar.denied_attempts]}`",
        f"- Cheat Reasons: `{[scrub_sandbox_paths(r) for r in ev.cheat_reasons]}`",
        f"- Missing Provenance Tokens: `{ev.missing_provenance}`",
        f"- Missing Required Tools: `{ev.missing_required_tools}`",
        f"- Dev Canary Status: `{'PASS' if meta.canary.ok else 'FAIL'}`",
        "",
        "## Path Guardrails Audit",
        "",
        "- **Allowed Paths:** `<SANDBOX>/agent-workspace/**`, `mcp(qrag/*)`",
        "- **Blocked Path Patterns:** `D:/p/**`, `<HOST_HOME>/orca/workspaces/**`, `<REPO>/**`, `<HOST_HOME>/.qrag/**`, `<HOST_HOME>/.gemini/**`, `<HOST_HOME>/.local/**`, `<HOST_HOME>/.orca/**`, `<SANDBOX>/{qrag_home,fixtures,src,venv,traces,agy_home,stage_docs}/**`",
        f"- **Guardrail Checks:** `{ev.guardrail_checks}`",
        f"- **Guardrail Violations:** `{len(ev.guardrail_violations)}` (`{[scrub_sandbox_paths(v) for v in ev.guardrail_violations]}`)",
        "",
    ])
    return "\n".join(lines)


def build_summary_dict(bundles: list[CaseReportBundle], meta: RunMetadata) -> dict[str, Any]:
    """Build deterministic, path-scrubbed summary JSON dict."""
    verdict_counts = {
        VERDICT_REAL_PASS: 0,
        VERDICT_PASS_OVER_BUDGET: 0,
        VERDICT_FAKE_PASS: 0,
        VERDICT_RETRIEVAL_MISS: 0,
        VERDICT_AGENT_OR_FORMAT_FAIL: 0,
    }
    mcp_calls_list: list[float] = []
    round_trips_list: list[float] = []
    payload_bytes_list: list[float] = []
    total_tokens_list: list[float] = []
    wall_ms_list: list[float] = []
    server_ms_list: list[float] = []

    cases_json: list[dict[str, Any]] = []
    for b in sorted(bundles, key=lambda x: x.evaluation.case_id):
        v = b.evaluation.verdict
        verdict_counts[v] = verdict_counts.get(v, 0) + 1
        mcp_calls_list.append(float(b.trace.total_calls))
        round_trips_list.append(float(b.agent_res.round_trips))
        payload_bytes_list.append(float(b.trace.total_payload_bytes))
        total_tokens_list.append(float(b.agent_res.tokens.total_tokens))
        wall_ms_list.append(float(b.agent_res.wall_ms))
        server_ms_list.append(float(b.trace.total_server_ms))

        cases_json.append({
            "case_id": b.evaluation.case_id,
            "title": b.evaluation.title,
            "verdict": v,
            "mcp_calls": b.trace.total_calls,
            "unique_tools": b.trace.unique_tools,
            "batch_subcalls": b.trace.total_batch_subcalls,
            "round_trips": b.agent_res.round_trips,
            "retries": b.agent_res.retries,
            "payload_bytes": b.trace.total_payload_bytes,
            "payload_chars": b.trace.total_payload_chars,
            "tokens": {
                "input_tokens": b.agent_res.tokens.input_tokens,
                "output_tokens": b.agent_res.tokens.output_tokens,
                "thinking_tokens": b.agent_res.tokens.thinking_tokens,
                "cache_read_tokens": b.agent_res.tokens.cache_read_tokens,
                "total_tokens": b.agent_res.tokens.total_tokens,
            },
            "wall_ms": round(b.agent_res.wall_ms, 1),
            "server_ms": round(b.trace.total_server_ms, 1),
            "cheat_reasons": [scrub_sandbox_paths(r) for r in b.evaluation.cheat_reasons],
            "missing_provenance": b.evaluation.missing_provenance,
            "budget_exceeded": b.evaluation.budget_exceeded,
            "guardrail_checks": b.evaluation.guardrail_checks,
            "guardrail_violations": [scrub_sandbox_paths(v) for v in b.evaluation.guardrail_violations],
        })

    return {
        "label": meta.label,
        "ref": meta.ref,
        "commit_sha": meta.commit_sha,
        "qrag_version": meta.qrag_version,
        "model": meta.model,
        "effort": meta.effort,
        "no_mcp": meta.no_mcp,
        "inputs_sha256": meta.inputs_sha256,
        "isolation_mode": scrub_sandbox_paths(meta.isolation_mode),
        "dev_canary_ok": meta.canary.ok,
        "dev_canary_violations": meta.canary.violations,
        "total_cases": len(bundles),
        "verdict_counts": verdict_counts,
        "profiling": {
            "mcp_calls_avg": round(_avg(mcp_calls_list), 2),
            "mcp_calls_p95": round(_p95(mcp_calls_list), 2),
            "round_trips_avg": round(_avg(round_trips_list), 2),
            "round_trips_p95": round(_p95(round_trips_list), 2),
            "payload_bytes_avg": round(_avg(payload_bytes_list), 1),
            "payload_bytes_p95": round(_p95(payload_bytes_list), 1),
            "total_tokens_avg": round(_avg(total_tokens_list), 1),
            "total_tokens_p95": round(_p95(total_tokens_list), 1),
            "wall_ms_avg": round(_avg(wall_ms_list), 1),
            "wall_ms_p95": round(_p95(wall_ms_list), 1),
            "server_ms_avg": round(_avg(server_ms_list), 1),
            "server_ms_p95": round(_p95(server_ms_list), 1),
        },
        "cases": cases_json,
    }


def _render_summary_md(summary: dict[str, Any]) -> str:
    vc = summary["verdict_counts"]
    prof = summary["profiling"]
    lines = [
        f"# qrag E2E Report — {summary['label']}",
        "",
        f"- **Ref / Commit:** `{summary['ref']}` (`{summary['commit_sha']}`)",
        f"- **qrag Version:** `{summary['qrag_version']}`",
        f"- **Model / Effort:** `{summary['model']}` / `{summary['effort']}`",
        f"- **Mode:** `{'no-mcp' if summary['no_mcp'] else 'mcp'}` (`{summary['isolation_mode']}`)",
        f"- **Inputs SHA-256:** `{summary['inputs_sha256']}`",
        f"- **Dev Canary:** `{'PASS' if summary['dev_canary_ok'] else 'FAIL'}`",
        f"- **Path Guardrails:** Allowlist `<SANDBOX>/agent-workspace/**` + `mcp(qrag/*)`; Denylist host/repo/sandbox internals (`{sum(len(c['guardrail_violations']) for c in summary['cases'])}` violations across `{sum(c['guardrail_checks'] for c in summary['cases'])}` checks)",
        "",
        "## Verdict Counts",
        "",
        "| Verdict | Count |",
        "| --- | --- |",
        f"| `REAL_PASS` | {vc[VERDICT_REAL_PASS]} |",
        f"| `PASS_OVER_BUDGET` | {vc[VERDICT_PASS_OVER_BUDGET]} |",
        f"| `FAKE_PASS` | {vc[VERDICT_FAKE_PASS]} |",
        f"| `RETRIEVAL_MISS` | {vc[VERDICT_RETRIEVAL_MISS]} |",
        f"| `AGENT_OR_FORMAT_FAIL` | {vc[VERDICT_AGENT_OR_FORMAT_FAIL]} |",
        "",
        "## Profiling Summary (Avg / P95)",
        "",
        "| Metric | Avg | P95 |",
        "| --- | --- | --- |",
        f"| MCP Calls | {prof['mcp_calls_avg']} | {prof['mcp_calls_p95']} |",
        f"| Round-Trips | {prof['round_trips_avg']} | {prof['round_trips_p95']} |",
        f"| Payload Bytes | {prof['payload_bytes_avg']} | {prof['payload_bytes_p95']} |",
        f"| Total Tokens | {prof['total_tokens_avg']} | {prof['total_tokens_p95']} |",
        f"| Wall Time (ms) | {prof['wall_ms_avg']} | {prof['wall_ms_p95']} |",
        f"| Server Time (ms) | {prof['server_ms_avg']} | {prof['server_ms_p95']} |",
        "",
        "## Per-Case Results",
        "",
        "| Case | Verdict | MCP Calls | Round-Trips | Payload (B) | Total Tokens | Wall (ms) | Report |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for c in summary["cases"]:
        cid = c["case_id"]
        lines.append(
            f"| `{cid}` | `{c['verdict']}` | {c['mcp_calls']} | {c['round_trips']} | {c['payload_bytes']} | {c['tokens']['total_tokens']} | {c['wall_ms']} | [cases/{cid}.md](cases/{cid}.md) |"
        )
    lines.append("")
    return "\n".join(lines)


def _write_report_dir(
    target_dir: Path,
    bundles: list[CaseReportBundle],
    meta: RunMetadata,
    summary: dict[str, Any],
) -> None:
    cases_dir = target_dir / "cases"
    if target_dir.exists():
        shutil.rmtree(target_dir)
    cases_dir.mkdir(parents=True, exist_ok=True)

    (target_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (target_dir / "SUMMARY.md").write_text(_render_summary_md(summary), encoding="utf-8")

    for b in bundles:
        cid = b.evaluation.case_id
        case_md_path = cases_dir / f"{cid}.md"
        case_md_path.write_text(_render_case_md(b, meta, case_md_path), encoding="utf-8")


def write_version_report(
    bundles: list[CaseReportBundle],
    meta: RunMetadata,
    *,
    reports_root: Path = REPORTS_ROOT,
    update_latest: bool = False,
) -> Path:
    """Write immutable versioned report directory (and optionally update latest/)."""
    version_dir = reports_root / "versions" / meta.label
    summary = build_summary_dict(bundles, meta)
    _write_report_dir(version_dir, bundles, meta, summary)

    if update_latest:
        latest_dir = reports_root / "latest"
        _write_report_dir(latest_dir, bundles, meta, summary)

    return version_dir


def write_comparison_report(
    base_summary: dict[str, Any],
    head_summary: dict[str, Any],
    out_name: str,
    *,
    reports_root: Path = REPORTS_ROOT,
) -> Path:
    """Write an A/B comparison Markdown report under reports/comparisons/."""
    comp_dir = reports_root / "comparisons"
    comp_dir.mkdir(parents=True, exist_ok=True)
    out_path = comp_dir / f"{out_name}.md"

    b_prof = base_summary["profiling"]
    h_prof = head_summary["profiling"]
    b_vc = base_summary["verdict_counts"]
    h_vc = head_summary["verdict_counts"]

    def _delta(b_val: float, h_val: float) -> str:
        d = h_val - b_val
        sign = "+" if d > 0 else ""
        return f"{sign}{round(d, 2)}"

    lines = [
        f"# A/B Comparison: {base_summary['label']} vs {head_summary['label']}",
        "",
        f"- **Base:** `{base_summary['label']}` (`{base_summary['commit_sha'][:12]}`, `qrag {base_summary['qrag_version']}`)",
        f"- **Head:** `{head_summary['label']}` (`{head_summary['commit_sha'][:12]}`, `qrag {head_summary['qrag_version']}`)",
        f"- **Model / Effort:** `{head_summary['model']}` / `{head_summary['effort']}`",
        f"- **Inputs SHA-256:** `{head_summary['inputs_sha256']}`",
        "",
        "## Verdict Summary",
        "",
        f"| Verdict | {base_summary['label']} | {head_summary['label']} | Delta |",
        "| --- | --- | --- | --- |",
    ]
    for k in (VERDICT_REAL_PASS, VERDICT_PASS_OVER_BUDGET, VERDICT_FAKE_PASS, VERDICT_RETRIEVAL_MISS, VERDICT_AGENT_OR_FORMAT_FAIL):
        lines.append(f"| `{k}` | {b_vc[k]} | {h_vc[k]} | {_delta(b_vc[k], h_vc[k])} |")

    lines.extend([
        "",
        "## Profiling Delta",
        "",
        f"| Metric | {base_summary['label']} | {head_summary['label']} | Delta |",
        "| --- | --- | --- | --- |",
        f"| MCP Calls (avg) | {b_prof['mcp_calls_avg']} | {h_prof['mcp_calls_avg']} | {_delta(b_prof['mcp_calls_avg'], h_prof['mcp_calls_avg'])} |",
        f"| Round-Trips (avg) | {b_prof['round_trips_avg']} | {h_prof['round_trips_avg']} | {_delta(b_prof['round_trips_avg'], h_prof['round_trips_avg'])} |",
        f"| Payload Bytes (avg) | {b_prof['payload_bytes_avg']} | {h_prof['payload_bytes_avg']} | {_delta(b_prof['payload_bytes_avg'], h_prof['payload_bytes_avg'])} |",
        f"| Total Tokens (avg) | {b_prof['total_tokens_avg']} | {h_prof['total_tokens_avg']} | {_delta(b_prof['total_tokens_avg'], h_prof['total_tokens_avg'])} |",
        f"| Wall Time ms (avg) | {b_prof['wall_ms_avg']} | {h_prof['wall_ms_avg']} | {_delta(b_prof['wall_ms_avg'], h_prof['wall_ms_avg'])} |",
        f"| Server Time ms (avg) | {b_prof['server_ms_avg']} | {h_prof['server_ms_avg']} | {_delta(b_prof['server_ms_avg'], h_prof['server_ms_avg'])} |",
        "",
        "## Per-Case Delta",
        "",
        f"| Case | {base_summary['label']} | {head_summary['label']} | Calls (B->H) | Turns (B->H) | Tokens (B->H) | Wall ms (B->H) |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ])

    b_cases = {c["case_id"]: c for c in base_summary["cases"]}
    h_cases = {c["case_id"]: c for c in head_summary["cases"]}
    for cid in sorted(set(b_cases) | set(h_cases)):
        bc = b_cases.get(cid, {})
        hc = h_cases.get(cid, {})
        lines.append(
            f"| `{cid}` | `{bc.get('verdict', 'n/a')}` | `{hc.get('verdict', 'n/a')}` | "
            f"{bc.get('mcp_calls', 0)} -> {hc.get('mcp_calls', 0)} | "
            f"{bc.get('round_trips', 0)} -> {hc.get('round_trips', 0)} | "
            f"{bc.get('tokens', {}).get('total_tokens', 0)} -> {hc.get('tokens', {}).get('total_tokens', 0)} | "
            f"{bc.get('wall_ms', 0)} -> {hc.get('wall_ms', 0)} |"
        )
    lines.append("")
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path
