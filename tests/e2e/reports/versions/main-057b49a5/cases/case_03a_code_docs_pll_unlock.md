# case_03a_code_docs_pll_unlock — Code + Docs cross-reference for ERR_KESTREL_PLL_UNLOCK_492

**Verdict:** `PASS_OVER_BUDGET`  
**Version Label:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)  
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
| MCP Calls | 7 |
| Unique Tools | list_databases, search_code, search_docs, get_symbol_definition, list_symbols |
| Batch Sub-Calls | 0 |
| Round-Trips | 5 |
| Retries | 0 |
| Payload Bytes / Chars | 22306 B / 22306 chars |
| Truncated / Error / Empty | 0 / 0 / 1 |
| Input Tokens | 27660 |
| Output Tokens | 2264 |
| Thinking Tokens | 1342 |
| Cache Read Tokens | 62654 |
| Total Tokens | 29924 |
| Wall Time (ms) | 26781.0 |
| Server Time (ms) | 796.0 |
| Cold Start (ms) | 485.0 |
| tools/list Schema (B/chars) | 2752 / 2752 |
| Budget Status | OVER BUDGET: mcp_calls=7 > 6 |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 15.0 | 88 | False | `[{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3325952}]` |
| 2 | `search_code` | `{"query": "ERR_KESTREL_PLL_UNLOCK_492"}` | 531.0 | 4670 | False | `{"results": [{"symbol_name": "kestrel_recover_pll_unlock", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_pmu_driver.py", "file_name": "kestrel_pmu_...` |
| 3 | `search_docs` | `{"query": "ERR_KESTREL_PLL_UNLOCK_492"}` | 125.0 | 6423 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_trm_registers.pdf", "doc_name": "kestrel_x9_trm_registers.pdf", "doc_revision": "", "do...` |
| 4 | `get_symbol_definition` | `{"symbol": "ERR_KESTREL_PLL_UNLOCK_492"}` | 0.0 | 58 | False | `{"error": "Symbol 'ERR_KESTREL_PLL_UNLOCK_492' not found"}` |
| 5 | `search_docs` | `{"query": "PLL_RST_N pulse duration microseconds unlock recovery"}` | 78.0 | 6422 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_trm_registers.pdf", "doc_name": "kestrel_x9_trm_registers.pdf", "doc_revision": "", "do...` |
| 6 | `list_symbols` | `{"pattern": "*"}` | 0.0 | 15 | False | `{"symbols": []}` |
| 7 | `search_code` | `{"query": "ERR_KESTREL_PLL_UNLOCK_492 constant value definition"}` | 47.0 | 4630 | False | `{"results": [{"symbol_name": "kestrel_recover_pll_unlock", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_pmu_driver.py", "file_name": "kestrel_pmu_...` |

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
- **Guardrail Checks:** `14`
- **Guardrail Violations:** `0` (`[]`)
