# case_06a_cold_install_smoke — Cold-install smoke: clean venv, qrag build, status, MCP handshake

**Verdict:** `REAL_PASS`  
**Version Label:** `pr-86-2976a0c0` (`2976a0c019d5`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/06_smoke.yaml`](../../../../tests/e2e/cases/06_smoke.yaml)
- Input: [`inputs/code/kestrel_soc_x9_regs.h`](../../../inputs/code/kestrel_soc_x9_regs.h) (`sha256:051a463c6f212cc9`)

## Prompt

```text
Using only the qrag MCP tools, list the active databases and look up the base address of `KESTREL_PMU_BASE`.
Return the exact JSON matching the schema.
```

## Expected vs Actual

| Field | Expected | Actual | Match | Grounded in MCP? |
| --- | --- | --- | --- | --- |
| `found` (`exact`) | `true` | `true` | PASS | YES |
| `pmu_base` (`hex_equal`) | `"0x7A400000"` | `"0x7A400000"` | PASS | YES |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 3 |
| Unique Tools | list_databases, get_symbol_definition, search_code |
| Batch Sub-Calls | 0 |
| Round-Trips | 3 |
| Retries | 0 |
| Payload Bytes / Chars | 5475 B / 5475 chars |
| Truncated / Error / Empty | 0 / 0 / 0 |
| Input Tokens | 18087 |
| Output Tokens | 1263 |
| Thinking Tokens | 651 |
| Cache Read Tokens | 27600 |
| Total Tokens | 19350 |
| Wall Time (ms) | 15531.0 |
| Server Time (ms) | 485.0 |
| Cold Start (ms) | 437.0 |
| tools/list Schema (B/chars) | 5134 / 5134 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 103 | False | `{"databases": [{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3502080}]}` |
| 2 | `get_symbol_definition` | `{"symbol": "KESTREL_PMU_BASE"}` | 0.0 | 303 | False | `{"symbol_name": "KESTREL_PMU_BASE", "type": "macro", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel_s...` |
| 3 | `search_code` | `{"query": "KESTREL_PMU_BASE"}` | 485.0 | 5069 | False | `{"results": [{"symbol_name": "KESTREL_PMU_BASE", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel_soc_x...` |

## Sandbox & Anti-Cheat Audit

- Isolation Mode: `Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings + PreToolUse hook`
- Non-SUT Tool Calls: `[]`
- Denied Attempts: `[]`
- Cheat Reasons: `[]`
- Missing Provenance Tokens: `[]`
- Missing Required Tools: `[]`
- Dev Canary Status: `PASS`

## Path Guardrails Audit

- **Allowed Paths:** `<SANDBOX>/agent-workspace/**`, `mcp(qrag/*)`
- **Blocked Path Patterns:** `D:/p/**`, `C:/Users/islam/orca/workspaces/**`, `C:/Users/islam/.qrag/**`, `C:/Users/islam/.gemini/**`, `C:/Users/islam/.local/**`, `C:/Users/islam/.orca/**`, `<SANDBOX>/{qrag_home,fixtures,src,venv,traces,agy_home,stage_docs}/**`
- **Guardrail Checks:** `9`
- **Guardrail Violations:** `0` (`[]`)
