"""Step 2: global de-duplication across ALL sources (exact, then near-duplicate).

    python -m qre_curate.dedup --config configs/curation.yaml                  # cpu backend (default, any machine)
    python -m qre_curate.dedup --config configs/curation.yaml --backend curator  # NeMo Curator GPU fuzzy workflow

Why global: the same NHTSA narrative, patent or MIL standard can arrive through more than one source
(EverySpec mirror vs DLA ASSIST, NTRS vs arXiv, Wikipedia vs Wikibooks). Sources are processed in `priority`
order (lowest number first) so the authoritative original is the copy that survives.

cpu backend     exact (normalised sha1) + MinHash-LSH (datasketch). Priority-aware, runs anywhere, fine up to a few
                hundred MB to ~1 GB of text. Signatures are computed in parallel; LSH insertion is sequential.
curator backend exact pass in Python, then Curator's GPU MinHash/LSH/connected-components workflow, then Curator's
                removal workflow. Needs RAPIDS (cudf/cuml, CUDA 13) in the Curator environment. It keeps an
                arbitrary member of each duplicate group, not the highest-priority one. UNTESTED in this repo's
                CI (no GPU there): run it first on a small slice.
Output: data/curated/stage2/<source>/part-*.jsonl and stage2/_dedup_stats.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import os
import re
import shutil
import time
from collections import Counter
from pathlib import Path

from .common import COLUMNS, ShardWriter, enabled_sources, ensure_ray_auth, iter_jsonl, jsonl_files, load_config, stage_dir

_WORD = re.compile(r"\w+")
_WS = re.compile(r"\s+")


def exact_key(text: str) -> bytes:
    return hashlib.sha1(_WS.sub(" ", text.lower()).strip().encode("utf-8")).digest()


def _ordered_sources(cfg: dict, only: list[str] | None) -> list[str]:
    srcs = enabled_sources(cfg, only)
    present = [n for n in srcs if jsonl_files(stage_dir(cfg, "stage1", n))]
    return sorted(present, key=lambda n: (srcs[n].get("priority", 100), n))


# ----------------------------------------------------------------------------------------------
# cpu backend
# ----------------------------------------------------------------------------------------------
def _signature(args: tuple[str, int, int, int]):  # -> MinHash | None (object is returned, so datasketch 1.x and 2.x both work)
    text, num_perm, k, min_words = args
    from datasketch import MinHash

    words = _WORD.findall(text.lower())
    if len(words) < max(k, min_words):
        return None
    m = MinHash(num_perm=num_perm)
    m.update_batch([" ".join(words[i:i + k]).encode("utf-8") for i in range(len(words) - k + 1)])
    return m


def _docs_in_order(cfg: dict, sources: list[str]):
    for s in sources:
        for f in jsonl_files(stage_dir(cfg, "stage1", s)):
            for rec in iter_jsonl(f):
                if rec.get("text"):
                    yield s, rec


def dedup_cpu(cfg: dict, sources: list[str], workers: int) -> dict:
    from datasketch import MinHashLSH

    d = cfg.get("dedup", {})
    num_perm = int(d.get("num_perm", 128))
    thr = float(d.get("near_dup_threshold", 0.8))
    k = int(d.get("shingle_words", 5))
    min_words = int(d.get("min_words_for_near_dedup", 20))
    lsh = MinHashLSH(threshold=thr, num_perm=num_perm)
    seen_exact: set[bytes] = set()
    writers = {s: ShardWriter(stage_dir(cfg, "stage2", s), docs_per_shard=cfg["mix"].get("docs_per_shard", 50000)) for s in sources}
    stats = {s: Counter() for s in sources}

    def exact_filtered():
        for s, rec in _docs_in_order(cfg, sources):
            stats[s]["in"] += 1
            key = exact_key(rec["text"])
            if key in seen_exact:
                stats[s]["exact_dup"] += 1
                continue
            seen_exact.add(key)
            yield s, rec

    # signatures are computed in a pool, in order; LSH query/insert is sequential so priority order is respected
    def work_items(buf):
        return [(rec["text"], num_perm, k, min_words) for _, rec in buf]

    chunk = 512
    pool = mp.Pool(workers) if workers > 1 else None
    try:
        buf: list[tuple[str, dict]] = []

        def flush():
            sigs = pool.map(_signature, work_items(buf), chunksize=16) if pool else [_signature(x) for x in work_items(buf)]
            for (s, rec), m in zip(buf, sigs):
                if m is not None:
                    if lsh.query(m):
                        stats[s]["near_dup"] += 1
                        continue
                    lsh.insert(f"{s}\x00{rec['id']}\x00{stats[s]['out']}", m)
                writers[s].write({c: rec.get(c, "") for c in COLUMNS})
                stats[s]["out"] += 1
            buf.clear()

        for item in exact_filtered():
            buf.append(item)
            if len(buf) >= chunk:
                flush()
        if buf:
            flush()
    finally:
        if pool:
            pool.close()
            pool.join()
        for w in writers.values():
            w.close()
    return {s: dict(c) for s, c in stats.items()}


# ----------------------------------------------------------------------------------------------
# curator (GPU) backend
# ----------------------------------------------------------------------------------------------
def dedup_curator(cfg: dict, sources: list[str]) -> dict:
    d = cfg.get("dedup", {})
    c = d.get("curator", {})
    work = Path(cfg["paths"]["work_root"])
    exact_dir, all_dir = work / "stage1b_exact", work / "stage1b_all"
    out_dir, cache = work / "stage1b_fuzzy", work / "stage1b_cache"
    for p in (exact_dir, all_dir, out_dir, cache):
        if p.exists():
            shutil.rmtree(p)
    all_dir.mkdir(parents=True)

    # 1) exact dedup (priority aware), one file per source shard, then symlinked into one input dir
    seen: set[bytes] = set()
    stats = {s: Counter() for s in sources}
    writers = {s: ShardWriter(exact_dir / s, docs_per_shard=cfg["mix"].get("docs_per_shard", 50000)) for s in sources}
    for s, rec in _docs_in_order(cfg, sources):
        stats[s]["in"] += 1
        key = exact_key(rec["text"])
        if key in seen:
            stats[s]["exact_dup"] += 1
            continue
        seen.add(key)
        writers[s].write({col: rec.get(col, "") for col in COLUMNS})
    for w in writers.values():
        w.close()
    for s in sources:
        for f in jsonl_files(exact_dir / s):
            (all_dir / f"{s}__{f.name}").symlink_to(f.resolve())

    # 2) Curator GPU fuzzy dedup
    from nemo_curator.backends.ray_data import RayDataExecutor
    from nemo_curator.core.client import RayClient
    from nemo_curator.stages.deduplication.fuzzy import FuzzyDeduplicationWorkflow
    from nemo_curator.stages.deduplication.id_generator import CURATOR_DEDUP_ID_STR
    from nemo_curator.stages.text.deduplication import TextDuplicatesRemovalWorkflow

    blocksize = str(c.get("input_blocksize", "512MiB"))
    ensure_ray_auth()
    client = RayClient(num_gpus=int(c.get("num_gpus", 1)))
    client.start()
    try:
        FuzzyDeduplicationWorkflow(
            cache_path=str(cache), output_path=str(out_dir), input_path=str(all_dir), input_filetype="jsonl",
            input_blocksize=blocksize, text_field="text", seed=int(cfg["mix"].get("seed", 42)),
            char_ngrams=int(c.get("char_ngrams", 24)), num_bands=int(c.get("num_bands", 20)),
            minhashes_per_band=int(c.get("minhashes_per_band", 13)), bands_per_iteration=int(c.get("bands_per_iteration", 5)),
        ).run()
        TextDuplicatesRemovalWorkflow(
            input_path=str(all_dir), ids_to_remove_path=str(out_dir / "FuzzyDuplicateIds"),
            output_path=str(out_dir / "deduped"), input_filetype="jsonl", input_blocksize=blocksize,
            duplicate_id_field=CURATOR_DEDUP_ID_STR, id_generator_path=str(out_dir / "fuzzy_id_generator.json"),
            output_filetype="jsonl",
        ).run(executor=RayDataExecutor())
    finally:
        client.stop()

    # 3) split the surviving documents back into per-source stage2 directories
    writers = {s: ShardWriter(stage_dir(cfg, "stage2", s), docs_per_shard=cfg["mix"].get("docs_per_shard", 50000)) for s in sources}
    for f in jsonl_files(out_dir / "deduped"):
        for rec in iter_jsonl(f):
            s = rec.get("qsrc")
            if s in writers:
                writers[s].write({col: rec.get(col, "") for col in COLUMNS})
                stats[s]["out"] += 1
    for w in writers.values():
        w.close()
    for s in sources:
        stats[s]["near_dup"] = stats[s]["in"] - stats[s]["exact_dup"] - stats[s]["out"]
    return {s: dict(v) for s, v in stats.items()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/curation.yaml")
    ap.add_argument("--backend", choices=["cpu", "curator"], default=None)
    ap.add_argument("--sources", nargs="*", default=None)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    args = ap.parse_args()
    cfg = load_config(args.config)
    backend = args.backend or cfg.get("dedup", {}).get("backend", "cpu")
    sources = _ordered_sources(cfg, args.sources)
    if not sources:
        raise SystemExit("no stage1 output found - run curate_source first")

    stage2 = stage_dir(cfg, "stage2")
    if stage2.exists():
        shutil.rmtree(stage2)
    t0 = time.time()
    stats = dedup_cpu(cfg, sources, args.workers) if backend == "cpu" else dedup_curator(cfg, sources)
    stage2.mkdir(parents=True, exist_ok=True)
    (stage2 / "_dedup_stats.json").write_text(json.dumps({"backend": backend, "priority_order": sources, "sources": stats}, indent=2))
    print(f"dedup ({backend}) finished in {time.time() - t0:.1f}s")
    for s in sources:
        st = stats[s]
        print(f"  {s:24} in={st.get('in', 0):>9} exact_dup={st.get('exact_dup', 0):>8} near_dup={st.get('near_dup', 0):>8} out={st.get('out', 0):>9}")


if __name__ == "__main__":
    main()
