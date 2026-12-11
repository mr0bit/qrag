"""Transparent stdio JSON-RPC 2.0 proxy and wire-trace logger for qrag-mcp-server."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def _extract_response_text(result: Any) -> str:
    if not isinstance(result, dict):
        return json.dumps(result, ensure_ascii=False)
    content = result.get("content")
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
            else:
                parts.append(json.dumps(item, ensure_ascii=False))
        return "\n".join(parts)
    return json.dumps(result, ensure_ascii=False)


def _detect_empty_and_truncated(tool_name: str, response_text: str, result: Any) -> tuple[bool, bool]:
    truncated = False
    is_empty = False
    if isinstance(result, dict) and result.get("isError"):
        return False, True

    try:
        parsed = json.loads(response_text)
    except Exception:
        parsed = None

    if isinstance(parsed, dict):
        if parsed.get("truncated") is True:
            truncated = True
        if "results" in parsed and isinstance(parsed["results"], list) and len(parsed["results"]) == 0:
            is_empty = True
        elif "databases" in parsed and isinstance(parsed["databases"], list) and len(parsed["databases"]) == 0:
            is_empty = True
        elif "symbols" in parsed and isinstance(parsed["symbols"], list) and len(parsed["symbols"]) == 0:
            is_empty = True
        elif parsed.get("found") is False:
            is_empty = True
    elif isinstance(parsed, list):
        if len(parsed) == 0:
            is_empty = True

    if '"truncated": true' in response_text.lower() or "truncated]" in response_text.lower():
        truncated = True

    return truncated, is_empty


@dataclass
class McpCallRecord:
    seq: int
    timestamp_mono: float
    tool_name: str
    arguments: dict[str, Any]
    batch_subcalls: int
    latency_ms: float
    payload_bytes: int
    payload_chars: int
    truncated: bool
    is_error: bool
    is_empty: bool
    response_text: str


@dataclass
class McpTraceSummary:
    cold_start_ms: float | None = None
    tools_list_bytes: int = 0
    tools_list_chars: int = 0
    total_calls: int = 0
    unique_tools: list[str] = field(default_factory=list)
    total_batch_subcalls: int = 0
    total_payload_bytes: int = 0
    total_payload_chars: int = 0
    total_server_ms: float = 0.0
    truncated_count: int = 0
    error_count: int = 0
    empty_count: int = 0
    calls: list[McpCallRecord] = field(default_factory=list)


def parse_mcp_trace(trace_path: Path) -> McpTraceSummary:
    """Parse a *.mcp.jsonl trace file into a structured McpTraceSummary."""
    summary = McpTraceSummary()
    if not trace_path.is_file():
        return summary

    seen_tools: list[str] = []
    seq = 0
    with trace_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            ev = json.loads(line)
            kind = ev.get("event")
            if kind == "initialize_response":
                summary.cold_start_ms = ev.get("cold_start_ms")
            elif kind == "tools_list_response":
                summary.tools_list_bytes = int(ev.get("payload_bytes", 0))
                summary.tools_list_chars = int(ev.get("payload_chars", 0))
            elif kind == "tool_call":
                seq += 1
                tool = ev.get("tool_name", "")
                if tool and tool not in seen_tools:
                    seen_tools.append(tool)
                rec = McpCallRecord(
                    seq=seq,
                    timestamp_mono=float(ev.get("timestamp_mono", 0.0)),
                    tool_name=tool,
                    arguments=ev.get("arguments") or {},
                    batch_subcalls=int(ev.get("batch_subcalls", 0)),
                    latency_ms=float(ev.get("latency_ms", 0.0)),
                    payload_bytes=int(ev.get("payload_bytes", 0)),
                    payload_chars=int(ev.get("payload_chars", 0)),
                    truncated=bool(ev.get("truncated", False)),
                    is_error=bool(ev.get("is_error", False)),
                    is_empty=bool(ev.get("is_empty", False)),
                    response_text=str(ev.get("response_text", "")),
                )
                summary.calls.append(rec)
                summary.total_calls += 1
                summary.total_batch_subcalls += rec.batch_subcalls
                summary.total_payload_bytes += rec.payload_bytes
                summary.total_payload_chars += rec.payload_chars
                summary.total_server_ms += rec.latency_ms
                if rec.truncated:
                    summary.truncated_count += 1
                if rec.is_error:
                    summary.error_count += 1
                if rec.is_empty:
                    summary.empty_count += 1

    summary.unique_tools = seen_tools
    return summary


def run_proxy(target: str, target_args: list[str], log_path: Path, extra_env: dict[str, str] | None = None) -> int:
    """Run the stdio JSON-RPC 2.0 proxy until EOF."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    launch_mono = time.monotonic()

    child_env = os.environ.copy()
    if extra_env:
        child_env.update(extra_env)

    proc = subprocess.Popen(
        [target, *target_args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=sys.stderr,
        env=child_env,
        bufsize=0,
    )
    assert proc.stdin is not None and proc.stdout is not None

    lock = threading.Lock()
    pending: dict[Any, dict[str, Any]] = {}
    log_file = log_path.open("a", encoding="utf-8")

    def write_log(record: dict[str, Any]) -> None:
        with lock:
            log_file.write(json.dumps(record, ensure_ascii=False) + "\n")
            log_file.flush()

    def forward_stdin() -> None:
        try:
            while True:
                raw_line = sys.stdin.buffer.readline()
                if not raw_line:
                    break
                text = raw_line.decode("utf-8", errors="replace").strip()
                if text:
                    try:
                        msg = json.loads(text)
                        if isinstance(msg, dict) and "id" in msg and "method" in msg:
                            with lock:
                                pending[msg["id"]] = {
                                    "method": msg["method"],
                                    "params": msg.get("params") or {},
                                    "start_mono": time.monotonic(),
                                }
                    except Exception:
                        pass
                proc.stdin.write(raw_line)
                proc.stdin.flush()
        finally:
            try:
                proc.stdin.close()
            except Exception:
                pass

    def forward_stdout() -> None:
        while True:
            raw_line = proc.stdout.readline()
            if not raw_line:
                break
            now_mono = time.monotonic()
            text = raw_line.decode("utf-8", errors="replace").strip()
            if text:
                try:
                    msg = json.loads(text)
                    if isinstance(msg, dict) and "id" in msg:
                        with lock:
                            req = pending.pop(msg["id"], None)
                        if req is not None:
                            method = req["method"]
                            latency_ms = (now_mono - req["start_mono"]) * 1000.0
                            result = msg.get("result")
                            error = msg.get("error")
                            serialized = json.dumps(result if error is None else error, ensure_ascii=False)
                            payload_bytes = len(serialized.encode("utf-8"))
                            payload_chars = len(serialized)

                            if method == "initialize":
                                write_log({
                                    "event": "initialize_response",
                                    "timestamp_mono": now_mono,
                                    "cold_start_ms": round((now_mono - launch_mono) * 1000.0, 2),
                                    "latency_ms": round(latency_ms, 2),
                                })
                            elif method == "tools/list":
                                write_log({
                                    "event": "tools_list_response",
                                    "timestamp_mono": now_mono,
                                    "latency_ms": round(latency_ms, 2),
                                    "payload_bytes": payload_bytes,
                                    "payload_chars": payload_chars,
                                })
                            elif method == "tools/call":
                                params = req["params"]
                                tool_name = params.get("name", "")
                                arguments = params.get("arguments") or {}
                                batch_subcalls = (
                                    len(arguments.get("queries", []))
                                    if tool_name == "batch_query" and isinstance(arguments.get("queries"), list)
                                    else 0
                                )
                                resp_text = _extract_response_text(result) if error is None else json.dumps(error, ensure_ascii=False)
                                is_error = error is not None or (isinstance(result, dict) and bool(result.get("isError")))
                                truncated, is_empty = _detect_empty_and_truncated(tool_name, resp_text, result)
                                write_log({
                                    "event": "tool_call",
                                    "timestamp_mono": now_mono,
                                    "tool_name": tool_name,
                                    "arguments": arguments,
                                    "batch_subcalls": batch_subcalls,
                                    "latency_ms": round(latency_ms, 2),
                                    "payload_bytes": len(resp_text.encode("utf-8")),
                                    "payload_chars": len(resp_text),
                                    "truncated": truncated,
                                    "is_error": is_error,
                                    "is_empty": is_empty,
                                    "response_text": resp_text,
                                })
                except Exception:
                    pass
            sys.stdout.buffer.write(raw_line)
            sys.stdout.buffer.flush()

    t_in = threading.Thread(target=forward_stdin, daemon=True)
    t_out = threading.Thread(target=forward_stdout, daemon=True)
    t_in.start()
    t_out.start()
    t_out.join()
    rc = proc.wait()
    log_file.close()
    return rc


def main() -> None:
    parser = argparse.ArgumentParser(description="qrag MCP stdio spy proxy")
    parser.add_argument("--target", required=True, help="Path to qrag-mcp-server executable")
    parser.add_argument("--log", required=True, help="Output *.mcp.jsonl path")
    parser.add_argument("--target-arg", action="append", default=[], help="Extra arg for target")
    parser.add_argument("--set-env", action="append", default=[], help="KEY=VALUE env override for target")
    args = parser.parse_args()
    extra_env: dict[str, str] = {}
    for item in args.set_env:
        if "=" in item:
            k, v = item.split("=", 1)
            extra_env[k] = v
    raise SystemExit(run_proxy(args.target, args.target_arg, Path(args.log), extra_env=extra_env))


if __name__ == "__main__":
    main()
