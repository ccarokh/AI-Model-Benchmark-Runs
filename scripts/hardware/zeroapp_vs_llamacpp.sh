#!/usr/bin/env bash
# Same model, same machine: llm.asm phase-06 "Zero-App OS" kernel in a KVM VM vs. llama.cpp on the Linux host (CPU only).
# Usage: zeroapp_vs_llamacpp.sh MODEL_DIR LLAMA_BIN_DIR OUT_DIR
# MODEL_DIR holds zero-app-os.elf, minicpm5-2b-zeroapp-v21-q8_0.zappm and minicpm5-2b-zeroapp-v21-q8_0.gguf (same fine-tune, Q8_0).
# llama-bench mirrors the kernel run: 125-token prompt, 1595 generated tokens (the "flappy bird" output is deterministic).
# Before each run it waits until the 1-minute load average is below MAX_LOAD, so desktop/background jobs do not skew a run.
set -u
M=$1; B=$2; O=$3
HERE=$(cd "$(dirname "$0")" && pwd)
MAX_LOAD=${MAX_LOAD:-2.5}
REPEATS=${REPEATS:-3}
THREADS=${THREADS:-"16 8"}
PROMPT=${PROMPT:-"flappy bird"}
mkdir -p "$O"

quiet() {
  while :; do
    l=$(cut -d' ' -f1 /proc/loadavg)
    awk -v l="$l" -v m="$MAX_LOAD" 'BEGIN{exit !(l<m)}' && return
    sleep 30
  done
}

echo "start $(date -Is) host=$(LC_ALL=C lscpu | sed -n 's/^Model name: *//p') kernel=$(uname -r)" | tee -a "$O/run.log"
for r in $(seq 1 "$REPEATS"); do
  for t in $THREADS; do
    quiet
    echo "$(date -Is) llama-bench t=$t r=$r load=$(cut -d' ' -f1 /proc/loadavg)" | tee -a "$O/run.log"
    CUDA_VISIBLE_DEVICES= "$B/llama-bench" -m "$M/minicpm5-2b-zeroapp-v21-q8_0.gguf" -ngl 0 -t "$t" \
      -p 125 -n 1595 -r 2 -o jsonl >> "$O/llamacpp.jsonl" 2>> "$O/llamacpp.err"
    quiet
    echo "$(date -Is) vm vcpus=$t r=$r load=$(cut -d' ' -f1 /proc/loadavg)" | tee -a "$O/run.log"
    python3 -I "$HERE/zeroapp_vm_run.py" "$M/zero-app-os.elf" "$M/minicpm5-2b-zeroapp-v21-q8_0.zappm" \
      "$t" "$PROMPT" "$O/vm_t${t}_r${r}" >> "$O/run.log" 2>&1
    for f in "$O/vm_t${t}_r${r}"/*.ppm; do [ -e "$f" ] && magick "$f" "${f%.ppm}.png" && rm -f "$f"; done
    python3 -I -c 'import json,re,sys; t="".join(json.loads(l)["s"] for l in open(sys.argv[1])); print((re.findall(r"\[ai\] Generated[^\n]*", t) or ["no summary line"])[-1])' "$O/vm_t${t}_r${r}/serial.jsonl" | tee -a "$O/run.log"
  done
done
echo "end $(date -Is)" | tee -a "$O/run.log"
