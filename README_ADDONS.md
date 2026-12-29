# QRE harvesting extensions

These are additive harvesters. They write gzip JSONL records under `data/raw/<source>/`
using the repository README's common schema. They do not overwrite existing harvesters.

## Install

```bash
pip install requests
# Optional Google Patents BigQuery support:
pip install google-cloud-bigquery
```

Set a real contact email for polite API identification:

```bash
# Linux/macOS
export CONTACT_EMAIL="your-email@example.com"
# PowerShell
$env:CONTACT_EMAIL="your-email@example.com"
```

## Run from the repository root

```bash
python -m harvest.harvest_extensions openalex --query '"failure mode" automotive' --max-records 500
python -m harvest.harvest_extensions osti --query 'reliability battery failure' --max-records 300
python -m harvest.harvest_extensions wikibooks --query 'engineering reliability' --max-records 100
```

Google Patents BigQuery:

1. Enable BigQuery API in a Google Cloud project.
2. Authenticate with Application Default Credentials (`gcloud auth application-default login`).
3. Run:

```bash
python -m harvest.harvest_extensions patents-bq --limit 1000
```

## Important legal/data-quality gates

- OpenAlex keeps only records whose best OA location explicitly reports CC-BY or CC0. Review the licence field and source terms before training.
- OSTI output is marked `US government / verify record-level rights`; do not treat every record as automatically public domain. Check the record and document-level rights before admitting it to training.
- Wikibooks is CC BY-SA. Preserve attribution and comply with share-alike obligations. If your training policy excludes share-alike material, route it to retrieval instead.
- Patent records are public patent records, but retain publication identifiers and verify dataset terms. Patent text can include claims and boilerplate; apply your normal curation and dedup stages.
- These scripts harvest metadata/abstracts or text exposed by the source APIs. They do not bypass paywalls or download restricted full text.
- API schemas and dataset schemas can change. Run small limits first and inspect the JSONL output before large pulls.

## Integration

The current repository README documents `python -m harvest.report`. After adding these scripts, run that report and ensure its discovery logic scans `data/raw/**/*.jsonl.gz`.

Do not add duplicate `harvest/` modules if your local branch already has files with these exact names. Merge the new `harvest_extensions.py` into your existing `harvest/` package.
