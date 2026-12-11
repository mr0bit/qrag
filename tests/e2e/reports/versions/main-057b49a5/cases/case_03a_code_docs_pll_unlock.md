# case_03a_code_docs_pll_unlock — Code + Docs cross-reference for ERR_KESTREL_PLL_UNLOCK_492

**Verdict:** `REAL_PASS`  
**Version Label:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/03_code_docs_crossref.yaml`](../../../../tests/e2e/cases/03_code_docs_crossref.yaml)
- Input: [`inputs/code/kestrel_pmu_driver.py`](../../../inputs/code/kestrel_pmu_driver.py) (`sha256:8e4e0ae604faabca`)
- Input: [`inputs/pdfs/kestrel_x9_trm_registers.pdf`](../../../inputs/pdfs/kestrel_x9_trm_registers.pdf) (`sha256:281654f85c10203d`)

## Prompt

```text
Using only the qrag MCP tools, cross-reference `ERR_KESTREL_PLL_UNLOCK_492` across both the driver code and the TRM documentation.
Return the numeric error code, the Python recovery function name, and the required PLL_RST_N pulse duration in microseconds.
```

## Expected vs Actual

| Field | Expected | Actual | Match | Grounded in MCP? |
| --- | --- | --- | --- | --- |
| `found` (`exact`) | `true` | `true` | PASS | YES |
| `error_code` (`exact`) | `-492` | `-492` | PASS | YES |
| `driver_function` (`exact`) | `"kestrel_recover_pll_unlock"` | `"kestrel_recover_pll_unlock"` | PASS | YES |
| `pulse_duration_us` (`numeric_tolerance`) | `120` | `120` | PASS | YES |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 4 |
| Unique Tools | list_databases, search_code, search_docs |
| Batch Sub-Calls | 0 |
| Round-Trips | 4 |
| Retries | 0 |
| Payload Bytes / Chars | 15851 B / 15851 chars |
| Truncated / Error / Empty | 0 / 0 / 0 |
| Input Tokens | 22521 |
| Output Tokens | 2066 |
| Thinking Tokens | 1362 |
| Cache Read Tokens | 46163 |
| Total Tokens | 24587 |
| Wall Time (ms) | 19766.0 |
| Server Time (ms) | 624.0 |
| Cold Start (ms) | 422.0 |
| tools/list Schema (B/chars) | 2752 / 2752 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 88 | False | `[{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3325952}]` |
| 2 | `search_code` | `{"query": "ERR_KESTREL_PLL_UNLOCK_492"}` | 515.0 | 4670 | False | `{"results": [{"symbol_name": "kestrel_recover_pll_unlock", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kes...` |
| 3 | `search_docs` | `{"query": "ERR_KESTREL_PLL_UNLOCK_492 PLL_RST_N"}` | 47.0 | 6423 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 4 | `search_code` | `{"query": "ERR_KESTREL_PLL_UNLOCK_492 = -492 kestrel_pmu_driver.py"}` | 62.0 | 4670 | False | `{"results": [{"symbol_name": "KESTREL_PMU_PLL_CFG", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel_so...` |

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
- **Guardrail Checks:** `10`
- **Guardrail Violations:** `0` (`[]`)
