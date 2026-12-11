# case_02a_register_hex_and_bitfield_decode — Register hex lookup and bitfield decode for 0x000008A4

**Verdict:** `REAL_PASS`  
**Version Label:** `pr-86-2976a0c0` (`2976a0c019d5`, `qrag 0.2.0`)  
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
| MCP Calls | 2 |
| Unique Tools | lookup_register, search_code |
| Batch Sub-Calls | 0 |
| Round-Trips | 4 |
| Retries | 0 |
| Payload Bytes / Chars | 9492 B / 9492 chars |
| Truncated / Error / Empty | 0 / 0 / 0 |
| Input Tokens | 21854 |
| Output Tokens | 2113 |
| Thinking Tokens | 1684 |
| Cache Read Tokens | 42538 |
| Total Tokens | 23967 |
| Wall Time (ms) | 23188.0 |
| Server Time (ms) | 484.0 |
| Cold Start (ms) | 438.0 |
| tools/list Schema (B/chars) | 5134 / 5134 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `lookup_register` | `{"register_name": "KESTREL_PMU_FAULT_STAT", "value": "0x000008A4"}` | 16.0 | 4241 | False | `{"query": {"address": null, "base_address": null, "offset": null, "register_name": "KESTREL_PMU_FAULT_STAT", "soc": null}, "base_offset_candidates": [], "reg...` |
| 2 | `search_code` | `{"query": "7A40"}` | 468.0 | 5251 | False | `{"results": [{"symbol_name": "KESTREL_SOC_X9_REGS_H", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_soc_x9_regs.h", "file_name": "kestrel_soc_x9_re...` |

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
- **Guardrail Checks:** `6`
- **Guardrail Violations:** `0` (`[]`)
