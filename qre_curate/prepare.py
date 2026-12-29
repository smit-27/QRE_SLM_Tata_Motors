"""Step 0: route every harvested record to its configured source, apply the licence gate,
and write flat plain-jsonl shards that NeMo Curator's reader can partition.

    python -m qre_curate.prepare --config configs/curation.yaml --scan      # what (source, subsource, licence) values exist?
    python -m qre_curate.prepare --config configs/curation.yaml             # route + gate -> data/curated/stage0/<source>/

Why a separate step: the harvester shards are gzip jsonl with a nested `meta` dict. Flattening them once
(meta -> `meta_json` string, fixed columns) keeps Curator's Arrow schema inference deterministic, and
this is the one place where licence rules are enforced before any text processing happens.
A truncated .gz (machine switched off mid-harvest) is read up to the break instead of crashing the run.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import re
import shutil
from collections import Counter
from pathlib import Path

from .common import COLUMNS, ShardWriter, load_config, open_text, stage_dir


def _compile_sources(cfg: dict) -> list[tuple[str, dict, dict]]:
    out = []
    for name, s in cfg["sources"].items():
        if not s.get("enabled", True):
            continue
        match = {k: re.compile(v, re.IGNORECASE) for k, v in (s.get("match") or {}).items()}
        allow = [re.compile(p, re.IGNORECASE) for p in (s.get("licence_allow") or [])]
        out.append((name, s, {"match": match, "allow": allow}))
    return out


def _input_files(cfg: dict) -> list[str]:
    files: list[str] = []
    for pattern in cfg["inputs"]:
        files.extend(glob.glob(pattern, recursive=True))
    # a path can match both *.jsonl.gz and *.jsonl globs only if names collide; dedupe anyway
    return sorted(set(files))


def _iter_records(path: str):
    """Yield dicts; tolerate a truncated gzip tail and malformed lines."""
    try:
        with open_text(path) as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue
    except (EOFError, OSError) as e:  # truncated/corrupt shard: keep what was read
        print(f"[warn] {path}: stopped early ({type(e).__name__}: {e})")


def _norm(rec: dict) -> dict | None:
    text = rec.get("text")
    if not isinstance(text, str) or not text.strip():
        return None
    meta = rec.get("meta")
    if isinstance(meta, (dict, list)):
        meta_json = json.dumps(meta, ensure_ascii=False)
    else:
        meta_json = "" if meta is None else str(meta)
    sha = rec.get("sha256") or hashlib.sha256(text.encode("utf-8")).hexdigest()
    return {
        "id": str(rec.get("id") or sha[:24]),
        "source": str(rec.get("source") or ""),
        "subsource": str(rec.get("subsource") or ""),
        "url": str(rec.get("url") or ""),
        "licence": str(rec.get("licence") or rec.get("license") or ""),
        "retrieved_at": str(rec.get("retrieved_at") or ""),
        "vertical": str(rec.get("vertical") or ""),
        "title": str(rec.get("title") or ""),
        "text": text,
        "sha256": sha,
        "meta_json": meta_json,
    }


def scan(cfg: dict, per_file: int = 3000) -> None:
    combos: Counter = Counter()
    licences: Counter = Counter()
    files = _input_files(cfg)
    print(f"{len(files)} input file(s)")
    for fp in files:
        for i, rec in enumerate(_iter_records(fp)):
            if i >= per_file:
                break
            combos[(str(rec.get("source")), str(rec.get("subsource")))] += 1
            licences[(str(rec.get("source")), str(rec.get("licence") or rec.get("license")))] += 1
    print(f"\n(source, subsource) in the first {per_file} records of each file:")
    for (s, sub), n in sorted(combos.items()):
        print(f"  {s!r:32} {sub!r:32} {n}")
    print("\n(source, licence):")
    for (s, lic), n in sorted(licences.items()):
        print(f"  {s!r:32} {lic!r:40} {n}")


def run(cfg: dict) -> dict:
    block = [re.compile(p, re.IGNORECASE) for p in (cfg.get("licence") or {}).get("block", [])]
    sources = _compile_sources(cfg)
    stage0 = stage_dir(cfg, "stage0")
    if stage0.exists():
        shutil.rmtree(stage0)
    writers = {name: ShardWriter(stage_dir(cfg, "stage0", name), docs_per_shard=cfg["mix"].get("docs_per_shard", 50000)) for name, _, _ in sources}
    stats = {name: Counter() for name, _, _ in sources}
    unmatched: Counter = Counter()
    n_files = 0

    for fp in _input_files(cfg):
        n_files += 1
        for raw in _iter_records(fp):
            rec = _norm(raw)
            if rec is None:
                continue
            owner = None
            for name, s, rx in sources:
                if rx["match"] and all(rx_k.search(rec.get(k, "")) for k, rx_k in rx["match"].items()):
                    owner = (name, s, rx)
                    break
            if owner is None:
                unmatched[(rec["source"], rec["subsource"])] += 1
                continue
            name, s, rx = owner
            st = stats[name]
            st["seen"] += 1
            lic = rec["licence"]
            if any(b.search(lic) for b in block):
                st["dropped_licence_blocked"] += 1
                continue
            if rx["allow"] and not any(a.search(lic) for a in rx["allow"]):
                st["dropped_licence_not_allowed"] += 1
                continue
            if len(rec["text"]) < int(s.get("min_chars", 50)):
                st["dropped_short"] += 1
                continue
            rec["qsrc"] = name
            writers[name].write({c: rec.get(c, "") for c in COLUMNS})
            st["kept"] += 1

    for w in writers.values():
        w.close()
    out = {
        "input_files": n_files,
        "sources": {n: dict(c) for n, c in stats.items()},
        "unmatched": {f"{s}|{sub}": n for (s, sub), n in unmatched.most_common(50)},
    }
    stage0.mkdir(parents=True, exist_ok=True)
    (stage0 / "_prepare_stats.json").write_text(json.dumps(out, indent=2), encoding="utf-8")

    print(f"{n_files} input files scanned")
    for n, c in stats.items():
        if c:
            print(f"  {n:24} seen={c['seen']:>9} kept={c['kept']:>9} "
                  f"licence_blocked={c['dropped_licence_blocked']} not_allowed={c['dropped_licence_not_allowed']} short={c['dropped_short']}")
    if unmatched:
        print("UNMATCHED records (adjust `match:` in the config; see --scan):")
        for (s, sub), n in unmatched.most_common(10):
            print(f"  source={s!r} subsource={sub!r}: {n}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/curation.yaml")
    ap.add_argument("--scan", action="store_true", help="print distinct source/subsource/licence values and exit")
    args = ap.parse_args()
    cfg = load_config(args.config)
    if args.scan:
        scan(cfg)
    else:
        run(cfg)


if __name__ == "__main__":
    main()
