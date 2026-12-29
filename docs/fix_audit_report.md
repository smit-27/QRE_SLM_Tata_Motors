# Priority-1 Issues, Dependencies, and `.gitignore` Audit Report

> **Scope & Restrictions:** No existing Python (`.py`), YAML (`.yaml`/`.yml`), or shell (`.sh`) code or logic was modified during this audit. All code/config fixes are documented below with exact recommended changes for separate approval.

---

## 1. Priority-1 Issues Verification

### P1.1: Benchmark directory and file consistency
- **Verification:**
  - Actual directory is `curator_benchmark/`, containing `curator_benchmark/qre_eval.example.jsonl`.
  - `configs/curation.yaml` (line 44) already references `curator_benchmark/qre_eval.jsonl`.
  - `curator_benchmark/qre_eval.jsonl` is **missing** from the repository.
  - Stale references to `benchmark/qre_eval.jsonl` and `curation_benchmark/` were found in `README_NEMO_CURATOR.md` and `DGX_SPARK_RUN_GUIDE.md`.
- **Action Taken:** Updated `README.md`, `README_NEMO_CURATOR.md`, and `DGX_SPARK_RUN_GUIDE.md` to reference `curator_benchmark/qre_eval.example.jsonl` and `curator_benchmark/qre_eval.jsonl` consistently, and documented that the real benchmark must be supplied separately.
- **Status:** Documentation fixed; real benchmark file (`curator_benchmark/qre_eval.jsonl`) still **missing** and must be supplied before production curation.

### P1.2: Missing benchmark fail-safe (`qre_curate/decontam_index.py`)
- **Verification:**
  - In `qre_curate/decontam_index.py` (lines 55–58 and 72), if a configured `local_benchmarks` file does not exist, it prints `[warn] benchmark file ... not found - indexing nothing from it` and continues.
  - When no hashes are collected, it writes an empty `ngrams_13.npy` (`unique_ngrams: 0`) and exits with code `0`.
- **Action Taken:** Left `qre_curate/decontam_index.py` untouched per change restrictions. Documented this high-priority risk in `README.md`, `README_NEMO_CURATOR.md`, `DGX_SPARK_RUN_GUIDE.md`, and this report.
- **Status:** **UNRESOLVED (code change required).**
- **Recommended Fix:** In `qre_curate/decontam_index.py`, when `dec.get("enabled", True)` is true, fail closed (raise `FileNotFoundError` or `SystemExit(1)`) if any configured `local_benchmarks` path is missing or if `arr.size == 0`, unless an explicit `--allow-empty-benchmark` CLI flag is passed for synthetic/smoke testing.

### P1.3: Runner script naming mismatch
- **Verification:**
  - Actual runner script is `run_all_nemo_curator.sh`.
  - `README_NEMO_CURATOR.md` and `DGX_SPARK_RUN_GUIDE.md` referenced `run_all.sh`.
  - `run_all_nemo_curator.sh` header comments (lines 4–7) also still say `bash run_all.sh`.
- **Action Taken:** Standardized `README.md`, `README_NEMO_CURATOR.md`, and `DGX_SPARK_RUN_GUIDE.md` on `run_all_nemo_curator.sh`, and added `run_all_nemo_curator.bat`. Left `run_all_nemo_curator.sh` untouched per strict `.sh` restriction.
- **Status:** Documentation standardized; stale comments in `run_all_nemo_curator.sh` lines 4–7 remain **UNRESOLVED** (cosmetic comment-only update recommended).

### P1.4: Smoke-test documentation mismatch
- **Verification:**
  - Actual test directory is `curator_tests/`, containing `smoke.sh`, `make_synthetic.py`, `check_smoke.py`, and `test_ingest.py`.
  - `curator_tests/smoke.sh` (lines 7, 17) already invokes `curator_tests/make_synthetic.py` and `curator_tests/check_smoke.py`, though its line 2 comment still says `tests/smoke.sh`.
  - Docstrings in `curator_tests/make_synthetic.py` (line 3), `curator_tests/check_smoke.py` (line 1), and `curator_tests/test_ingest.py` (line 1) still reference `tests/`.
  - `README_NEMO_CURATOR.md` referenced `tests/smoke.sh` and `tests/test_ingest.py`; `DGX_SPARK_RUN_GUIDE.md` claimed `curator_tests/smoke.sh` still called `tests/`.
- **Action Taken:** Updated `README.md`, `README_NEMO_CURATOR.md`, and `DGX_SPARK_RUN_GUIDE.md` to reference `curator_tests/` paths accurately. Left `.py` and `.sh` files untouched.
- **Status:** Documentation fixed; stale comments/docstrings inside `curator_tests/` files remain **UNRESOLVED** (cosmetic comment-only update recommended).

### P1.5: OSTI licensing and rights verification
- **Verification:**
  - `harvest/harvest_extensions.py` (`harvest_osti`, lines 139–143) emits `"licence": "US government / verify record-level rights"` and `"rights_review_required": True` in `meta`.
  - `configs/curation.yaml` (`sources.osti`, lines 185–190) has **no** `licence_allow:` rule.
  - `qre_curate/prepare.py` (lines 127–135) only drops records matching `licence.block` (`non-?commercial`, `nc`, `nd`, `no[- ]?derivs?`, `all rights reserved`, `proprietary`, `confidential`) or failing `licence_allow` if defined. Because `"US government / verify record-level rights"` does not match `licence.block` and `osti` has no `licence_allow`, **unverified OSTI records pass into `stage0` and training**.
- **Action Taken:** Left `configs/curation.yaml`, `qre_curate/prepare.py`, and `harvest/harvest_extensions.py` untouched.
- **Status:** **UNRESOLVED (high-priority licensing risk).**
- **Recommended Policy & Fix:**
  1. Set `enabled: false` on `sources.osti` in `configs/curation.yaml` until record-level rights verification is implemented.
  2. Add a strict `licence_allow:` regex to `sources.osti` (e.g., matching only explicitly verified `"public[- ]?domain"` or `"^cc[-_ ]?(0|by)"` values, never `"verify record-level rights"`).
  3. Update `harvest_osti()` or a post-harvest verification step to inspect OSTI record/document-level rights metadata and only emit an approved licence string when verified.

### P1.6: Pipeline resumability and stale `_DONE` markers
- **Verification:**
  - `qre_curate/prepare.py` (lines 100–102) deletes and rebuilds `data/curated/stage0/` on every run.
  - `qre_curate/curate_source.py` (lines 59–61) skips any source whose `data/curated/stage1/<source>/_DONE` file exists unless `--force` is passed.
  - `run_all_nemo_curator.sh` (line 28) invokes `python -m qre_curate.curate_source --config "$CONFIG" --execution-mode "$EXEC_MODE" "${CPU_ARG[@]}"` **without** `--force`.
  - **Risk:** If raw/ingested inputs, `configs/curation.yaml`, `qre_curate/profiles.py`, or `curator_benchmark/qre_eval.jsonl` change, `prepare.py` and `decontam_index.py` rebuild their outputs, but `curate_source.py` skips previously completed sources, causing `dedup.py` and `mix.py` to mix stale `stage1/` outputs with new runs.
- **Action Taken:** Left `curate_source.py` and `run_all_nemo_curator.sh` untouched. Documented the `--force` requirement in `DGX_SPARK_RUN_GUIDE.md` and this report.
- **Status:** **UNRESOLVED (code change required).**
- **Recommended Fix:** Store a SHA-256 fingerprint in `_DONE` (covering `stage0/<source>` file sizes/mtimes/hashes, the source's `configs/curation.yaml` block, and the `decontam/ngrams_*.npy` hash) and automatically invalidate `_DONE` when the fingerprint changes.

### P1.7: DGX Spark guide path mismatches
- **Verification:** Inspected `DGX_SPARK_RUN_GUIDE.md` (902 lines). Found `curation_benchmark/`, `benchmark/qre_eval.jsonl`, outdated `curator_tests/smoke.sh` instructions, and `run_all.sh` wrapper guidance.
- **Action Taken:** Updated `DGX_SPARK_RUN_GUIDE.md` to use `curator_benchmark/`, `curator_tests/`, and `run_all_nemo_curator.sh` consistently while preserving all ARM64, CUDA, container, and resource-management guidance.
- **Status:** **Fixed** (hardware execution on DGX Spark remains unverified in this Windows environment).

---

## 2. Dependency Audit (`requirements.txt` & `requirements-curation.txt`)

| File | Intended Environment | Observed Duplicates / Overlaps |
|---|---|---|
| `requirements.txt` | Harvesting + (currently mixed) curation helpers | • `requests` declared twice with different specifiers: `requests>=2.31` (line 1) and `requests>=2.31.0` (line 6).<br>• `pyyaml>=6.0` (line 3) duplicated by unpinned `pyyaml` (line 9).<br>• Lines 8–20 duplicate the entire contents of `requirements-curation.txt`. |
| `requirements-curation.txt` | Curation helper packages (inside NGC NeMo Curator container or Linux venv) | • Does not pin `nemo-curator` or `ray` (expected to come from the NGC container or manual install). |

**Recommended Cleanup Plan (not applied due to strict no-edit restriction):**
1. Trim `requirements.txt` to harvesting-only packages (`requests>=2.31.0`, `lxml>=5.0`, `pyyaml>=6.0`, `pypdf>=4.0`, `trafilatura>=1.8`, and optional `google-cloud-bigquery>=3.17.0` documented as optional).
2. Keep `requirements-curation.txt` solely for curation/ingest helpers (`pyyaml`, `ftfy`, `regex`, `nltk`, `datasketch`, `numpy`, `pandas`, `pyarrow`, `loguru`, `datasets`, `pymupdf`).
3. Record exact tested versions of `nemo-curator`, `ray`, `torch`, `cudf`, and `cuml` in a lockfile or `docs/dgx_spark_run_log.md` after DGX Spark validation.

---

## 3. `.gitignore` Audit

Observed duplicate rules in `.gitignore` (40 lines):
- `data/raw/` (lines 1, 20)
- `data/processed/` (lines 2, 23)
- `*.log` (line 28) overlaps with `docs/*.log` (line 4)
- `__pycache__/` (lines 5, 38)
- `*.part` (lines 6, 26)
- `.env` (lines 10, 32)
- `.venv` / `.venv/` (lines 11, 12, 40)

None of these duplicates alter gitignore behavior, and `.gitignore` was left untouched per Section 6 ("Do not alter ignore behavior. If cleanup requires changing the existing file, report the proposed change separately.").

**Recommended Consolidated `.gitignore` (for future cleanup):**
Group once under `# Python`, `# Environments`, `# Credentials`, `# Logs & temp`, and `# Data & models` without repeated patterns, while preserving `models/tokenizers/` and `data/raw/_downloads/` exclusions.
