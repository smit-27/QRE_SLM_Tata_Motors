# Repository Structure

## Overview

```text
QRE_SLM_Tata_Motors/
├── configs/
│   ├── curation.yaml                  # NeMo Curator stages, source routing, licence gates, dedup, mixing
│   └── sources.yaml                   # Harvester endpoints, NHTSA/eCFR/USPTO settings, contact_email
├── curator_benchmark/
│   └── qre_eval.example.jsonl         # Example benchmark schema (supply qre_eval.jsonl separately)
├── curator_tests/
│   ├── check_smoke.py                 # End-to-end smoke-test assertions
│   ├── make_synthetic.py              # Synthetic 25-record corpus generator for smoke testing
│   ├── smoke.bat                      # Windows wrapper (redirects to WSL2 / Docker / Linux)
│   ├── smoke.sh                       # End-to-end NeMo Curator smoke test (Linux/WSL/Docker)
│   └── test_ingest.py                 # Ingestion adapter unit tests (PDF/OCR, CSV, HF, StackExchange)
├── data/                              # Local corpus & intermediate artifacts (mostly gitignored)
│   ├── manual/
│   │   ├── everyspec/.gitkeep         # Drop-in directory for manual EverySpec PDFs
│   │   └── unece/.gitkeep             # Drop-in directory for manual UNECE PDFs
│   ├── processed/                     # Local flat-text outputs (input.txt, input_40mb.txt; gitignored)
│   └── raw/                           # Harvester JSONL.GZ shards (gitignored)
├── docs/
│   ├── cleanup_report.md              # File renames, moves, and deletions audit
│   ├── data_manifest.md               # Raw harvest summary manifest
│   ├── fix_audit_report.md            # Priority-1 issues, dependency, and .gitignore audit
│   ├── repository_structure.md        # This file
│   ├── validation_report.md           # Static and runtime validation results
│   └── windows_support.md             # Linux-to-Windows script mapping and limitations
├── harvest/
│   ├── __init__.py
│   ├── adapt_existing.py              # Convert existing qa-graphrag outputs & manual PDFs to shared schema
│   ├── common.py                      # Shared schema helpers, gzip writers, logging
│   ├── ecfr.py                        # eCFR / FMVSS Title 49 harvester
│   ├── harvest_extensions.py          # Supplemental harvesters (OpenAlex, OSTI, Wikibooks, BigQuery Patents)
│   ├── netcheck.py                    # Online reachability check
│   ├── nhtsa.py                       # NHTSA complaints, recalls, and investigations harvester
│   ├── report.py                      # Generates docs/data_manifest.md
│   ├── selftest.py                    # Offline parser self-tests
│   └── uspto.py                       # USPTO PTGRXML patent harvester
├── models/
│   └── tokenizers/                    # Local SentencePiece tokenizer assets (gitignored)
├── notebooks/
│   ├── language_model_build/          # Early char-level bigram & self-attention notebooks
│   └── tokenization/                  # Tokenization & BPE exploration notebooks
├── qre_curate/
│   ├── __init__.py
│   ├── common.py                      # Shared paths, YAML loader, _DONE marker helpers
│   ├── curate_source.py               # Stage 1: per-source NeMo Curator pipelines
│   ├── decontam_index.py              # Stage 0b: 13-gram benchmark index builder
│   ├── dedup.py                       # Stage 2: exact + MinHash-LSH / GPU fuzzy deduplication
│   ├── ingest.py                      # Adapters for PDF, table/CSV, Hugging Face, StackExchange
│   ├── mix.py                         # Stage 3: token budgeting, upsampling, train/val split
│   ├── prepare.py                     # Stage 0: source routing & licence gate
│   ├── profiles.py                    # Per-profile filter and cleaner configurations
│   ├── report.py                      # Generates docs/curation_manifest.md
│   └── stages.py                      # Custom NeMo Curator stages (PII, relevance, decontam, copyright)
├── .gitignore                         # Ignore rules for data, venvs, caches, logs, credentials
├── compress_raw_text.py               # Utility: slices data/processed/input.txt to 40 MiB
├── DGX_SPARK_RUN_GUIDE.md             # NVIDIA DGX Spark (ARM64) setup & runbook
├── harvest.bat / harvest.sh           # Master harvesting wrapper (NHTSA + eCFR + USPTO + report)
├── harvest_ecfr.bat / harvest_ecfr.sh # Idempotent eCFR harvest wrapper (.done_ecfr marker)
├── harvest_nhtsa.bat / harvest_nhtsa.sh # Idempotent NHTSA harvest wrapper (.done_nhtsa marker)
├── harvest_uspto.bat / harvest_uspto.sh # Resumable USPTO harvest wrapper (.done_uspto marker)
├── prepare_corpus.py                  # Utility: flattens data/raw/*.jsonl.gz into data/processed/input.txt
├── README.md                          # Project overview, setup, execution, and testing
├── README_ADDONS.md                   # Documentation for harvest/harvest_extensions.py
├── README_NEMO_CURATOR.md             # NeMo Curator pipeline architecture and usage
├── requirements.txt                   # Harvesting + (overlapping) curation helper dependencies
├── requirements-curation.txt          # Curation helper dependencies (excluding NeMo Curator / Ray)
├── run_all_nemo_curator.bat           # Windows wrapper (redirects to WSL2 / Docker / Linux)
├── run_all_nemo_curator.sh            # Full NeMo Curator pipeline runner
└── setup.bat / setup.sh               # Virtual environment & dependency setup scripts
```

## Naming Conventions
- Python packages and modules: lowercase `snake_case` (`harvest/`, `qre_curate/`).
- Notebooks: lowercase `snake_case` directories and `.ipynb` filenames under `notebooks/`.
- Documentation reports: lowercase `snake_case` under `docs/`.
- Root guides (`README.md`, `README_NEMO_CURATOR.md`, `README_ADDONS.md`, `DGX_SPARK_RUN_GUIDE.md`) and pipeline runners (`run_all_nemo_curator.sh`, `setup.sh`, `harvest*.sh`) retain their established names to preserve external references and command compatibility.
