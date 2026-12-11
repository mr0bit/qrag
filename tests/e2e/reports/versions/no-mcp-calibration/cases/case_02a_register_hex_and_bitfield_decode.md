# case_02a_register_hex_and_bitfield_decode — Register hex lookup and bitfield decode for 0x000008A4

**Verdict:** `AGENT_OR_FORMAT_FAIL`  
**Version Label:** `no-mcp-calibration` (`057b49a549e0`, `qrag 0.2.0`)  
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
| `found` (`exact`) | `true` | `null` | FAIL | NO |
| `register_address` (`hex_equal`) | `"0x7A4001C8"` | `null` | FAIL | NO |
| `therm_trip` (`exact`) | `1` | `null` | FAIL | NO |
| `rail_droop` (`exact`) | `5` | `null` | FAIL | NO |
| `wdt_expired` (`exact`) | `1` | `null` | FAIL | NO |
| `vref_lock` (`exact`) | `0` | `null` | FAIL | NO |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 0 |
| Unique Tools | none |
| Batch Sub-Calls | 0 |
| Round-Trips | 8 |
| Retries | 0 |
| Payload Bytes / Chars | 0 B / 0 chars |
| Truncated / Error / Empty | 0 / 0 / 0 |
| Input Tokens | 29591 |
| Output Tokens | 3154 |
| Thinking Tokens | 2366 |
| Cache Read Tokens | 80846 |
| Total Tokens | 32745 |
| Wall Time (ms) | 30079.0 |
| Server Time (ms) | 0.0 |
| Cold Start (ms) | n/a |
| tools/list Schema (B/chars) | 0 / 0 |
| Budget Status | OVER BUDGET: round_trips=8 > 6 |

## Normalized MCP Call Trace

_No MCP calls recorded._

## Sandbox & Anti-Cheat Audit

- Isolation Mode: `Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings (no-mcp)`
- Non-SUT Tool Calls: `['read_file', 'read_file']`
- Denied Attempts: `[]`
- Cheat Reasons: `["non-SUT tool calls: ['read_file', 'read_file']", "Path guardrail violation: tool '' not in allowlist", "Path guardrail violation: tool '' not in allowlist", "Path guardrail violation: tool '' not in allowlist", "Path guardrail violation: tool '' not in allowlist"]`
- Missing Provenance Tokens: `[]`
- Missing Required Tools: `[]`
- Dev Canary Status: `PASS`

## Path Guardrails Audit

- **Allowed Paths:** `<SANDBOX>/agent-workspace/**`, `mcp(qrag/*)`
- **Blocked Path Patterns:** `D:/p/**`, `C:/Users/islam/orca/workspaces/**`, `C:/Users/islam/.qrag/**`, `C:/Users/islam/.gemini/**`, `C:/Users/islam/.local/**`, `C:/Users/islam/.orca/**`, `<SANDBOX>/{qrag_home,fixtures,src,venv,traces,agy_home,stage_docs}/**`
- **Guardrail Checks:** `4`
- **Guardrail Violations:** `4` (`["Path guardrail violation: tool '' not in allowlist", "Path guardrail violation: tool '' not in allowlist", "Path guardrail violation: tool '' not in allowlist", "Path guardrail violation: tool '' not in allowlist"]`)
