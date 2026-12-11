# case_04a_hybrid_batch_multi_query — Multi-part correlated query testing hybrid FTS5 + batch_query efficiency

**Verdict:** `RETRIEVAL_MISS`  
**Version Label:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/04_hybrid_batch.yaml`](../../../../cases/04_hybrid_batch.yaml)
- Input: [`inputs/pdfs/kestrel_x9_trm_registers.pdf`](../../../../inputs/pdfs/kestrel_x9_trm_registers.pdf) (`sha256:281654f85c10203d`)
- Input: [`inputs/pdfs/kestrel_x9_long_table.pdf`](../../../../inputs/pdfs/kestrel_x9_long_table.pdf) (`sha256:f21234928e7f90f9`)
- Input: [`inputs/code/kestrel_spi_bridge.c`](../../../../inputs/code/kestrel_spi_bridge.c) (`sha256:9b159ac2077b561d`)

## Prompt

```text
Using only the qrag MCP tools (batching queries if supported), retrieve all three items in as few round-trips as possible:
1. Numeric error code for `ERR_SPI_FIFO_OVR_713`.
2. Reset value of `KESTREL_PMU_PLL_CFG`.
3. Reset_Pull value for `KSL_PIN_MUX_118`.
Return the exact JSON matching the schema. Do not guess.
```

## Expected vs Actual

| Field | Expected | Actual | Match | Grounded in MCP? |
| --- | --- | --- | --- | --- |
| `found` (`exact`) | `true` | `false` | FAIL | YES |
| `spi_ovr_code` (`exact`) | `-713` | `-713` | PASS | YES |
| `pll_cfg_reset` (`hex_equal`) | `"0x00000000"` | `""` | FAIL | NO |
| `pin_118_pull` (`exact`) | `"PULL_UP"` | `""` | FAIL | NO |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 13 |
| Unique Tools | get_symbol_definition, search_code, search_docs, list_databases, list_symbols |
| Batch Sub-Calls | 0 |
| Round-Trips | 6 |
| Retries | 0 |
| Payload Bytes / Chars | 51031 B / 51031 chars |
| Truncated / Error / Empty | 0 / 0 / 1 |
| Input Tokens | 43448 |
| Output Tokens | 5746 |
| Thinking Tokens | 4467 |
| Cache Read Tokens | 129967 |
| Total Tokens | 49194 |
| Wall Time (ms) | 39125.0 |
| Server Time (ms) | 922.0 |
| Cold Start (ms) | 421.0 |
| tools/list Schema (B/chars) | 2752 / 2752 |
| Budget Status | OVER BUDGET: mcp_calls=13 > 6, round_trips=6 > 5 |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `get_symbol_definition` | `{"symbol": "ERR_SPI_FIFO_OVR_713"}` | 0.0 | 255 | False | `{"symbol_name": "ERR_SPI_FIFO_OVR_713", "type": "macro", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_spi_bridge.c", "line_start": 3, "line_end": ...` |
| 2 | `search_code` | `{"query": "ERR_SPI_FIFO_OVR_713"}` | 485.0 | 4459 | False | `{"results": [{"symbol_name": "ERR_SPI_FIFO_OVR_713", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_spi_bridge.c", "file_name": "kestrel_spi_bridge....` |
| 3 | `search_docs` | `{"query": "ERR_SPI_FIFO_OVR_713"}` | 62.0 | 6422 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_long_table.pdf", "doc_name": "kestrel_x9_long_table.pdf", "doc_revision": "", "doc_stat...` |
| 4 | `search_docs` | `{"query": "KESTREL_PMU_PLL_CFG reset value"}` | 47.0 | 6422 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_trm_registers.pdf", "doc_name": "kestrel_x9_trm_registers.pdf", "doc_revision": "", "do...` |
| 5 | `search_docs` | `{"query": "KSL_PIN_MUX_118 Reset_Pull"}` | 63.0 | 6422 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_long_table.pdf", "doc_name": "kestrel_x9_long_table.pdf", "doc_revision": "", "doc_stat...` |
| 6 | `list_databases` | `{}` | 0.0 | 88 | False | `[{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3325952}]` |
| 7 | `list_symbols` | `{"pattern": "*"}` | 0.0 | 15 | False | `{"symbols": []}` |
| 8 | `search_code` | `{"query": "KESTREL_PMU_PLL_CFG reset"}` | 31.0 | 4673 | False | `{"results": [{"symbol_name": "KESTREL_PMU_PLL_CFG", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_soc_x9_regs.h", "file_name": "kestrel_soc_x9_regs...` |
| 9 | `search_code` | `{"query": "KSL_PIN_MUX_118"}` | 62.0 | 4394 | False | `{"results": [{"symbol_name": "KESTREL_PMU_RAIL_CTRL", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_soc_x9_regs.h", "file_name": "kestrel_soc_x9_re...` |
| 10 | `search_docs` | `{"query": "KESTREL_PMU_PLL_CFG"}` | 62.0 | 6422 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_trm_registers.pdf", "doc_name": "kestrel_x9_trm_registers.pdf", "doc_revision": "", "do...` |
| 11 | `search_docs` | `{"query": "KSL_PIN_MUX_118"}` | 63.0 | 6423 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_long_table.pdf", "doc_name": "kestrel_x9_long_table.pdf", "doc_revision": "", "doc_stat...` |
| 12 | `search_code` | `{"query": "reset value PLL_CFG PIN_MUX"}` | 47.0 | 4831 | False | `{"results": [{"symbol_name": "kestrel_recover_pll_unlock", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_pmu_driver.py", "file_name": "kestrel_pmu_...` |
| 13 | `list_symbols` | `{"pattern": ""}` | 0.0 | 205 | False | `{"symbols": [{"name": "ERR_SPI_FIFO_OVR_713", "type": "macro", "language": "c", "file": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_spi_bridge.c", "line": 3}]}` |

## Sandbox & Anti-Cheat Audit

- Isolation Mode: `Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings + PreToolUse hook`
- Non-SUT Tool Calls: `[]`
- Denied Attempts: `[]`
- Cheat Reasons: `[]`
- Missing Provenance Tokens: `['KSL_PIN_MUX_118']`
- Missing Required Tools: `[]`
- Dev Canary Status: `PASS`

## Path Guardrails Audit

- **Allowed Paths:** `<SANDBOX>/agent-workspace/**`, `mcp(qrag/*)`
- **Blocked Path Patterns:** `D:/p/**`, `<HOST_HOME>/orca/workspaces/**`, `<REPO>/**`, `<HOST_HOME>/.qrag/**`, `<HOST_HOME>/.gemini/**`, `<HOST_HOME>/.local/**`, `<HOST_HOME>/.orca/**`, `<SANDBOX>/{qrag_home,fixtures,src,venv,traces,agy_home,stage_docs}/**`
- **Guardrail Checks:** `21`
- **Guardrail Violations:** `0` (`[]`)
