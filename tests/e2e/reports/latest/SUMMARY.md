# qrag E2E Report — pr-86-2976a0c0

- **Ref / Commit:** `2976a0c019d5b0edcef02bf8d2d5236bf0cda657` (`2976a0c019d5b0edcef02bf8d2d5236bf0cda657`)
- **qrag Version:** `0.2.0`
- **Model / Effort:** `gemini-4-hydrogen-medium` / `medium`
- **Mode:** `mcp` (`Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings + PreToolUse hook`)
- **Inputs SHA-256:** `6032b2a248b42a61e0c384c50e367a83f0357a2ca0ffeb17c60d992141f41ef1`
- **Dev Canary:** `PASS`
- **Path Guardrails:** Allowlist `<SANDBOX>/agent-workspace/**` + `mcp(qrag/*)`; Denylist host/repo/sandbox internals (`0` violations across `106` checks)

## Verdict Counts

| Verdict | Count |
| --- | --- |
| `REAL_PASS` | 6 |
| `PASS_OVER_BUDGET` | 3 |
| `FAKE_PASS` | 0 |
| `RETRIEVAL_MISS` | 1 |
| `AGENT_OR_FORMAT_FAIL` | 0 |

## Profiling Summary (Avg / P95)

| Metric | Avg | P95 |
| --- | --- | --- |
| MCP Calls | 4.3 | 8.0 |
| Round-Trips | 4.9 | 7.0 |
| Payload Bytes | 37069.5 | 72557.0 |
| Total Tokens | 38129.2 | 60046.0 |
| Wall Time (ms) | 23018.8 | 29094.0 |
| Server Time (ms) | 639.2 | 1250.0 |

## Per-Case Results

| Case | Verdict | MCP Calls | Round-Trips | Payload (B) | Total Tokens | Wall (ms) | Report |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `case_01a_intra_page_tail_row` | `REAL_PASS` | 4 | 5 | 45001 | 41906 | 25422.0 | [cases/case_01a_intra_page_tail_row.md](cases/case_01a_intra_page_tail_row.md) |
| `case_01b_cross_page_headerless_and_tail` | `REAL_PASS` | 5 | 5 | 60135 | 49487 | 22734.0 | [cases/case_01b_cross_page_headerless_and_tail.md](cases/case_01b_cross_page_headerless_and_tail.md) |
| `case_02a_register_hex_and_bitfield_decode` | `REAL_PASS` | 1 | 3 | 4241 | 21920 | 17562.0 | [cases/case_02a_register_hex_and_bitfield_decode.md](cases/case_02a_register_hex_and_bitfield_decode.md) |
| `case_02b_base_offset_hex_variants` | `REAL_PASS` | 2 | 5 | 58923 | 42635 | 22141.0 | [cases/case_02b_base_offset_hex_variants.md](cases/case_02b_base_offset_hex_variants.md) |
| `case_03a_code_docs_pll_unlock` | `PASS_OVER_BUDGET` | 8 | 5 | 33607 | 33818 | 28656.0 | [cases/case_03a_code_docs_pll_unlock.md](cases/case_03a_code_docs_pll_unlock.md) |
| `case_03b_messy_layout_calibration` | `REAL_PASS` | 4 | 5 | 24654 | 30092 | 19516.0 | [cases/case_03b_messy_layout_calibration.md](cases/case_03b_messy_layout_calibration.md) |
| `case_04a_hybrid_batch_multi_query` | `PASS_OVER_BUDGET` | 2 | 7 | 72557 | 60046 | 29094.0 | [cases/case_04a_hybrid_batch_multi_query.md](cases/case_04a_hybrid_batch_multi_query.md) |
| `case_05a_negative_control_nonexistent` | `PASS_OVER_BUDGET` | 8 | 5 | 41604 | 32748 | 23079.0 | [cases/case_05a_negative_control_nonexistent.md](cases/case_05a_negative_control_nonexistent.md) |
| `case_05b_db_lifecycle_switch` | `RETRIEVAL_MISS` | 6 | 6 | 24498 | 49290 | 26453.0 | [cases/case_05b_db_lifecycle_switch.md](cases/case_05b_db_lifecycle_switch.md) |
| `case_06a_cold_install_smoke` | `REAL_PASS` | 3 | 3 | 5475 | 19350 | 15531.0 | [cases/case_06a_cold_install_smoke.md](cases/case_06a_cold_install_smoke.md) |
