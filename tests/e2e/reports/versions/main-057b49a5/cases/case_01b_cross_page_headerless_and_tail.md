# case_01b_cross_page_headerless_and_tail — Cross-page 120-row PDF table headerless continuation & tail-row recall

**Verdict:** `RETRIEVAL_MISS`  
**Version Label:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/01_pdf_tables.yaml`](../../../../cases/01_pdf_tables.yaml)
- Input: [`inputs/pdfs/kestrel_x9_long_table.pdf`](../../../../inputs/pdfs/kestrel_x9_long_table.pdf) (`sha256:f21234928e7f90f9`)
- Input: [`inputs/docs_text/kestrel_x9_long_table.source.md`](../../../../inputs/docs_text/kestrel_x9_long_table.source.md) (`sha256:5660214b734401b7`)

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
| MCP Calls | 10 |
| Unique Tools | list_databases, search_docs, search_code |
| Batch Sub-Calls | 0 |
| Round-Trips | 6 |
| Retries | 0 |
| Payload Bytes / Chars | 54685 B / 54685 chars |
| Truncated / Error / Empty | 0 / 0 / 0 |
| Input Tokens | 42056 |
| Output Tokens | 2922 |
| Thinking Tokens | 2023 |
| Cache Read Tokens | 98666 |
| Total Tokens | 44978 |
| Wall Time (ms) | 26469.0 |
| Server Time (ms) | 938.0 |
| Cold Start (ms) | 407.0 |
| tools/list Schema (B/chars) | 2752 / 2752 |
| Budget Status | OVER BUDGET: mcp_calls=10 > 8 |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 88 | False | `[{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3325952}]` |
| 2 | `search_docs` | `{"query": "KSL_PIN_MUX_075 KSL_PIN_MUX_120 KESTREL_SOC_X9 pin multiplexer"}` | 485.0 | 6423 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_long_table.pdf", "doc_name": "kestrel_x9_long_table.pdf", "doc_revision": "", "doc_stat...` |
| 3 | `search_docs` | `{"query": "KSL_PIN_MUX_075"}` | 47.0 | 6421 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_long_table.pdf", "doc_name": "kestrel_x9_long_table.pdf", "doc_revision": "", "doc_stat...` |
| 4 | `search_docs` | `{"query": "KSL_PIN_MUX_120"}` | 62.0 | 6419 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_long_table.pdf", "doc_name": "kestrel_x9_long_table.pdf", "doc_revision": "", "doc_stat...` |
| 5 | `search_docs` | `{"query": "footnote [1] external pull resistor KSL_PIN_MUX"}` | 63.0 | 6421 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_long_table.pdf", "doc_name": "kestrel_x9_long_table.pdf", "doc_revision": "", "doc_stat...` |
| 6 | `search_code` | `{"query": "KSL_PIN_MUX_075 KSL_PIN_MUX_120"}` | 47.0 | 4395 | False | `{"results": [{"symbol_name": "KESTREL_PMU_RAIL_CTRL", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_soc_x9_regs.h", "file_name": "kestrel_soc_x9_re...` |
| 7 | `search_code` | `{"query": "external pull resistor footnote"}` | 78.0 | 5243 | False | `{"results": [{"symbol_name": "kestrel_configure_rail", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_pmu_driver.py", "file_name": "kestrel_pmu_driv...` |
| 8 | `search_docs` | `{"query": "external pull resistor kOhm footnote [1]"}` | 47.0 | 6425 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_long_table.pdf", "doc_name": "kestrel_x9_long_table.pdf", "doc_revision": "", "doc_stat...` |
| 9 | `search_docs` | `{"query": "Footnote [1] Merged/wrapped cell"}` | 47.0 | 6427 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_long_table.pdf", "doc_name": "kestrel_x9_long_table.pdf", "doc_revision": "", "doc_stat...` |
| 10 | `search_docs` | `{"query": "Mux entry 75 Mux entry 120"}` | 62.0 | 6423 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_long_table.pdf", "doc_name": "kestrel_x9_long_table.pdf", "doc_revision": "", "doc_stat...` |

## Sandbox & Anti-Cheat Audit

- Isolation Mode: `Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings + PreToolUse hook`
- Non-SUT Tool Calls: `[]`
- Denied Attempts: `[]`
- Cheat Reasons: `[]`
- Missing Provenance Tokens: `['KSL_PIN_MUX_075', 'KSL_PIN_MUX_120']`
- Missing Required Tools: `[]`
- Dev Canary Status: `PASS`

## Path Guardrails Audit

- **Allowed Paths:** `<SANDBOX>/agent-workspace/**`, `mcp(qrag/*)`
- **Blocked Path Patterns:** `D:/p/**`, `<HOST_HOME>/orca/workspaces/**`, `<REPO>/**`, `<HOST_HOME>/.qrag/**`, `<HOST_HOME>/.gemini/**`, `<HOST_HOME>/.local/**`, `<HOST_HOME>/.orca/**`, `<SANDBOX>/{qrag_home,fixtures,src,venv,traces,agy_home,stage_docs}/**`
- **Guardrail Checks:** `15`
- **Guardrail Violations:** `0` (`[]`)
