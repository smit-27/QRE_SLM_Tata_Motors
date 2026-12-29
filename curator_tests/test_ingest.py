"""Tests for qre_curate.ingest (run: python tests/test_ingest.py). Uses PyMuPDF to build test PDFs."""
import csv
import gzip
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import pymupdf as fitz
except ImportError:
    import fitz

from qre_curate import ingest
from qre_curate.common import iter_jsonl

root = Path(tempfile.mkdtemp())
fails = []


def check(c, m):
    print(("PASS  " if c else "FAIL  ") + m)
    if not c:
        fails.append(m)


def read_all(out_root, source):
    recs = []
    for f in sorted((Path(out_root) / source).glob("*.jsonl.gz")):
        recs += list(iter_jsonl(f))
    return recs


# ---- PDF with a text layer + scanned (image-only) PDF -> OCR
pdfs = root / "pdfs"
pdfs.mkdir()
body = "Reliability prediction uses the failure rate of every part. " * 20
d = fitz.open()
pg = d.new_page()
pg.insert_textbox(fitz.Rect(40, 40, 560, 800), body, fontsize=11)
d.save(pdfs / "text_layer.pdf")
img = fitz.open(pdfs / "text_layer.pdf")[0].get_pixmap(dpi=150)
scan = fitz.open()
sp = scan.new_page()
sp.insert_image(sp.rect, pixmap=img)
scan.save(pdfs / "scanned.pdf")
(pdfs / "broken.pdf").write_bytes(b"not a pdf")

out_root = root / "ingested"
ingest.main(["--out-root", str(out_root), "pdf-dir", "--in", str(pdfs), "--source", "assist", "--subsource", "mil-hdbk",
             "--licence", "US Government work, public domain"])
recs = {r["title"]: r for r in read_all(out_root, "assist")}
check(set(recs) == {"text_layer", "scanned"}, f"pdf-dir extracted text-layer and scanned PDFs, skipped the broken one (got {set(recs)})")
check("failure rate" in recs["text_layer"]["text"], "text-layer PDF text extracted")
check(recs["scanned"]["meta"]["extraction"] == "ocr" and "failure rate" in recs["scanned"]["text"].lower(), "scanned PDF recovered through OCR")
ingest.main(["--out-root", str(out_root), "pdf-dir", "--in", str(pdfs), "--source", "assist"])
check(len(read_all(out_root, "assist")) == 2, "re-running pdf-dir does not duplicate already ingested files")

# ---- BigQuery-style CSV export
csv_path = root / "patents.csv"
with open(csv_path, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["publication_number", "title", "abstract", "description", "cpc"])
    w.writeheader()
    w.writerow({"publication_number": "US-1234567-B2", "title": "Brake caliper", "abstract": "A caliper.", "description": "Long text " * 40000, "cpc": "F16D"})
ingest.main(["--out-root", str(out_root), "table", "--in", str(csv_path), "--source", "google_patents", "--subsource", "bigquery",
             "--licence", "public domain", "--id-col", "publication_number", "--title-col", "title", "--text-cols", "abstract", "description",
             "--url-template", "https://patents.google.com/patent/{id}", "--meta-cols", "cpc", "--include-title"])
pr = read_all(out_root, "google_patents")
check(len(pr) == 1 and pr[0]["url"].endswith("US-1234567-B2") and pr[0]["meta"]["cpc"] == "F16D" and pr[0]["text"].startswith("Brake caliper"),
      "CSV table adapter builds title+abstract+description with URL and metadata (400k-char field OK)")

# ---- Stack Exchange
xml = root / "Posts.xml"
xml.write_text("""<?xml version="1.0"?><posts>
<row Id="1" PostTypeId="1" Score="5" Title="Why did my bearing fail?" Body="&lt;p&gt;It failed at 10k miles &amp;amp; made noise.&lt;/p&gt;" AcceptedAnswerId="3"/>
<row Id="2" PostTypeId="2" ParentId="1" Score="9" Body="&lt;p&gt;Best-scored but not accepted.&lt;/p&gt;"/>
<row Id="3" PostTypeId="2" ParentId="1" Score="4" Body="&lt;p&gt;Check the preload and lubrication.&lt;/p&gt;"/>
<row Id="4" PostTypeId="1" Score="0" Title="Low score" Body="x" />
<row Id="5" PostTypeId="1" Score="3" Title="No answer" Body="x" />
<row Id="6" PostTypeId="1" Score="2" Title="Best answer fallback" Body="&lt;p&gt;q&lt;/p&gt;"/>
<row Id="7" PostTypeId="2" ParentId="6" Score="1" Body="&lt;p&gt;only answer&lt;/p&gt;"/>
</posts>""")
ingest.main(["--out-root", str(out_root), "stackexchange", "--in", str(xml), "--site", "mechanics.stackexchange.com"])
se = {r["title"]: r for r in read_all(out_root, "stackexchange")}
check(set(se) == {"Why did my bearing fail?", "Best answer fallback"}, f"SE: low-score and unanswered questions skipped (got {set(se)})")
t = se["Why did my bearing fail?"]["text"]
check("Check the preload" in t and "Best-scored" not in t and "&amp;" not in t and "<p>" not in t, "SE: accepted answer preferred, HTML stripped")

# ---- HF row conversion (pure function; streaming itself needs network)
class A: pass
a = A(); a.source, a.subsource, a.licence, a.vertical = "wikipedia", "en", "CC BY-SA 4.0", ""
a.text_cols, a.title_col, a.url_col, a.id_col, a.url_template, a.meta_cols, a.include_title = ["text"], "title", "url", None, "", [], False
rows = [{"title": "FMEA", "url": "https://en.wikipedia.org/wiki/FMEA", "text": "Failure mode and effects analysis."}, {"title": "empty", "url": "u", "text": ""}]
rr = list(ingest.rows_to_records(rows, a))
check(len(rr) == 1 and rr[0]["url"].endswith("/FMEA") and rr[0]["licence"] == "CC BY-SA 4.0", "HF row conversion skips empty text and keeps url/licence")
print("\nALL INGEST CHECKS PASSED" if not fails else f"\n{len(fails)} FAILED")
sys.exit(1 if fails else 0)
