# case_03b_messy_layout_calibration — Messy PDF layout calibration constants recall

**Verdict:** `REAL_PASS`  
**Version Label:** `pr-86-2976a0c0` (`2976a0c019d5`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/03_code_docs_crossref.yaml`](../../../../tests/e2e/cases/03_code_docs_crossref.yaml)
- Input: [`inputs/pdfs/kestrel_x9_messy_layout.pdf`](../../../inputs/pdfs/kestrel_x9_messy_layout.pdf) (`sha256:e7a557790d07d6d2`)
- Input: [`inputs/docs_text/kestrel_x9_messy_layout.source.md`](../../../inputs/docs_text/kestrel_x9_messy_layout.source.md) (`sha256:a9b84da0e3f5452f`)

## Prompt

```text
Using only the qrag MCP tools, look up the nominal values for `ADC_GAIN_CAL_Q12` and `TEMP_SLOPE_MV_C` in the KESTREL_SOC_X9 Analog Calibration & Errata sheet.
Return the exact JSON matching the schema. Do not guess.
```

## Expected vs Actual

| Field | Expected | Actual | Match | Grounded in MCP? |
| --- | --- | --- | --- | --- |
| `found` (`exact`) | `true` | `true` | PASS | YES |
| `adc_gain_cal_q12` (`numeric_tolerance`) | `1.0472` | `1.0472` | PASS | YES |
| `temp_slope_mv_c` (`numeric_tolerance`) | `-2.14` | `-2.14` | PASS | YES |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 4 |
| Unique Tools | list_databases, search_docs, search_code, get_page_context |
| Batch Sub-Calls | 0 |
| Round-Trips | 5 |
| Retries | 0 |
| Payload Bytes / Chars | 24654 B / 24654 chars |
| Truncated / Error / Empty | 1 / 0 / 0 |
| Input Tokens | 28818 |
| Output Tokens | 1274 |
| Thinking Tokens | 794 |
| Cache Read Tokens | 67605 |
| Total Tokens | 30092 |
| Wall Time (ms) | 19516.0 |
| Server Time (ms) | 531.0 |
| Cold Start (ms) | 563.0 |
| tools/list Schema (B/chars) | 5134 / 5134 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 103 | False | `{"databases": [{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3502080}]}` |
| 2 | `search_docs` | `{"query": "ADC_GAIN_CAL_Q12 TEMP_SLOPE_MV_C KESTREL_SOC_X9"}` | 484.0 | 18234 | True | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\2976a0c0-03a387ec\\stage_docs\\main\\kes...` |
| 3 | `search_code` | `{"query": "ADC_GAIN_CAL_Q12 TEMP_SLOPE_MV_C"}` | 47.0 | 5265 | False | `{"results": [{"symbol_name": "KESTREL_FAULT_THERM_TRIP_MASK", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\...` |
| 4 | `get_page_context` | `{"doc_name": "kestrel_x9_messy_layout.pdf", "padding_pages": 1, "page_number": 1}` | 0.0 | 1052 | False | `{"doc_name": "kestrel_x9_messy_layout.pdf", "source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\2976a0c0-0...` |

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
- **Guardrail Checks:** `7`
- **Guardrail Violations:** `0` (`[]`)
