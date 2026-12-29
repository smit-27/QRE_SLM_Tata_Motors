"""Turn the sources that the harvester does not produce into the shared schema (id, source, subsource, url, licence,
retrieved_at, vertical, title, text, meta, sha256) as gzip jsonl under data/ingested/<source>/.

    # PDFs (UNECE, MIL/ASSIST, NASA standards, NTRS/DTIC/OSTI downloads, gov human-factors docs, NHTSA research reports)
    python -m qre_curate.ingest pdf-dir --in downloads/mil --source assist --subsource mil-hdbk \
        --licence "US Government work, public domain" --vertical reliability

    # Google Patents on BigQuery: export your CPC-filtered query result to CSV or newline-JSON, then
    python -m qre_curate.ingest table --in patents.csv --source google_patents --subsource bigquery --licence "public domain" \
        --id-col publication_number --title-col title --text-cols abstract description \
        --url-template "https://patents.google.com/patent/{id}" --meta-cols cpc grant_date

    # Hugging Face datasets (streamed): Wikipedia (relevance-prefiltered), FineWeb-Edu, FineMath, HUPD ...
    python -m qre_curate.ingest hf --dataset wikimedia/wikipedia --name 20231101.en --source wikipedia --subsource en \
        --licence "CC BY-SA 4.0" --title-col title --url-col url --prefilter-relevance
    python -m qre_curate.ingest hf --dataset HuggingFaceFW/fineweb-edu --name sample-10BT --source fineweb_edu \
        --licence "ODC-By 1.0" --max-tokens 400000000

    # Stack Exchange data dump (Posts.xml from the official dump)
    python -m qre_curate.ingest stackexchange --in engineering.stackexchange.com/Posts.xml --site engineering.stackexchange.com

Re-running pdf-dir skips files already listed in <out>/_done_files.txt.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Iterable, Iterator

from .common import ShardWriter, iter_jsonl

TODAY = time.strftime("%Y-%m-%d")


def make_record(source: str, subsource: str, text: str, url: str = "", licence: str = "", title: str = "",
                vertical: str = "", meta: dict | None = None, rid: str | None = None) -> dict:
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return {"id": rid or f"{source}-{sha[:16]}", "source": source, "subsource": subsource, "url": url,
            "licence": licence, "retrieved_at": TODAY, "vertical": vertical, "title": title,
            "text": text, "meta": meta or {}, "sha256": sha}


def _writer(out_root: str, source: str) -> ShardWriter:
    # unique prefix: a re-run adds shards instead of overwriting earlier ones
    return ShardWriter(Path(out_root) / source, docs_per_shard=20000, prefix=f"part-{int(time.time())}", gz=True)


# ------------------------------------------------------------------------------------------------ PDFs
def _pymupdf_text(path: Path) -> tuple[str, int]:
    try:
        import pymupdf
    except ImportError:  # older PyMuPDF only exposes the legacy `fitz` name
        import fitz as pymupdf
    with pymupdf.open(path) as doc:
        return "\n".join(page.get_text() for page in doc), doc.page_count


def _pdftotext(path: Path) -> tuple[str, int]:
    out = subprocess.run(["pdftotext", str(path), "-"], capture_output=True, text=True, check=True).stdout
    try:
        info = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True).stdout
        pages = int(re.search(r"Pages:\s+(\d+)", info).group(1))
    except Exception:
        pages = max(1, out.count("\f"))
    return out, pages


def _docling_text(path: Path) -> tuple[str, int]:
    from docling.document_converter import DocumentConverter
    res = DocumentConverter().convert(str(path))
    return res.document.export_to_markdown(), len(getattr(res.document, "pages", {}) or {}) or 1


def _ocr_pdf(path: Path) -> str:
    if not (shutil.which("pdftoppm") and shutil.which("tesseract")):
        raise RuntimeError("OCR needs poppler-utils (pdftoppm) and tesseract-ocr")
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(["pdftoppm", "-r", "150", "-jpeg", str(path), f"{td}/p"], check=True)
        pages = sorted(Path(td).glob("p*.jpg"))
        out = []
        for img in pages:
            out.append(subprocess.run(["tesseract", str(img), "-", "--psm", "1"], capture_output=True, text=True).stdout)
        return "\n\f".join(out)


def extract_pdf(path: Path, engine: str = "auto", ocr: str = "auto") -> tuple[str, str, int]:
    """-> (text, engine_used, pages). Falls back to OCR when the text layer is (nearly) empty."""
    errors = []
    candidates = {"pymupdf": [_pymupdf_text], "pdftotext": [_pdftotext], "docling": [_docling_text],
                  "auto": [_pymupdf_text, _pdftotext]}[engine]
    text, used, pages = "", engine, 1
    for fn in candidates:
        try:
            text, pages = fn(path)
            used = fn.__name__.strip("_").replace("_text", "")
            break
        except Exception as e:  # noqa: BLE001 - try the next engine
            errors.append(f"{fn.__name__}: {e}")
    if not text and errors and ocr == "never":
        raise RuntimeError("; ".join(errors))
    if ocr != "never" and len(text.strip()) < 100 * max(1, pages):
        try:
            ocr_text = _ocr_pdf(path)
            if len(ocr_text.strip()) > len(text.strip()):
                text, used = ocr_text, "ocr"
        except Exception as e:  # noqa: BLE001
            errors.append(f"ocr: {e}")
    if not text.strip():
        raise RuntimeError("no text extracted (" + "; ".join(errors) + ")")
    return text, used, pages


def cmd_pdf_dir(a) -> None:
    root = Path(a.inp)
    out = _writer(a.out_root, a.source)
    done_file = Path(a.out_root) / a.source / "_done_files.txt"
    done = set(done_file.read_text().splitlines()) if done_file.exists() else set()
    n_ok = n_fail = 0
    with open(done_file, "a", encoding="utf-8") as dflog:
        for pdf in sorted(root.rglob("*.pdf")):
            rel = str(pdf.relative_to(root))
            if rel in done:
                continue
            try:
                text, used, pages = extract_pdf(pdf, a.engine, a.ocr)
            except Exception as e:  # noqa: BLE001
                print(f"[fail] {rel}: {e}")
                n_fail += 1
                continue
            url = (a.url_prefix.rstrip("/") + "/" + rel) if a.url_prefix else f"file://{rel}"
            out.write(make_record(a.source, a.subsource, text, url, a.licence, pdf.stem, a.vertical,
                                  {"file": rel, "pages": pages, "extraction": used}))
            dflog.write(rel + "\n")
            dflog.flush()
            n_ok += 1
    out.close()
    print(f"pdf-dir: {n_ok} extracted, {n_fail} failed -> {Path(a.out_root) / a.source}")


# ------------------------------------------------------------------------------------------------ CSV / JSONL tables
def _iter_table(path: Path) -> Iterator[dict]:
    name = path.name.lower()
    if name.endswith((".jsonl", ".jsonl.gz", ".json")):
        yield from iter_jsonl(path)
    else:
        csv.field_size_limit(sys.maxsize)  # patent descriptions are huge
        with open(path, newline="", encoding="utf-8") as f:
            yield from csv.DictReader(f)


def rows_to_records(rows: Iterable[dict], a) -> Iterator[dict]:
    for row in rows:
        parts = [str(row.get(c) or "").strip() for c in a.text_cols]
        text = "\n\n".join(p for p in parts if p)
        title = str(row.get(a.title_col) or "").strip() if a.title_col else ""
        if a.include_title and title:
            text = title + "\n\n" + text
        if not text:
            continue
        rid = str(row.get(a.id_col)) if a.id_col and row.get(a.id_col) else None
        if a.url_template and rid:
            url = a.url_template.format(id=rid)
        else:
            url = str(row.get(a.url_col) or "") if a.url_col else ""
        meta = {c: row.get(c) for c in (a.meta_cols or [])}
        yield make_record(a.source, a.subsource, text, url, a.licence, title, a.vertical, meta,
                          rid=f"{a.source}-{rid}" if rid else None)


def cmd_table(a) -> None:
    out = _writer(a.out_root, a.source)
    n = 0
    for rec in rows_to_records(_iter_table(Path(a.inp)), a):
        out.write(rec)
        n += 1
    out.close()
    print(f"table: {n} records -> {Path(a.out_root) / a.source}")


# ------------------------------------------------------------------------------------------------ Hugging Face
def cmd_hf(a) -> None:
    from datasets import load_dataset

    keep = None
    if a.prefilter_relevance:
        from .stages import QreRelevanceFilter
        f = QreRelevanceFilter(min_hits_per_1k_words=a.min_density, min_distinct_terms=a.min_distinct)
        keep = lambda t: f.keep_document(f.score_document(t))  # noqa: E731
    ds = load_dataset(a.dataset, a.name, split=a.split, streaming=True)
    out = _writer(a.out_root, a.source)
    seen = n = 0
    chars = 0
    for rec in rows_to_records(ds, a):
        seen += 1
        if keep and not keep(rec["text"]):
            continue
        out.write(rec)
        n += 1
        chars += len(rec["text"])
        if (a.max_docs and n >= a.max_docs) or (a.max_tokens and chars / 4 >= a.max_tokens):
            break
        if seen % 100000 == 0:
            print(f"  scanned {seen:,}, kept {n:,}")
    out.close()
    print(f"hf: scanned {seen:,}, kept {n:,} (~{chars // 4:,} tokens) -> {Path(a.out_root) / a.source}")


# ------------------------------------------------------------------------------------------------ Stack Exchange
def _html_to_text(h: str) -> str:
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</pre>|</h\d>", "\n\n", h)
    h = re.sub(r"<[^>]+>", "", h)
    h = html.unescape(h)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", h)).strip()


def stackexchange_records(posts_xml: Path, site: str, min_score: int, source: str, licence: str) -> Iterator[dict]:
    """One document per question: title + body + the accepted answer (or the best-scored one)."""
    import xml.etree.ElementTree as ET
    answers: dict[str, tuple[int, str]] = {}      # answer id -> (score, body)
    best_for: dict[str, str] = {}                 # question id -> best answer id
    questions: list[dict] = []
    for _, el in ET.iterparse(posts_xml, events=("end",)):
        if el.tag != "row":
            continue
        kind, score = el.attrib.get("PostTypeId"), int(el.attrib.get("Score", "0"))
        if kind == "2":
            aid, qid = el.attrib["Id"], el.attrib.get("ParentId", "")
            answers[aid] = (score, el.attrib.get("Body", ""))
            if qid and (qid not in best_for or score > answers[best_for[qid]][0]):
                best_for[qid] = aid
        elif kind == "1" and score >= min_score:
            questions.append({"id": el.attrib["Id"], "title": el.attrib.get("Title", ""), "body": el.attrib.get("Body", ""),
                              "accepted": el.attrib.get("AcceptedAnswerId", ""), "score": score})
        el.clear()
    for q in questions:
        aid = q["accepted"] if q["accepted"] in answers else best_for.get(q["id"])
        if not aid:
            continue
        text = f"Question: {q['title']}\n\n{_html_to_text(q['body'])}\n\nAnswer: {_html_to_text(answers[aid][1])}"
        yield make_record(source, site, text, f"https://{site}/questions/{q['id']}", licence, q["title"], "",
                          {"score": q["score"]}, rid=f"{source}-{site}-{q['id']}")


def cmd_stackexchange(a) -> None:
    out = _writer(a.out_root, a.source)
    n = 0
    for rec in stackexchange_records(Path(a.inp), a.site, a.min_score, a.source, a.licence):
        out.write(rec)
        n += 1
    out.close()
    print(f"stackexchange: {n} Q&A documents -> {Path(a.out_root) / a.source}")


# ------------------------------------------------------------------------------------------------ CLI
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-root", default="data/ingested")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--source", required=True)
        p.add_argument("--subsource", default="")
        p.add_argument("--licence", default="")
        p.add_argument("--vertical", default="")

    p = sub.add_parser("pdf-dir"); common(p)
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--engine", choices=["auto", "pymupdf", "pdftotext", "docling"], default="auto")
    p.add_argument("--ocr", choices=["auto", "never"], default="auto", help="auto = OCR when the PDF has no usable text layer")
    p.add_argument("--url-prefix", default="")
    p.set_defaults(fn=cmd_pdf_dir)

    def tabular(p):
        p.add_argument("--id-col"); p.add_argument("--title-col"); p.add_argument("--url-col")
        p.add_argument("--url-template", default="")
        p.add_argument("--text-cols", nargs="+", default=["text"])
        p.add_argument("--meta-cols", nargs="*", default=[])
        p.add_argument("--include-title", action="store_true")

    p = sub.add_parser("table"); common(p); tabular(p)
    p.add_argument("--in", dest="inp", required=True)
    p.set_defaults(fn=cmd_table)

    p = sub.add_parser("hf"); common(p); tabular(p)
    p.add_argument("--dataset", required=True); p.add_argument("--name", default=None); p.add_argument("--split", default="train")
    p.add_argument("--max-docs", type=int, default=0); p.add_argument("--max-tokens", type=int, default=0)
    p.add_argument("--prefilter-relevance", action="store_true", help="keep only QRE-relevant documents while streaming (use for Wikipedia)")
    p.add_argument("--min-density", type=float, default=1.0); p.add_argument("--min-distinct", type=int, default=2)
    p.set_defaults(fn=cmd_hf)

    p = sub.add_parser("stackexchange")
    p.add_argument("--in", dest="inp", required=True); p.add_argument("--site", required=True)
    p.add_argument("--source", default="stackexchange"); p.add_argument("--licence", default="CC BY-SA 4.0")
    p.add_argument("--min-score", type=int, default=1)
    p.set_defaults(fn=cmd_stackexchange)
    return ap


def main(argv: list[str] | None = None) -> None:
    a = build_parser().parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
