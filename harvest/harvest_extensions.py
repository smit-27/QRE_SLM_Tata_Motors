"""
Supplemental QRE source harvesters.

These scripts write the repository's documented record schema:
id, source, subsource, url, licence, retrieved_at, vertical, title, text, meta, sha256

Run from the repository root:
  python -m harvest.harvest_extensions openalex --query '"failure mode" automotive'
  python -m harvest.harvest_extensions osti --query reliability battery
  python -m harvest.harvest_extensions wikibooks --query engineering reliability
  python -m harvest.harvest_extensions patents-bq --limit 1000

Install optional dependencies as needed:
  pip install requests
  pip install google-cloud-bigquery  # only for patents-bq
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "raw"
TIMEOUT = 45
UA = "QRE-SLM-corpus-harvester/1.0 (academic research; set CONTACT_EMAIL)"
CONTACT = os.getenv("CONTACT_EMAIL", "replace-with-contact@example.org")


def clean(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def abstract_from_inverted_index(index: dict | None) -> str:
    if not isinstance(index, dict):
        return ""
    words = {}
    for word, positions in index.items():
        for pos in positions:
            words[int(pos)] = word
    return " ".join(words[k] for k in sorted(words))


def record(source: str, subsource: str, url: str, licence: str,
           vertical: str, title: str, body: str, meta: dict | None = None) -> dict:
    title, body = clean(title), clean(body)
    payload = (title + "\n\n" + body).strip()
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return {
        "id": f"{source}:{digest[:20]}",
        "source": source,
        "subsource": subsource,
        "url": url or "",
        "licence": licence or "UNKNOWN - REVIEW REQUIRED",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "vertical": vertical,
        "title": title,
        "text": body,
        "meta": meta or {},
        "sha256": digest,
    }


def writer(source: str):
    folder = OUT / source
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = folder / f"{source}_{stamp}.jsonl.gz"
    import gzip
    return path, gzip.open(path, "wt", encoding="utf-8")


def save_rows(source: str, rows: Iterable[dict]) -> int:
    path, fh = writer(source)
    count = 0
    with fh:
        for row in rows:
            if row.get("text", "").strip():
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                count += 1
    print(f"{source}: wrote {count:,} records -> {path}")
    return count


def get_json(url: str, params: dict | None = None) -> Any:
    response = requests.get(url, params=params, timeout=TIMEOUT,
                            headers={"User-Agent": UA})
    response.raise_for_status()
    return response.json()


def harvest_openalex(query: str, max_records: int, mailto: str) -> int:
    """OpenAlex works API. Only CC0/CC-BY records are retained by default."""
    def rows():
        cursor = "*"
        emitted = 0
        while emitted < max_records:
            data = get_json("https://api.openalex.org/works", {
                "search": query, "per-page": min(100, max_records-emitted),
                "cursor": cursor, "mailto": mailto or CONTACT,
            })
            results = data.get("results", [])
            if not results:
                break
            for item in results:
                loc = item.get("best_oa_location") or {}
                licence = (loc.get("license") or "").lower()
                if licence not in {"cc-by", "cc0"}:
                    continue
                abstract = abstract_from_inverted_index(item.get("abstract_inverted_index"))
                if not abstract:
                    continue
                doi = item.get("doi") or ""
                url = doi or item.get("id", "")
                yield record("openalex", "works", url, licence.upper(),
                    "engineering", item.get("title", ""), abstract,
                    {"openalex_id": item.get("id"), "doi": doi,
                     "publication_year": item.get("publication_year"),
                     "type": item.get("type"), "license": licence})
                emitted += 1
                if emitted >= max_records:
                    break
            cursor = (data.get("meta") or {}).get("next_cursor")
            if not cursor:
                break
            time.sleep(0.15)
    return save_rows("openalex", rows())


def harvest_osti(query: str, max_records: int) -> int:
    """OSTI API metadata/abstract harvest. Treat licence as review-required."""
    def rows():
        offset = 0
        emitted = 0
        while emitted < max_records:
            params = {"q": query, "rows": min(100, max_records-emitted),
                      "page": offset, "sort": "date"}
            data = get_json("https://www.osti.gov/api/v1/records", params)
            items = data if isinstance(data, list) else data.get("records", [])
            if not items:
                break
            for item in items:
                title = item.get("title") or ""
                abstract = item.get("description") or item.get("abstract") or ""
                if not abstract:
                    continue
                links = item.get("links") or {}
                url = item.get("doi") or item.get("product_url") or links.get("html") or ""
                yield record("osti", "DOE technical reports", url,
                    "US government / verify record-level rights",
                    "reliability_engineering", title, abstract,
                    {"osti_id": item.get("osti_id") or item.get("id"),
                     "publication_date": item.get("publication_date"),
                     "authors": item.get("authors"), "product_type": item.get("product_type"),
                     "rights_review_required": True})
                emitted += 1
                if emitted >= max_records:
                    break
            offset += len(items)
            if len(items) < params["rows"]:
                break
            time.sleep(0.2)
    return save_rows("osti", rows())


def harvest_wikibooks(query: str, max_records: int) -> int:
    """MediaWiki API search/extract. CC BY-SA requires attribution/share-alike."""
    def rows():
        data = get_json("https://en.wikibooks.org/w/api.php", {
            "action": "query", "list": "search", "srsearch": query,
            "srnamespace": 0, "srlimit": min(50, max_records),
            "format": "json", "formatversion": 2,
        })
        hits = data.get("query", {}).get("search", [])
        titles = [h["title"] for h in hits]
        for start in range(0, len(titles), 20):
            batch = titles[start:start+20]
            pages = get_json("https://en.wikibooks.org/w/api.php", {
                "action": "query", "prop": "extracts|info", "inprop": "url",
                "explaintext": 1, "exsectionformat": "plain",
                "titles": "|".join(batch), "format": "json",
                "formatversion": 2,
            }).get("query", {}).get("pages", [])
            for page in pages:
                body = page.get("extract", "")
                if body:
                    yield record("wikibooks", "English Wikibooks",
                        page.get("fullurl", ""), "CC BY-SA (retain attribution/share-alike)",
                        "engineering", page.get("title", ""), body,
                        {"pageid": page.get("pageid"), "license": "CC BY-SA"})
    return save_rows("wikibooks", rows())


def harvest_patents_bigquery(limit: int, cpc_prefixes: list[str]) -> int:
    """Query Google patents-public-data. Requires ADC credentials and BigQuery API."""
    try:
        from google.cloud import bigquery
    except ImportError as exc:
        raise SystemExit("Install google-cloud-bigquery to use patents-bq") from exc

    client = bigquery.Client()
    # CPC is an array of STRUCTs in the public publications table.
    prefixes = ", ".join("'" + p.replace("'", "") + "%'" for p in cpc_prefixes)
    sql = f"""
      SELECT publication_number, country_code, title, abstract, description,
             ARRAY(SELECT c.code FROM UNNEST(cpc) c LIMIT 30) AS cpc_codes
      FROM `patents-public-data.patents.publications`
      WHERE country_code = 'US'
        AND EXISTS (
          SELECT 1 FROM UNNEST(cpc) c
          WHERE STARTS_WITH(c.code, ({' OR '.join('"' + p + '"' for p in cpc_prefixes)}))
        )
        AND description IS NOT NULL
      LIMIT @row_limit
    """
    # Use a simpler OR predicate to avoid interpolating untrusted user input.
    ors = " OR ".join([f"STARTS_WITH(c.code, '{p}')" for p in cpc_prefixes])
    sql = f"""
      SELECT publication_number, country_code, title, abstract, description,
             ARRAY(SELECT c.code FROM UNNEST(cpc) c LIMIT 30) AS cpc_codes
      FROM `patents-public-data.patents.publications`
      WHERE country_code = 'US'
        AND EXISTS (SELECT 1 FROM UNNEST(cpc) c WHERE {ors})
        AND description IS NOT NULL
      LIMIT @row_limit
    """
    config = bigquery.QueryJobConfig(query_parameters=[
        bigquery.ScalarQueryParameter("row_limit", "INT64", limit)])
    results = client.query(sql, job_config=config).result()

    def rows():
        for item in results:
            pub = item.publication_number or ""
            title = item.title or ""
            abstract = item.abstract or ""
            description = item.description or ""
            text = "\n".join(x for x in [abstract, description] if x)
            yield record("google_patents_bigquery", "US CPC-filtered patents",
                f"https://patents.google.com/patent/{pub}/en",
                "Public patent record; verify source terms and retain patent ID",
                "automotive_engineering", title, text,
                {"publication_number": pub, "country_code": item.country_code,
                 "cpc_codes": list(item.cpc_codes or []), "dataset":
                 "patents-public-data.patents.publications"})
    return save_rows("google_patents_bigquery", rows())


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("openalex", "osti", "wikibooks"):
        p = sub.add_parser(name)
        p.add_argument("--query", required=True)
        p.add_argument("--max-records", type=int, default=500)
        if name == "openalex":
            p.add_argument("--mailto", default=CONTACT)
    p = sub.add_parser("patents-bq")
    p.add_argument("--limit", type=int, default=1000)
    p.add_argument("--cpc", nargs="+", default=["B60", "B62D", "F02", "F16", "G01M", "G05B"])
    args = parser.parse_args()
    if args.command == "openalex":
        harvest_openalex(args.query, args.max_records, args.mailto)
    elif args.command == "osti":
        harvest_osti(args.query, args.max_records)
    elif args.command == "wikibooks":
        harvest_wikibooks(args.query, args.max_records)
    else:
        harvest_patents_bigquery(args.limit, args.cpc)


if __name__ == "__main__":
    main()
