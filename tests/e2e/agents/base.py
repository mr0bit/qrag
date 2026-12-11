"""Abstract interface for E2E agent runners."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tests.e2e.sandbox import SandboxEnv


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0
    cache_read_tokens: int = 0
    total_tokens: int = 0


@dataclass
class AgentRunResult:
    status: str  # "SUCCESS", "ERROR", "TIMEOUT"
    structured_output: dict[str, Any] | None
    raw_response: str
    wall_ms: float
    round_trips: int
    retries: int
    denied_attempts: list[str] = field(default_factory=list)
    non_sut_tool_calls: list[str] = field(default_factory=list)
    tokens: TokenUsage = field(default_factory=TokenUsage)
    isolation_mode: str = ""
    ndjson_path: Path | None = None
    mcp_trace_path: Path | None = None
    guardrail_log_path: Path | None = None
    error_message: str | None = None


class AgentRunner(ABC):
    """Interface for executing a single E2E prompt against an isolated sandbox."""

    @abstractmethod
    def preflight(self, sandbox: SandboxEnv, *, no_mcp: bool = False) -> str:
        """Verify agent isolation and return a description of the verified isolation mode."""

    @abstractmethod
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
        """Run a single benchmark prompt and return structured + profiling telemetry."""
