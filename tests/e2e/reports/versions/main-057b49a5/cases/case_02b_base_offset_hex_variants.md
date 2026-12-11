# case_02b_base_offset_hex_variants — Base+Offset resolution across 0x38U and 38h hex variants

**Verdict:** `REAL_PASS`  
**Version Label:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/02_registers_bitfields.yaml`](../../../../cases/02_registers_bitfields.yaml)
- Input: [`inputs/pdfs/kestrel_x9_trm_registers.pdf`](../../../../inputs/pdfs/kestrel_x9_trm_registers.pdf) (`sha256:281654f85c10203d`)
- Input: [`inputs/code/kestrel_soc_x9_regs.h`](../../../../inputs/code/kestrel_soc_x9_regs.h) (`sha256:051a463c6f212cc9`)
- Input: [`inputs/code/kestrel_spi_bridge.c`](../../../../inputs/code/kestrel_spi_bridge.c) (`sha256:9b159ac2077b561d`)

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
| Unique Tools | list_databases, search_code, search_docs, get_symbol_definition |
| Batch Sub-Calls | 0 |
| Round-Trips | 4 |
| Retries | 0 |
| Payload Bytes / Chars | 17903 B / 17903 chars |
| Truncated / Error / Empty | 0 / 0 / 0 |
| Input Tokens | 23551 |
| Output Tokens | 2085 |
| Thinking Tokens | 1177 |
| Cache Read Tokens | 47006 |
| Total Tokens | 25636 |
| Wall Time (ms) | 19609.0 |
| Server Time (ms) | 641.0 |
| Cold Start (ms) | 422.0 |
| tools/list Schema (B/chars) | 2752 / 2752 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 88 | False | `[{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3325952}]` |
| 2 | `search_code` | `{"query": "KESTREL_SPI_CTRL KESTREL_PMU_RAIL_CTRL"}` | 500.0 | 4623 | False | `{"results": [{"symbol_name": "KESTREL_PMU_RAIL_CTRL", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_soc_x9_regs.h", "file_name": "kestrel_soc_x9_re...` |
| 3 | `search_docs` | `{"query": "KESTREL_SPI_CTRL KESTREL_PMU_RAIL_CTRL base address memory map"}` | 63.0 | 6423 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_trm_registers.pdf", "doc_name": "kestrel_x9_trm_registers.pdf", "doc_revision": "", "do...` |
| 4 | `get_symbol_definition` | `{"symbol": "KESTREL_SPI_CTRL"}` | 0.0 | 48 | False | `{"error": "Symbol 'KESTREL_SPI_CTRL' not found"}` |
| 5 | `get_symbol_definition` | `{"symbol": "KESTREL_PMU_RAIL_CTRL"}` | 16.0 | 300 | False | `{"symbol_name": "KESTREL_PMU_RAIL_CTRL", "type": "macro", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_soc_x9_regs.h", "line_start": 11, "line_end...` |
| 6 | `search_docs` | `{"query": "KESTREL_PMU_RAIL_CTRL 0x7A40_0000 PMU base address"}` | 62.0 | 6421 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_trm_registers.pdf", "doc_name": "kestrel_x9_trm_registers.pdf", "doc_revision": "", "do...` |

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
- **Guardrail Checks:** `13`
- **Guardrail Violations:** `0` (`[]`)
