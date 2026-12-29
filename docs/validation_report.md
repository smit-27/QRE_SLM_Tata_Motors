# Validation Report

**Date:** 2026-12-29  
**Environment:** Windows (`win32`), Python `3.13.3` (`.venv` present for harvesting)

---

## 1. Static Checks

| Check | Command | Result | Notes |
|---|---|---|---|
| Python AST parse (all 26 `.py` files) | `python -B -c "import ast, pathlib; ..."` | **PASS** (`AST_OK: 26 python files`) | Parsed all `.py` files outside `.venv` and `.git` without modifying them |
| YAML syntax (`configs/*.yaml`) | `python -B -c "import yaml, pathlib; ..."` | **PASS** (`YAML_OK: configs/curation.yaml, configs/sources.yaml`) | Both config files parse cleanly |
| Markdown stale-path scan | `Select-String -Path *.md -Pattern "(curation_benchmark\|benchmark/qre_eval\|run_all\.sh\|tests/smoke\|tests/make_synthetic\|tests/check_smoke\|tests/test_ingest)"` | **PASS** | Only intentional warning note in `DGX_SPARK_RUN_GUIDE.md` line 184 ("Do not rely on commands that refer to a nonexistent `tests/` directory or `run_all.sh`") remains |
| Windows `.bat` wrapper notice check | `cmd /c run_all_nemo_curator.bat` & `cmd /c curator_tests\smoke.bat` | **PASS** | Both print the Linux/WSL2/Docker requirement notice and exit with code `1` as designed |
| Shell script syntax (`bash -n`) | `bash -n setup.sh harvest.sh harvest_ecfr.sh harvest_nhtsa.sh harvest_uspto.sh run_all_nemo_curator.sh curator_tests/smoke.sh` | **UNVERIFIED (env block)** | `C:\Windows\System32\bash.exe` returned `Bash/E_ACCESSDENIED` and Git Bash failed with `NtCreateDirectoryObject(...): 0xC0000022` in the sandbox |

## 2. Runtime & Smoke Tests

| Test | Command | Result | Notes |
|---|---|---|---|
| Harvesting offline self-test | `.\.venv\Scripts\python.exe -B -m harvest.selftest` | **PASS** (`ALL 20 CHECKS PASSED`) | Verified config, NHTSA, USPTO, eCFR, and existing-source adapter parsers on synthetic data |
| Ingestion unit tests | `.\.venv\Scripts\python.exe -B curator_tests/test_ingest.py` | **FAIL (missing optional dep)** | `ModuleNotFoundError: No module named 'pymupdf'` in `.venv` (expected: `pymupdf` is an optional curation/ingest dependency, not installed in the harvesting `.venv`) |
| NeMo Curator end-to-end smoke test | `bash curator_tests/smoke.sh` | **NOT RUN (env limitation)** | Requires Linux/WSL2/Docker with `nemo_curator` and `ray` |
| DGX Spark hardware / ARM64 / RAPIDS validation | — | **NOT RUN (hardware unavailable)** | Must be executed on the actual NVIDIA DGX Spark (ARM64) host |

## 3. Summary of Limitations
- No production harvesting or model training was executed.
- `nemo_curator`, `ray`, `cudf`, `cuml`, and `pymupdf` are not installed in the Windows harvesting `.venv`, so `qre_curate` runtime stages and `curator_tests/smoke.sh` remain unverified until run in WSL2 or the DGX Spark ARM64 container.
