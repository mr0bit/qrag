# case_03b_messy_layout_calibration — Messy PDF layout calibration constants recall

**Verdict:** `REAL_PASS`  
**Version Label:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/03_code_docs_crossref.yaml`](../../../../cases/03_code_docs_crossref.yaml)
- Input: [`inputs/pdfs/kestrel_x9_messy_layout.pdf`](../../../../inputs/pdfs/kestrel_x9_messy_layout.pdf) (`sha256:e7a557790d07d6d2`)
- Input: [`inputs/docs_text/kestrel_x9_messy_layout.source.md`](../../../../inputs/docs_text/kestrel_x9_messy_layout.source.md) (`sha256:a9b84da0e3f5452f`)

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
| MCP Calls | 3 |
| Unique Tools | list_databases, search_docs, search_code |
| Batch Sub-Calls | 0 |
| Round-Trips | 3 |
| Retries | 0 |
| Payload Bytes / Chars | 11256 B / 11256 chars |
| Truncated / Error / Empty | 0 / 0 / 0 |
| Input Tokens | 19612 |
| Output Tokens | 1476 |
| Thinking Tokens | 917 |
| Cache Read Tokens | 26506 |
| Total Tokens | 21088 |
| Wall Time (ms) | 15906.0 |
| Server Time (ms) | 532.0 |
| Cold Start (ms) | 437.0 |
| tools/list Schema (B/chars) | 2752 / 2752 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 88 | False | `[{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3325952}]` |
| 2 | `search_docs` | `{"query": "KESTREL_SOC_X9 Analog Calibration Errata ADC_GAIN_CAL_Q12 TEMP_SLOPE_MV_C"}` | 485.0 | 6404 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_messy_layout.pdf", "doc_name": "kestrel_x9_messy_layout.pdf", "doc_revision": "", "doc_...` |
| 3 | `search_code` | `{"query": "ADC_GAIN_CAL_Q12 TEMP_SLOPE_MV_C"}` | 47.0 | 4764 | False | `{"results": [{"symbol_name": "KESTREL_FAULT_THERM_TRIP_MASK", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_soc_x9_regs.h", "file_name": "kestrel_s...` |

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
- **Guardrail Checks:** `8`
- **Guardrail Violations:** `0` (`[]`)
