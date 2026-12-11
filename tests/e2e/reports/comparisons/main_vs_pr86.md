# A/B Comparison: main-057b49a5 vs pr-86-2976a0c0

- **Base:** `main-057b49a5` (`057b49a549e0`, `qrag 0.2.0`)
- **Head:** `pr-86-2976a0c0` (`2976a0c019d5`, `qrag 0.2.0`)
- **Model / Effort:** `gemini-4-hydrogen-medium` / `medium`
- **Inputs SHA-256:** `6032b2a248b42a61e0c384c50e367a83f0357a2ca0ffeb17c60d992141f41ef1`

## Verdict Summary

| Verdict | main-057b49a5 | pr-86-2976a0c0 | Delta |
| --- | --- | --- | --- |
| `REAL_PASS` | 5 | 6 | +1 |
| `PASS_OVER_BUDGET` | 1 | 3 | +2 |
| `FAKE_PASS` | 0 | 0 | 0 |
| `RETRIEVAL_MISS` | 4 | 1 | -3 |
| `AGENT_OR_FORMAT_FAIL` | 0 | 0 | 0 |

## Profiling Delta

| Metric | main-057b49a5 | pr-86-2976a0c0 | Delta |
| --- | --- | --- | --- |
| MCP Calls (avg) | 6.0 | 4.3 | -1.7 |
| Round-Trips (avg) | 4.3 | 4.9 | +0.6 |
| Payload Bytes (avg) | 22359.0 | 37069.5 | +14710.5 |
| Total Tokens (avg) | 28753.5 | 38129.2 | +9375.7 |
| Wall Time ms (avg) | 22884.5 | 23018.8 | +134.3 |
| Server Time ms (avg) | 642.3 | 639.2 | -3.1 |

## Per-Case Delta

| Case | main-057b49a5 | pr-86-2976a0c0 | Calls (B->H) | Turns (B->H) | Tokens (B->H) | Wall ms (B->H) |
| --- | --- | --- | --- | --- | --- | --- |
| `case_01a_intra_page_tail_row` | `RETRIEVAL_MISS` | `REAL_PASS` | 6 -> 4 | 5 -> 5 | 27794 -> 41906 | 27109.0 -> 25422.0 |
| `case_01b_cross_page_headerless_and_tail` | `RETRIEVAL_MISS` | `REAL_PASS` | 8 -> 5 | 5 -> 5 | 36995 -> 49487 | 29250.0 -> 22734.0 |
| `case_02a_register_hex_and_bitfield_decode` | `REAL_PASS` | `REAL_PASS` | 5 -> 1 | 4 -> 3 | 29346 -> 21920 | 23313.0 -> 17562.0 |
| `case_02b_base_offset_hex_variants` | `REAL_PASS` | `REAL_PASS` | 6 -> 2 | 3 -> 5 | 24939 -> 42635 | 18547.0 -> 22141.0 |
| `case_03a_code_docs_pll_unlock` | `REAL_PASS` | `PASS_OVER_BUDGET` | 4 -> 8 | 4 -> 5 | 24587 -> 33818 | 19766.0 -> 28656.0 |
| `case_03b_messy_layout_calibration` | `REAL_PASS` | `REAL_PASS` | 3 -> 4 | 4 -> 5 | 22823 -> 30092 | 15469.0 -> 19516.0 |
| `case_04a_hybrid_batch_multi_query` | `RETRIEVAL_MISS` | `PASS_OVER_BUDGET` | 12 -> 2 | 5 -> 7 | 45416 -> 60046 | 31766.0 -> 29094.0 |
| `case_05a_negative_control_nonexistent` | `PASS_OVER_BUDGET` | `PASS_OVER_BUDGET` | 5 -> 8 | 4 -> 5 | 26266 -> 32748 | 17078.0 -> 23079.0 |
| `case_05b_db_lifecycle_switch` | `RETRIEVAL_MISS` | `RETRIEVAL_MISS` | 7 -> 6 | 6 -> 6 | 27830 -> 49290 | 25672.0 -> 26453.0 |
| `case_06a_cold_install_smoke` | `REAL_PASS` | `REAL_PASS` | 4 -> 3 | 3 -> 3 | 21539 -> 19350 | 20875.0 -> 15531.0 |
