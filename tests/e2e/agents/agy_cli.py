"""Signed-in `agy` CLI runner using Shadow Home isolation on Windows."""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from tests.e2e.agents.base import AgentRunResult, AgentRunner, TokenUsage
from tests.e2e.sandbox import REPO_ROOT, SandboxEnv


ALLOWED_MCP_TOOLS = {"call_mcp_tool", "list_resources", "read_resource", "finish", "read_file", "view_file"}


def parse_agy_stream_json(ndjson_text: str) -> dict[str, Any]:
    """Parse agy --output-format stream-json NDJSON into metrics and structured output."""
    round_trips = 0
    retries = 0
    non_sut_tool_calls: list[str] = []
    denied_attempts: list[str] = []
    status = "ERROR"
    structured_output: dict[str, Any] | None = None
    raw_response = ""
    duration_ms = 0.0
    tokens = TokenUsage()
    error_message: str | None = None

    for line in ndjson_text.splitlines():
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue

        ev_type = ev.get("event")
        if ev_type == "step_update":
            su = ev.get("step_update") or {}
            state = su.get("state")
            step_type = su.get("step_type", "")
            if state == "DONE" and step_type in ("agent_response", "tool_call", "call_mcp_tool"):
                round_trips += 1
            if "tool_name" in su:
                tname = str(su["tool_name"])
                if not (tname.startswith("mcp_qrag_") or tname in ALLOWED_MCP_TOOLS):
                    non_sut_tool_calls.append(tname)
            if su.get("error") or su.get("denied"):
                err_txt = str(su.get("error") or su.get("denied"))
                if "denied" in err_txt.lower() or "permission" in err_txt.lower():
                    denied_attempts.append(err_txt)
                else:
                    retries += 1

        elif ev_type == "result":
            res = ev.get("result") or {}
            status = str(res.get("status", "ERROR"))
            raw_response = str(res.get("response", ""))
            if isinstance(res.get("structured_output"), dict):
                structured_output = res["structured_output"]
            elif raw_response:
                try:
                    parsed = json.loads(raw_response)
                    if isinstance(parsed, dict):
                        structured_output = parsed
                except Exception:
                    pass
            if res.get("num_turns") is not None:
                round_trips = max(round_trips, int(res["num_turns"]))
            if res.get("duration_seconds") is not None:
                duration_ms = float(res["duration_seconds"]) * 1000.0
            usage = res.get("usage") or {}
            tokens = TokenUsage(
                input_tokens=int(usage.get("input_tokens", 0)),
                output_tokens=int(usage.get("output_tokens", 0)),
                thinking_tokens=int(usage.get("thinking_tokens", 0)),
                cache_read_tokens=int(usage.get("cache_read_tokens", 0)),
                total_tokens=int(usage.get("total_tokens", 0)),
            )
            if status != "SUCCESS":
                error_message = str(res.get("error") or status)

    return {
        "status": status,
        "structured_output": structured_output,
        "raw_response": raw_response,
        "duration_ms": duration_ms,
        "round_trips": round_trips,
        "retries": retries,
        "non_sut_tool_calls": non_sut_tool_calls,
        "denied_attempts": denied_attempts,
        "tokens": tokens,
        "error_message": error_message,
    }


class AgyCliRunner(AgentRunner):
    """Runs `agy` CLI in Shadow Home + --sandbox + ephemeral --settings isolation."""

    def __init__(self, model: str = "gemini-4-hydrogen-medium", effort: str = "medium") -> None:
        self.model = model
        self.effort = effort
        self.agy_bin = shutil.which("agy") or "agy"

    def _configure_shadow_home(self, sandbox: SandboxEnv, trace_path: Path, *, no_mcp: bool) -> Path:
        mcp_cfg_path = sandbox.agy_home / ".gemini" / "config" / "mcp_config.json"
        mcp_cfg_path.parent.mkdir(parents=True, exist_ok=True)

        if no_mcp:
            mcp_cfg = {"mcpServers": {}}
        else:
            spy_script = REPO_ROOT / "tests" / "e2e" / "mcp_spy.py"
            qrag_env = sandbox.qrag_env()
            spy_args = [
                str(spy_script),
                "--target",
                str(sandbox.qrag_mcp_exe),
                "--log",
                str(trace_path),
            ]
            for key in ("USERPROFILE", "HOME", "QRAG_HOME", "QRAG_MODEL_DIR", "HF_HUB_OFFLINE"):
                if key in qrag_env:
                    spy_args.extend(["--set-env", f"{key}={qrag_env[key]}"])
            mcp_cfg = {
                "mcpServers": {
                    "qrag": {
                        "command": str(sandbox.venv_python),
                        "args": spy_args,
                    }
                }
            }
        mcp_cfg_path.write_text(json.dumps(mcp_cfg, indent=2), encoding="utf-8")

        settings_path = sandbox.root_dir / "ephemeral_settings.json"
        ws_glob = sandbox.agent_workspace.as_posix() + "/**"
        run_posix = sandbox.root_dir.as_posix()
        allow_list = [f"read_file({ws_glob})"]
        if not no_mcp:
            allow_list.insert(0, "mcp(qrag/*)")
            allow_list.append(f"read_file({run_posix}/agy_home/.gemini/antigravity-cli/mcp/qrag/**)")
            allow_list.append(f"read_file({run_posix}/agy_home/.gemini/antigravity-cli/brain/*/.system_generated/steps/*/output.txt)")

        deny_list = [
            "mcp(shadcn/*)",
            "command(*)",
            "write_file(*)",
            "read_url(*)",
            "execute_url(*)",
            "read_file(D:/p/**)",
            "read_file(C:/Users/islam/orca/workspaces/**)",
            f"read_file({REPO_ROOT.as_posix()}/**)",
            "read_file(C:/Users/islam/.qrag/**)",
            "read_file(C:/Users/islam/.gemini/**)",
            "read_file(C:/Users/islam/.local/**)",
            "read_file(C:/Users/islam/.orca/**)",
            f"read_file({run_posix}/qrag_home/**)",
            f"read_file({run_posix}/fixtures/**)",
            f"read_file({run_posix}/src/**)",
            f"read_file({run_posix}/venv/**)",
            f"read_file({run_posix}/traces/**)",
            f"read_file({run_posix}/stage_docs/**)",
        ]
        settings_cfg = {
            "permissions": {
                "allow": allow_list,
                "deny": deny_list,
            }
        }
        settings_path.write_text(json.dumps(settings_cfg, indent=2), encoding="utf-8")
        return settings_path

    def _configure_guardrail_hook(self, sandbox: SandboxEnv, guardrail_log_path: Path, *, no_mcp: bool) -> None:
        hook_script = REPO_ROOT / "tests" / "e2e" / "guardrail_hook.py"
        no_mcp_flag = " --no-mcp" if no_mcp else ""
        cmd = (
            f'"{sandbox.venv_python}" "{hook_script}" '
            f'--workspace "{sandbox.agent_workspace}" '
            f'--run-root "{sandbox.root_dir}" '
            f'--log "{guardrail_log_path}"{no_mcp_flag}'
        )
        hooks_cfg = {
            "qrag-e2e-guard": {
                "PreToolUse": [
                    {
                        "matcher": "*",
                        "hooks": [
                            {
                                "type": "command",
                                "command": cmd,
                                "timeout": 10,
                            }
                        ],
                    }
                ]
            }
        }
        hooks_path = sandbox.agent_workspace / ".agents" / "hooks.json"
        hooks_path.parent.mkdir(parents=True, exist_ok=True)
        hooks_path.write_text(json.dumps(hooks_cfg, indent=2), encoding="utf-8")

    def preflight(self, sandbox: SandboxEnv, *, no_mcp: bool = False) -> str:
        dummy_trace = sandbox.traces_dir / "preflight.mcp.jsonl"
        self._configure_shadow_home(sandbox, dummy_trace, no_mcp=no_mcp)
        proc = subprocess.run(
            [self.agy_bin, "mcp", "list"],
            cwd=str(sandbox.agent_workspace),
            env=sandbox.agy_env(),
            capture_output=True,
            text=True,
            check=True,
        )
        out = proc.stdout
        if "shadcn" in out or r"\.local\bin\qrag-mcp-server" in out:
            raise RuntimeError(f"Global MCP servers leaked into Shadow Home:\n{out}")
        if no_mcp:
            if "qrag" in out:
                raise RuntimeError(f"Expected 0 MCP servers in --no-mcp mode, got:\n{out}")
            return "Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings (no-mcp)"
        if "qrag" not in out or "mcp_spy.py" not in out:
            raise RuntimeError(f"SUT qrag mcp_spy not active in Shadow Home:\n{out}")
        return "Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings + PreToolUse hook"

    def run_case(
        self,
        sandbox: SandboxEnv,
        *,
        case_id: str,
        prompt: str,
        json_schema: dict[str, Any],
        timeout_sec: int = 120,
        no_mcp: bool = False,
    ) -> AgentRunResult:
        trace_path = sandbox.traces_dir / f"{case_id}.mcp.jsonl"
        trace_path.unlink(missing_ok=True)
        guardrail_log_path = sandbox.traces_dir / f"{case_id}.guardrail.jsonl"
        guardrail_log_path.unlink(missing_ok=True)
        ndjson_path = sandbox.traces_dir / f"{case_id}.agy.ndjson"
        schema_path = sandbox.traces_dir / f"{case_id}.schema.json"
        schema_path.write_text(json.dumps(json_schema, indent=2), encoding="utf-8")

        settings_path = self._configure_shadow_home(sandbox, trace_path, no_mcp=no_mcp)
        self._configure_guardrail_hook(sandbox, guardrail_log_path, no_mcp=no_mcp)
        isolation_mode = (
            "Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings (no-mcp)"
            if no_mcp
            else "Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings + PreToolUse hook"
        )

        cmd = [
            self.agy_bin,
            "-p",
            prompt,
            "--output-format",
            "stream-json",
            "--json-schema",
            str(schema_path),
            "--model",
            self.model,
            "--effort",
            self.effort,
            "--print-timeout",
            f"{timeout_sec}s",
            "--sandbox",
            "--settings",
            str(settings_path),
            "--dangerously-skip-permissions",
        ]

        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(sandbox.agent_workspace),
                env=sandbox.agy_env(),
                capture_output=True,
                text=True,
                timeout=timeout_sec + 30,
            )
            wall_ms = (time.monotonic() - t0) * 1000.0
            ndjson_path.write_text(proc.stdout, encoding="utf-8")
            parsed = parse_agy_stream_json(proc.stdout)
            if proc.returncode != 0 and parsed["status"] == "SUCCESS":
                parsed["status"] = "ERROR"
                parsed["error_message"] = f"Exit code {proc.returncode}: {proc.stderr.strip()}"
            return AgentRunResult(
                status=parsed["status"],
                structured_output=parsed["structured_output"],
                raw_response=parsed["raw_response"],
                wall_ms=round(wall_ms, 2),
                round_trips=parsed["round_trips"],
                retries=parsed["retries"],
                denied_attempts=parsed["denied_attempts"],
                non_sut_tool_calls=parsed["non_sut_tool_calls"],
                tokens=parsed["tokens"],
                isolation_mode=isolation_mode,
                ndjson_path=ndjson_path,
                mcp_trace_path=trace_path if trace_path.is_file() else None,
                guardrail_log_path=guardrail_log_path if guardrail_log_path.is_file() else None,
                error_message=parsed["error_message"],
            )
        except subprocess.TimeoutExpired as exc:
            wall_ms = (time.monotonic() - t0) * 1000.0
            stdout_str = (exc.stdout or "") if isinstance(exc.stdout, str) else (exc.stdout or b"").decode("utf-8", errors="replace")
            ndjson_path.write_text(stdout_str, encoding="utf-8")
            return AgentRunResult(
                status="TIMEOUT",
                structured_output=None,
                raw_response="",
                wall_ms=round(wall_ms, 2),
                round_trips=0,
                retries=0,
                isolation_mode=isolation_mode,
                ndjson_path=ndjson_path,
                mcp_trace_path=trace_path if trace_path.is_file() else None,
                guardrail_log_path=guardrail_log_path if guardrail_log_path.is_file() else None,
                error_message=f"Timed out after {timeout_sec}s",
            )
