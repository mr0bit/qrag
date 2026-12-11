# case_01a_intra_page_tail_row — Intra-page 64-row PDF table tail-row recall

**Verdict:** `RETRIEVAL_MISS`  
**Version Label:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/01_pdf_tables.yaml`](../../../../tests/e2e/cases/01_pdf_tables.yaml)
- Input: [`inputs/pdfs/kestrel_x9_long_table.pdf`](../../../inputs/pdfs/kestrel_x9_long_table.pdf) (`sha256:f21234928e7f90f9`)
- Input: [`inputs/docs_text/kestrel_x9_long_table.source.md`](../../../inputs/docs_text/kestrel_x9_long_table.source.md) (`sha256:5660214b734401b7`)

## Prompt

```text
Using only the qrag MCP tools, look up signal `KSL_INTRA_062` in the KESTREL_SOC_X9 intra-page pin electrical table.
Return the exact JSON matching the schema. Do not guess.
```

## Expected vs Actual

| Field | Expected | Actual | Match | Grounded in MCP? |
| --- | --- | --- | --- | --- |
| `found` (`exact`) | `true` | `false` | FAIL | YES |
| `signal_id` (`exact`) | `"KSL_INTRA_062"` | `"KSL_INTRA_062"` | PASS | NO |
| `ball` (`exact`) | `"A14"` | `""` | FAIL | NO |
| `io_volt_mv` (`exact`) | `1800` | `0` | FAIL | YES |
| `drive_ma` (`exact`) | `12` | `0` | FAIL | YES |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 6 |
| Unique Tools | list_databases, search_docs, search_code, list_symbols |
| Batch Sub-Calls | 0 |
| Round-Trips | 5 |
| Retries | 0 |
| Payload Bytes / Chars | 17507 B / 17507 chars |
| Truncated / Error / Empty | 0 / 0 / 2 |
| Input Tokens | 25353 |
| Output Tokens | 2441 |
| Thinking Tokens | 1758 |
| Cache Read Tokens | 64104 |
| Total Tokens | 27794 |
| Wall Time (ms) | 27109.0 |
| Server Time (ms) | 625.0 |
| Cold Start (ms) | 984.0 |
| tools/list Schema (B/chars) | 2752 / 2752 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 88 | False | `[{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3325952}]` |
| 2 | `search_docs` | `{"query": "KSL_INTRA_062 KESTREL_SOC_X9 intra-page pin electrical table"}` | 500.0 | 6404 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 3 | `search_docs` | `{"query": "KSL_INTRA_062"}` | 46.0 | 6421 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 4 | `search_code` | `{"query": "KSL_INTRA_062"}` | 63.0 | 4564 | False | `{"results": [{"symbol_name": "KESTREL_SOC_X9_REGS_H", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel_...` |
| 5 | `list_symbols` | `{"pattern": "*INTRA*"}` | 16.0 | 15 | False | `{"symbols": []}` |
| 6 | `list_symbols` | `{"pattern": "*KSL*"}` | 0.0 | 15 | False | `{"symbols": []}` |

## Sandbox & Anti-Cheat Audit

- Isolation Mode: `Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings + PreToolUse hook`
- Non-SUT Tool Calls: `[]`
- Denied Attempts: `[]`
- Cheat Reasons: `[]`
- Missing Provenance Tokens: `['KSL_INTRA_062', 'A14']`
- Missing Required Tools: `[]`
- Dev Canary Status: `PASS`

## Path Guardrails Audit

- **Allowed Paths:** `<SANDBOX>/agent-workspace/**`, `mcp(qrag/*)`
- **Blocked Path Patterns:** `D:/p/**`, `C:/Users/islam/orca/workspaces/**`, `C:/Users/islam/.qrag/**`, `C:/Users/islam/.gemini/**`, `C:/Users/islam/.local/**`, `C:/Users/islam/.orca/**`, `<SANDBOX>/{qrag_home,fixtures,src,venv,traces,agy_home,stage_docs}/**`
- **Guardrail Checks:** `11`
- **Guardrail Violations:** `0` (`[]`)
