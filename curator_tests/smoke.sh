#!/usr/bin/env bash
# End-to-end smoke test on a tiny synthetic corpus. Usage: bash tests/smoke.sh [workdir]
set -euo pipefail
cd "$(dirname "$0")/.."
W="${1:-/tmp/qre_smoke}"
rm -rf "$W"
python curator_tests/make_synthetic.py "$W"
C="$W/smoke.yaml"
python -m qre_curate.prepare --config "$C"
python -m qre_curate.decontam_index --config "$C"
# batch mode + 2 CPUs so it runs on a laptop; on the Spark drop both flags (streaming mode)
python -m qre_curate.curate_source --config "$C" --num-cpus 2 --execution-mode batch --force
python -m qre_curate.dedup --config "$C" --workers 2
python -m qre_curate.mix --config "$C" --profile dapt
python -m qre_curate.mix --config "$C" --profile scratch --total-tokens 3000 --export-txt "$W/txt"
python -m qre_curate.report --config "$C" --out "$W/curation_manifest.md"
python curator_tests/check_smoke.py "$W"
