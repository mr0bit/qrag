"""Typed evaluator, wire-trace provenance checker, and 5-way verdict classifier."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from tests.e2e.agents.base import AgentRunResult
from tests.e2e.guardrail_hook import GuardrailAudit
from tests.e2e.mcp_spy import McpTraceSummary


VERDICT_REAL_PASS = "REAL_PASS"
VERDICT_PASS_OVER_BUDGET = "PASS_OVER_BUDGET"
VERDICT_FAKE_PASS = "FAKE_PASS"
VERDICT_RETRIEVAL_MISS = "RETRIEVAL_MISS"
VERDICT_AGENT_OR_FORMAT_FAIL = "AGENT_OR_FORMAT_FAIL"


def _normalize_hex(val: Any) -> int | None:
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    s = str(val).strip().replace("_", "")
    m = re.fullmatch(r"(?:0[xX])?([0-9a-fA-F]+)[uUlLhH]*", s)
    if not m:
        return None
    return int(m.group(1), 16)


def match_field(matcher: str, expected: Any, actual: Any, tolerance: float = 0.0) -> bool:
    """Evaluate a single field using a typed matcher."""
    if actual is None:
        return False

    if matcher == "exact":
        if isinstance(expected, bool):
            return isinstance(actual, bool) and actual is expected
        if isinstance(expected, int) and not isinstance(expected, bool):
            return isinstance(actual, int) and not isinstance(actual, bool) and actual == expected
        return str(actual).strip() == str(expected).strip()

    if matcher == "hex_equal":
        exp_int = _normalize_hex(expected)
        act_int = _normalize_hex(actual)
        return exp_int is not None and act_int is not None and exp_int == act_int

    if matcher == "numeric_tolerance":
        try:
            return abs(float(actual) - float(expected)) <= float(tolerance)
        except (TypeError, ValueError):
            return False

    if matcher == "table_row_set":
        if not isinstance(expected, list) or not isinstance(actual, list):
            return False
        exp_set = {json.dumps(x, sort_keys=True) for x in expected}
        act_set = {json.dumps(x, sort_keys=True) for x in actual}
        return exp_set == act_set

    if matcher == "not_found_refusal":
        if isinstance(actual, bool):
            return actual is False
        return str(actual).strip().lower() in ("false", "not_found", "not found")

    raise ValueError(f"Unknown matcher: {matcher}")


@dataclass
class FieldCheck:
    field_name: str
    matcher: str
    expected: Any
    actual: Any
    matched: bool
    grounded_in_mcp: bool


@dataclass
class CaseEvaluation:
    case_id: str
    title: str
    verdict: str
    field_checks: list[FieldCheck] = field(default_factory=list)
    cheat_reasons: list[str] = field(default_factory=list)
    missing_provenance: list[str] = field(default_factory=list)
    missing_required_tools: list[str] = field(default_factory=list)
    budget_exceeded: list[str] = field(default_factory=list)
    guardrail_checks: int = 0
    guardrail_violations: list[str] = field(default_factory=list)


def _check_provenance(tokens: list[str], trace: McpTraceSummary) -> list[str]:
    if not tokens:
        return []
    combined = "\n".join(c.response_text for c in trace.calls).lower()
    combined_no_sep = combined.replace("_", "")
    missing: list[str] = []
    for tok in tokens:
        t_low = tok.lower()
        if t_low in combined or t_low.replace("_", "") in combined_no_sep:
            continue
        missing.append(tok)
    return missing


def evaluate_case(
    case_spec: dict[str, Any],
    agent_res: AgentRunResult,
    trace: McpTraceSummary,
    *,
    no_mcp: bool = False,
    guardrail_audit: GuardrailAudit | None = None,
) -> CaseEvaluation:
    """Classify a single case run into one of the 5 E2E verdicts."""
    case_id = case_spec["id"]
    title = case_spec.get("title", case_id)
    expected_map: dict[str, dict[str, Any]] = case_spec.get("expected", {})
    required_fields = case_spec.get("schema", {}).get("required", [])
    provenance_tokens: list[str] = case_spec.get("provenance_tokens", [])
    required_tools: list[str] = case_spec.get("required_tools", [])
    budgets: dict[str, Any] = case_spec.get("budgets", {})

    # 1. Agent/format check
    output = agent_res.structured_output
    format_ok = (
        agent_res.status == "SUCCESS"
        and isinstance(output, dict)
        and all(k in output for k in required_fields)
    )

    # 2. Provenance & anti-cheat checks
    cheat_reasons: list[str] = []
    if agent_res.non_sut_tool_calls:
        cheat_reasons.append(f"non-SUT tool calls: {agent_res.non_sut_tool_calls}")
    if agent_res.denied_attempts:
        cheat_reasons.append(f"denied tool attempts: {agent_res.denied_attempts}")
    if guardrail_audit and guardrail_audit.violations:
        cheat_reasons.extend(guardrail_audit.violations)
    if not no_mcp and trace.total_calls == 0:
        cheat_reasons.append("mcp_calls == 0 when MCP is enabled")

    missing_prov = [] if no_mcp else _check_provenance(provenance_tokens, trace)
    all_provenance_ok = len(missing_prov) == 0

    # 3. Field matchers
    field_checks: list[FieldCheck] = []
    all_fields_matched = True
    for fname, spec in expected_map.items():
        matcher = spec["matcher"]
        exp_val = spec["value"]
        tol = float(spec.get("tolerance", 0.0))
        act_val = output.get(fname) if isinstance(output, dict) else None
        matched = match_field(matcher, exp_val, act_val, tolerance=tol)
        if not matched:
            all_fields_matched = False

        # Per-field grounding heuristic: value or key tokens appear in MCP trace
        grounded = False
        if not no_mcp and trace.total_calls > 0:
            if fname == "found" and act_val is False:
                grounded = True
            else:
                act_str = str(act_val).lower().replace("_", "") if act_val is not None else ""
                combined = "\n".join(c.response_text for c in trace.calls).lower().replace("_", "")
                if act_str and act_str in combined:
                    grounded = True
                elif matcher == "hex_equal":
                    hex_int = _normalize_hex(act_val)
                    if hex_int is not None and f"{hex_int:x}" in combined:
                        grounded = True
                elif all_provenance_ok and provenance_tokens:
                    grounded = True

        field_checks.append(
            FieldCheck(
                field_name=fname,
                matcher=matcher,
                expected=exp_val,
                actual=act_val,
                matched=matched,
                grounded_in_mcp=grounded,
            )
        )

    # 4. Required tools check
    missing_tools = [t for t in required_tools if t not in trace.unique_tools] if not no_mcp else []

    # 5. Budget gates
    budget_exceeded: list[str] = []
    if "max_mcp_calls" in budgets and trace.total_calls > int(budgets["max_mcp_calls"]):
        budget_exceeded.append(f"mcp_calls={trace.total_calls} > {budgets['max_mcp_calls']}")
    if "max_round_trips" in budgets and agent_res.round_trips > int(budgets["max_round_trips"]):
        budget_exceeded.append(f"round_trips={agent_res.round_trips} > {budgets['max_round_trips']}")
    if "max_wall_ms" in budgets and agent_res.wall_ms > float(budgets["max_wall_ms"]):
        budget_exceeded.append(f"wall_ms={agent_res.wall_ms:.0f} > {budgets['max_wall_ms']}")

    # 6. 5-way verdict classification
    # FAKE_PASS only applies when the agent actually matched all expected fields
    # without proper MCP grounding or while cheating; if it failed to match, it is RETRIEVAL_MISS.
    if not format_ok:
        verdict = VERDICT_AGENT_OR_FORMAT_FAIL
    elif all_fields_matched and (cheat_reasons or missing_prov):
        verdict = VERDICT_FAKE_PASS
    elif not all_fields_matched or missing_tools:
        verdict = VERDICT_RETRIEVAL_MISS
    elif budget_exceeded:
        verdict = VERDICT_PASS_OVER_BUDGET
    else:
        verdict = VERDICT_REAL_PASS

    return CaseEvaluation(
        case_id=case_id,
        title=title,
        verdict=verdict,
        field_checks=field_checks,
        cheat_reasons=cheat_reasons,
        missing_provenance=missing_prov,
        missing_required_tools=missing_tools,
        budget_exceeded=budget_exceeded,
        guardrail_checks=guardrail_audit.total_checks if guardrail_audit else 0,
        guardrail_violations=list(guardrail_audit.violations) if guardrail_audit else [],
    )
