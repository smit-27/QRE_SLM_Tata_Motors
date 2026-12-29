"""Step 4: write docs/curation_manifest.md - per-source attrition through every stage.

    python -m qre_curate.report --config configs/curation.yaml [--out docs/curation_manifest.md]
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from .common import est_tokens, iter_jsonl, jsonl_files, load_config, stage_dir


def _count(cfg: dict, stage: str, source: str, licences: bool = False):
    docs = chars = 0
    lic: Counter = Counter()
    for f in jsonl_files(stage_dir(cfg, stage, source)):
        for rec in iter_jsonl(f):
            docs += 1
            chars += len(rec.get("text", ""))
            if licences:
                lic[rec.get("licence", "") or "(none)"] += 1
    return docs, chars, lic


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/curation.yaml")
    ap.add_argument("--out", default="docs/curation_manifest.md")
    args = ap.parse_args()
    cfg = load_config(args.config)
    prep = {}
    p = stage_dir(cfg, "stage0") / "_prepare_stats.json"
    if p.exists():
        prep = json.loads(p.read_text())
    mix = {}
    m = stage_dir(cfg, "final") / "mix_manifest.json"
    if m.exists():
        mix = json.loads(m.read_text())

    lines = ["# QRE corpus curation manifest", "",
             f"Token figures are estimates (chars / {cfg['chars_per_token']}).", "",
             "| Source | Routed | After licence/length gate | After Curator filters | After dedup | Tokens (after dedup) | Kept by filters | Kept by dedup | In final mix (tokens) | Licences present |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |"]
    tot = Counter()
    for name in cfg["sources"]:
        seen = prep.get("sources", {}).get(name, {}).get("seen", 0)
        d0, _, _ = _count(cfg, "stage0", name)
        d1, _, _ = _count(cfg, "stage1", name)
        d2, c2, lic = _count(cfg, "stage2", name, licences=True)
        if not (seen or d0 or d1 or d2):
            continue
        t2 = est_tokens(c2, cfg)
        fin = mix.get("sources", {}).get(name, {}).get("selected_tokens", "")
        pct1 = f"{100 * d1 / d0:.0f}%" if d0 else "-"
        pct2 = f"{100 * d2 / d1:.0f}%" if d1 else "-"
        lic_s = ", ".join(f"{k} ({v})" for k, v in lic.most_common(3))
        lines.append(f"| {name} | {seen:,} | {d0:,} | {d1:,} | {d2:,} | {t2:,} | {pct1} | {pct2} | {fin if fin == '' else format(fin, ',')} | {lic_s} |")
        tot["seen"] += seen; tot["d0"] += d0; tot["d1"] += d1; tot["d2"] += d2; tot["t2"] += t2
    lines.append(f"| **TOTAL** | {tot['seen']:,} | {tot['d0']:,} | {tot['d1']:,} | {tot['d2']:,} | {tot['t2']:,} | | | | |")
    unmatched = prep.get("unmatched", {})
    if unmatched:
        lines += ["", "## Records no source claimed (fix `match:` in the config)", "", "| source \\| subsource | records |", "| --- | ---: |"]
        lines += [f"| {k} | {v:,} |" for k, v in unmatched.items()]
    if mix:
        lines += ["", f"## Final mix ({mix['profile']})", "",
                  f"train: {mix['train']['docs']:,} docs, ~{mix['train']['tokens_est']:,} tokens; "
                  f"val: {mix['val']['docs']:,} docs, ~{mix['val']['tokens_est']:,} tokens"]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
