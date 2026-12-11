# qrag E2E Report — pr-86-2976a0c0

- **Ref / Commit:** `2976a0c019d5b0edcef02bf8d2d5236bf0cda657` (`2976a0c019d5b0edcef02bf8d2d5236bf0cda657`)
- **qrag Version:** `0.2.0`
- **Model / Effort:** `gemini-4-hydrogen-medium` / `medium`
- **Mode:** `mcp` (`Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings + PreToolUse hook`)
- **Inputs SHA-256:** `6032b2a248b42a61e0c384c50e367a83f0357a2ca0ffeb17c60d992141f41ef1`
- **Dev Canary:** `PASS`
- **Path Guardrails:** Allowlist `<SANDBOX>/agent-workspace/**` + `mcp(qrag/*)`; Denylist host/repo/sandbox internals (`0` violations across `105` checks)

## Verdict Counts

| Verdict | Count |
| --- | --- |
| `REAL_PASS` | 7 |
| `PASS_OVER_BUDGET` | 3 |
| `FAKE_PASS` | 0 |
| `RETRIEVAL_MISS` | 0 |
| `AGENT_OR_FORMAT_FAIL` | 0 |

## Profiling Summary (Avg / P95)

| Metric | Avg | P95 |
| --- | --- | --- |
| MCP Calls | 3.8 | 8.0 |
| Round-Trips | 5.1 | 7.0 |
| Payload Bytes | 35061.1 | 72280.0 |
| Total Tokens | 35239.4 | 48841.0 |
| Wall Time (ms) | 22384.5 | 27938.0 |
| Server Time (ms) | 709.4 | 1219.0 |

## Per-Case Results

| Case | Verdict | MCP Calls | Round-Trips | Payload (B) | Total Tokens | Wall (ms) | Report |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `case_01a_intra_page_tail_row` | `REAL_PASS` | 4 | 5 | 45001 | 41397 | 21000.0 | [cases/case_01a_intra_page_tail_row.md](cases/case_01a_intra_page_tail_row.md) |
| `case_01b_cross_page_headerless_and_tail` | `REAL_PASS` | 5 | 5 | 60136 | 40640 | 22000.0 | [cases/case_01b_cross_page_headerless_and_tail.md](cases/case_01b_cross_page_headerless_and_tail.md) |
| `case_02a_register_hex_and_bitfield_decode` | `REAL_PASS` | 2 | 4 | 9492 | 23967 | 23188.0 | [cases/case_02a_register_hex_and_bitfield_decode.md](cases/case_02a_register_hex_and_bitfield_decode.md) |
| `case_02b_base_offset_hex_variants` | `REAL_PASS` | 2 | 5 | 59374 | 42992 | 21515.0 | [cases/case_02b_base_offset_hex_variants.md](cases/case_02b_base_offset_hex_variants.md) |
| `case_03a_code_docs_pll_unlock` | `PASS_OVER_BUDGET` | 5 | 7 | 28789 | 35223 | 24109.0 | [cases/case_03a_code_docs_pll_unlock.md](cases/case_03a_code_docs_pll_unlock.md) |
| `case_03b_messy_layout_calibration` | `REAL_PASS` | 3 | 5 | 19390 | 31852 | 20797.0 | [cases/case_03b_messy_layout_calibration.md](cases/case_03b_messy_layout_calibration.md) |
| `case_04a_hybrid_batch_multi_query` | `PASS_OVER_BUDGET` | 2 | 6 | 72280 | 48841 | 27938.0 | [cases/case_04a_hybrid_batch_multi_query.md](cases/case_04a_hybrid_batch_multi_query.md) |
| `case_05a_negative_control_nonexistent` | `PASS_OVER_BUDGET` | 8 | 5 | 48306 | 40806 | 25469.0 | [cases/case_05a_negative_control_nonexistent.md](cases/case_05a_negative_control_nonexistent.md) |
| `case_05b_db_lifecycle_switch` | `REAL_PASS` | 4 | 6 | 1211 | 27060 | 21657.0 | [cases/case_05b_db_lifecycle_switch.md](cases/case_05b_db_lifecycle_switch.md) |
| `case_06a_cold_install_smoke` | `REAL_PASS` | 3 | 3 | 6632 | 19616 | 16172.0 | [cases/case_06a_cold_install_smoke.md](cases/case_06a_cold_install_smoke.md) |
