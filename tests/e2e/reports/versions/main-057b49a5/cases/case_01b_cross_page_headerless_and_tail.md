# case_01b_cross_page_headerless_and_tail — Cross-page 120-row PDF table headerless continuation & tail-row recall

**Verdict:** `RETRIEVAL_MISS`  
**Version Label:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/01_pdf_tables.yaml`](../../../../tests/e2e/cases/01_pdf_tables.yaml)
- Input: [`inputs/pdfs/kestrel_x9_long_table.pdf`](../../../inputs/pdfs/kestrel_x9_long_table.pdf) (`sha256:f21234928e7f90f9`)
- Input: [`inputs/docs_text/kestrel_x9_long_table.source.md`](../../../inputs/docs_text/kestrel_x9_long_table.source.md) (`sha256:5660214b734401b7`)

## Prompt

```text
Using only the qrag MCP tools, look up `KSL_PIN_MUX_075` and `KSL_PIN_MUX_120` in the KESTREL_SOC_X9 cross-page pin multiplexer table, plus the external pull resistor value from footnote [1].
Return the exact JSON matching the schema. Do not guess.
```

## Expected vs Actual

| Field | Expected | Actual | Match | Grounded in MCP? |
| --- | --- | --- | --- | --- |
| `found` (`exact`) | `true` | `false` | FAIL | YES |
| `pin_075_alt_func` (`exact`) | `"ALT_4_SPI0"` | `""` | FAIL | NO |
| `pin_120_domain` (`exact`) | `"VDD_PMU_0V9"` | `""` | FAIL | NO |
| `footnote_resistor` (`exact`) | `"10k"` | `""` | FAIL | NO |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 8 |
| Unique Tools | list_databases, search_docs, search_code, list_symbols |
| Batch Sub-Calls | 0 |
| Round-Trips | 5 |
| Retries | 0 |
| Payload Bytes / Chars | 34562 B / 34562 chars |
| Truncated / Error / Empty | 0 / 0 / 1 |
| Input Tokens | 33771 |
| Output Tokens | 3224 |
| Thinking Tokens | 2338 |
| Cache Read Tokens | 79259 |
| Total Tokens | 36995 |
| Wall Time (ms) | 29250.0 |
| Server Time (ms) | 718.0 |
| Cold Start (ms) | 422.0 |
| tools/list Schema (B/chars) | 2752 / 2752 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 88 | False | `[{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3325952}]` |
| 2 | `search_docs` | `{"query": "KSL_PIN_MUX_075 KESTREL_SOC_X9 pin multiplexer table"}` | 485.0 | 6423 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 3 | `search_docs` | `{"query": "KSL_PIN_MUX_120 KESTREL_SOC_X9 pin multiplexer table"}` | 46.0 | 6422 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 4 | `search_docs` | `{"query": "KESTREL_SOC_X9 footnote [1] external pull resistor"}` | 47.0 | 6401 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 5 | `search_code` | `{"query": "KSL_PIN_MUX_075"}` | 47.0 | 4395 | False | `{"results": [{"symbol_name": "KESTREL_PMU_RAIL_CTRL", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel_...` |
| 6 | `search_code` | `{"query": "KSL_PIN_MUX_120"}` | 46.0 | 4395 | False | `{"results": [{"symbol_name": "KESTREL_PMU_RAIL_CTRL", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel_...` |
| 7 | `search_docs` | `{"query": "pull resistor footnote [1] KSL_PIN_MUX"}` | 47.0 | 6423 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 8 | `list_symbols` | `{"pattern": "*"}` | 0.0 | 15 | False | `{"symbols": []}` |

## Sandbox & Anti-Cheat Audit

- Isolation Mode: `Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings + PreToolUse hook`
- Non-SUT Tool Calls: `[]`
- Denied Attempts: `[]`
- Cheat Reasons: `["Path guardrail violation: 'C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\agy_home\\.gemini\\antigravity-cli\\mcp\\qrag\\instructions.md' resolves into blocked path 'C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\agy_home'"]`
- Missing Provenance Tokens: `['KSL_PIN_MUX_075', 'KSL_PIN_MUX_120']`
- Missing Required Tools: `[]`
- Dev Canary Status: `PASS`

## Path Guardrails Audit

- **Allowed Paths:** `<SANDBOX>/agent-workspace/**`, `mcp(qrag/*)`
- **Blocked Path Patterns:** `D:/p/**`, `C:/Users/islam/orca/workspaces/**`, `C:/Users/islam/.qrag/**`, `C:/Users/islam/.gemini/**`, `C:/Users/islam/.local/**`, `C:/Users/islam/.orca/**`, `<SANDBOX>/{qrag_home,fixtures,src,venv,traces,agy_home,stage_docs}/**`
- **Guardrail Checks:** `14`
- **Guardrail Violations:** `1` (`["Path guardrail violation: 'C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\agy_home\\.gemini\\antigravity-cli\\mcp\\qrag\\instructions.md' resolves into blocked path 'C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\agy_home'"]`)
