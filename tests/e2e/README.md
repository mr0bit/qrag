# Sandboxed E2E Benchmark Harness (`tests/e2e/`)

This directory contains the fully isolated, Git-diffable, human-verifiable end-to-end benchmark harness for `qrag`.

## Isolation Architecture

- **Ephemeral Sandbox (`sandbox.py`):** Each run checks out a clean commit via `git archive <sha>` into `$TEMP/qrag-e2e/<run-id>/`, creates an isolated `uv venv`, installs `<src>[cpu,build]`, and isolates all `qrag` state via `USERPROFILE`, `HOME`, `QRAG_HOME`, `QRAG_MODEL_DIR`, and `HF_HUB_OFFLINE=1`.
- **Signed-In `agy` Isolation (`agents/agy_cli.py`):** Verified on Windows using **Shadow Home** (`USERPROFILE` + `HOME` -> `<run-root>/agy_home` with `.gemini/config/mcp_config.json` containing ONLY `qrag` -> `mcp_spy.py`), combined with `--sandbox`, ephemeral `--settings` (`permissions.allow: ["mcp(qrag/*)"]`, `permissions.deny` on `shadcn/*`, `command(*)`, `read_file(*)`, `write_file(*)`, `read_url(*)`, `execute_url(*)`), and a `.agents/hooks.json` `PreToolUse` hard-deny gate.
- **Dev Integrity Canary (`DevCanary`):** SHA-256 + `mtime_ns` is verified before and after every run on:
  - `C:\Users\islam\.qrag\config.json`
  - `C:\Users\islam\.gemini\config\mcp_config.json`
  - `C:\Users\islam\.gemini\antigravity-cli\settings.json`
  - `C:\Users\islam\.local\bin\qrag.exe`

## CLI Usage

### Single Ref Run
```powershell
python -m tests.e2e.runner --ref main --version-label main-057b49a5 --update-latest
```

### A/B Comparison (`--compare <base> <head>`)
```powershell
python -m tests.e2e.runner --compare main mr0bit/opti `
  --base-label main-057b49a5 `
  --head-label pr-86-2976a0c0 `
  --compare-name main_vs_pr86 `
  --model gemini-4-hydrogen-medium `
  --effort medium `
  --update-latest
```

### Useful Flags
- `--cases <pattern>`: Filter cases by ID or suite glob (e.g., `--cases "case_02*"` or `--cases "pdf_tables"`).
- `--runs <n>`: Number of runs per case (default `1`).
- `--no-mcp`: Disable MCP servers for negative-control guessing calibration.
- `--keep-sandbox`: Retain `$TEMP/qrag-e2e/<run-id>/` for post-mortem inspection.
- `--update-latest`: Copy the resulting version report to `tests/e2e/reports/latest/`.

## Git-Diffable Inputs & Versioned Reports

1. **Inputs (`tests/e2e/inputs/`):**
   - Regenerate deterministic synthetic PDFs and `.source.md` mirrors from `inputs/specs/*.yaml`:
     ```powershell
     python -m tests.e2e.inputs.generate_fixtures
     ```
   - `inputs/manifest.json` records the SHA-256 of every spec, PDF, Markdown mirror, and fixture code file.
2. **Versioned Reports (`tests/e2e/reports/`):**
   - `reports/versions/<label>/SUMMARY.md` & `summary.json` (sorted keys, `<SANDBOX>`-scrubbed paths)
   - `reports/versions/<label>/cases/<case_id>.md` (per-use-case Expected vs Actual, MCP provenance, profiling, and trace)
   - `reports/comparisons/<base>_vs_<head>.md` (A/B delta table)
   - `reports/latest/` (updated when `--update-latest` is passed)
3. **Unit Tests (Offline, No Live `agy`):**
   ```powershell
   pytest tests/e2e/test_harness_unit.py
   ```
   Live `agy` runs are never executed during standard `pytest` / `pytest -m "not integration"`.
