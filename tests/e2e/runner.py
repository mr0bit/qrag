"""CLI entrypoint for the sandboxed qrag E2E benchmark harness."""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

import yaml

from tests.e2e.agents.agy_cli import AgyCliRunner
from tests.e2e.evaluator import CaseEvaluation, evaluate_case
from tests.e2e.guardrail_hook import GuardrailAudit, parse_guardrail_log
from tests.e2e.inputs.generate_fixtures import INPUTS_DIR, MANIFEST_PATH, generate_all
from tests.e2e.mcp_spy import McpTraceSummary, parse_mcp_trace
from tests.e2e.reporter import (
    REPORTS_ROOT,
    CaseReportBundle,
    RunMetadata,
    build_summary_dict,
    write_comparison_report,
    write_version_report,
)
from tests.e2e.sandbox import DevCanary, SandboxEnv, create_sandbox


CASES_DIR = Path(__file__).resolve().parent / "cases"
REPO_ROOT = Path(__file__).resolve().parents[2]


def _sanitize_label(label: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", label).strip("-") or "run"


def load_cases(pattern: str = "*") -> list[tuple[str, dict[str, Any]]]:
    """Load all YAML case specs matching `pattern` (by case id or suite)."""
    loaded: list[tuple[str, dict[str, Any]]] = []
    for path in sorted(CASES_DIR.glob("*.yaml")):
        rel_yaml = path.relative_to(REPO_ROOT).as_posix()
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        suite = data.get("suite", "")
        for c in data.get("cases", []):
            cid = c["id"]
            if fnmatch.fnmatch(cid, pattern) or fnmatch.fnmatch(suite, pattern):
                loaded.append((rel_yaml, c))
    return loaded


def _prepare_sandbox_dbs(sandbox: SandboxEnv) -> None:
    """Build kestrel-main and kestrel-extra databases inside the isolated sandbox."""
    docs_stage = sandbox.root_dir / "stage_docs"
    main_docs = docs_stage / "main"
    extra_docs = docs_stage / "extra"
    main_docs.mkdir(parents=True, exist_ok=True)
    extra_docs.mkdir(parents=True, exist_ok=True)

    pdfs_dir = INPUTS_DIR / "pdfs"
    for pdf in sorted(pdfs_dir.glob("*.pdf")):
        if "extra_trim" in pdf.name:
            shutil.copy2(pdf, extra_docs / pdf.name)
        else:
            shutil.copy2(pdf, main_docs / pdf.name)

    sandbox.build_db("kestrel-main", code_dir=INPUTS_DIR / "code", docs_dir=main_docs)
    sandbox.build_db("kestrel-extra", docs_dir=extra_docs)
    sandbox.use_db("kestrel-main")


def run_single_ref(
    ref: str,
    *,
    version_label: str | None = None,
    model: str = "gemini-4-hydrogen-medium",
    effort: str = "medium",
    runs: int = 1,
    cases_pattern: str = "*",
    update_latest: bool = False,
    keep_sandbox: bool = False,
    no_mcp: bool = False,
) -> tuple[dict[str, Any], Path]:
    """Execute the E2E suite for a single git ref and write versioned reports."""
    manifest = generate_all() if not MANIFEST_PATH.is_file() else json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    cases = load_cases(cases_pattern)
    if not cases:
        raise SystemExit(f"No cases matched pattern: {cases_pattern}")

    canary = DevCanary()
    canary.snapshot_before()

    sandbox = create_sandbox(ref, keep_sandbox=keep_sandbox)
    try:
        _prepare_sandbox_dbs(sandbox)
        runner = AgyCliRunner(model=model, effort=effort)
        isolation_mode = runner.preflight(sandbox, no_mcp=no_mcp)

        bundles: list[CaseReportBundle] = []
        for rel_yaml, case_spec in cases:
            # Set active DBs per case if specified
            active_dbs = case_spec.get("active_dbs", ["kestrel-main"])
            sandbox.use_db(*active_dbs)

            # For multi-run averaging, run `runs` times and keep the median/last run
            # (or last run while recording all runs; here we run `runs` times)
            for _run_idx in range(max(1, runs)):
                agent_res = runner.run_case(
                    sandbox,
                    case_id=case_spec["id"],
                    prompt=case_spec["prompt"],
                    json_schema=case_spec["schema"],
                    timeout_sec=int(case_spec.get("budgets", {}).get("max_wall_ms", 90000) / 1000) + 30,
                    no_mcp=no_mcp,
                )
                trace = (
                    parse_mcp_trace(agent_res.mcp_trace_path)
                    if agent_res.mcp_trace_path
                    else McpTraceSummary()
                )
                guardrail_audit = (
                    parse_guardrail_log(agent_res.guardrail_log_path)
                    if agent_res.guardrail_log_path
                    else GuardrailAudit()
                )
                evaluation: CaseEvaluation = evaluate_case(
                    case_spec,
                    agent_res,
                    trace,
                    no_mcp=no_mcp,
                    guardrail_audit=guardrail_audit,
                )

            bundles.append(
                CaseReportBundle(
                    case_spec=case_spec,
                    case_yaml_rel=rel_yaml,
                    agent_res=agent_res,
                    trace=trace,
                    evaluation=evaluation,
                )
            )

        canary_report = canary.verify_after()
        if not canary_report.ok:
            raise RuntimeError("DevCanary FAILED:\n" + "\n".join(canary_report.violations))

        label = _sanitize_label(version_label or f"{ref}-{sandbox.commit_sha[:8]}")
        meta = RunMetadata(
            label=label,
            ref=ref,
            commit_sha=sandbox.commit_sha,
            qrag_version=sandbox.qrag_version,
            model=model,
            effort=effort,
            inputs_sha256=manifest["inputs_sha256"],
            input_file_hashes=manifest["files"],
            isolation_mode=isolation_mode,
            canary=canary_report,
            no_mcp=no_mcp,
        )
        report_dir = write_version_report(bundles, meta, update_latest=update_latest)
        summary = build_summary_dict(bundles, meta)
        return summary, report_dir
    finally:
        sandbox.cleanup()


def main() -> None:
    parser = argparse.ArgumentParser(description="Sandboxed qrag E2E benchmark runner")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ref", help="Single git ref/SHA to benchmark")
    group.add_argument("--compare", nargs=2, metavar=("BASE_REF", "HEAD_REF"), help="Compare two git refs")

    parser.add_argument("--version-label", help="Version label for --ref report directory")
    parser.add_argument("--base-label", help="Version label for --compare base ref")
    parser.add_argument("--head-label", help="Version label for --compare head ref")
    parser.add_argument("--compare-name", help="Output filename stem under reports/comparisons/")
    parser.add_argument("--model", default="gemini-4-hydrogen-medium", help="Pinned agy model")
    parser.add_argument("--effort", default="medium", help="Pinned agy effort")
    parser.add_argument("--runs", type=int, default=1, help="Number of runs per case")
    parser.add_argument("--cases", default="*", help="Glob pattern for case IDs or suite names")
    parser.add_argument("--update-latest", action="store_true", help="Copy final report to reports/latest/")
    parser.add_argument("--keep-sandbox", action="store_true", help="Keep ephemeral sandbox directory")
    parser.add_argument("--no-mcp", action="store_true", help="Disable MCP servers for negative-control calibration")

    args = parser.parse_args()

    if args.ref:
        summary, report_dir = run_single_ref(
            args.ref,
            version_label=args.version_label,
            model=args.model,
            effort=args.effort,
            runs=args.runs,
            cases_pattern=args.cases,
            update_latest=args.update_latest,
            keep_sandbox=args.keep_sandbox,
            no_mcp=args.no_mcp,
        )
        print(f"Completed {summary['label']}: {summary['verdict_counts']} -> {report_dir}")
    else:
        base_ref, head_ref = args.compare
        base_summary, base_dir = run_single_ref(
            base_ref,
            version_label=args.base_label,
            model=args.model,
            effort=args.effort,
            runs=args.runs,
            cases_pattern=args.cases,
            update_latest=False,
            keep_sandbox=args.keep_sandbox,
            no_mcp=args.no_mcp,
        )
        head_summary, head_dir = run_single_ref(
            head_ref,
            version_label=args.head_label,
            model=args.model,
            effort=args.effort,
            runs=args.runs,
            cases_pattern=args.cases,
            update_latest=args.update_latest,
            keep_sandbox=args.keep_sandbox,
            no_mcp=args.no_mcp,
        )
        comp_name = args.compare_name or f"{base_summary['label']}_vs_{head_summary['label']}"
        comp_path = write_comparison_report(base_summary, head_summary, comp_name)
        print(f"Base: {base_dir}")
        print(f"Head: {head_dir}")
        print(f"Comparison: {comp_path}")


if __name__ == "__main__":
    main()
