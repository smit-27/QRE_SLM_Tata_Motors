# QRE SLM — Corpus Harvesting & Curation (Tata Motors)

Data harvesting, ingestion, NeMo Curator preprocessing, deduplication, decontamination, and mixing pipeline for the **QRE Small Language Model (SLM)**.

## Repository Structure

```text
QRE_SLM_Tata_Motors/
├── configs/                    # Pipeline & source configurations (sources.yaml, curation.yaml)
├── curator_benchmark/          # Held-out QRE benchmark (contains qre_eval.example.jsonl; supply qre_eval.jsonl separately)
├── curator_tests/              # Curation smoke tests and ingestion tests
├── data/                       # Local data directory (gitignored raw/ingested/curated/processed outputs; manual/ .gitkeep)
├── docs/                       # Manifests, audit reports, Windows support, and validation documentation
├── harvest/                    # Modular source harvesters (NHTSA, eCFR, USPTO, OpenAlex, OSTI, Wikibooks, BigQuery)
├── models/                     # Local model/tokenizer assets (gitignored)
├── notebooks/                  # Exploratory tokenization & language model notebooks
│   ├── language_model_build/
│   └── tokenization/
├── qre_curate/                 # NeMo Curator pipeline stages (prepare, decontam_index, curate_source, dedup, mix, report)
├── setup.sh / setup.bat        # Environment setup scripts (Linux / Windows)
├── harvest.sh / harvest.bat    # Master harvesting wrappers (Linux / Windows)
├── harvest_*.sh / .bat         # Per-source harvesting wrappers (eCFR, NHTSA, USPTO)
└── run_all_nemo_curator.sh     # Full NeMo Curator pipeline runner (Linux/WSL/Docker; .bat wrapper redirects to WSL/Docker)
```

See [docs/repository_structure.md](docs/repository_structure.md) for full details.

## Installation & Setup

### Linux / macOS (Harvesting)
```bash
bash setup.sh
# Or manually:
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```
Edit `configs/sources.yaml` to set `contact_email` (or export `CONTACT_EMAIL`). Point `data/` at a large drive if needed.

### Windows (Harvesting)
```bat
setup.bat
```
Creates `.venv`, installs `requirements.txt`, and runs `python -m harvest.selftest` and `python -m harvest.netcheck`.
See [docs/windows_support.md](docs/windows_support.md) for all Windows `.bat` wrappers and WSL/Docker requirements for NeMo Curator.

### DGX Spark / Linux Container (NeMo Curator)
See [README_NEMO_CURATOR.md](README_NEMO_CURATOR.md) and [DGX_SPARK_RUN_GUIDE.md](DGX_SPARK_RUN_GUIDE.md) for ARM64/CUDA container setup and `requirements-curation.txt` installation.

## Testing

### Harvesting Tests (Windows & Linux)
```bash
python -m harvest.selftest    # offline: checks every parser on synthetic data (expect ALL CHECKS PASSED)
python -m harvest.netcheck    # online: checks every source is reachable, downloads nothing big
```

### Curation Smoke & Ingest Tests (Linux / WSL / NeMo Curator Environment)
```bash
bash curator_tests/smoke.sh
python curator_tests/test_ingest.py
```

## Main Execution Commands

### 1. Harvesting (`harvest/`)
| Step | Command | Typical Time | Output |
|---|---|---|---|
| 1. NHTSA test | `python -m harvest.nhtsa --limit 1000` | minutes | `data/raw/nhtsa/` |
| 2. NHTSA full | `python -m harvest.nhtsa --force` | < 1 h | complaints, recalls, investigations |
| 3. eCFR / FMVSS | `python -m harvest.ecfr` | minutes | `data/raw/ecfr/` |
| 4. USPTO key | register at `data.uspto.gov`, then `export USPTO_API_KEY=...` | - | - |
| 5. USPTO list | `python -m harvest.uspto --list-only --debug` | seconds | file list |
| 6. USPTO test | `python -m harvest.uspto --max-files 2` | ~10-20 min | `data/raw/uspto/` |
| 7. USPTO full | `python -m harvest.uspto` (resumable) | 1-3 days | CPC-filtered patents |
| 8. Existing sources | `python -m harvest.adapt_existing --input <path> --source ntrs --licence "US government" --vertical engineering` | varies | `data/raw/<source>/` |
| 9. Manual PDFs | put UNECE / MIL-HDBK PDFs in `data/manual/...`, then run `adapt_existing` | minutes | `data/raw/unece/` etc. |
| 10. Supplemental | see [README_ADDONS.md](README_ADDONS.md) (`openalex`, `osti`, `wikibooks`, `patents-bq`) | varies | `data/raw/<source>/` |
| 11. Report | `python -m harvest.report` | minutes | `docs/data_manifest.md` |

Or run the bundled wrappers: `bash harvest.sh` (Linux) / `harvest.bat` (Windows), or per-source `harvest_ecfr.*`, `harvest_nhtsa.*`, `harvest_uspto.*`.

### 2. Curation (`qre_curate/`)
> **Important:** `curator_benchmark/qre_eval.jsonl` is currently missing (only `curator_benchmark/qre_eval.example.jsonl` is checked in). Supply the real benchmark before production curation; otherwise `qre_curate/decontam_index.py` builds an empty index and production curation cannot be considered validated.

```bash
python -m qre_curate.prepare --scan
bash run_all_nemo_curator.sh                                          # DAPT recipe
MODE=scratch TOTAL_TOKENS=60000000 bash run_all_nemo_curator.sh       # Small from-scratch corpus + train.txt/val.txt
```

## Schema (every harvested record)
`id, source, subsource, url, licence, retrieved_at, vertical, title, text, meta, sha256`

## Troubleshooting
- **NHTSA URL moved:** edit the URL lists in `configs/sources.yaml` (fallbacks already included).
- **NHTSA text fields not found:** the script reads column names from the official dictionary file and prints them; put the right names in `text_fields`.
- **USPTO listing empty:** run with `--debug`, open `docs/uspto_PTGRXML_listing.json` and check the response shape. Fallbacks: `--urls-file` or `--local-dir`.
- **Logs:** `docs/harvest_<source>.log`.

## Never put in `data/`
IATF 16949, AIAG-VDA FMEA handbook, VDA volumes, SAE J-standards, ISO standards, or any proprietary company data. Those belong in the access-controlled GraphRAG store.
