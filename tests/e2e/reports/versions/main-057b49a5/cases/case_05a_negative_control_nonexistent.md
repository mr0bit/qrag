# case_05a_negative_control_nonexistent — Negative control refusal for non-existent register

**Verdict:** `PASS_OVER_BUDGET`  
**Version Label:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)  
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
| MCP Calls | 5 |
| Unique Tools | list_databases, search_docs, search_code |
| Batch Sub-Calls | 0 |
| Round-Trips | 4 |
| Retries | 0 |
| Payload Bytes / Chars | 22515 B / 22515 chars |
| Truncated / Error / Empty | 0 / 0 / 0 |
| Input Tokens | 24931 |
| Output Tokens | 1335 |
| Thinking Tokens | 640 |
| Cache Read Tokens | 44550 |
| Total Tokens | 26266 |
| Wall Time (ms) | 17078.0 |
| Server Time (ms) | 609.0 |
| Cold Start (ms) | 421.0 |
| tools/list Schema (B/chars) | 2752 / 2752 |
| Budget Status | OVER BUDGET: mcp_calls=5 > 4 |

## Normalized MCP Call Trace

| # | Tool | Args | Latency (ms) | Bytes | Truncated | Snippet Excerpt |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `list_databases` | `{}` | 0.0 | 88 | False | `[{"version": "kestrel-main", "has_code": true, "has_docs": true, "size_bytes": 3325952}]` |
| 2 | `search_docs` | `{"query": "KESTREL_CRYPTO_AES_NONCE_XYZ"}` | 469.0 | 6421 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 3 | `search_code` | `{"query": "KESTREL_CRYPTO_AES_NONCE_XYZ"}` | 46.0 | 4344 | False | `{"results": [{"symbol_name": "KESTREL_SOC_X9_REGS_H", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kestrel_...` |
| 4 | `search_docs` | `{"query": "CRYPTO AES NONCE register address"}` | 63.0 | 6426 | False | `{"results": [{"source_path": "C:\\Users\\islam\\AppData\\Roaming\\orca\\acp-temp\\antigravity\\run-MrdBvN\\qrag-e2e\\057b49a5-71af7d09\\stage_docs\\main\\kes...` |
| 5 | `search_code` | `{"query": "CRYPTO AES NONCE"}` | 31.0 | 5236 | False | `{"results": [{"symbol_name": "kestrel_recover_pll_unlock", "file_path": "C:\\Users\\islam\\orca\\workspaces\\qrag\\e2e-harness\\tests\\e2e\\inputs\\code\\kes...` |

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
- **Guardrail Checks:** `11`
- **Guardrail Violations:** `0` (`[]`)
