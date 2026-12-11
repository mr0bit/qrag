# case_01b_cross_page_headerless_and_tail — Cross-page 120-row PDF table headerless continuation & tail-row recall

**Verdict:** `REAL_PASS`  
**Version Label:** `pr-86-2976a0c0` (`2976a0c019d5`, `qrag 0.2.0`)  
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
| `found` (`exact`) | `true` | `true` | PASS | YES |
| `pin_075_alt_func` (`exact`) | `"ALT_4_SPI0"` | `"ALT_4_SPI0"` | PASS | YES |
| `pin_120_domain` (`exact`) | `"VDD_PMU_0V9"` | `"VDD_PMU_0V9"` | PASS | YES |
| `footnote_resistor` (`exact`) | `"10k"` | `"10k"` | PASS | YES |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 5 |
| Unique Tools | list_databases, search_docs, get_page_context |
| Batch Sub-Calls | 0 |
| Round-Trips | 5 |
| Retries | 0 |
| Payload Bytes / Chars | 60135 B / 60135 chars |
| Truncated / Error / Empty | 3 / 0 / 0 |
| Input Tokens | 47330 |
| Output Tokens | 2157 |
| Thinking Tokens | 1055 |
| Cache Read Tokens | 84086 |
| Total Tokens | 49487 |
| Wall Time (ms) | 22734.0 |
| Server Time (ms) | 624.0 |
| Cold Start (ms) | 422.0 |
| tools/list Schema (B/chars) | 5134 / 5134 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 103 | False | `{"databases": [{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3502080}]}` |
| 2 | `search_docs` | `{"query": "KESTREL_SOC_X9 KSL_PIN_MUX_075 KSL_PIN_MUX_120"}` | 484.0 | 18259 | True | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\2976a0c0-03a387ec\\stage_docs\\main\\kes...` |
| 3 | `search_docs` | `{"query": "KSL_PIN_MUX_120"}` | 62.0 | 18315 | True | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\2976a0c0-03a387ec\\stage_docs\\main\\kes...` |
| 4 | `search_docs` | `{"query": "KSL_PIN_MUX_075"}` | 78.0 | 18312 | True | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\2976a0c0-03a387ec\\stage_docs\\main\\kes...` |
| 5 | `get_page_context` | `{"doc_name": "kestrel_x9_long_table.pdf", "padding_pages": 1, "page_number": 5}` | 0.0 | 5146 | False | `{"doc_name": "kestrel_x9_long_table.pdf", "source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\2976a0c0-03a...` |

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
- **Guardrail Checks:** `13`
- **Guardrail Violations:** `0` (`[]`)
