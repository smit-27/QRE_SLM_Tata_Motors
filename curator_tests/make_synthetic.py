"""Generate a tiny fake corpus that exercises every stage/filter, plus a matching smoke config.

    python tests/make_synthetic.py /tmp/qre_smoke
"""
import gzip
import json
import random
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
out = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/qre_smoke")
(out / "raw" / "nhtsa").mkdir(parents=True, exist_ok=True)
(out / "raw" / "other").mkdir(parents=True, exist_ok=True)
(out / "benchmark").mkdir(parents=True, exist_ok=True)

rnd = random.Random(7)

SENT = [
    "The contact owns a {y} {mk} {md} and reported that the {part} failed at {mi} miles while driving {sp} mph.",
    "The dealer inspected the vehicle and stated that the {part} required replacement under warranty.",
    "A root cause analysis showed that the failure mode was driven by {mech} in the {part} assembly.",
    "The manufacturer notified the agency that the {part} may increase the risk of a crash.",
    "Process capability for the {part} feature measured a Cpk of {cp} across {n} sampled units.",
    "The control plan requires gauge R&R below {gr} percent before the {part} line is released.",
    "Weibull analysis of {n} field returns gave a shape parameter of {sh} for the {part}.",
    "The corrective action closed the 8D report after containment of {n} suspect parts at the supplier.",
    "The inspection record lists the torque, tolerance and measured values for each {part} sample.",
    "Engineers reviewed the DFMEA severity and occurrence ratings for the {part} and revised the RPN.",
]
PARTS = ["brake caliper", "fuel pump", "transmission", "steering rack", "airbag module", "wheel bearing", "turbocharger", "ECU harness"]
MAKES = ["FORD", "HONDA", "TOYOTA", "TATA", "CHEVROLET"]
MODELS = ["F-150", "CIVIC", "CAMRY", "NEXON", "SILVERADO"]
MECH = ["fatigue", "corrosion", "thermal cycling", "wear", "vibration"]


def sentence() -> str:
    return rnd.choice(SENT).format(
        y=rnd.randint(2005, 2023), mk=rnd.choice(MAKES), md=rnd.choice(MODELS), part=rnd.choice(PARTS),
        mi=rnd.randint(1000, 90000), sp=rnd.randint(20, 70), mech=rnd.choice(MECH), cp=round(rnd.uniform(0.8, 2.0), 2),
        n=rnd.randint(5, 400), gr=rnd.randint(5, 30), sh=round(rnd.uniform(0.7, 4.5), 2))


def text(words: int) -> str:
    out, n = [], 0
    while n < words:
        s = sentence()
        out.append(s)
        n += len(s.split())
    return " ".join(out)


recs = []


def add(source, sub, txt, lic="US Government work, public domain", rid=None, **kw):
    recs.append({"id": rid or f"{source}-{len(recs)}", "source": source, "subsource": sub,
                 "url": f"https://example.org/{len(recs)}", "licence": lic, "retrieved_at": "2026-10-01",
                 "vertical": "engineering", "title": kw.get("title", "t"), "text": txt, "meta": {"k": len(recs)}})


# --- NHTSA ------------------------------------------------------------------------------------------
base = text(60) + " Contact reachable at jane.doe@example.com or (555) 123-4567. VIN 1HGCM82633A004352 *TR"
add("nhtsa", "complaints", base, rid="c1")
add("nhtsa", "complaints", base, rid="c1-exact-dup")                                    # exact duplicate -> dedup
add("nhtsa", "complaints", base + " The dealer later confirmed the visit.", rid="c1-near-dup")  # near duplicate -> dedup
for i in range(6):
    add("nhtsa", "complaints", text(55 + i), rid=f"c-ok{i}")
add("nhtsa", "complaints", "too short to keep", rid="c-short")                           # < min words
add("nhtsa", "complaints", "#### @@@@ $$$$ %%%% ^^^^ &&&& **** #### @@@@ $$$$ %%%% ^^^^ &&&& ****", rid="c-junk")
add("nhtsa", "recalls", text(40), rid="r1")
add("nhtsa", "recalls", text(45), rid="r2")
# --- eCFR ------------------------------------------------------------------------------------------
add("ecfr", "title49-part571", "S5.1 Requirements. " + text(80), rid="e1")
# --- MIL (technical_pdf) ----------------------------------------------------------------------------
hdr = "MIL-HDBK-217F NOTICE 2 RELIABILITY PREDICTION"
body = []
for p in range(40):
    body.append(hdr)
    body.append(text(30))
    body.append(f"Page {p + 1} of 40")
body.append("The reli-\nability of the assembly is predicted from the part failure rates.")
add("everyspec", "mil-hdbk", "\n".join(body), rid="m1")
add("everyspec", "mil-std", text(150) + "\n(c) 2019 SAE International. All rights reserved.", rid="m-copyright")   # copyright marker -> drop
add("everyspec", "mil-std", text(150), lic="CC BY-NC-SA 4.0", rid="m-nc")                                          # licence block -> drop
# --- patents (with benchmark leakage + boilerplate) -------------------------------------------------
BENCH_Q = "A supplier reports a Cpk of 1.1 on a critical brake caliper bore diameter and the customer requires 1.67 what should the engineer do next"
add("google_patents", "bigquery", "CROSS-REFERENCE TO RELATED APPLICATIONS\nThis application claims priority to US 61/000,000.\n\nBACKGROUND\n" + text(300), rid="p1", lic="public domain")
add("google_patents", "bigquery", text(300) + " " + BENCH_Q + " " + text(40), rid="p-leak", lic="public domain")     # decontam -> drop
# --- arXiv / OA -------------------------------------------------------------------------------------
add("arxiv", "eess.SY", text(260) + "\nReferences\n[1] A. Author, Reliability, 2020.\n[2] B. Author, FMEA, 2019.", lic="CC-BY-4.0", rid="a1")
add("arxiv", "eess.SY", text(260), lic="arXiv non-exclusive license", rid="a-nolicence")                           # not on allow-list
add("arxiv", "cs.LG", "The mountain expedition crossed the glacier and climbed the summit during the winter season. " * 40, lic="CC-BY-4.0", rid="a-offtopic")
# --- Wikipedia --------------------------------------------------------------------------------------
add("wikipedia", "en", "Failure mode and effects analysis (FMEA) is a method to identify failure modes and their root cause. " + text(60), lic="CC BY-SA 4.0", rid="w1")
add("wikipedia", "en", "Mount Everest is the highest mountain on Earth above sea level located in the Himalayas. " * 8, lic="CC BY-SA 4.0", rid="w-offtopic")
# --- unmatched --------------------------------------------------------------------------------------
add("mystery", "x", text(80), rid="u1")

with gzip.open(out / "raw" / "nhtsa" / "shard-0000.jsonl.gz", "wt", encoding="utf-8") as f:
    for r in recs[: len(recs) // 2]:
        f.write(json.dumps(r) + "\n")
with gzip.open(out / "raw" / "other" / "shard-0001.jsonl.gz", "wt", encoding="utf-8") as f:
    for r in recs[len(recs) // 2:]:
        f.write(json.dumps(r) + "\n")
# a truncated shard (machine switched off mid-write): prepare must not crash
data = gzip.compress(("\n".join(json.dumps(r) for r in recs[:5]) + "\n").encode())
(out / "raw" / "other" / "truncated.jsonl.gz").write_bytes(data[: len(data) - 12])

(out / "benchmark" / "qre_eval.jsonl").write_text(json.dumps({"question": BENCH_Q, "answer": "x"}) + "\n")

cfg = yaml.safe_load((ROOT / "configs" / "curation.yaml").read_text())
cfg["paths"] = {"raw_root": str(out / "raw"), "ingest_root": str(out / "ingested"), "work_root": str(out / "curated")}
cfg["inputs"] = [str(out / "raw" / "**" / "*.jsonl.gz")]
cfg["decontam"]["local_benchmarks"] = [{"path": str(out / "benchmark" / "qre_eval.jsonl"), "fields": ["question", "answer"]}]
cfg["decontam"]["hf_benchmarks"] = []
cfg["mix"]["docs_per_shard"] = 100
cfg["mix"]["val_fraction"] = 0.3     # tiny corpus: make sure validation is non-empty
for k in cfg["mix"]["group_caps_tokens"]:
    cfg["mix"]["group_caps_tokens"][k] = 10**9
(out / "smoke.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))
print(f"synthetic corpus: {len(recs)} records -> {out}")
