# case_01a_intra_page_tail_row — Intra-page 64-row PDF table tail-row recall

**Verdict:** `REAL_PASS`  
**Version Label:** `pr-86-2976a0c0` (`2976a0c019d5`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/01_pdf_tables.yaml`](../../../../cases/01_pdf_tables.yaml)
- Input: [`inputs/pdfs/kestrel_x9_long_table.pdf`](../../../../inputs/pdfs/kestrel_x9_long_table.pdf) (`sha256:f21234928e7f90f9`)
- Input: [`inputs/docs_text/kestrel_x9_long_table.source.md`](../../../../inputs/docs_text/kestrel_x9_long_table.source.md) (`sha256:5660214b734401b7`)

## Prompt

```text
Using only the qrag MCP tools, look up signal `KSL_INTRA_062` in the KESTREL_SOC_X9 intra-page pin electrical table.
Return the exact JSON matching the schema. Do not guess.
```

## Expected vs Actual

| Field | Expected | Actual | Match | Grounded in MCP? |
| --- | --- | --- | --- | --- |
| `found` (`exact`) | `true` | `true` | PASS | YES |
| `signal_id` (`exact`) | `"KSL_INTRA_062"` | `"KSL_INTRA_062"` | PASS | YES |
| `ball` (`exact`) | `"A14"` | `"A14"` | PASS | YES |
| `io_volt_mv` (`exact`) | `1800` | `1800` | PASS | YES |
| `drive_ma` (`exact`) | `12` | `12` | PASS | YES |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 4 |
| Unique Tools | list_databases, search_docs, get_page_context |
| Batch Sub-Calls | 0 |
| Round-Trips | 5 |
| Retries | 0 |
| Payload Bytes / Chars | 45001 B / 45001 chars |
| Truncated / Error / Empty | 2 / 0 / 0 |
| Input Tokens | 39665 |
| Output Tokens | 1732 |
| Thinking Tokens | 841 |
| Cache Read Tokens | 73926 |
| Total Tokens | 41397 |
| Wall Time (ms) | 21000.0 |
| Server Time (ms) | 626.0 |
| Cold Start (ms) | 1672.0 |
| tools/list Schema (B/chars) | 5134 / 5134 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 103 | False | `{"databases": [{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3502080}]}` |
| 2 | `search_docs` | `{"query": "KSL_INTRA_062"}` | 547.0 | 18143 | True | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_long_table.pdf", "doc_name": "kestrel_x9_long_table.pdf", "doc_revision": "", "doc_stat...` |
| 3 | `search_docs` | `{"query": "KESTREL_SOC_X9 intra-page pin electrical table"}` | 79.0 | 18462 | True | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_trm_registers.pdf", "doc_name": "kestrel_x9_trm_registers.pdf", "doc_revision": "", "do...` |
| 4 | `get_page_context` | `{"doc_name": "kestrel_x9_long_table.pdf", "padding_pages": 0, "page_number": 1}` | 0.0 | 8293 | False | `{"doc_name": "kestrel_x9_long_table.pdf", "source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_long_table.pdf", "requested_page": 1, "padding_pages": 0, "...` |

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
