# case_05b_db_lifecycle_switch — Multi-DB list_databases / set_active_databases / reset_active_databases

**Verdict:** `RETRIEVAL_MISS`  
**Version Label:** `pr-86-2976a0c0` (`2976a0c019d5`, `qrag 0.2.0`)  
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
| MCP Calls | 6 |
| Unique Tools | list_databases, set_active_databases, lookup_register, search_docs, search_code, reset_active_databases |
| Batch Sub-Calls | 0 |
| Round-Trips | 6 |
| Retries | 0 |
| Payload Bytes / Chars | 24498 B / 24498 chars |
| Truncated / Error / Empty | 1 / 1 / 0 |
| Input Tokens | 46969 |
| Output Tokens | 2321 |
| Thinking Tokens | 1334 |
| Cache Read Tokens | 51878 |
| Total Tokens | 49290 |
| Wall Time (ms) | 26453.0 |
| Server Time (ms) | 548.0 |
| Cold Start (ms) | 438.0 |
| tools/list Schema (B/chars) | 5134 / 5134 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 103 | False | `{"databases": [{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3502080}]}` |
| 2 | `set_active_databases` | `{"versions": ["kestrel-extra"]}` | 0.0 | 159 | False | `{"code": -32603, "message": "Internal error: Unknown version(s) not in the globally active set: ['kestrel-extra']. Globally active versions: ['kestrel-main']"}` |
| 3 | `lookup_register` | `{"register_name": "AUX_TRIM_CRC_904"}` | 0.0 | 213 | False | `{"query": {"address": null, "base_address": null, "offset": null, "register_name": "AUX_TRIM_CRC_904", "soc": null}, "base_offset_candidates": [], "registers...` |
| 4 | `search_docs` | `{"query": "AUX_TRIM_CRC_904"}` | 485.0 | 18292 | True | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\2976a0c0-03a387ec\\stage_docs\\main\\kes...` |
| 5 | `search_code` | `{"query": "AUX_TRIM_CRC_904"}` | 63.0 | 5693 | False | `{"results": [{"symbol_name": "ERR_SPI_FIFO_OVR_713", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel_s...` |
| 6 | `reset_active_databases` | `{}` | 0.0 | 38 | False | `{"active_databases": ["kestrel-main"]}` |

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
- **Guardrail Checks:** `14`
- **Guardrail Violations:** `0` (`[]`)
