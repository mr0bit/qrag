# case_02a_register_hex_and_bitfield_decode — Register hex lookup and bitfield decode for 0x000008A4

**Verdict:** `PASS_OVER_BUDGET`  
**Version Label:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/02_registers_bitfields.yaml`](../../../../cases/02_registers_bitfields.yaml)
- Input: [`inputs/pdfs/kestrel_x9_trm_registers.pdf`](../../../../inputs/pdfs/kestrel_x9_trm_registers.pdf) (`sha256:281654f85c10203d`)
- Input: [`inputs/code/kestrel_soc_x9_regs.h`](../../../../inputs/code/kestrel_soc_x9_regs.h) (`sha256:051a463c6f212cc9`)

## Prompt

```text
Using only the qrag MCP tools, look up register `KESTREL_PMU_FAULT_STAT` and decode the raw 32-bit value `0x000008A4` according to its bitfield specification.
Return the exact JSON matching the schema. Do not guess.
```

## Expected vs Actual

| Field | Expected | Actual | Match | Grounded in MCP? |
| --- | --- | --- | --- | --- |
| `found` (`exact`) | `true` | `true` | PASS | YES |
| `register_address` (`hex_equal`) | `"0x7A4001C8"` | `"0x7A4001C8"` | PASS | YES |
| `therm_trip` (`exact`) | `1` | `1` | PASS | YES |
| `rail_droop` (`exact`) | `5` | `5` | PASS | YES |
| `wdt_expired` (`exact`) | `1` | `1` | PASS | YES |
| `vref_lock` (`exact`) | `0` | `0` | PASS | YES |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 8 |
| Unique Tools | list_databases, search_docs, search_code, list_symbols |
| Batch Sub-Calls | 0 |
| Round-Trips | 5 |
| Retries | 0 |
| Payload Bytes / Chars | 28972 B / 28972 chars |
| Truncated / Error / Empty | 0 / 0 / 0 |
| Input Tokens | 28546 |
| Output Tokens | 3174 |
| Thinking Tokens | 2180 |
| Cache Read Tokens | 71410 |
| Total Tokens | 31720 |
| Wall Time (ms) | 26297.0 |
| Server Time (ms) | 702.0 |
| Cold Start (ms) | 406.0 |
| tools/list Schema (B/chars) | 2752 / 2752 |
| Budget Status | OVER BUDGET: mcp_calls=8 > 6 |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 88 | False | `[{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3325952}]` |
| 2 | `search_docs` | `{"query": "KESTREL_PMU_FAULT_STAT"}` | 468.0 | 6402 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_trm_registers.pdf", "doc_name": "kestrel_x9_trm_registers.pdf", "doc_revision": "", "do...` |
| 3 | `search_code` | `{"query": "KESTREL_PMU_FAULT_STAT"}` | 47.0 | 4656 | False | `{"results": [{"symbol_name": "KESTREL_PMU_FAULT_STAT", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_soc_x9_regs.h", "file_name": "kestrel_soc_x9_r...` |
| 4 | `search_code` | `{"query": "KESTREL_FAULT_WDT_EXPIRED"}` | 62.0 | 4578 | False | `{"results": [{"symbol_name": "KESTREL_FAULT_WDT_EXPIRED_MASK", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_soc_x9_regs.h", "file_name": "kestrel_...` |
| 5 | `search_docs` | `{"query": "KESTREL_PMU_FAULT_STAT THERM_TRIP RAIL_DROOP WDT_EXPIRED VREF_LOCK"}` | 63.0 | 6404 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_trm_registers.pdf", "doc_name": "kestrel_x9_trm_registers.pdf", "doc_revision": "", "do...` |
| 6 | `list_symbols` | `{"pattern": "KESTREL_FAULT"}` | 0.0 | 216 | False | `{"symbols": [{"name": "KESTREL_FAULT_RAIL_DROOP_MASK", "type": "macro", "language": "c", "file": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_soc_x9_regs.h", "...` |
| 7 | `list_symbols` | `{"pattern": "KESTREL_PMU"}` | 0.0 | 202 | False | `{"symbols": [{"name": "KESTREL_PMU_BASE", "type": "macro", "language": "c", "file": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_soc_x9_regs.h", "line": 7}]}` |
| 8 | `search_docs` | `{"query": "0x7A40_01C8 0x01C8 FAULT_STAT"}` | 62.0 | 6426 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_trm_registers.pdf", "doc_name": "kestrel_x9_trm_registers.pdf", "doc_revision": "", "do...` |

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
- **Guardrail Checks:** `15`
- **Guardrail Violations:** `0` (`[]`)
