# case_03a_code_docs_pll_unlock — Code + Docs cross-reference for ERR_KESTREL_PLL_UNLOCK_492

**Verdict:** `PASS_OVER_BUDGET`  
**Version Label:** `pr-86-2976a0c0` (`2976a0c019d5`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/03_code_docs_crossref.yaml`](../../../../cases/03_code_docs_crossref.yaml)
- Input: [`inputs/code/kestrel_pmu_driver.py`](../../../../inputs/code/kestrel_pmu_driver.py) (`sha256:8e4e0ae604faabca`)
- Input: [`inputs/pdfs/kestrel_x9_trm_registers.pdf`](../../../../inputs/pdfs/kestrel_x9_trm_registers.pdf) (`sha256:281654f85c10203d`)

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
| MCP Calls | 5 |
| Unique Tools | list_databases, search_code, search_docs, get_symbol_definition |
| Batch Sub-Calls | 0 |
| Round-Trips | 7 |
| Retries | 0 |
| Payload Bytes / Chars | 28789 B / 28789 chars |
| Truncated / Error / Empty | 1 / 0 / 0 |
| Input Tokens | 33302 |
| Output Tokens | 1921 |
| Thinking Tokens | 1135 |
| Cache Read Tokens | 109065 |
| Total Tokens | 35223 |
| Wall Time (ms) | 24109.0 |
| Server Time (ms) | 609.0 |
| Cold Start (ms) | 421.0 |
| tools/list Schema (B/chars) | 5134 / 5134 |
| Budget Status | OVER BUDGET: round_trips=7 > 6 |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 103 | False | `{"databases": [{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3502080}]}` |
| 2 | `search_code` | `{"query": "ERR_KESTREL_PLL_UNLOCK_492"}` | 500.0 | 5150 | False | `{"results": [{"symbol_name": "kestrel_recover_pll_unlock", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_pmu_driver.py", "file_name": "kestrel_pmu_...` |
| 3 | `search_docs` | `{"query": "ERR_KESTREL_PLL_UNLOCK_492"}` | 62.0 | 18312 | True | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_trm_registers.pdf", "doc_name": "kestrel_x9_trm_registers.pdf", "doc_revision": "", "do...` |
| 4 | `get_symbol_definition` | `{"symbol": "ERR_KESTREL_PLL_UNLOCK_492"}` | 0.0 | 58 | False | `{"error": "Symbol 'ERR_KESTREL_PLL_UNLOCK_492' not found"}` |
| 5 | `search_code` | `{"query": "ERR_KESTREL_PLL_UNLOCK_492 ="}` | 47.0 | 5166 | False | `{"results": [{"symbol_name": "kestrel_recover_pll_unlock", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_pmu_driver.py", "file_name": "kestrel_pmu_...` |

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
- **Blocked Path Patterns:** `D:/p/**`, `<HOST_HOME>/orca/workspaces/**`, `<REPO>/**`, `<HOST_HOME>/.qrag/**`, `<HOST_HOME>/.gemini/**`, `<HOST_HOME>/.local/**`, `<HOST_HOME>/.orca/**`, `<SANDBOX>/{qrag_home,fixtures,src,venv,traces,agy_home,stage_docs}/**`
- **Guardrail Checks:** `11`
- **Guardrail Violations:** `0` (`[]`)
