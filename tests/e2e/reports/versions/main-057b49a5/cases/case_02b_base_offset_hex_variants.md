# case_02b_base_offset_hex_variants — Base+Offset resolution across 0x38U and 38h hex variants

**Verdict:** `REAL_PASS`  
**Version Label:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)  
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
| `pmu_rail_ctrl_addr` (`hex_equal`) | `"0x7A400038"` | `"0x7A400038"` | PASS | NO |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 6 |
| Unique Tools | list_databases, search_docs, search_code, get_symbol_definition |
| Batch Sub-Calls | 0 |
| Round-Trips | 3 |
| Retries | 0 |
| Payload Bytes / Chars | 17903 B / 17903 chars |
| Truncated / Error / Empty | 0 / 0 / 0 |
| Input Tokens | 23011 |
| Output Tokens | 1928 |
| Thinking Tokens | 1122 |
| Cache Read Tokens | 26939 |
| Total Tokens | 24939 |
| Wall Time (ms) | 18547.0 |
| Server Time (ms) | 579.0 |
| Cold Start (ms) | 422.0 |
| tools/list Schema (B/chars) | 2752 / 2752 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 88 | False | `[{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3325952}]` |
| 2 | `search_docs` | `{"query": "KESTREL_SPI_CTRL offset 38h physical address base address"}` | 485.0 | 6422 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 3 | `search_docs` | `{"query": "KESTREL_PMU_RAIL_CTRL offset 0x38U physical address base address"}` | 63.0 | 6422 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 4 | `search_code` | `{"query": "KESTREL_SPI_CTRL KESTREL_PMU_RAIL_CTRL"}` | 31.0 | 4623 | False | `{"results": [{"symbol_name": "KESTREL_PMU_RAIL_CTRL", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel_...` |
| 5 | `get_symbol_definition` | `{"symbol": "KESTREL_SPI_CTRL"}` | 0.0 | 48 | False | `{"error": "Symbol 'KESTREL_SPI_CTRL' not found"}` |
| 6 | `get_symbol_definition` | `{"symbol": "KESTREL_PMU_RAIL_CTRL"}` | 0.0 | 300 | False | `{"symbol_name": "KESTREL_PMU_RAIL_CTRL", "type": "macro", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kest...` |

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
- **Guardrail Checks:** `12`
- **Guardrail Violations:** `0` (`[]`)
