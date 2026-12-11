# case_02b_base_offset_hex_variants — Base+Offset resolution across 0x38U and 38h hex variants

**Verdict:** `REAL_PASS`  
**Version Label:** `pr-86-2976a0c0` (`2976a0c019d5`, `qrag 0.2.0`)  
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
| `found` (`exact`) | `true` | `true` | PASS | YES |
| `spi_ctrl_addr` (`hex_equal`) | `"0x7B200038"` | `"0x7B200038"` | PASS | YES |
| `pmu_rail_ctrl_addr` (`hex_equal`) | `"0x7A400038"` | `"0x7A400038"` | PASS | YES |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 2 |
| Unique Tools | list_databases, batch_query |
| Batch Sub-Calls | 6 |
| Round-Trips | 5 |
| Retries | 0 |
| Payload Bytes / Chars | 58923 B / 58923 chars |
| Truncated / Error / Empty | 1 / 0 / 0 |
| Input Tokens | 40516 |
| Output Tokens | 2119 |
| Thinking Tokens | 1414 |
| Cache Read Tokens | 54266 |
| Total Tokens | 42635 |
| Wall Time (ms) | 22141.0 |
| Server Time (ms) | 1016.0 |
| Cold Start (ms) | 438.0 |
| tools/list Schema (B/chars) | 5134 / 5134 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 103 | False | `{"databases": [{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3502080}]}` |
| 2 | `batch_query` | `{"queries": [{"args": {"offset": "0x38", "register_name": "KESTREL_SPI_CTRL"}, "tool": "lookup_register"}, {"args": {"offset": "0x38", "register_name": "KESTREL_PMU_RAIL_CTRL"}, "tool": "lookup_register"}, {"args": {"query": "KESTREL_SPI_CTRL"}, "tool": "search_code"}, {"args": {"query": "KESTREL_PMU_RAIL_CTRL"}, "tool": "search_code"}, {"args": {"query": "KESTREL_SPI_CTRL 38h"}, "tool": "search_docs"}, {"args": {"query": "KESTREL_PMU_RAIL_CTRL 38h"}, "tool": "search_docs"}]}` | 1016.0 | 58820 | True | `{"results": [{"index": 0, "tool": "lookup_register", "result": {"query": {"address": null, "base_address": null, "offset": "0x38", "register_name": "KESTREL_...` |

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
