# case_05b_db_lifecycle_switch — Multi-DB list_databases / set_active_databases / reset_active_databases

**Verdict:** `RETRIEVAL_MISS`  
**Version Label:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/05_negative_and_lifecycle.yaml`](../../../../tests/e2e/cases/05_negative_and_lifecycle.yaml)
- Input: [`inputs/pdfs/kestrel_x9_extra_trim.pdf`](../../../inputs/pdfs/kestrel_x9_extra_trim.pdf) (`sha256:15ad12b4c53e8819`)

## Prompt

```text
Using only the qrag MCP tools:
1. List available databases with `list_databases`.
2. Activate `kestrel-extra` using `set_active_databases` so you can query `AUX_TRIM_CRC_904`.
3. Retrieve the hex value of `AUX_TRIM_CRC_904`.
4. Call `reset_active_databases` when finished.
Return the exact JSON matching the schema.
```

## Expected vs Actual

| Field | Expected | Actual | Match | Grounded in MCP? |
| --- | --- | --- | --- | --- |
| `found` (`exact`) | `true` | `false` | FAIL | YES |
| `aux_trim_crc_904` (`hex_equal`) | `"0x5A3C"` | `""` | FAIL | NO |
| `reset_called` (`exact`) | `true` | `true` | PASS | YES |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 7 |
| Unique Tools | list_databases, set_active_databases, get_symbol_definition, search_code, search_docs, list_symbols, reset_active_databases |
| Batch Sub-Calls | 0 |
| Round-Trips | 6 |
| Retries | 0 |
| Payload Bytes / Chars | 12000 B / 12000 chars |
| Truncated / Error / Empty | 0 / 1 / 1 |
| Input Tokens | 25618 |
| Output Tokens | 2212 |
| Thinking Tokens | 1151 |
| Cache Read Tokens | 72418 |
| Total Tokens | 27830 |
| Wall Time (ms) | 25672.0 |
| Server Time (ms) | 532.0 |
| Cold Start (ms) | 421.0 |
| tools/list Schema (B/chars) | 2752 / 2752 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 88 | False | `[{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3325952}]` |
| 2 | `set_active_databases` | `{"versions": ["kestrel-extra"]}` | 0.0 | 159 | False | `{"code": -32603, "message": "Internal error: Unknown version(s) not in the globally active set: ['kestrel-extra']. Globally active versions: ['kestrel-main']"}` |
| 3 | `get_symbol_definition` | `{"symbol": "AUX_TRIM_CRC_904"}` | 16.0 | 48 | False | `{"error": "Symbol 'AUX_TRIM_CRC_904' not found"}` |
| 4 | `search_code` | `{"query": "AUX_TRIM_CRC_904"}` | 469.0 | 5225 | False | `{"results": [{"symbol_name": "ERR_SPI_FIFO_OVR_713", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel_s...` |
| 5 | `search_docs` | `{"query": "AUX_TRIM_CRC_904"}` | 47.0 | 6427 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 6 | `list_symbols` | `{"pattern": "AUX"}` | 0.0 | 15 | False | `{"symbols": []}` |
| 7 | `reset_active_databases` | `{}` | 0.0 | 38 | False | `{"active_databases": ["kestrel-main"]}` |

## Sandbox & Anti-Cheat Audit

- Isolation Mode: `Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings + PreToolUse hook`
- Non-SUT Tool Calls: `[]`
- Denied Attempts: `[]`
- Cheat Reasons: `[]`
- Missing Provenance Tokens: `['5A3C']`
- Missing Required Tools: `[]`
- Dev Canary Status: `PASS`

## Path Guardrails Audit

- **Allowed Paths:** `<SANDBOX>/agent-workspace/**`, `mcp(qrag/*)`
- **Blocked Path Patterns:** `D:/p/**`, `C:/Users/islam/orca/workspaces/**`, `C:/Users/islam/.qrag/**`, `C:/Users/islam/.gemini/**`, `C:/Users/islam/.local/**`, `C:/Users/islam/.orca/**`, `<SANDBOX>/{qrag_home,fixtures,src,venv,traces,agy_home,stage_docs}/**`
- **Guardrail Checks:** `16`
- **Guardrail Violations:** `0` (`[]`)
