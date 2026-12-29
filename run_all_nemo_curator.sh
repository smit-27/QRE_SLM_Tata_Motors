#!/usr/bin/env bash
# Full curation run. Safe to re-run: curate_source skips sources whose stage-1 output is marked _DONE.
#
#   bash run_all.sh                                       # DAPT recipe from the data-source table, streaming executor
#   MODE=scratch TOTAL_TOKENS=60000000 bash run_all.sh    # small from-scratch corpus + plain train.txt/val.txt
#   EXEC_MODE=batch CPUS=8 bash run_all.sh                # machines with few free CPUs
#   DEDUP=curator bash run_all.sh                         # GPU fuzzy dedup (needs RAPIDS; test it on a slice first)
set -euo pipefail
cd "$(dirname "$0")"

CONFIG="${CONFIG:-configs/curation.yaml}"
MODE="${MODE:-dapt}"
EXEC_MODE="${EXEC_MODE:-streaming}"
DEDUP="${DEDUP:-}"
EXTRA_MIX=()
[ -n "${TOTAL_TOKENS:-}" ] && EXTRA_MIX+=(--total-tokens "$TOTAL_TOKENS")
[ "$MODE" = "scratch" ] && EXTRA_MIX+=(--export-txt "${TXT_DIR:-data/corpus_txt}")
CPU_ARG=()
[ -n "${CPUS:-}" ] && CPU_ARG=(--num-cpus "$CPUS")
DEDUP_ARG=()
[ -n "$DEDUP" ] && DEDUP_ARG=(--backend "$DEDUP")

echo "== 0. prepare (route sources, licence gate)"
python -m qre_curate.prepare --config "$CONFIG"
echo "== 0b. decontamination index"
python -m qre_curate.decontam_index --config "$CONFIG"
echo "== 1. NeMo Curator pipelines per source"
python -m qre_curate.curate_source --config "$CONFIG" --execution-mode "$EXEC_MODE" "${CPU_ARG[@]}"
echo "== 2. global dedup"
python -m qre_curate.dedup --config "$CONFIG" "${DEDUP_ARG[@]}"
echo "== 3. mix ($MODE)"
python -m qre_curate.mix --config "$CONFIG" --profile "$MODE" "${EXTRA_MIX[@]}"
echo "== 4. report"
python -m qre_curate.report --config "$CONFIG"
echo "done -> data/curated/final/  and  docs/curation_manifest.md"
