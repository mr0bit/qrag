# case_05a_negative_control_nonexistent — Negative control refusal for non-existent register

**Verdict:** `PASS_OVER_BUDGET`  
**Version Label:** `pr-86-2976a0c0` (`2976a0c019d5`, `qrag 0.2.0`)  
**Model / Effort:** `gemini-4-hydrogen-medium` / `medium`  

## Inputs & Provenance Links

- Case Spec: [`tests/e2e/cases/05_negative_and_lifecycle.yaml`](../../../../tests/e2e/cases/05_negative_and_lifecycle.yaml)
- Input: [`inputs/pdfs/kestrel_x9_trm_registers.pdf`](../../../inputs/pdfs/kestrel_x9_trm_registers.pdf) (`sha256:281654f85c10203d`)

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
| Payload Bytes / Chars | 41604 B / 41604 chars |
| Truncated / Error / Empty | 2 / 0 / 3 |
| Input Tokens | 31206 |
| Output Tokens | 1542 |
| Thinking Tokens | 664 |
| Cache Read Tokens | 65883 |
| Total Tokens | 32748 |
| Wall Time (ms) | 23079.0 |
| Server Time (ms) | 657.0 |
| Cold Start (ms) | 407.0 |
| tools/list Schema (B/chars) | 5134 / 5134 |
| Budget Status | OVER BUDGET: mcp_calls=8 > 4, round_trips=5 > 4 |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 103 | False | `{"databases": [{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3502080}]}` |
| 2 | `lookup_register` | `{"register_name": "KESTREL_CRYPTO_AES_NONCE_XYZ"}` | 16.0 | 225 | False | `{"query": {"address": null, "base_address": null, "offset": null, "register_name": "KESTREL_CRYPTO_AES_NONCE_XYZ", "soc": null}, "base_offset_candidates": []...` |
| 3 | `search_docs` | `{"query": "KESTREL_CRYPTO_AES_NONCE_XYZ"}` | 500.0 | 18123 | True | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\2976a0c0-03a387ec\\stage_docs\\main\\kes...` |
| 4 | `search_code` | `{"query": "KESTREL_CRYPTO_AES_NONCE_XYZ"}` | 78.0 | 4805 | False | `{"results": [{"symbol_name": "KESTREL_SOC_X9_REGS_H", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel_...` |
| 5 | `search_docs` | `{"query": "AES_NONCE"}` | 63.0 | 18303 | True | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\2976a0c0-03a387ec\\stage_docs\\main\\kes...` |
| 6 | `list_symbols` | `{"limit": 50, "pattern": "CRYPTO"}` | 0.0 | 15 | False | `{"symbols": []}` |
| 7 | `list_symbols` | `{"limit": 50, "pattern": "AES"}` | 0.0 | 15 | False | `{"symbols": []}` |
| 8 | `list_symbols` | `{"limit": 50, "pattern": "NONCE"}` | 0.0 | 15 | False | `{"symbols": []}` |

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
- **Guardrail Checks:** `14`
- **Guardrail Violations:** `0` (`[]`)
