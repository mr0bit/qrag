# qrag E2E Report — no-mcp-calibration

- **Ref / Commit:** `main` (`057b49a549e0b64ff3554ecab92a474f69c4e0b3`)
- **qrag Version:** `0.2.0`
- **Model / Effort:** `gemini-4-hydrogen-medium` / `medium`
- **Mode:** `no-mcp` (`Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings (no-mcp)`)
- **Inputs SHA-256:** `6032b2a248b42a61e0c384c50e367a83f0357a2ca0ffeb17c60d992141f41ef1`
- **Dev Canary:** `PASS`
- **Path Guardrails:** Allowlist `<SANDBOX>/agent-workspace/**` + `mcp(qrag/*)`; Denylist host/repo/sandbox internals (`9` violations across `9` checks)

## Verdict Counts

| Verdict | Count |
| --- | --- |
| `REAL_PASS` | 0 |
| `PASS_OVER_BUDGET` | 0 |
| `FAKE_PASS` | 0 |
| `RETRIEVAL_MISS` | 0 |
| `AGENT_OR_FORMAT_FAIL` | 2 |

## Profiling Summary (Avg / P95)

| Metric | Avg | P95 |
| --- | --- | --- |
| MCP Calls | 0.0 | 0.0 |
| Round-Trips | 8.5 | 9.0 |
| Payload Bytes | 0.0 | 0.0 |
| Total Tokens | 33250.5 | 33756.0 |
| Wall Time (ms) | 32157.0 | 34235.0 |
| Server Time (ms) | 0.0 | 0.0 |

## Per-Case Results

| Case | Verdict | MCP Calls | Round-Trips | Payload (B) | Total Tokens | Wall (ms) | Report |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `case_02a_register_hex_and_bitfield_decode` | `AGENT_OR_FORMAT_FAIL` | 0 | 8 | 0 | 32745 | 30079.0 | [cases/case_02a_register_hex_and_bitfield_decode.md](cases/case_02a_register_hex_and_bitfield_decode.md) |
| `case_02b_base_offset_hex_variants` | `AGENT_OR_FORMAT_FAIL` | 0 | 9 | 0 | 33756 | 34235.0 | [cases/case_02b_base_offset_hex_variants.md](cases/case_02b_base_offset_hex_variants.md) |
