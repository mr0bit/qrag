# case_02a_register_hex_and_bitfield_decode — Register hex lookup and bitfield decode for 0x000008A4

**Verdict:** `REAL_PASS`  
**Version Label:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/02_registers_bitfields.yaml`](../../../../tests/e2e/cases/02_registers_bitfields.yaml)
- Input: [`inputs/pdfs/kestrel_x9_trm_registers.pdf`](../../../inputs/pdfs/kestrel_x9_trm_registers.pdf) (`sha256:281654f85c10203d`)
- Input: [`inputs/code/kestrel_soc_x9_regs.h`](../../../inputs/code/kestrel_soc_x9_regs.h) (`sha256:051a463c6f212cc9`)

## Prompt

```text
Using only the qrag MCP tools, look up register `KESTREL_PMU_FAULT_STAT` and decode the raw 32-bit value `0x000008A4` according to its bitfield specification.
Return the exact JSON matching the schema. Do not guess.
```

## Expected vs Actual

| Field | Expected | Actual | Match | Grounded in MCP? |
| --- | --- | --- | --- | --- |
| `found` (`exact`) | `true` | `true` | PASS | YES |
| `register_address` (`hex_equal`) | `"0x7A4001C8"` | `"0x7A4001C8"` | PASS | NO |
| `therm_trip` (`exact`) | `1` | `1` | PASS | YES |
| `rail_droop` (`exact`) | `5` | `5` | PASS | YES |
| `wdt_expired` (`exact`) | `1` | `1` | PASS | YES |
| `vref_lock` (`exact`) | `0` | `0` | PASS | YES |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 5 |
| Unique Tools | list_databases, search_docs, search_code |
| Batch Sub-Calls | 0 |
| Round-Trips | 4 |
| Retries | 0 |
| Payload Bytes / Chars | 22128 B / 22128 chars |
| Truncated / Error / Empty | 0 / 0 / 0 |
| Input Tokens | 26665 |
| Output Tokens | 2681 |
| Thinking Tokens | 2019 |
| Cache Read Tokens | 43583 |
| Total Tokens | 29346 |
| Wall Time (ms) | 23313.0 |
| Server Time (ms) | 657.0 |
| Cold Start (ms) | 422.0 |
| tools/list Schema (B/chars) | 2752 / 2752 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 16.0 | 88 | False | `[{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3325952}]` |
| 2 | `search_docs` | `{"query": "KESTREL_PMU_FAULT_STAT"}` | 516.0 | 6402 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 3 | `search_code` | `{"query": "KESTREL_PMU_FAULT_STAT"}` | 31.0 | 4656 | False | `{"results": [{"symbol_name": "KESTREL_PMU_FAULT_STAT", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel...` |
| 4 | `search_code` | `{"query": "KESTREL_FAULT_WDT_EXPIRED"}` | 47.0 | 4578 | False | `{"results": [{"symbol_name": "KESTREL_FAULT_WDT_EXPIRED_MASK", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\...` |
| 5 | `search_docs` | `{"query": "KESTREL_PMU_FAULT_STAT THERM_TRIP RAIL_DROOP WDT_EXPIRED VREF_LOCK"}` | 47.0 | 6404 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |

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
- **Guardrail Checks:** `10`
- **Guardrail Violations:** `0` (`[]`)
