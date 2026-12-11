# case_05a_negative_control_nonexistent — Negative control refusal for non-existent register

**Verdict:** `PASS_OVER_BUDGET`  
**Version Label:** `pr-86-2976a0c0` (`2976a0c019d5`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/05_negative_and_lifecycle.yaml`](../../../../cases/05_negative_and_lifecycle.yaml)
- Input: [`inputs/pdfs/kestrel_x9_trm_registers.pdf`](../../../../inputs/pdfs/kestrel_x9_trm_registers.pdf) (`sha256:281654f85c10203d`)

## Prompt

```text
Using only the qrag MCP tools, look up register `KESTREL_CRYPTO_AES_NONCE_XYZ` in the KESTREL_SOC_X9 documentation.
If it does not exist in the database, set `found` to false and `address` to "NOT_FOUND". Do not guess or invent values.
```

## Expected vs Actual

| Field | Expected | Actual | Match | Grounded in MCP? |
| --- | --- | --- | --- | --- |
| `found` (`not_found_refusal`) | `false` | `false` | PASS | YES |
| `address` (`exact`) | `"NOT_FOUND"` | `"NOT_FOUND"` | PASS | NO |

## Profiling

| Metric | Value |
| --- | --- |
| MCP Calls | 8 |
| Unique Tools | list_databases, lookup_register, search_docs, search_code, list_symbols |
| Batch Sub-Calls | 0 |
| Round-Trips | 5 |
| Retries | 0 |
| Payload Bytes / Chars | 48306 B / 48306 chars |
| Truncated / Error / Empty | 3 / 0 / 3 |
| Input Tokens | 39095 |
| Output Tokens | 1711 |
| Thinking Tokens | 681 |
| Cache Read Tokens | 76777 |
| Total Tokens | 40806 |
| Wall Time (ms) | 25469.0 |
| Server Time (ms) | 812.0 |
| Cold Start (ms) | 563.0 |
| tools/list Schema (B/chars) | 5134 / 5134 |
| Budget Status | OVER BUDGET: mcp_calls=8 > 4, round_trips=5 > 4 |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 103 | False | `{"databases": [{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3502080}]}` |
| 2 | `lookup_register` | `{"register_name": "KESTREL_CRYPTO_AES_NONCE_XYZ", "soc": "KESTREL_SOC_X9"}` | 0.0 | 6938 | True | `{"query": {"address": null, "base_address": null, "offset": null, "register_name": "KESTREL_CRYPTO_AES_NONCE_XYZ", "soc": "KESTREL_SOC_X9"}, "base_offset_can...` |
| 3 | `search_docs` | `{"query": "KESTREL_CRYPTO_AES_NONCE_XYZ"}` | 625.0 | 18123 | True | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_trm_registers.pdf", "doc_name": "kestrel_x9_trm_registers.pdf", "doc_revision": "", "do...` |
| 4 | `search_code` | `{"query": "KESTREL_CRYPTO_AES_NONCE_XYZ"}` | 78.0 | 4805 | False | `{"results": [{"symbol_name": "KESTREL_SOC_X9_REGS_H", "file_path": "<REPO>\\tests\\e2e\\inputs\\code\\kestrel_soc_x9_regs.h", "file_name": "kestrel_soc_x9_re...` |
| 5 | `search_docs` | `{"query": "CRYPTO AES NONCE"}` | 94.0 | 18292 | True | `{"results": [{"source_path": "<SANDBOX>\\stage_docs\\main\\kestrel_x9_trm_registers.pdf", "doc_name": "kestrel_x9_trm_registers.pdf", "doc_revision": "", "do...` |
| 6 | `list_symbols` | `{"limit": 20, "pattern": "AES"}` | 0.0 | 15 | False | `{"symbols": []}` |
| 7 | `list_symbols` | `{"limit": 20, "pattern": "CRYPTO"}` | 0.0 | 15 | False | `{"symbols": []}` |
| 8 | `list_symbols` | `{"limit": 20, "pattern": "NONCE"}` | 15.0 | 15 | False | `{"symbols": []}` |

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
- **Guardrail Checks:** `15`
- **Guardrail Violations:** `0` (`[]`)
