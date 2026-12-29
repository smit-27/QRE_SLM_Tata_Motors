"""Shared helpers: config loading, paths, token estimates, jsonl IO."""
from __future__ import annotations

import gzip
import json
import os
from pathlib import Path
from typing import Iterable, Iterator

import yaml

# Columns carried through every stage. `meta` from the harvester is stored as a JSON string
# (`meta_json`) so nested/variable keys never break Curator's Arrow schema inference.
COLUMNS = [
    "id", "qsrc", "source", "subsource", "url", "licence", "retrieved_at",
    "vertical", "title", "text", "sha256", "meta_json",
]


def load_config(path: str | os.PathLike) -> dict:
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg.setdefault("chars_per_token", 4.0)
    return cfg


def stage_dir(cfg: dict, stage: str, source: str | None = None) -> Path:
    base = Path(cfg["paths"]["work_root"]) / stage
    return base / source if source else base


def enabled_sources(cfg: dict, only: list[str] | None = None) -> dict[str, dict]:
    out = {}
    for name, s in cfg["sources"].items():
        if only and name not in only:
            continue
        if not only and not s.get("enabled", True):
            continue
        out[name] = s
    return out


def open_text(path: str | os.PathLike, mode: str = "rt"):
    p = str(path)
    if p.endswith(".gz"):
        return gzip.open(p, mode, encoding="utf-8")
    return open(p, mode, encoding="utf-8")


def iter_jsonl(path: str | os.PathLike) -> Iterator[dict]:
    with open_text(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def jsonl_files(directory: str | os.PathLike) -> list[Path]:
    d = Path(directory)
    if not d.exists():
        return []
    return sorted(p for p in d.rglob("*") if p.is_file() and (p.name.endswith(".jsonl") or p.name.endswith(".jsonl.gz")))


def est_tokens(chars: int, cfg: dict) -> int:
    return int(chars / float(cfg.get("chars_per_token", 4.0)))


def done_marker(cfg: dict, stage: str, source: str) -> Path:
    return stage_dir(cfg, stage, source) / "_DONE"


class ShardWriter:
    """Plain jsonl shard writer (rotates by doc count)."""

    def __init__(self, out_dir: Path, docs_per_shard: int = 20000, prefix: str = "part", gz: bool = False):
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.docs_per_shard = docs_per_shard
        self.prefix = prefix
        self.gz = gz
        self._n = 0
        self._shard = 0
        self._f = None
        self.docs = 0
        self.chars = 0

    def _open(self):
        ext = "jsonl.gz" if self.gz else "jsonl"
        p = self.out_dir / f"{self.prefix}-{self._shard:05d}.{ext}"
        self._f = open_text(p, "wt")
        self._n = 0
        self._shard += 1

    def write(self, rec: dict) -> None:
        if self._f is None or self._n >= self.docs_per_shard:
            self.close()
            self._open()
        self._f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self._n += 1
        self.docs += 1
        self.chars += len(rec.get("text", ""))

    def close(self) -> None:
        if self._f is not None:
            self._f.close()
            self._f = None


def ensure_ray_auth() -> None:
    """Ray >= 2.60 refuses to start a cluster without an auth token (`ray get-auth-token --generate`).
    NeMo Curator's RayClient does not create one, so do it here; a no-op / ignored error on older Ray."""
    import shutil
    import subprocess
    import sys

    cmd = [shutil.which("ray") or sys.executable, ]
    cmd = ([cmd[0]] if shutil.which("ray") else [sys.executable, "-m", "ray.scripts.scripts"]) + ["get-auth-token", "--generate"]
    try:
        subprocess.run(cmd, check=False, capture_output=True, timeout=60)
    except Exception:
        pass
