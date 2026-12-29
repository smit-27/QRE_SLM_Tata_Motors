"""Step 3: turn the de-duplicated per-source corpora into the final training mix.

    python -m qre_curate.mix --config configs/curation.yaml --profile dapt                       # data-source-table recipe
    python -m qre_curate.mix --config configs/curation.yaml --profile scratch --total-tokens 60000000 --export-txt data/corpus_txt
    python -m qre_curate.mix --config configs/curation.yaml --profile dapt --dry-run             # print the plan only

dapt     per source: min(available x upsample, target_tokens); then group caps (patents 550M, gov_methods 100M, ...);
         then, if --total-tokens is given, everything is scaled down proportionally.
scratch  sources with in_scratch: true, weighted by scratch_share, filled to --total-tokens. If a source runs out of data
         its unused share is redistributed to the others, so a missing source (e.g. no patents yet) never shrinks the corpus.

Documents are drawn at random per source (copies for upsampling), scattered over shuffled shards, and split into
train/val BY DOCUMENT ID so an upsampled copy can never leak into validation. Validation holds one copy per document.
Output: data/curated/final/{train,val}/shard-*.jsonl.gz, final/mix_manifest.json, optional plain train.txt / val.txt.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import shutil
from pathlib import Path

from .common import COLUMNS, enabled_sources, est_tokens, iter_jsonl, jsonl_files, load_config, open_text, stage_dir


def source_stats(cfg: dict, sources: list[str]) -> dict[str, dict]:
    out = {}
    for s in sources:
        docs = chars = 0
        for f in jsonl_files(stage_dir(cfg, "stage2", s)):
            for rec in iter_jsonl(f):
                docs += 1
                chars += len(rec.get("text", ""))
        out[s] = {"docs": docs, "chars": chars, "tokens": est_tokens(chars, cfg)}
    return out


def _water_fill(total: float, shares: dict[str, float], capacity: dict[str, float]) -> dict[str, float]:
    """Split `total` by `shares`, capping each at `capacity` and redistributing the surplus."""
    alloc = {s: 0.0 for s in shares}
    active = {s for s in shares if shares[s] > 0 and capacity[s] > 0}
    remaining = float(total)
    while active and remaining > 1e-9:
        wsum = sum(shares[s] for s in active)
        saturated = set()
        for s in active:
            give = remaining * shares[s] / wsum
            if alloc[s] + give >= capacity[s]:
                saturated.add(s)
        if not saturated:
            for s in active:
                alloc[s] += remaining * shares[s] / wsum
            return alloc
        for s in saturated:
            remaining -= capacity[s] - alloc[s]
            alloc[s] = capacity[s]
        active -= saturated
    return alloc


def plan(cfg: dict, stats: dict[str, dict], profile: str, total_tokens: int | None) -> dict[str, float]:
    """Tokens to take (after upsampling) per source."""
    srcs = enabled_sources(cfg)
    names = [s for s in stats if stats[s]["tokens"] > 0 and s in srcs]
    if profile == "scratch":
        names = [s for s in names if srcs[s].get("in_scratch")]
        if not total_tokens:
            raise SystemExit("--profile scratch needs --total-tokens")
        shares = {s: float(srcs[s].get("scratch_share", 0.0)) for s in names}
        cap = {s: stats[s]["tokens"] * float(srcs[s].get("scratch_upsample", 1)) for s in names}
        want = _water_fill(total_tokens, shares, cap)
    else:
        want = {}
        for s in names:
            w = stats[s]["tokens"] * float(srcs[s].get("upsample", 1))
            t = srcs[s].get("target_tokens")
            want[s] = min(w, float(t)) if t else w
    # group caps (apply in both profiles)
    caps = (cfg.get("mix") or {}).get("group_caps_tokens", {})
    for g, cap in caps.items():
        members = [s for s in want if srcs[s].get("group") == g]
        tot = sum(want[s] for s in members)
        if members and tot > cap:
            for s in members:
                want[s] *= cap / tot
    if profile == "dapt" and total_tokens:
        tot = sum(want.values())
        if tot > total_tokens:
            for s in want:
                want[s] *= total_tokens / tot
    return want


def _is_val(doc_id: str, frac: float) -> bool:
    h = int.from_bytes(hashlib.sha1(doc_id.encode("utf-8")).digest()[:4], "little")
    return (h % 100000) < frac * 100000


def run(cfg: dict, profile: str, total_tokens: int | None, dry_run: bool, export_txt: str | None, eot: str) -> dict:
    mixcfg = cfg.get("mix", {})
    srcs = enabled_sources(cfg)
    present = [s for s in srcs if jsonl_files(stage_dir(cfg, "stage2", s))]
    stats = source_stats(cfg, present)
    want = plan(cfg, stats, profile, total_tokens)

    print(f"{'source':24} {'avail_tok':>12} {'take_tok':>12} {'x':>6}")
    for s in want:
        a = stats[s]["tokens"]
        print(f"{s:24} {a:>12,} {int(want[s]):>12,} {want[s] / a:>6.2f}")
    print(f"{'TOTAL':24} {'':>12} {int(sum(want.values())):>12,}")
    if dry_run:
        return {}

    rng = random.Random(int(mixcfg.get("seed", 42)))
    val_frac = float(mixcfg.get("val_fraction", 0.01))
    final = stage_dir(cfg, "final")
    if final.exists():
        shutil.rmtree(final)
    tmp = final / "_tmp"
    tmp.mkdir(parents=True)
    total_chars = sum(stats[s]["chars"] * want[s] / max(1, stats[s]["tokens"]) for s in want)
    n_shards = max(1, math.ceil(total_chars / float(mixcfg.get("chars_per_shard", 200_000_000))))
    tmp_files = [open(tmp / f"t{i:05d}.jsonl", "w", encoding="utf-8") for i in range(n_shards)]

    manifest: dict[str, dict] = {}
    for s in want:
        r = want[s] / stats[s]["tokens"]           # copies per document, in expectation
        whole, frac = int(r), r - int(r)
        sel_docs = sel_chars = 0
        for f in jsonl_files(stage_dir(cfg, "stage2", s)):
            for rec in iter_jsonl(f):
                copies = whole + (1 if rng.random() < frac else 0)
                for c in range(copies):
                    out = {k: rec.get(k, "") for k in COLUMNS}
                    out["_copy"] = c
                    tmp_files[rng.randrange(n_shards)].write(json.dumps(out, ensure_ascii=False) + "\n")
                    sel_docs += 1
                    sel_chars += len(rec.get("text", ""))
        manifest[s] = {"avail_tokens": stats[s]["tokens"], "target_tokens": int(want[s]), "copies_per_doc": round(r, 3),
                       "selected_docs": sel_docs, "selected_tokens": est_tokens(sel_chars, cfg)}
    for fh in tmp_files:
        fh.close()

    (final / "train").mkdir()
    (final / "val").mkdir()
    txt_dir = Path(export_txt) if export_txt else None
    if txt_dir:
        txt_dir.mkdir(parents=True, exist_ok=True)
        train_txt = open(txt_dir / "train.txt", "w", encoding="utf-8")
        val_txt = open(txt_dir / "val.txt", "w", encoding="utf-8")
    tr_docs = va_docs = tr_chars = va_chars = 0
    for i in range(n_shards):
        rows = [json.loads(l) for l in open(tmp / f"t{i:05d}.jsonl", encoding="utf-8")]
        rng.shuffle(rows)
        with open_text(final / "train" / f"shard-{i:05d}.jsonl.gz", "wt") as ftr, open_text(final / "val" / f"shard-{i:05d}.jsonl.gz", "wt") as fva:
            for row in rows:
                is_val = _is_val(row["id"], val_frac)
                if is_val and row["_copy"] > 0:
                    continue                                   # one copy per val document
                copy = row.pop("_copy")
                line = json.dumps(row, ensure_ascii=False) + "\n"
                if is_val:
                    fva.write(line); va_docs += 1; va_chars += len(row["text"])
                    if txt_dir: val_txt.write(row["text"] + "\n\n" + eot)
                else:
                    ftr.write(line); tr_docs += 1; tr_chars += len(row["text"])
                    if txt_dir: train_txt.write(row["text"] + "\n\n" + eot)
        (tmp / f"t{i:05d}.jsonl").unlink()
    if txt_dir:
        train_txt.close(); val_txt.close()
    tmp.rmdir()

    result = {"profile": profile, "seed": mixcfg.get("seed", 42), "chars_per_token": cfg["chars_per_token"],
              "train": {"docs": tr_docs, "tokens_est": est_tokens(tr_chars, cfg)},
              "val": {"docs": va_docs, "tokens_est": est_tokens(va_chars, cfg)}, "sources": manifest}
    (final / "mix_manifest.json").write_text(json.dumps(result, indent=2))
    print(f"\ntrain: {tr_docs} docs ~{result['train']['tokens_est']:,} tokens | val: {va_docs} docs ~{result['val']['tokens_est']:,} tokens -> {final}")
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/curation.yaml")
    ap.add_argument("--profile", choices=["dapt", "scratch"], default="dapt")
    ap.add_argument("--total-tokens", type=int, default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--export-txt", default=None, help="also write plain train.txt/val.txt (docs separated by a blank line) into this directory")
    ap.add_argument("--txt-eot", default="", help="string appended after each document in the txt export, e.g. '<|endoftext|>'")
    args = ap.parse_args()
    run(load_config(args.config), args.profile, args.total_tokens, args.dry_run, args.export_txt, args.txt_eot)


if __name__ == "__main__":
    main()
