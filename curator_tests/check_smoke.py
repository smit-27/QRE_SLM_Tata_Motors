"""Assertions for tests/smoke.sh: each synthetic record was designed to hit one stage."""
import json
import sys
from pathlib import Path

import yaml

W = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/qre_smoke")
cfg = yaml.safe_load((W / "smoke.yaml").read_text())
work = Path(cfg["paths"]["work_root"])


def ids(stage, src):
    out = []
    for f in sorted((work / stage / src).glob("*.jsonl")):
        out += [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    return out


fails = []


def check(cond, msg):
    print(("PASS  " if cond else "FAIL  ") + msg)
    if not cond:
        fails.append(msg)


# ---- stage 0: routing + licence gate
p0 = json.loads((work / "stage0" / "_prepare_stats.json").read_text())
check(p0["unmatched"].get("mystery|x") == 1, "unmatched source reported")
check(p0["sources"]["mil_standards"]["dropped_licence_blocked"] == 1, "CC BY-NC document blocked by licence gate")
check(p0["sources"]["arxiv"]["dropped_licence_not_allowed"] == 1, "arXiv non-CC-BY licence not on allow-list")

# ---- stage 1: Curator filters
c1 = {r["id"]: r for r in ids("stage1", "nhtsa_complaints")}
check("c-short" not in c1 and "c-junk" not in c1, "short and symbol-junk complaints removed by filters")
check("c-ok0" in c1 and "c1" in c1, "normal complaints kept")
t = c1["c1"]["text"]
check("[EMAIL]" in t and "[PHONE]" in t and "jane.doe@example.com" not in t, "email/phone redacted")
check("1HGCM82633AXXXXXX" in t, "17-char VIN truncated to first 11 chars")
check("*TR" not in t, "NHTSA staff initials stripped")
check("Weibull" in t or "Cpk" in t or "FORD" in t or "TOYOTA" in t or "TATA" in t or "HONDA" in t or "CHEVROLET" in t, "domain text preserved (digits and make names untouched)")
mil = {r["id"] for r in ids("stage1", "mil_standards")}
check(mil == {"m1"}, f"MIL: copyright-marked doc dropped, clean doc kept (got {mil})")
mtext = ids("stage1", "mil_standards")[0]["text"]
check("Page 3 of 40" not in mtext and mtext.count("MIL-HDBK-217F NOTICE 2") == 0, "page marks and repeated headers removed")
check("reliability of the assembly" in mtext, "hyphenated line break repaired (reli-/ability)")
pat = {r["id"]: r for r in ids("stage1", "patents_bigquery")}
check(set(pat) == {"p1"}, f"patent containing benchmark question dropped by decontamination (got {set(pat)})")
check("CROSS-REFERENCE" not in pat["p1"]["text"], "patent cross-reference boilerplate stripped")
arx = ids("stage1", "arxiv")
check([r["id"] for r in arx] == ["a1"], "arXiv: off-topic dropped by relevance filter")
check("References" not in arx[0]["text"] and "A. Author" not in arx[0]["text"], "reference list stripped")
wiki = [r["id"] for r in ids("stage1", "wikipedia")]
check(wiki == ["w1"], f"Wikipedia: off-topic article dropped (got {wiki})")

# ---- stage 2: dedup
c2 = ids("stage2", "nhtsa_complaints")
c2ids = {r["id"] for r in c2}
check(len(c2) == len({r["text"] for r in c2}), "no exact duplicates remain")
check(("c1-near-dup" not in c2ids) and ("c1" in c2ids or "c1-exact-dup" in c2ids), "near-duplicate removed, one representative kept")
check(len(c2) == 7, f"complaints after dedup: 7 expected (c1 + 6 distinct), got {len(c2)}")

# ---- stage 3: mix
man = json.loads((work / "final" / "mix_manifest.json").read_text())
check(man["profile"] == "scratch", "final manifest written by the last mix run (scratch)")
check(man["sources"]["patents_bigquery"]["target_tokens"] > 0, "scratch mix includes patents")
check("ecfr" in man["sources"] and "unece" not in man["sources"], "scratch mix limited to in_scratch sources with data")
txt = (W / "txt" / "train.txt").read_text()
check(len(txt) > 1000, "plain-text export written")
import gzip
vals = [json.loads(l)["id"] for f in (work / "final" / "val").glob("*.jsonl.gz") for l in gzip.open(f, "rt")]
trains = {json.loads(l)["id"] for f in (work / "final" / "train").glob("*.jsonl.gz") for l in gzip.open(f, "rt")}
check(len(vals) > 0, "validation set is non-empty")
check(len(vals) == len(set(vals)), "val set holds one copy per document")
check(not (set(vals) & trains), "no document id appears in both train and val")
print("\nALL CHECKS PASSED" if not fails else f"\n{len(fails)} CHECK(S) FAILED")
sys.exit(1 if fails else 0)
