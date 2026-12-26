#!/usr/bin/env bash
# First run downloads Qwen3-8B and its tokenizer; an identical command resumes completed trials.
# Usage: bash scripts/pilot_pc.sh
# Optional: OUT=runs/pilot-new CONTEXT=16384 OUTPUT=4096 SEEDS=1,2 bash scripts/pilot_pc.sh
# Another case: CASE=cases/legacy/case4_uart_f407towb55 PROTOCOL=exploratory OUT=runs/uart bash scripts/pilot_pc.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
CASE="${CASE:-cases/legacy/case1_ble_temperature_oled_baseline_v4tov5}"
PROTOCOL="${PROTOCOL:-pilot}"
# The standard pilot always uses both study pipelines. Explicit methods are legacy diagnostics.
if [[ "$PROTOCOL" == pilot && -z "${METHODS:-}" && -z "${MATRIX:-}" ]]; then
  MATRIX=experiments/matrix.yaml
  SEEDS="${SEEDS:-1}"
fi
if [[ -n "${MATRIX:-}" ]]; then
  OUT="${OUT:-runs/two-pipeline-pilot}"
  if [[ -n "${METHODS:-}" || -z "${SEEDS:-}" || "${PROTOCOL:-pilot}" != pilot ]]; then
    echo 'MATRIX requires explicit SEEDS, PROTOCOL=pilot and no METHODS override.' >&2
    exit 2
  fi
  selection=(--matrix "$MATRIX")
else
  OUT="${OUT:-runs/pilot}"
  selection=(--methods "${METHODS:-llm_only,graphrag_spl}")
fi
SEEDS="${SEEDS:-1}"
CONTEXT="${CONTEXT:-16384}"
OUTPUT="${OUTPUT:-4096}"
MODEL="${MODEL:-qwen3:8b}"
PORT="${PORT:-11435}"
PY="${PY:-$ROOT/.venv/bin/python}"
mkdir -p "$OUT"
SERVER=''
MONITOR=''
STAGE=checks
cleanup() {
  code=$?
  trap - EXIT
  [ -z "$MONITOR" ] || kill "$MONITOR" 2>/dev/null || true
  [ -z "$SERVER" ] || kill "$SERVER" 2>/dev/null || true
  if [ "$code" -ne 0 ]; then
    printf 'STOPPED during %s (exit %s); inspect preflight.json or summary.txt for the verdict.\n' "$STAGE" "$code" | tee -a "$OUT/launch-status.txt"
    if [ -f "$OUT/eval/trials.jsonl" ]; then
      "$PY" scripts/pilot_summary.py "$OUT/eval" > "$OUT/summary.txt" 2>&1 || true
    fi
  fi
  exit "$code"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
need() { command -v "$1" >/dev/null 2>&1 || { echo "missing: $1. $2" >&2; exit 1; }; }
need nvidia-smi 'Install the NVIDIA driver; WSL uses the Windows NVIDIA driver.'
need ollama 'Install Ollama from https://ollama.com/download/linux'
need arm-none-eabi-gcc 'Fedora: sudo dnf install arm-none-eabi-gcc-cs arm-none-eabi-newlib'
need gcc 'Fedora: sudo dnf install gcc make'
need make 'Fedora: sudo dnf install make'
need curl 'Install curl.'
[ -x "$PY" ] || { echo "Create .venv and install requirements.lock plus plaimera first." >&2; exit 1; }
used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1)
if [ "$used" -gt 1500 ]; then
  echo "GPU has ${used} MiB in use; finish the other GPU work before running this pilot." >&2
  exit 1
fi
STAGE=inputs
"$PY" -m plaimera fetch --case "$CASE"
[ -f models/minilm/model.onnx ] || "$PY" scripts/fetch_models.py
STAGE=legacy-preflight
# Fail on missing cross/host build inputs before downloading or warming Qwen3.
# Rehearsal preparation calls no generative model and checks both firmware variants.
"$PY" -m plaimera prepare --case "$CASE" --protocol rehearsal --workdir "$OUT/legacy-preflight" \
  2>&1 | tee -a "$OUT/legacy-preflight.log"
# A separate local port leaves an existing desktop Ollama service alone.
export OLLAMA_HOST="127.0.0.1:$PORT"
if curl -fsS --max-time 2 "http://$OLLAMA_HOST/api/version" >/dev/null 2>&1; then
  echo "Port $PORT is in use; choose a free PORT for a new OUT." >&2
  exit 1
fi
STAGE=server
OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 OLLAMA_NUM_PARALLEL=1 \
  OLLAMA_CONTEXT_LENGTH="$CONTEXT" ollama serve >> "$OUT/ollama.log" 2>&1 &
SERVER=$!
ready=0
for _ in $(seq 60); do
  kill -0 "$SERVER" 2>/dev/null || { echo 'Ollama exited; inspect ollama.log.' >&2; exit 1; }
  if curl -fsS --max-time 2 "http://$OLLAMA_HOST/api/version" >/dev/null 2>&1; then ready=1; break; fi
  sleep 1
done
[ "$ready" = 1 ] || { echo 'Ollama did not become ready; inspect ollama.log.' >&2; exit 1; }
STAGE=model-download
# Do not update a mutable model tag on resume. The config check also enforces its digest/version.
if [ -f "$OUT/model-config.json" ]; then
  ollama show "$MODEL" >/dev/null
elif ! ollama show "$MODEL" >/dev/null 2>&1; then
  ollama pull "$MODEL" 2>&1 | tee -a "$OUT/model-download.log"
fi
STAGE=gpu-preflight
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader > "$OUT/gpu.txt"
tokenizer_args=()
[ -z "${TOKENIZER_URL:-}" ] || tokenizer_args=(--tokenizer-url "$TOKENIZER_URL")
"$PY" scripts/pilot_runtime.py --out "$OUT" --endpoint "http://$OLLAMA_HOST" --model "$MODEL" \
  --context "$CONTEXT" --output "$OUTPUT" "${tokenizer_args[@]}" | tee -a "$OUT/preflight.log"
nvidia-smi --query-gpu=timestamp,memory.used,memory.total,utilization.gpu,temperature.gpu \
  --format=csv -l 2 >> "$OUT/gpu-telemetry.csv" &
MONITOR=$!
STAGE=evaluation
start=$(date +%s)
"$PY" -m plaimera evaluate --case "$CASE" --workdir "$OUT/eval" --protocol "$PROTOCOL" "${selection[@]}" --seeds "$SEEDS" \
  --model-config "$OUT/model-config.json" 2>&1 | tee -a "$OUT/evaluate.log"
printf 'wall time: %s s\n' "$(( $(date +%s) - start ))" | tee -a "$OUT/evaluate.log"
"$PY" scripts/pilot_summary.py "$OUT/eval" | tee "$OUT/summary.txt"
if [[ -n "${MATRIX:-}" ]]; then
  "$PY" -m plaimera instrument --eval "$OUT/eval/method_evaluation.json" --out "$OUT/paired"
fi
# evaluate writes a report even for failed trials. Require evidence for every scheduled trial.
"$PY" - "$OUT/eval/method_evaluation.json" "$PROTOCOL" <<'PYTHON'
import json, sys
from scripts.pilot_summary import pilot_exit_status
result = json.load(open(sys.argv[1]))
code, message = pilot_exit_status(result, sys.argv[2])
print(message)
raise SystemExit(code)
PYTHON
if [ "$PROTOCOL" = model_smoke ] || [ "$PROTOCOL" = model_precheck ]; then
  printf 'PROBE_COMPLETED: scoped patch accepted; complete migration and physical acceptance not assessed.\n' > "$OUT/launch-status.txt"
else
  printf 'COMPLETED: all scheduled trials HOST_VALIDATED; physical acceptance remains pending.\n' > "$OUT/launch-status.txt"
fi
