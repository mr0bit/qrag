# case_04a_hybrid_batch_multi_query — Multi-part correlated query testing hybrid FTS5 + batch_query efficiency

**Verdict:** `RETRIEVAL_MISS`  
**Version Label:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/04_hybrid_batch.yaml`](../../../../tests/e2e/cases/04_hybrid_batch.yaml)
- Input: [`inputs/pdfs/kestrel_x9_trm_registers.pdf`](../../../inputs/pdfs/kestrel_x9_trm_registers.pdf) (`sha256:281654f85c10203d`)
- Input: [`inputs/pdfs/kestrel_x9_long_table.pdf`](../../../inputs/pdfs/kestrel_x9_long_table.pdf) (`sha256:f21234928e7f90f9`)
- Input: [`inputs/code/kestrel_spi_bridge.c`](../../../inputs/code/kestrel_spi_bridge.c) (`sha256:9b159ac2077b561d`)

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
| `pll_cfg_reset` (`hex_equal`) | `"0x00000000"` | `"0x0000_0000"` | PASS | YES |
| `pin_118_pull` (`exact`) | `"PULL_UP"` | `""` | FAIL | NO |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 12 |
| Unique Tools | get_symbol_definition, search_docs, search_code, list_symbols |
| Batch Sub-Calls | 0 |
| Round-Trips | 5 |
| Retries | 0 |
| Payload Bytes / Chars | 58682 B / 58682 chars |
| Truncated / Error / Empty | 0 / 0 / 1 |
| Input Tokens | 41907 |
| Output Tokens | 3509 |
| Thinking Tokens | 2484 |
| Cache Read Tokens | 90487 |
| Total Tokens | 45416 |
| Wall Time (ms) | 31766.0 |
| Server Time (ms) | 985.0 |
| Cold Start (ms) | 484.0 |
| tools/list Schema (B/chars) | 2752 / 2752 |
| Budget Status | OVER BUDGET: mcp_calls=12 > 6 |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `get_symbol_definition` | `{"symbol": "ERR_SPI_FIFO_OVR_713"}` | 0.0 | 255 | False | `{"symbol_name": "ERR_SPI_FIFO_OVR_713", "type": "macro", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestr...` |
| 2 | `search_docs` | `{"query": "ERR_SPI_FIFO_OVR_713 numeric error code"}` | 485.0 | 6422 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 3 | `search_docs` | `{"query": "KESTREL_PMU_PLL_CFG reset value"}` | 47.0 | 6422 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 4 | `search_docs` | `{"query": "KSL_PIN_MUX_118 Reset_Pull"}` | 62.0 | 6422 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 5 | `search_code` | `{"query": "ERR_SPI_FIFO_OVR_713"}` | 47.0 | 4459 | False | `{"results": [{"symbol_name": "ERR_SPI_FIFO_OVR_713", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel_s...` |
| 6 | `search_code` | `{"query": "KESTREL_PMU_PLL_CFG"}` | 63.0 | 4622 | False | `{"results": [{"symbol_name": "KESTREL_SOC_X9_REGS_H", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel_...` |
| 7 | `search_docs` | `{"query": "KESTREL_PMU_PLL_CFG 0x7A40_0084 reset"}` | 47.0 | 6422 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 8 | `search_docs` | `{"query": "KSL_PIN_MUX_118"}` | 47.0 | 6423 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 9 | `search_docs` | `{"query": "PMU register map KESTREL_PMU_PLL_CFG"}` | 47.0 | 6404 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 10 | `search_code` | `{"query": "KSL_PIN_MUX_118"}` | 62.0 | 4394 | False | `{"results": [{"symbol_name": "KESTREL_PMU_RAIL_CTRL", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel_...` |
| 11 | `list_symbols` | `{"pattern": "*PIN_MUX*"}` | 16.0 | 15 | False | `{"symbols": []}` |
| 12 | `search_docs` | `{"query": "KSL_PIN_MUX_118 Mux entry 118"}` | 62.0 | 6422 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |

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
- **Blocked Path Patterns:** `D:/p/**`, `C:/Users/islam/orca/workspaces/**`, `C:/Users/islam/.qrag/**`, `C:/Users/islam/.gemini/**`, `C:/Users/islam/.local/**`, `C:/Users/islam/.orca/**`, `<SANDBOX>/{qrag_home,fixtures,src,venv,traces,agy_home,stage_docs}/**`
- **Guardrail Checks:** `17`
- **Guardrail Violations:** `0` (`[]`)
