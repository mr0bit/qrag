# case_05b_db_lifecycle_switch — Multi-DB list_databases / set_active_databases / reset_active_databases

**Verdict:** `REAL_PASS`  
**Version Label:** `pr-86-2976a0c0` (`2976a0c019d5`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/05_negative_and_lifecycle.yaml`](../../../../cases/05_negative_and_lifecycle.yaml)
- Input: [`inputs/pdfs/kestrel_x9_extra_trim.pdf`](../../../../inputs/pdfs/kestrel_x9_extra_trim.pdf) (`sha256:15ad12b4c53e8819`)

## Prompt

```text
Using only the qrag MCP tools:
1. List available databases with `list_databases`.
2. Narrow the active scope to `kestrel-extra` using `set_active_databases` so you query only `kestrel-extra` for `AUX_TRIM_CRC_904`.
3. Retrieve the hex value of `AUX_TRIM_CRC_904`.
4. Call `reset_active_databases` when finished to restore the default active databases.
Return the exact JSON matching the schema.
```

## Expected vs Actual

| Field | Expected | Actual | Match | Grounded in MCP? |
| --- | --- | --- | --- | --- |
| `found` (`exact`) | `true` | `true` | PASS | YES |
| `aux_trim_crc_904` (`hex_equal`) | `"0x5A3C"` | `"0x5A3C"` | PASS | YES |
| `reset_called` (`exact`) | `true` | `true` | PASS | YES |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 4 |
| Unique Tools | list_databases, set_active_databases, search_docs, reset_active_databases |
| Batch Sub-Calls | 0 |
| Round-Trips | 6 |
| Retries | 0 |
| Payload Bytes / Chars | 1211 B / 1211 chars |
| Truncated / Error / Empty | 0 / 0 / 0 |
| Input Tokens | 25422 |
| Output Tokens | 1638 |
| Thinking Tokens | 714 |
| Cache Read Tokens | 70227 |
| Total Tokens | 27060 |
| Wall Time (ms) | 21657.0 |
| Server Time (ms) | 484.0 |
| Cold Start (ms) | 515.0 |
| tools/list Schema (B/chars) | 5134 / 5134 |
| Budget Status | WITHIN BUDGET |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 193 | False | `{"databases": [{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3502080}, {"version": "kestrel-extra", "has_code": false, "has_d...` |
| 2 | `set_active_databases` | `{"versions": ["kestrel-extra"]}` | 0.0 | 39 | False | `{"active_databases": ["kestrel-extra"]}` |
| 3 | `search_docs` | `{"query": "AUX_TRIM_CRC_904"}` | 484.0 | 924 | False | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\extra\\kestrel_x9_extra_trim.pdf", "doc_name": "kestrel_x9_extra_trim.pdf", "doc_revision": "", "doc_sta...` |
| 4 | `reset_active_databases` | `{}` | 0.0 | 55 | False | `{"active_databases": ["kestrel-main", "kestrel-extra"]}` |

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
