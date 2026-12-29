"""Build the n-gram index used by DecontaminationFilter.

    python -m qre_curate.decontam_index --config configs/curation.yaml            # local QRE benchmark only
    python -m qre_curate.decontam_index --config configs/curation.yaml --with-hf  # + MMLU / GSM8K / IFEval (needs network + `datasets`)

Writes data/curated/decontam/ngrams_<n>.npy (sorted unique uint64 hashes). An absent benchmark file produces an
EMPTY index with a warning, so the pipeline still runs before the 400-question benchmark exists. Re-run this step
and re-run curate_source whenever the benchmark changes.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from .common import iter_jsonl, load_config
from .stages import ngram_hashes


def _strings(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        out = []
        for v in value:
            out.extend(_strings(v))
        return out
    if isinstance(value, dict):
        out = []
        for v in value.values():
            out.extend(_strings(v))
        return out
    return [str(value)]


def build(cfg: dict, with_hf: bool = False) -> Path:
    dec = cfg.get("decontam") or {}
    n = int(dec.get("ngram", 13))
    cache: dict[str, int] = {}
    hashes: list[np.ndarray] = []
    items = 0
    skipped_short = 0

    def add(texts: list[str]) -> None:
        nonlocal items, skipped_short
        for t in texts:
            h = ngram_hashes(t, n, cache)
            if h.size:
                hashes.append(h)
                items += 1
            elif t.strip():
                skipped_short += 1

    for b in dec.get("local_benchmarks", []):
        p = Path(b["path"])
        if not p.exists():
            print(f"[warn] benchmark file {p} not found - indexing nothing from it")
            continue
        for rec in iter_jsonl(p):
            for f in b.get("fields", []):
                add(_strings(rec.get(f)))

    if with_hf:
        from datasets import load_dataset  # imported lazily: only needed here
        for b in dec.get("hf_benchmarks", []):
            ds = load_dataset(b["dataset"], b.get("name"), split=b["split"])
            for rec in ds:
                for f in b.get("fields", []):
                    add(_strings(rec.get(f)))
            print(f"indexed {b['dataset']}")

    out_dir = Path(cfg["paths"]["work_root"]) / "decontam"
    out_dir.mkdir(parents=True, exist_ok=True)
    arr = np.unique(np.concatenate(hashes)) if hashes else np.empty(0, dtype=np.uint64)
    out = out_dir / f"ngrams_{n}.npy"
    np.save(out, arr)
    (out_dir / "index_stats.json").write_text(json.dumps(
        {"ngram": n, "items_indexed": items, "items_shorter_than_n_words": skipped_short, "unique_ngrams": int(arr.size)}, indent=2))
    print(f"decontam index: n={n} items={items} unique_ngrams={arr.size} short_items_not_indexed={skipped_short} -> {out}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/curation.yaml")
    ap.add_argument("--with-hf", action="store_true")
    args = ap.parse_args()
    build(load_config(args.config), with_hf=args.with_hf)


if __name__ == "__main__":
    main()
