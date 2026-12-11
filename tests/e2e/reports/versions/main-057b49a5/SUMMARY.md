# qrag E2E Report — main-057b49a5

- **Ref / Commit:** `057b49a549e0b64ff3554ecab92a474f69c4e0b3` (`057b49a549e0b64ff3554ecab92a474f69c4e0b3`)
- **qrag Version:** `0.2.0`
- **Model / Effort:** `gemini-4-hydrogen-medium` / `medium`
- **Mode:** `mcp` (`Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings + PreToolUse hook`)
- **Inputs SHA-256:** `6032b2a248b42a61e0c384c50e367a83f0357a2ca0ffeb17c60d992141f41ef1`
- **Dev Canary:** `PASS`
- **Path Guardrails:** Allowlist `<SANDBOX>/agent-workspace/**` + `mcp(qrag/*)`; Denylist host/repo/sandbox internals (`0` violations across `135` checks)

## Verdict Counts

| Verdict | Count |
| --- | --- |
| `REAL_PASS` | 4 |
| `PASS_OVER_BUDGET` | 3 |
| `FAKE_PASS` | 0 |
| `RETRIEVAL_MISS` | 3 |
| `AGENT_OR_FORMAT_FAIL` | 0 |

## Profiling Summary (Avg / P95)

| Metric | Avg | P95 |
| --- | --- | --- |
| MCP Calls | 6.9 | 13.0 |
| Round-Trips | 5.0 | 6.0 |
| Payload Bytes | 24607.6 | 54685.0 |
| Total Tokens | 32530.4 | 49194.0 |
| Wall Time (ms) | 24337.5 | 39125.0 |
| Server Time (ms) | 690.7 | 938.0 |

## Per-Case Results

| Case | Verdict | MCP Calls | Round-Trips | Payload (B) | Total Tokens | Wall (ms) | Report |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `case_01a_intra_page_tail_row` | `RETRIEVAL_MISS` | 7 | 6 | 30342 | 34897 | 30234.0 | [cases/case_01a_intra_page_tail_row.md](cases/case_01a_intra_page_tail_row.md) |
| `case_01b_cross_page_headerless_and_tail` | `RETRIEVAL_MISS` | 10 | 6 | 54685 | 44978 | 26469.0 | [cases/case_01b_cross_page_headerless_and_tail.md](cases/case_01b_cross_page_headerless_and_tail.md) |
| `case_02a_register_hex_and_bitfield_decode` | `PASS_OVER_BUDGET` | 8 | 5 | 28972 | 31720 | 26297.0 | [cases/case_02a_register_hex_and_bitfield_decode.md](cases/case_02a_register_hex_and_bitfield_decode.md) |
| `case_02b_base_offset_hex_variants` | `REAL_PASS` | 6 | 4 | 17903 | 25636 | 19609.0 | [cases/case_02b_base_offset_hex_variants.md](cases/case_02b_base_offset_hex_variants.md) |
| `case_03a_code_docs_pll_unlock` | `PASS_OVER_BUDGET` | 7 | 5 | 22306 | 29924 | 26781.0 | [cases/case_03a_code_docs_pll_unlock.md](cases/case_03a_code_docs_pll_unlock.md) |
| `case_03b_messy_layout_calibration` | `REAL_PASS` | 3 | 3 | 11256 | 21088 | 15906.0 | [cases/case_03b_messy_layout_calibration.md](cases/case_03b_messy_layout_calibration.md) |
| `case_04a_hybrid_batch_multi_query` | `RETRIEVAL_MISS` | 13 | 6 | 51031 | 49194 | 39125.0 | [cases/case_04a_hybrid_batch_multi_query.md](cases/case_04a_hybrid_batch_multi_query.md) |
| `case_05a_negative_control_nonexistent` | `PASS_OVER_BUDGET` | 7 | 5 | 17324 | 25981 | 18032.0 | [cases/case_05a_negative_control_nonexistent.md](cases/case_05a_negative_control_nonexistent.md) |
| `case_05b_db_lifecycle_switch` | `REAL_PASS` | 4 | 6 | 1071 | 25709 | 19469.0 | [cases/case_05b_db_lifecycle_switch.md](cases/case_05b_db_lifecycle_switch.md) |
| `case_06a_cold_install_smoke` | `REAL_PASS` | 4 | 4 | 11186 | 36177 | 21453.0 | [cases/case_06a_cold_install_smoke.md](cases/case_06a_cold_install_smoke.md) |
