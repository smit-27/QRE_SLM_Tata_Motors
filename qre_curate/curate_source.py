"""Step 1: run one NeMo Curator pipeline per source.

    python -m qre_curate.curate_source --config configs/curation.yaml                 # every enabled source
    python -m qre_curate.curate_source --config configs/curation.yaml --sources nhtsa_recalls ecfr
    python -m qre_curate.curate_source --config configs/curation.yaml --force         # ignore _DONE markers

Per source:  JsonlReader -> UnicodeReformatter -> TextCleaner -> PIIRedactor -> ScoreFilter[heuristics, relevance, decontam]
             -> JsonlWriter     (profiles.py decides the exact filters)
A source whose _DONE marker exists is skipped, so a shutdown only costs the source that was running.
"""
from __future__ import annotations

import argparse
import shutil
import time

from .common import COLUMNS, done_marker, enabled_sources, ensure_ray_auth, jsonl_files, load_config, stage_dir


def run_source(name: str, scfg: dict, cfg: dict, execution_mode: str = "streaming") -> dict:
    from nemo_curator.backends.xenna import XennaExecutor
    from nemo_curator.pipeline import Pipeline
    from nemo_curator.stages.text.io.reader import JsonlReader
    from nemo_curator.stages.text.io.writer import JsonlWriter

    from .profiles import build_stages

    in_dir = stage_dir(cfg, "stage0", name)
    out_dir = stage_dir(cfg, "stage1", name)
    if not jsonl_files(in_dir):
        print(f"[{name}] no stage0 input - skipped")
        return {"source": name, "skipped": True}
    if out_dir.exists():
        shutil.rmtree(out_dir)

    stages = [JsonlReader(file_paths=str(in_dir), files_per_partition=int(scfg.get("files_per_partition", 1)), fields=COLUMNS)]
    stages += build_stages(scfg, cfg)
    stages.append(JsonlWriter(path=str(out_dir), fields=COLUMNS, mode="overwrite"))

    pipeline = Pipeline(name=f"qre_{name}", description=f"QRE curation: {name} ({scfg['profile']})", stages=stages)
    t0 = time.time()
    pipeline.run(executor=XennaExecutor(config={"execution_mode": execution_mode}))
    dt = time.time() - t0
    out_dir.mkdir(parents=True, exist_ok=True)
    done_marker(cfg, "stage1", name).write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\n")
    print(f"[{name}] done in {dt:.1f}s -> {out_dir}")
    return {"source": name, "seconds": dt}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="configs/curation.yaml")
    ap.add_argument("--sources", nargs="*", default=None)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--num-cpus", type=int, default=None, help="limit Ray CPUs (default: all)")
    ap.add_argument("--execution-mode", choices=["streaming", "batch"], default="streaming",
                    help="streaming needs ~7 free CPUs for the stage chain; use batch on small machines")
    args = ap.parse_args()
    cfg = load_config(args.config)
    sources = enabled_sources(cfg, args.sources)

    todo = {n: s for n, s in sources.items() if args.force or not done_marker(cfg, "stage1", n).exists()}
    for n in sources.keys() - todo.keys():
        print(f"[{n}] already done (use --force to redo)")
    if not todo:
        return

    from nemo_curator.core.client import RayClient
    ensure_ray_auth()
    client = RayClient(num_cpus=args.num_cpus) if args.num_cpus else RayClient()
    client.start()
    try:
        for name, scfg in todo.items():
            run_source(name, scfg, cfg, args.execution_mode)
    finally:
        client.stop()


if __name__ == "__main__":
    main()
