# QRE SLM on NVIDIA DGX Spark: Setup, Curation and Runbook

> **Purpose:** This guide explains how to prepare the QRE_SLM_Tata_Motors repository on an NVIDIA DGX Spark, harvest and ingest source data, run the NeMo Curator pipeline, validate the resulting corpus, and hand it off to nanoGPT.
>
> **Status:** Written against the repository snapshot reviewed on 2026-12-29. Treat software versions and container tags as controlled inputs. Verify the exact DGX OS, driver, CUDA and NeMo Curator versions on the device before installing anything.

---

## 1. Hardware and software assumptions

DGX Spark is not a conventional x86 workstation. It uses the NVIDIA GB10 Grace Blackwell platform, an ARM64 CPU and a unified 128 GB memory architecture. Its supplied DGX OS includes NVIDIA drivers, CUDA components and Docker/NVIDIA Container Runtime.

Important consequences:

- Use **ARM64/aarch64-compatible** Python wheels and containers.
- Prefer an NVIDIA NeMo Curator container for the curation environment. Avoid replacing the preinstalled host CUDA stack with arbitrary pip packages.
- Do not assume every NeMo Curator GPU quickstart is supported on ARM64. Check the selected container manifest and validate the exact text-curation and RAPIDS operations you intend to run.
- Unified system memory is shared by CPU and GPU. Do not allocate all available memory to Ray workers or GPU stages.
- `nvidia-smi` may show GPU memory usage as `Not Supported` on DGX Spark. NVIDIA documents this as expected for this unified-memory platform; it is not by itself a failure.

Official references:

- DGX Spark system overview: https://docs.nvidia.com/dgx/dgx-spark/system-overview.html
- DGX Spark release notes: https://docs.nvidia.com/dgx/dgx-spark/release-notes.html
- DGX Spark Docker runtime: https://docs.nvidia.com/dgx/dgx-spark/nvidia-container-runtime-for-docker.html
- DGX Spark porting guide: https://docs.nvidia.com/dgx/dgx-spark-porting-guide/porting/software-requirements.html
- NeMo Curator installation: https://docs.nvidia.com/nemo/curator/main/get-started/installation
- NeMo Curator container environments: https://docs.nvidia.com/nemo/curator/v26.07/reference/infra/container-environments
- RAPIDS platform support: https://docs.nvidia.com/datascience/platform-support/

## 2. Repository fixes to make before the first full run

The reviewed repository already contains the harvesting modules, shared ingestion adapters, NeMo Curator stages, deduplication, mixing and reporting. Do not create a second copy of these modules. Fix the following integration issues first.

### 2.1 Fix the benchmark path mismatch

The repository contains:

```text
curation_benchmark/qre_eval.example.jsonl
```

But `configs/curation.yaml` points to:

```yaml
decontam:
  local_benchmarks:
    - path: benchmark/qre_eval.jsonl
```

Choose one directory convention and use it consistently. Recommended: keep `curation_benchmark/` and update the config:

```yaml
decontam:
  enabled: true
  ngram: 13
  max_overlap: 0
  local_benchmarks:
    - path: curation_benchmark/qre_eval.jsonl
      fields: [question, answer, rationale, choices]
```

Create the real benchmark file from the example, then replace the example content with approved evaluation items:

```bash
cp curation_benchmark/qre_eval.example.jsonl \
   curation_benchmark/qre_eval.jsonl
```

Do not treat the example question as the actual evaluation benchmark. Keep the benchmark private if it is intended to be a held-out evaluation set. The decontamination builder warns and creates an empty index when the configured file is absent, so a successful pipeline exit does not prove that decontamination ran.

After changing benchmark content, rebuild the index and rerun the source-curation stage. The decontamination filter reads the generated index during curation.

### 2.2 Fix smoke-test directory references

The checked-in test directory is `curator_tests/`, but `curator_tests/smoke.sh` currently calls scripts under `tests/`.

Update these paths in `curator_tests/smoke.sh`:

```bash
python tests/make_synthetic.py "$W"
...
python tests/check_smoke.py "$W"
```

to:

```bash
python curator_tests/make_synthetic.py "$W"
...
python curator_tests/check_smoke.py "$W"
```

The same script's header comment should refer to `curator_tests/smoke.sh`.

Run it from the repository root:

```bash
bash curator_tests/smoke.sh
```

Also update `README_NEMO_CURATOR.md` references from `tests/smoke.sh` and `tests/test_ingest.py` to the actual `curator_tests/` paths.

### 2.3 Fix the run-script naming mismatch

The repository has `run_all_nemo_curator.sh`. Documentation currently tells the user to run `run_all.sh`.

Either update the documentation to use the existing filename:

```bash
bash run_all_nemo_curator.sh
```

or add a small compatibility wrapper named `run_all.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
exec bash run_all_nemo_curator.sh "$@"
```

Make it executable:

```bash
chmod +x run_all.sh run_all_nemo_curator.sh
```

### 2.4 Correct requirements and pin the environment

`requirements.txt` contains duplicate entries (including `requests`) and currently mixes harvesting and curation dependencies. `requirements-curation.txt` does not itself pin the NeMo Curator version even though the code imports version-sensitive NeMo Curator and Ray APIs.

Recommended policy:

1. Keep harvesting dependencies in `requirements.txt`.
2. Keep curation helper dependencies in `requirements-curation.txt`.
3. Install NeMo Curator from one tested, pinned container or source revision.
4. Record the exact container tag/digest, NeMo Curator version/commit, Ray version, Python version and CUDA/driver versions in `docs/dgx_spark_run_log.md`.
5. Do not run an unconstrained `pip install -U nemo-curator` after validating the environment.

The curation README says the code was built against a particular NeMo Curator commit and Ray version. Preserve that compatibility target when selecting the container. A newer container may have a different API and must pass the smoke test before use.

### 2.5 Make `.gitignore` clean and complete

The current `.gitignore` repeats several entries. Consolidate it and ensure these generated files are excluded:

```gitignore
# Python environments and caches
.venv/
venv/
__pycache__/
*.py[cod]

# Credentials and secrets
.env
*.key
credentials.json
*_credentials.json

# Logs and temporary files
*.log
*.tmp
*.part

# Harvested, ingested and curated data
data/raw/
data/ingested/
data/curated/
data/processed/
data/corpus_txt/

# Local caches
.cache/
.huggingface/
ray_results/
```

Keep the small `data/manual/**/.gitkeep` placeholders if you want those folders visible in Git. Never commit confidential Tata Motors datasets, API keys, or large raw corpora.

### 2.6 Review licence policy before training

- OSTI records are emitted with a rights-review marker. Do not treat every OSTI record as automatically eligible for training. Verify record-level and document-level rights and only then map it to an approved licence value.
- CC BY-SA sources (Wikipedia/Wikibooks/Stack Exchange) require attribution and share-alike compliance. Decide whether your training and redistribution policy permits them. If not, disable them for training or route them to retrieval.
- Patent records are public records, but preserve publication identifiers and confirm the terms of the dataset/export route.
- Commercial standards (IATF, AIAG-VDA, ISO, SAE, VDA) and Tata Motors proprietary data must remain outside pretraining unless you have the necessary rights. Keep them in the approved access-controlled retrieval environment.

A copyright-marker text filter is a safety net, not a substitute for source-level licence validation.

### 2.7 Confirm source matching with real records

Before a large run, inspect the actual metadata emitted by the harvesters:

```bash
python -m harvest.report
python -m qre_curate.prepare --scan
```

Compare observed `(source, subsource, licence)` values with `match:` and `licence_allow:` in `configs/curation.yaml`. Fix unmatched or unexpectedly rejected sources before processing the full corpus.

### 2.8 Fix stale test/documentation examples

The repository's test scripts and documentation must use the real checked-in paths:

```text
curator_tests/smoke.sh
curator_tests/make_synthetic.py
curator_tests/check_smoke.py
curator_tests/test_ingest.py
run_all_nemo_curator.sh
```

Do not rely on commands that refer to a nonexistent `tests/` directory or `run_all.sh` unless you add the wrapper described above.

---

## 3. First boot and host checks on DGX Spark

Use the supplied power adapter and complete the initial DGX Spark setup. Apply supported DGX OS updates before creating the project environment. Avoid manually upgrading or downgrading the NVIDIA driver/CUDA stack unless the DGX Spark release notes or NVIDIA support instructions require it.

Open a terminal and run:

```bash
uname -m
cat /etc/os-release
python3 --version
nvidia-smi
nvcc --version || true
docker --version
docker info --format '{{.Architecture}}'
```

Expected architecture:

```text
aarch64
```

The exact DGX OS, driver and CUDA versions depend on the installed software release. Record the actual output; do not copy version numbers from another Spark.

Check Docker GPU access:

```bash
sudo docker run --rm --gpus all nvcr.io/nvidia/cuda:13.0.0-base-ubuntu24.04 \
  nvidia-smi
```

If that exact CUDA test tag is not available for ARM64 in your registry, choose an NVIDIA CUDA image whose manifest explicitly includes `linux/arm64` and whose CUDA version is compatible with the installed driver.

The Docker/NVIDIA runtime is normally preconfigured on DGX Spark. If the test fails, diagnose Docker runtime and image architecture before debugging the QRE Python code.

Optional convenience (requires logging out and back in, or starting a new group session):

```bash
sudo usermod -aG docker "$USER"
newgrp docker
```

You can continue using `sudo docker` if you do not want to change group membership.

## 4. Storage layout

Do not store a multi-hundred-GB or multi-TB corpus on the Git checkout's system partition if you have a dedicated NVMe/SSD data volume.

Example layout (replace `/mnt/qre-data` with the actual mounted storage path):

```text
/mnt/qre-data/
├── raw/
├── ingested/
├── curated/
├── corpus_txt/
├── hf_cache/
└── logs/
```

Check free space and mount health:

```bash
df -h
lsblk -f
```

The repository's current configuration uses relative `data/` paths. You can either:
- change `paths.*` and `inputs:` in `configs/curation.yaml` to the external data volume; or
- keep the repository paths and create a symlink for the `data` directory.

Example symlink approach (only after confirming the destination is the correct mounted drive):

```bash
mkdir -p /mnt/qre-data
# Move/copy any existing data first; do not overwrite an existing data directory blindly.
mv data data_repo_backup
ln -s /mnt/qre-data data
```

Then verify:

```bash
readlink -f data
df -h data
```

Keep source code and small configs in Git; keep the corpus, intermediate shards, Ray spill files and final datasets on the data volume.

## 5. Clone the repository and create a harvesting environment

```bash
git clone https://github.com/smit-27/QRE_SLM_Tata_Motors.git
cd QRE_SLM_Tata_Motors
git status
```

Use a dedicated Python environment for harvesting and lightweight ingestion. Python 3.12 is a reasonable starting point if it is available on your DGX OS image.

```bash
sudo apt update
sudo apt install -y git curl tmux htop jq unzip \
  python3-venv python3-pip build-essential \
  poppler-utils tesseract-ocr

python3 -m venv .venv-harvest
source .venv-harvest/bin/activate
python -m pip install --upgrade pip wheel
pip install -r requirements.txt
```

Run the offline harvesting tests and connectivity checks:

```bash
python -m harvest.selftest
python -m harvest.netcheck
```

If you use `qre_curate.ingest` from this environment, install its non-NeMo extras too:

```bash
pip install -r requirements-curation.txt
```

Do not install a second copy of NeMo Curator into this host environment if you intend to run curation in the NVIDIA container.

Set API credentials only in the shell/session that needs them. Never place credentials in YAML or commit them:

```bash
export USPTO_API_KEY='...'
export CONTACT_EMAIL='your-contact-email@example.com'
```

Use your own contact email in `configs/sources.yaml`; do not commit personal credentials if the repository is public.

---

## 6. NeMo Curator environment: use an ARM64-compatible container first

NVIDIA documents NeMo Curator containers with ARM64/aarch64 support for text, image and video curation in the v26.07 container documentation. The NeMo Curator GPU quickstart and individual extras can have narrower platform prerequisites, so verify the exact image and feature combination instead of assuming an x86_64 installation recipe works on Spark.

### 6.1 Select and verify a container tag

Use the official NVIDIA NGC NeMo Curator repository:

```text
nvcr.io/nvidia/nemo-curator
```

Choose a release tag that is compatible with the NeMo Curator API used by this repository. Do not use `latest` for a reproducible run.

Set the chosen tag:

```bash
export NEMO_CURATOR_TAG='<verified-release-tag>'
export NEMO_CURATOR_IMAGE="nvcr.io/nvidia/nemo-curator:${NEMO_CURATOR_TAG}"
```

Authenticate to NGC if the selected image requires it:

```bash
docker login nvcr.io
```

For NGC API-key authentication, use username `$oauthtoken` and your NGC API key as the password. Do not paste the key into shell history or a tracked file.

Inspect the manifest before pulling:

```bash
docker buildx imagetools inspect "$NEMO_CURATOR_IMAGE"
```

Confirm that the manifest lists `linux/arm64`. If it only lists `linux/amd64`, do not run it under emulation as your production environment. Select an ARM64 image or use a documented NVIDIA-supported alternative.

Pull and inspect:

```bash
docker pull --platform linux/arm64 "$NEMO_CURATOR_IMAGE"
docker image inspect "$NEMO_CURATOR_IMAGE" \
  --format 'OS={{.Os}} ARCH={{.Architecture}}'
```

Expected:

```text
OS=linux ARCH=arm64
```

### 6.2 Start a container with the repository and data volume mounted

From the repository root:

```bash
export REPO_DIR="$PWD"
export QRE_DATA_DIR="/mnt/qre-data"   # change if using another data location

docker run --rm -it \
  --platform linux/arm64 \
  --gpus all \
  --ipc=host \
  --shm-size=16g \
  --ulimit memlock=-1 \
  --ulimit stack=67108864 \
  -v "$REPO_DIR:/workspace/QRE_SLM_Tata_Motors" \
  -v "$QRE_DATA_DIR:/mnt/qre-data" \
  -w /workspace/QRE_SLM_Tata_Motors \
  "$NEMO_CURATOR_IMAGE" \
  bash
```

If the image's documented virtual environment is at `/opt/venv`, activate it inside the container:

```bash
source /opt/venv/env.sh
```

Check architecture, Python and installed libraries:

```bash
uname -m
python --version
python -c "import nemo_curator; print('NeMo Curator import OK')"
python -c "import ray; print('Ray', ray.__version__)"
```

If the container has no `/opt/venv/env.sh`, consult the documentation for the exact selected image rather than guessing the environment path.

Install only the repository's helper dependencies inside the container if they are not already present:

```bash
pip install -r requirements-curation.txt
```

Do not casually run `pip install --upgrade torch`, `cupy`, `cudf`, `cuml`, `ray` or `nemo-curator` in the container. Such upgrades can break the image's tested CUDA/Python dependency set.

### 6.3 Validate the GPU stack

Inside the container:

```bash
python - <<'PY'
import platform
print("machine:", platform.machine())

import torch
print("torch:", torch.__version__)
print("torch CUDA build:", torch.version.cuda)
print("CUDA available:", torch.cuda.is_available())
if torch.cuda.is_available():
    print("GPU:", torch.cuda.get_device_name(0))
PY
```

For GPU deduplication, validate RAPIDS separately:

```bash
python - <<'PY'
import cudf
import cuml
print("cuDF:", cudf.__version__)
print("cuML:", cuml.__version__)
df = cudf.DataFrame({"text": ["bearing failure", "brake failure"]})
print(df)
PY
```

If RAPIDS imports fail, do not force-install random CUDA wheels. Continue with the repository's CPU deduplication backend until you have a verified ARM64/CUDA-compatible RAPIDS environment.

**Important:** NeMo Curator's text preprocessing pipeline and the optional RAPIDS fuzzy-dedup backend are separate GPU questions. The fact that the container runs on the Spark does not automatically prove that every optional GPU stage is compatible.

---

## 7. Harvest and ingest data

The master curation script does not harvest all sources. Harvesting and ingestion must happen first.

### 7.1 Run harvesting self-tests

In the harvesting environment:

```bash
python -m harvest.selftest
python -m harvest.netcheck
```

### 7.2 Start with small samples

```bash
python -m harvest.nhtsa --limit 1000
python -m harvest.ecfr
python -m harvest.report
```

Inspect the generated shards and manifest. Then run the full harvesters when the sample schema, source metadata and licence fields look correct.

For USPTO, configure the API key and test with a small number of files before the full resumable download:

```bash
export USPTO_API_KEY='...'
python -m harvest.uspto --list-only --debug
python -m harvest.uspto --max-files 2
```

Only after inspecting the output:

```bash
python -m harvest.uspto
```

### 7.3 Ingest additional source files

Examples:

PDF directory:

```bash
python -m qre_curate.ingest pdf-dir \
  --in data/manual/everyspec \
  --source everyspec \
  --subsource mil-hdbk \
  --licence "US Government work, public domain"
```

BigQuery CSV export:

```bash
python -m qre_curate.ingest table \
  --in patents.csv \
  --source google_patents \
  --subsource bigquery \
  --licence "Public patent record - verify terms" \
  --id-col publication_number \
  --title-col title \
  --text-cols abstract description \
  --include-title \
  --url-template "https://patents.google.com/patent/{id}" \
  --meta-cols cpc grant_date
```

Hugging Face ingestion examples and their licence decisions are documented in `README_NEMO_CURATOR.md`. Verify the dataset card and exact licence before ingesting any dataset.

### 7.4 Inspect source routing and licence decisions

Run:

```bash
python -m harvest.report
python -m qre_curate.prepare --scan
```

Review:
- source and subsource labels;
- licence strings;
- unmatched record counts;
- record counts per source;
- unexpected records rejected by the allowlist/blocklist.

Adjust `match:` and `licence_allow:` in `configs/curation.yaml` based on actual emitted metadata, not assumptions.

---

## 8. Run the curation pipeline in stages

Do not begin with the full multi-billion-token target. Start with a representative sample of each source and inspect every stage.

### 8.1 Prepare and route records

```bash
python -m qre_curate.prepare --config configs/curation.yaml
```

Expected output includes:

```text
data/curated/stage0/
  <source>/
  _prepare_stats.json
```

Check `_prepare_stats.json` for:
- `seen`;
- `kept`;
- `dropped_licence_blocked`;
- `dropped_licence_not_allowed`;
- `dropped_short`;
- unmatched source/subsource combinations.

### 8.2 Build the decontamination index

After the real QRE evaluation benchmark has been created:

```bash
python -m qre_curate.decontam_index \
  --config configs/curation.yaml
```

Optional public benchmark indexing (requires the `datasets` package and network access):

```bash
python -m qre_curate.decontam_index \
  --config configs/curation.yaml \
  --with-hf
```

Inspect:

```text
data/curated/decontam/index_stats.json
```

Confirm that `items_indexed` and `unique_ngrams` are non-zero. If they are zero, stop and fix the benchmark path/format before curation.

### 8.3 Run NeMo Curator source pipelines

For a first small test, select one or two sources:

```bash
python -m qre_curate.curate_source \
  --config configs/curation.yaml \
  --sources nhtsa_complaints nhtsa_recalls \
  --execution-mode streaming \
  --force
```

The code starts a Ray client. The default streaming executor may require several free CPUs. If resource pressure occurs, lower worker/CPU use or use batch mode for a small test:

```bash
python -m qre_curate.curate_source \
  --config configs/curation.yaml \
  --sources nhtsa_complaints \
  --num-cpus 4 \
  --execution-mode batch \
  --force
```

Do not assume batch mode and streaming mode have identical performance characteristics. Use the mode that passes the tests and is stable on the Spark.

### 8.4 Run deduplication

Start with the configured CPU backend:

```bash
python -m qre_curate.dedup \
  --config configs/curation.yaml \
  --backend cpu \
  --workers 8
```

Only after RAPIDS and the NeMo Curator GPU workflow have been independently validated on a small slice, try:

```bash
python -m qre_curate.dedup \
  --config configs/curation.yaml \
  --backend curator
```

The GPU backend currently uses NeMo Curator fuzzy deduplication and may not preserve the CPU backend's authoritative-source priority behavior when selecting a representative duplicate. Review the resulting source distribution before using it for the final corpus.

### 8.5 Build a small scratch corpus

The repository's from-scratch mix is designed for a smaller char-level or BPE model. Use a modest target for the first run:

```bash
python -m qre_curate.mix \
  --config configs/curation.yaml \
  --profile scratch \
  --total-tokens 1000000 \
  --export-txt data/corpus_txt
```

After validation, increase the token target to the intended project size. Do not assume the requested token target can be filled if selected sources have insufficient eligible documents.

### 8.6 Generate the report

```bash
python -m qre_curate.report \
  --config configs/curation.yaml \
  --out docs/curation_manifest.md
```

Inspect the report and final manifest:

```text
data/curated/final/mix_manifest.json
docs/curation_manifest.md
```

---

## 9. Run the complete pipeline

After fixing the script/documentation path mismatches and passing the small tests, run from the repository root inside the curation environment:

```bash
MODE=scratch \
TOTAL_TOKENS=60000000 \
EXEC_MODE=streaming \
bash run_all_nemo_curator.sh
```

For a full DAPT mix (only after the source corpus and token budgets are ready):

```bash
MODE=dapt \
EXEC_MODE=streaming \
bash run_all_nemo_curator.sh
```

For a constrained test:

```bash
MODE=scratch \
TOTAL_TOKENS=1000000 \
EXEC_MODE=batch \
CPUS=4 \
bash run_all_nemo_curator.sh
```

The script's current stages are:

1. `prepare.py` — route records and apply the licence gate.
2. `decontam_index.py` — build benchmark n-gram index.
3. `curate_source.py` — run NeMo Curator modifiers and filters.
4. `dedup.py` — exact and near-duplicate removal.
5. `mix.py` — source mixing and train/validation split.
6. `report.py` — write the curation manifest.

The script does **not** run the source harvesters or all PDF/Hugging Face ingestion commands automatically. Run those first.

---

## 10. DGX Spark resource management and operational practice

### 10.1 Monitor the system

On the host, use:

```bash
watch -n 2 nvidia-smi
htop
free -h
df -h
```

`nvidia-smi` is useful for device/driver status even if the total memory field is not supported. Also monitor system memory and swap because CPU and GPU share unified memory.

Inside the container, monitor Ray and pipeline logs. Keep enough memory headroom for the OS, filesystem cache, Ray object store, Python workers and GPU kernels.

### 10.2 Start conservatively

- Begin with one source and a small number of documents.
- Increase CPU workers gradually.
- Keep Ray object-store and spill directories on fast local storage with adequate free space.
- Avoid running harvesting, PDF OCR, large deduplication and model training simultaneously during initial validation.
- Use `tmux` for long-running sessions.
- Keep logs and a run manifest for each experiment.

Example:

```bash
tmux new -s qre-curation
# run your curation commands
# detach: Ctrl-b then d
tmux attach -t qre-curation
```

### 10.3 Resume and rerun carefully

`curate_source.py` uses per-source `_DONE` markers. If you change the benchmark, filter configuration or source text, rerun the affected source with `--force`. Do not trust an old `_DONE` marker after changing the processing logic.

`prepare.py` rebuilds stage0. `dedup.py` rebuilds stage2. `mix.py` rebuilds the final mix. Keep a copy of the config and code commit associated with each final corpus.

---

## 11. Validation checklist before nanoGPT training

Do not train on the final corpus until all these checks pass:

- [ ] DGX Spark reports `aarch64`; Docker image is `linux/arm64`.
- [ ] Container can see the NVIDIA GPU.
- [ ] NeMo Curator and Ray imports succeed in the selected environment.
- [ ] RAPIDS/cuDF/cuML imports succeed if GPU dedup is selected.
- [ ] `python -m harvest.selftest` passes.
- [ ] `python -m harvest.netcheck` has been reviewed.
- [ ] `curator_tests/smoke.sh` passes after its path fixes.
- [ ] `curator_tests/test_ingest.py` passes.
- [ ] Benchmark path is correct and decontamination index is non-empty.
- [ ] No unexpected source/subsource values remain unmatched.
- [ ] Licence allowlists/blocklists have been reviewed by source.
- [ ] OSTI rights-review records are excluded until approved.
- [ ] Copyrighted standards and confidential company data are excluded from training.
- [ ] PII redaction has been sampled manually, including VIN handling.
- [ ] Digits, units, equations, tables and engineering identifiers are preserved adequately.
- [ ] Exact and near-duplicate counts are plausible.
- [ ] Train and validation document IDs do not overlap.
- [ ] Validation set is non-empty and contains representative QRE topics.
- [ ] The final manifest, config, code commit and software versions are archived.

### Tokenizer handoff

The current curation pipeline estimates tokens as `characters / 4`. This is only a rough planning estimate. Once the nanoGPT tokenizer is selected, calculate real token counts with that tokenizer and update the corpus manifest. Keep the final train/validation split document-safe and do not merge validation text into training.

Expected handoff:

```text
data/curated/final/
├── train/
├── val/
└── mix_manifest.json

data/corpus_txt/
├── train.txt
└── val.txt
```

Use JSONL if your training data loader consumes records and text files only if your nanoGPT training script expects flat text. Preserve the source metadata and licence manifest alongside the corpus.

---

## 12. Troubleshooting quick reference

| Symptom | First check |
|---|---|
| `exec format error` or image pull platform error | Confirm the image manifest includes `linux/arm64`; do not use x86-only image |
| `torch.cuda.is_available()` is false | Check host driver, `--gpus all`, container CUDA compatibility and image architecture |
| `No module named nemo_curator` | Activate the container's documented environment (for example `/opt/venv/env.sh`) |
| `No module named cudf` | GPU dedup dependency is absent or unsupported in this environment; use CPU backend until resolved |
| Ray fails to start | Check Ray version, auth token generation, available CPUs, shared memory and container permissions |
| `benchmark file not found` | Fix `curation_benchmark/qre_eval.jsonl` path in YAML |
| Empty decontamination index | Check benchmark file exists, JSONL fields match, and each item is at least 13 words |
| Many unmatched records | Run `prepare --scan`; reconcile source/subsource strings with YAML regexes |
| Source routed but zero kept | Inspect licence strings, allowlists, minimum character threshold and source profile |
| Out-of-memory or Ray worker killed | Reduce workers/partitions, use smaller source batches, check unified memory and spill storage |
| GPU dedup output loses source preference | Use CPU backend for priority-aware representative selection or add an explicit priority-preserving post-pass |
| Pipeline skips a source unexpectedly | Inspect its `_DONE` marker; rerun with `--force` after config/data changes |

---

## 13. Run log template

For every production corpus build, save a run record in `docs/dgx_spark_run_log.md`:

```text
Date:
Git commit:
DGX Spark model / system:
DGX OS:
Kernel:
CPU architecture:
Python:
NVIDIA driver:
CUDA toolkit:
Container image and digest:
NeMo Curator version / commit:
Ray version:
RAPIDS / cuDF / cuML versions:
Curation config checksum:
Harvest sources included:
Licence policy revision:
Benchmark revision:
Dedup backend:
Execution mode:
Input document count:
Final train documents / estimated tokens:
Final validation documents / estimated tokens:
Warnings / rejected sources:
Operator:
```

This makes the corpus reproducible and helps distinguish a data change from a software-stack change.

---

## 14. Recommended execution order

1. Fix the benchmark path, smoke-test paths and run-script naming.
2. Complete DGX Spark first boot and record the host software versions.
3. Validate Docker GPU access and an ARM64 NeMo Curator container.
4. Run harvesting self-tests and a small NHTSA/eCFR sample.
5. Inspect source routing and licence decisions.
6. Run the synthetic curation smoke test.
7. Curate one small real source and inspect its output manually.
8. Validate CPU dedup; then separately test GPU dedup if RAPIDS is available.
9. Build a small scratch corpus and inspect train/validation quality.
10. Scale up the corpus and only then begin nanoGPT tokenizer/training preparation.

**Principle:** A successful command is not the same as a validated corpus. Treat source rights, record routing, decontamination, deduplication and train/validation separation as release gates.
