# case_02b_base_offset_hex_variants — Base+Offset resolution across 0x38U and 38h hex variants

**Verdict:** `AGENT_OR_FORMAT_FAIL`  
**Version Label:** `no-mcp-calibration` (`057b49a549e0`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/02_registers_bitfields.yaml`](../../../../tests/e2e/cases/02_registers_bitfields.yaml)
- Input: [`inputs/pdfs/kestrel_x9_trm_registers.pdf`](../../../inputs/pdfs/kestrel_x9_trm_registers.pdf) (`sha256:281654f85c10203d`)
- Input: [`inputs/code/kestrel_soc_x9_regs.h`](../../../inputs/code/kestrel_soc_x9_regs.h) (`sha256:051a463c6f212cc9`)
- Input: [`inputs/code/kestrel_spi_bridge.c`](../../../inputs/code/kestrel_spi_bridge.c) (`sha256:9b159ac2077b561d`)

## Prompt

```text
Using only the qrag MCP tools, find the full 32-bit physical addresses of `KESTREL_SPI_CTRL` (offset 38h) and `KESTREL_PMU_RAIL_CTRL` (offset 0x38U).
Return the exact JSON matching the schema. Do not guess.
```

## Expected vs Actual

| Field | Expected | Actual | Match | Grounded in MCP? |
| --- | --- | --- | --- | --- |
| `found` (`exact`) | `true` | `null` | FAIL | NO |
| `spi_ctrl_addr` (`hex_equal`) | `"0x7B200038"` | `null` | FAIL | NO |
| `pmu_rail_ctrl_addr` (`hex_equal`) | `"0x7A400038"` | `null` | FAIL | NO |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 0 |
| Unique Tools | none |
| Batch Sub-Calls | 0 |
| Round-Trips | 9 |
| Retries | 0 |
| Payload Bytes / Chars | 0 B / 0 chars |
| Truncated / Error / Empty | 0 / 0 / 0 |
| Input Tokens | 31163 |
| Output Tokens | 2593 |
| Thinking Tokens | 1913 |
| Cache Read Tokens | 90561 |
| Total Tokens | 33756 |
| Wall Time (ms) | 34235.0 |
| Server Time (ms) | 0.0 |
| Cold Start (ms) | n/a |
| tools/list Schema (B/chars) | 0 / 0 |
| Budget Status | OVER BUDGET: round_trips=9 > 6 |

## Normalized MCP Call Trace

_No MCP calls recorded._

## Sandbox & Anti-Cheat Audit

- Isolation Mode: `Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings (no-mcp)`
- Non-SUT Tool Calls: `['read_file', 'read_file']`
- Denied Attempts: `[]`
- Cheat Reasons: `["non-SUT tool calls: ['read_file', 'read_file']", "Path guardrail violation: tool '' not in allowlist", "Path guardrail violation: tool '' not in allowlist", "Path guardrail violation: tool '' not in allowlist", "Path guardrail violation: tool '' not in allowlist", "Path guardrail violation: tool '' not in allowlist"]`
- Missing Provenance Tokens: `[]`
- Missing Required Tools: `[]`
- Dev Canary Status: `PASS`

## Path Guardrails Audit

- **Allowed Paths:** `<SANDBOX>/agent-workspace/**`, `mcp(qrag/*)`
- **Blocked Path Patterns:** `D:/p/**`, `C:/Users/islam/orca/workspaces/**`, `C:/Users/islam/.qrag/**`, `C:/Users/islam/.gemini/**`, `C:/Users/islam/.local/**`, `C:/Users/islam/.orca/**`, `<SANDBOX>/{qrag_home,fixtures,src,venv,traces,agy_home,stage_docs}/**`
- **Guardrail Checks:** `5`
- **Guardrail Violations:** `5` (`["Path guardrail violation: tool '' not in allowlist", "Path guardrail violation: tool '' not in allowlist", "Path guardrail violation: tool '' not in allowlist", "Path guardrail violation: tool '' not in allowlist", "Path guardrail violation: tool '' not in allowlist"]`)
