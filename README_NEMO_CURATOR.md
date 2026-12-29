# QRE corpus curation with NVIDIA NeMo Curator

Turns everything in `QRE_SLM_Final_Data_Sources.md` into a clean, licence-checked, de-duplicated, decontaminated
training corpus. Built and tested against NeMo Curator `NVIDIA-NeMo/Curator` @ `eb03309` (2026-12-28, Ray-based
`Pipeline`/`ProcessingStage` API), Python 3.12, Ray 2.61.

```
harvest (your repo)  ─┐
ingest.py (PDF/CSV/HF/SE) ─┴─► prepare ─► curate_source ─► dedup ─► mix ─► report
                             route+licence   NeMo Curator     global     budgets,     attrition
                             gate            filters/PII/     exact +    upsampling,  table
                                             decontam         near-dup   train/val
```

## How it maps onto the reference "Data Curation Pipeline" diagram

| Diagram stage | Here | Deliberate difference |
| --- | --- | --- |
| Stage 1 modifiers (boilerplate, HTML, Unicode, quotes, whitespace) | Curator `UnicodeReformatter` (ligatures, curly quotes, NFC) + `TextCleaner` (dehyphenate, page marks, repeated headers/footers, reference lists, patent boilerplate, NHTSA staff initials) | NFC not NFKC, so units like m/s² survive |
| Stage 1 heuristic filters (word count, repeated n-grams, URLs, symbols, **numbers**) | Curator heuristic filters, thresholds per profile in `profiles.py` | **The Numbers / non-alphanumeric filters are removed or loosened** for NHTSA, regulations, MIL/NASA PDFs and patents: digits, tables and clause numbers are the signal in this domain |
| Stage 2 language ID + fastText quality classifiers | `CommonEnglishWordsFilter` + `QreRelevanceFilter` (QRE keyword density) on broad sources | The corpus is English-only for now; swap in a fastText classifier once the ~2k relevance labels exist (`relevance.lexicon_file` / Curator `FastTextQualityFilter`) |
| Stage 3 exact + fuzzy dedup | `dedup.py`: exact + MinHash-LSH, **across sources, authoritative source wins** (`priority:`) | `--backend curator` uses Curator's GPU workflow instead |
| Stage 4 toxicity filtering | **Not applied** | Crash/injury narratives are the signal in NHTSA data; a toxicity classifier would remove them |
| Stage 4 PII redaction | `PIIRedactor` (email, phone, SSN, VIN serial) | NER redactors (e.g. GLiNER) also tag vehicle identifiers and dates, which would erase make/model/year |
| Stage 4 decontamination | `DecontaminationFilter`: 13-gram overlap vs the QRE benchmark (+ MMLU/GSM8K/IFEval with `--with-hf`) | |
| (not in diagram) | Licence gate in `prepare.py`; `CopyrightMarkerFilter` safety net | Keeps IATF/AIAG/VDA/SAE/ISO text out of the weights (Section 3 of the data-source table) |

## Install (DGX Spark)

```bash
python3.12 -m venv .venv && source .venv/bin/activate        # Curator needs Python 3.11-3.13
pip install "nemo-curator[text_cpu]"                           # core + filters; add the next line only if you want GPU dedup
pip install "nemo-curator[deduplication_cuda13]"               # optional: RAPIDS (cudf/cuml 26.8) for --backend curator
pip install -r requirements-curation.txt
python -c "import cudf"                                        # if this fails, stay on the default cpu dedup backend
sudo apt install -y poppler-utils tesseract-ocr                # only for ingest.py pdf-dir OCR of scanned PDFs
```

Ray >= 2.60 refuses to start without an auth token and Curator does not create one; `curate_source.py` runs
`ray get-auth-token --generate` for you. The Spark is an ARM machine: if pip's PyTorch conflicts with the system
CUDA build, use NVIDIA's NeMo Curator container instead of a venv.

## Run

1. **Get every source into the shared schema** (`data/raw` from your harvester, `data/ingested` from `ingest.py`):

   | Source | Command |
   | --- | --- |
   | NHTSA, eCFR, USPTO | your existing `harvest/` modules (already writes `data/raw`) |
   | NTRS / EverySpec / NIST / arXiv / DTIC | `harvest/adapt_existing.py` |
   | MIL, ASSIST, NASA standards, UNECE, EUR-Lex, DTIC/OSTI/NTRS downloads, gov human-factors docs, NHTSA research reports (PDFs) | `python -m qre_curate.ingest pdf-dir --in <folder> --source <name> --subsource <x> --licence "US Government work, public domain"` |
   | Google Patents (BigQuery export) | `python -m qre_curate.ingest table --in patents.csv --source google_patents --subsource bigquery --licence "public domain" --id-col publication_number --title-col title --text-cols abstract description --include-title --url-template "https://patents.google.com/patent/{id}" --meta-cols cpc grant_date` |
   | Wikipedia / Wikibooks | `ingest hf --dataset wikimedia/wikipedia --name 20231101.en --source wikipedia --subsource en --licence "CC BY-SA 4.0" --title-col title --url-col url --prefilter-relevance` |
   | FineWeb-Edu / FineMath | `ingest hf --dataset HuggingFaceFW/fineweb-edu --name sample-10BT --source fineweb_edu --licence "ODC-By 1.0" --max-tokens 400000000` (FineMath: `HuggingFaceTB/finemath`, `--name finemath-3plus`) |
   | Stack Exchange | `ingest stackexchange --in <site>/Posts.xml --site engineering.stackexchange.com` (also `mechanics.stackexchange.com`) |
   | Synthetic QRE text | write jsonl in the shared schema with `source: synthetic` |
   | OpenAlex / CORE / PMC open-access papers | harvesting is not included here (see Limits); land PDFs in a folder and use `pdf-dir` with `--licence "CC BY 4.0"` |

2. `python -m qre_curate.prepare --scan` prints the real `(source, subsource, licence)` values in your shards; edit the
   `match:` regexes in `configs/curation.yaml` if any records show up as UNMATCHED.
3. Copy `curator_benchmark/qre_eval.example.jsonl` to `curator_benchmark/qre_eval.jsonl` and replace it with the real 400-question
   benchmark (fields `question`, `answer`, `rationale`, `choices`). **Note:** `curator_benchmark/qre_eval.jsonl` is currently
   missing from the repository; if it is absent, `qre_curate/decontam_index.py` warns and writes an empty index.
   Production curation must not be considered fully validated without the real benchmark.
4. `bash run_all_nemo_curator.sh` (DAPT recipe) or `MODE=scratch TOTAL_TOKENS=60000000 bash run_all_nemo_curator.sh` (small model; also writes
   `data/corpus_txt/train.txt` and `val.txt` for your Karpathy-style training script).

Outputs: `data/curated/final/{train,val}/*.jsonl.gz`, `data/curated/final/mix_manifest.json`, `docs/curation_manifest.md`
(per-source counts after every stage, licences present, tokens in the final mix).

## Configuration cheat-sheet (`configs/curation.yaml`)

* Add a source: one entry under `sources:` with a `profile`, a `match`, and optionally `licence_allow`, `upsample`,
  `target_tokens`, `group`, `priority`, `in_scratch` / `scratch_share`.
* Loosen a filter for one source: `filters: {Numbers: {max_number_to_text_ratio: 0.5}}`; remove one: `filters: {Numbers: false}`.
* Change the token estimate once the BPE tokenizer exists: `chars_per_token`.
* Group caps (patents 550M, gov_methods 100M, ...) are the percentage columns of the data-source table.

## Tests

`bash curator_tests/smoke.sh` generates a 25-record synthetic corpus in which every record is designed to hit one stage (junk,
exact and near duplicates, PII, a copyright-marked scan, an NC-licensed file, a benchmark-leaking patent, off-topic
Wikipedia, a truncated .gz) and asserts the outcome. `python curator_tests/test_ingest.py` covers the ingest adapters
including OCR of an image-only PDF.

## Limits (read before trusting numbers)

* `--backend curator` (GPU fuzzy dedup) could not be run where this was written (no GPU). It follows NeMo Curator's own
  tutorial, but run it on a small slice first. It keeps an arbitrary member of a duplicate group, not the highest-priority one.
* `ingest.py hf` (network streaming) was tested only through its row-conversion function, not against the live datasets.
* Not included: harvesters for OpenAlex/CORE/PMC, UNECE, EUR-Lex, NASA Technical Standards, OSTI and NHTSA research
  reports (they need to land as PDFs/JSON first), the fastText relevance classifier, and SFT-format data (SmolTalk, DPO pairs).
* Decontamination only indexes benchmark items of at least `ngram` (13) words; shorter items are counted in
  `index_stats.json` but not matched.
* Token counts are `chars / 4` estimates until the real tokenizer is plugged in.
* The cpu dedup backend is single-node Python: fine for hundreds of MB, slow for the full 550M-token patent slice; use the GPU backend there.
