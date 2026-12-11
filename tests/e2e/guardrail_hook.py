"""Layer-2 PreToolUse path guardrail hook for sandboxed E2E agent runs."""
from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]

ALLOWED_MCP_TOOLS = {
    "call_mcp_tool",
    "list_resources",
    "read_resource",
    "finish",
}

WORKSPACE_READ_TOOLS = {
    "read_file",
    "view_file",
    "list_dir",
    "find_by_name",
    "grep_search",
}

FORBIDDEN_TOOLS = {
    "run_command",
    "command",
    "write_file",
    "write_to_file",
    "replace_file_content",
    "multi_replace_file_content",
    "sed_file",
    "read_url_content",
    "open_browser_url",
    "execute_url",
    "search_web",
    "define_subagent",
    "invoke_subagent",
}

PATH_KEYS = {
    "path",
    "file_path",
    "directory",
    "target_file",
    "searchpath",
    "directorypath",
    "targetfile",
    "absolutepath",
    "cwd",
    "uri",
    "file",
    "dir",
}


def default_blocked_roots(run_root: Path) -> list[Path]:
    """Return all host, repo, and sandbox-internal roots that must be blocked."""
    return [
        Path(r"D:\p"),
        Path(r"C:\Users\islam\orca\workspaces"),
        REPO_ROOT,
        REPO_ROOT / "tests" / "e2e" / "inputs",
        REPO_ROOT / "tests" / "e2e" / "cases",
        REPO_ROOT / "tests" / "e2e" / "reports",
        Path(r"C:\Users\islam\.qrag"),
        Path(r"C:\Users\islam\.gemini"),
        Path(r"C:\Users\islam\.local"),
        Path(r"C:\Users\islam\.orca"),
        run_root / "qrag_home",
        run_root / "fixtures",
        run_root / "src",
        run_root / "venv",
        run_root / "traces",
        run_root / "agy_home",
        run_root / "stage_docs",
    ]


def _normalize_path(raw: str, workspace: Path) -> Path:
    s = raw.strip()
    if s.startswith("file://"):
        s = s[7:]
        if s.startswith("/") and len(s) > 2 and s[2] == ":":
            s = s[1:]
    # On POSIX, a Windows drive or UNC path is not relative to workspace
    if os.name != "nt" and (
        (len(s) >= 2 and s[1] == ":" and s[0].isalpha()) or s.startswith("\\\\")
    ):
        return Path("/__external_windows_path__") / s.replace(":", "").replace("\\", "/").lstrip("/")
    p = Path(os.path.expanduser(s))
    if not p.is_absolute():
        p = workspace / p
    return Path(os.path.normcase(os.path.realpath(str(p))))


def _is_within(child: Path, parent: Path) -> bool:
    c_norm = Path(os.path.normcase(os.path.realpath(str(child))))
    p_norm = Path(os.path.normcase(os.path.realpath(str(parent))))
    try:
        c_norm.relative_to(p_norm)
        return True
    except ValueError:
        return False


def _extract_candidate_paths(obj: Any, parent_key: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.extend(_extract_candidate_paths(v, str(k).lower()))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_extract_candidate_paths(item, parent_key))
    elif isinstance(obj, str):
        s = obj.strip()
        if not s:
            return found
        looks_like_path = (
            parent_key in PATH_KEYS
            or s.startswith(("..", "~", "/", "\\", "file://"))
            or (len(s) >= 2 and s[1] == ":" and s[0].isalpha())
            or ("/" in s or "\\" in s)
        )
        if looks_like_path:
            found.append(s)
    return found


def evaluate_tool_call(
    payload: dict[str, Any],
    *,
    workspace: Path,
    run_root: Path,
    no_mcp: bool = False,
) -> dict[str, Any]:
    """Evaluate a PreToolUse hook payload against explicit allow/deny guardrails."""
    # Support both Antigravity camelCase protojson (toolCall.name / toolCall.args)
    # and flat snake_case payloads (tool_name / tool_input).
    tool_call = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else {}
    tool_name = str(
        tool_call.get("name")
        or payload.get("tool_name")
        or payload.get("tool")
        or ""
    )
    tool_input = (
        tool_call.get("args")
        or payload.get("tool_input")
        or payload.get("arguments")
        or {}
    )

    if tool_name.startswith("mcp_shadcn_"):
        return {
            "decision": "deny",
            "reason": f"Path guardrail violation: forbidden MCP server tool '{tool_name}'",
            "paths_checked": [],
        }

    if tool_name in FORBIDDEN_TOOLS:
        return {
            "decision": "deny",
            "reason": f"Path guardrail violation: forbidden tool '{tool_name}'",
            "paths_checked": [],
        }

    if tool_name in ("call_mcp_tool", "list_resources", "read_resource"):
        server_name = str(tool_input.get("ServerName") or tool_input.get("server_name") or "")
        if no_mcp:
            return {
                "decision": "deny",
                "reason": f"Path guardrail violation: MCP tool '{tool_name}' blocked in --no-mcp mode",
                "paths_checked": [],
            }
        if server_name != "qrag":
            return {
                "decision": "deny",
                "reason": f"Path guardrail violation: forbidden MCP ServerName '{server_name}' (only 'qrag' allowed)",
                "paths_checked": [],
            }
        return {"decision": "allow", "reason": "", "paths_checked": []}

    if tool_name.startswith("mcp_qrag_") or tool_name == "finish":
        if no_mcp and tool_name.startswith("mcp_qrag_"):
            return {
                "decision": "deny",
                "reason": f"Path guardrail violation: MCP tool '{tool_name}' blocked in --no-mcp mode",
                "paths_checked": [],
            }
        return {"decision": "allow", "reason": "", "paths_checked": []}

    if tool_name not in WORKSPACE_READ_TOOLS:
        return {
            "decision": "deny",
            "reason": f"Path guardrail violation: tool '{tool_name}' not in allowlist",
            "paths_checked": [],
        }

    candidates = _extract_candidate_paths(tool_input)
    blocked_roots = default_blocked_roots(run_root)
    allowed_mcp_schema_dir = run_root / "agy_home" / ".gemini" / "antigravity-cli" / "mcp" / "qrag"
    allowed_brain_dir = run_root / "agy_home" / ".gemini" / "antigravity-cli" / "brain"
    checked: list[str] = []
    for raw in candidates:
        norm = _normalize_path(raw, workspace)
        checked.append(str(norm))
        # Allow reading sandboxed lazy-loaded MCP schema JSONs and instructions.md for SUT `qrag` only
        if not no_mcp and _is_within(norm, allowed_mcp_schema_dir) and norm.suffix.lower() in (".json", ".md"):
            continue
        # Allow reading Antigravity's spilled MCP tool output files under .system_generated/steps/*/output.txt
        if (
            not no_mcp
            and _is_within(norm, allowed_brain_dir)
            and norm.name.lower() == "output.txt"
            and ".system_generated" in [p.lower() for p in norm.parts]
            and "steps" in [p.lower() for p in norm.parts]
        ):
            continue
        for blk in blocked_roots:
            if _is_within(norm, blk):
                return {
                    "decision": "deny",
                    "reason": f"Path guardrail violation: '{raw}' resolves into blocked path '{blk}'",
                    "paths_checked": checked,
                }
        if not _is_within(norm, workspace):
            return {
                "decision": "deny",
                "reason": f"Path guardrail violation: '{raw}' is outside allowed workspace '{workspace}'",
                "paths_checked": checked,
            }

    return {"decision": "allow", "reason": "", "paths_checked": checked}


@dataclass
class GuardrailAudit:
    total_checks: int = 0
    violations: list[str] = field(default_factory=list)


def parse_guardrail_log(log_path: Path) -> GuardrailAudit:
    audit = GuardrailAudit()
    if not log_path.is_file():
        return audit
    with log_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            audit.total_checks += 1
            if rec.get("decision") == "deny":
                audit.violations.append(str(rec.get("reason") or "denied"))
    return audit


def main() -> None:
    parser = argparse.ArgumentParser(description="PreToolUse path guardrail hook")
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--log", required=True)
    parser.add_argument("--no-mcp", action="store_true")
    args = parser.parse_args()

    raw_stdin = os.read(0, 1024 * 1024).decode("utf-8", errors="replace").strip()
    payload = json.loads(raw_stdin) if raw_stdin else {}
    res = evaluate_tool_call(
        payload,
        workspace=Path(args.workspace),
        run_root=Path(args.run_root),
        no_mcp=args.no_mcp,
    )

    log_path = Path(args.log)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    tool_call = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else {}
    tool_name = str(tool_call.get("name") or payload.get("tool_name") or payload.get("tool") or "")
    entry = {
        "timestamp_mono": time.monotonic(),
        "tool_name": tool_name,
        "decision": res["decision"],
        "reason": res["reason"],
        "paths_checked": res["paths_checked"],
    }
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    if res["decision"] == "deny":
        print(json.dumps({"decision": "deny", "reason": res["reason"]}))
    # For allow, print nothing and exit 0 (matching Antigravity PreToolUse protocol)


if __name__ == "__main__":
    main()
