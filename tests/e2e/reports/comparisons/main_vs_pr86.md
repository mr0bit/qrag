# A/B Comparison: main-057b49a5 vs pr-86-2976a0c0

- **Base:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)
- **Head:** `pr-86-2976a0c0` (`2976a0c019d5`, `qrag 0.2.0`)
- **Model / Effort:** `gemini-4-hydrogen-medium` / `medium`
- **Inputs SHA-256:** `6032b2a248b42a61e0c384c50e367a83f0357a2ca0ffeb17c60d992141f41ef1`

## Verdict Summary

| Verdict | main-057b49a5 | pr-86-2976a0c0 | Delta |
| --- | --- | --- | --- |
| `REAL_PASS` | 4 | 7 | +3 |
| `PASS_OVER_BUDGET` | 3 | 3 | 0 |
| `FAKE_PASS` | 0 | 0 | 0 |
| `RETRIEVAL_MISS` | 3 | 0 | -3 |
| `AGENT_OR_FORMAT_FAIL` | 0 | 0 | 0 |

## Profiling Delta

| Metric | main-057b49a5 | pr-86-2976a0c0 | Delta |
| --- | --- | --- | --- |
| MCP Calls (avg) | 6.9 | 3.8 | -3.1 |
| Round-Trips (avg) | 5.0 | 5.1 | +0.1 |
| Payload Bytes (avg) | 24607.6 | 35061.1 | +10453.5 |
| Total Tokens (avg) | 32530.4 | 35239.4 | +2709.0 |
| Wall Time ms (avg) | 24337.5 | 22384.5 | -1953.0 |
| Server Time ms (avg) | 690.7 | 709.4 | +18.7 |

## Per-Case Delta

| Case | main-057b49a5 | pr-86-2976a0c0 | Calls (B->H) | Turns (B->H) | Tokens (B->H) | Wall ms (B->H) |
| --- | --- | --- | --- | --- | --- | --- |
| `case_01a_intra_page_tail_row` | `RETRIEVAL_MISS` | `REAL_PASS` | 7 -> 4 | 6 -> 5 | 34897 -> 41397 | 30234.0 -> 21000.0 |
| `case_01b_cross_page_headerless_and_tail` | `RETRIEVAL_MISS` | `REAL_PASS` | 10 -> 5 | 6 -> 5 | 44978 -> 40640 | 26469.0 -> 22000.0 |
| `case_02a_register_hex_and_bitfield_decode` | `PASS_OVER_BUDGET` | `REAL_PASS` | 8 -> 2 | 5 -> 4 | 31720 -> 23967 | 26297.0 -> 23188.0 |
| `case_02b_base_offset_hex_variants` | `REAL_PASS` | `REAL_PASS` | 6 -> 2 | 4 -> 5 | 25636 -> 42992 | 19609.0 -> 21515.0 |
| `case_03a_code_docs_pll_unlock` | `PASS_OVER_BUDGET` | `PASS_OVER_BUDGET` | 7 -> 5 | 5 -> 7 | 29924 -> 35223 | 26781.0 -> 24109.0 |
| `case_03b_messy_layout_calibration` | `REAL_PASS` | `REAL_PASS` | 3 -> 3 | 3 -> 5 | 21088 -> 31852 | 15906.0 -> 20797.0 |
| `case_04a_hybrid_batch_multi_query` | `RETRIEVAL_MISS` | `PASS_OVER_BUDGET` | 13 -> 2 | 6 -> 6 | 49194 -> 48841 | 39125.0 -> 27938.0 |
| `case_05a_negative_control_nonexistent` | `PASS_OVER_BUDGET` | `PASS_OVER_BUDGET` | 7 -> 8 | 5 -> 5 | 25981 -> 40806 | 18032.0 -> 25469.0 |
| `case_05b_db_lifecycle_switch` | `REAL_PASS` | `REAL_PASS` | 4 -> 4 | 6 -> 6 | 25709 -> 27060 | 19469.0 -> 21657.0 |
| `case_06a_cold_install_smoke` | `REAL_PASS` | `REAL_PASS` | 4 -> 3 | 4 -> 3 | 36177 -> 19616 | 21453.0 -> 16172.0 |
