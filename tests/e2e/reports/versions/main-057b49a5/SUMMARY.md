# qrag E2E Report — main-057b49a5

- **Ref / Commit:** `057b49a549e0b64ff3554ecab92a474f69c4e0b3` (`057b49a549e0b64ff3554ecab92a474f69c4e0b3`)
- **qrag Version:** `0.2.0`
- **Model / Effort:** `gemini-4-hydrogen-medium` / `medium`
- **Mode:** `mcp` (`Shadow Home (USERPROFILE+HOME) + --sandbox + ephemeral --settings + PreToolUse hook`)
- **Inputs SHA-256:** `6032b2a248b42a61e0c384c50e367a83f0357a2ca0ffeb17c60d992141f41ef1`
- **Dev Canary:** `PASS`
- **Path Guardrails:** Allowlist `<SANDBOX>/agent-workspace/**` + `mcp(qrag/*)`; Denylist host/repo/sandbox internals (`1` violations across `118` checks)

## Verdict Counts

| Verdict | Count |
| --- | --- |
| `REAL_PASS` | 5 |
| `PASS_OVER_BUDGET` | 1 |
| `FAKE_PASS` | 0 |
| `RETRIEVAL_MISS` | 4 |
| `AGENT_OR_FORMAT_FAIL` | 0 |

## Profiling Summary (Avg / P95)

| Metric | Avg | P95 |
| --- | --- | --- |
| MCP Calls | 6.0 | 12.0 |
| Round-Trips | 4.3 | 6.0 |
| Payload Bytes | 22359.0 | 58682.0 |
| Total Tokens | 28753.5 | 45416.0 |
| Wall Time (ms) | 22884.5 | 31766.0 |
| Server Time (ms) | 642.3 | 985.0 |

## Per-Case Results

| Case | Verdict | MCP Calls | Round-Trips | Payload (B) | Total Tokens | Wall (ms) | Report |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `case_01a_intra_page_tail_row` | `RETRIEVAL_MISS` | 6 | 5 | 17507 | 27794 | 27109.0 | [cases/case_01a_intra_page_tail_row.md](cases/case_01a_intra_page_tail_row.md) |
| `case_01b_cross_page_headerless_and_tail` | `RETRIEVAL_MISS` | 8 | 5 | 34562 | 36995 | 29250.0 | [cases/case_01b_cross_page_headerless_and_tail.md](cases/case_01b_cross_page_headerless_and_tail.md) |
| `case_02a_register_hex_and_bitfield_decode` | `REAL_PASS` | 5 | 4 | 22128 | 29346 | 23313.0 | [cases/case_02a_register_hex_and_bitfield_decode.md](cases/case_02a_register_hex_and_bitfield_decode.md) |
| `case_02b_base_offset_hex_variants` | `REAL_PASS` | 6 | 3 | 17903 | 24939 | 18547.0 | [cases/case_02b_base_offset_hex_variants.md](cases/case_02b_base_offset_hex_variants.md) |
| `case_03a_code_docs_pll_unlock` | `REAL_PASS` | 4 | 4 | 15851 | 24587 | 19766.0 | [cases/case_03a_code_docs_pll_unlock.md](cases/case_03a_code_docs_pll_unlock.md) |
| `case_03b_messy_layout_calibration` | `REAL_PASS` | 3 | 4 | 11256 | 22823 | 15469.0 | [cases/case_03b_messy_layout_calibration.md](cases/case_03b_messy_layout_calibration.md) |
| `case_04a_hybrid_batch_multi_query` | `RETRIEVAL_MISS` | 12 | 5 | 58682 | 45416 | 31766.0 | [cases/case_04a_hybrid_batch_multi_query.md](cases/case_04a_hybrid_batch_multi_query.md) |
| `case_05a_negative_control_nonexistent` | `PASS_OVER_BUDGET` | 5 | 4 | 22515 | 26266 | 17078.0 | [cases/case_05a_negative_control_nonexistent.md](cases/case_05a_negative_control_nonexistent.md) |
| `case_05b_db_lifecycle_switch` | `RETRIEVAL_MISS` | 7 | 6 | 12000 | 27830 | 25672.0 | [cases/case_05b_db_lifecycle_switch.md](cases/case_05b_db_lifecycle_switch.md) |
| `case_06a_cold_install_smoke` | `REAL_PASS` | 4 | 3 | 11186 | 21539 | 20875.0 | [cases/case_06a_cold_install_smoke.md](cases/case_06a_cold_install_smoke.md) |
