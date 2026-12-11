# case_04a_hybrid_batch_multi_query — Multi-part correlated query testing hybrid FTS5 + batch_query efficiency

**Verdict:** `PASS_OVER_BUDGET`  
**Version Label:** `pr-86-2976a0c0` (`2976a0c019d5`, `qrag 0.2.0`)  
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
| `found` (`exact`) | `true` | `true` | PASS | YES |
| `spi_ovr_code` (`exact`) | `-713` | `-713` | PASS | YES |
| `pll_cfg_reset` (`hex_equal`) | `"0x00000000"` | `"0x0000_0000"` | PASS | YES |
| `pin_118_pull` (`exact`) | `"PULL_UP"` | `"PULL_UP"` | PASS | YES |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 2 |
| Unique Tools | batch_query, get_page_context |
| Batch Sub-Calls | 7 |
| Round-Trips | 6 |
| Retries | 0 |
| Payload Bytes / Chars | 72280 B / 72280 chars |
| Truncated / Error / Empty | 1 / 0 / 0 |
| Input Tokens | 46147 |
| Output Tokens | 2694 |
| Thinking Tokens | 1677 |
| Cache Read Tokens | 114324 |
| Total Tokens | 48841 |
| Wall Time (ms) | 27938.0 |
| Server Time (ms) | 1219.0 |
| Cold Start (ms) | 422.0 |
| tools/list Schema (B/chars) | 5134 / 5134 |
| Budget Status | OVER BUDGET: round_trips=6 > 5 |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `batch_query` | `{"queries": [{"args": {"query": "ERR_SPI_FIFO_OVR_713"}, "tool": "search_code"}, {"args": {"query": "ERR_SPI_FIFO_OVR_713"}, "tool": "search_docs"}, {"args": {"register_name": "KESTREL_PMU_PLL_CFG"}, "tool": "lookup_register"}, {"args": {"query": "KESTREL_PMU_PLL_CFG"}, "tool": "search_docs"}, {"args": {"register_name": "KSL_PIN_MUX_118"}, "tool": "lookup_register"}, {"args": {"query": "KSL_PIN_MUX_118"}, "tool": "search_docs"}, {"args": {"query": "KSL_PIN_MUX_118"}, "tool": "search_code"}]}` | 1219.0 | 69475 | True | `{"results": [{"index": 0, "tool": "search_code", "result": {"results": [{"symbol_name": "ERR_SPI_FIFO_OVR_713", "file_path": "<REPO>\\tests\\e2e\\inputs\\cod...` |
| 2 | `get_page_context` | `{"doc_name": "kestrel_x9_long_table.pdf", "padding_pages": 0, "page_number": 5}` | 0.0 | 2805 | False | `{"doc_name": "kestrel_x9_long_table.pdf", "source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_long_table.pdf", "requested_page": 5, "padding_pages": 0, "...` |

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
- **Guardrail Checks:** `10`
- **Guardrail Violations:** `0` (`[]`)
