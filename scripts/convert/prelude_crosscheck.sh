#!/bin/bash
# Prelude 9B SFT v3 scored last on Belebele as Q4_K_M without thinking, 10 points below the model card's 29-language average.
# Two checks on the same 150 questions, same build: full precision (BF16) instead of Q4_K_M, and thinking on (the model's default),
# the latter also for Qwen3.5-9B so that there is something to compare with.
set -u
export HF_HOME=/root/hf_cache HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1
M=/opt/llm-infra/models; B=/opt/llama-cpp; PORT=18216; OUT=/root/eval/prelude_crosscheck.tsv; LOG=/root/eval/prelude_crosscheck_server.log
D=/sys/class/drm/card1/device
export LD_LIBRARY_PATH=$B/lib
ts() { date '+%d.%m. %H:%M:%S'; }
[ -s $OUT ] || printf "model\tlang\tharness\tmax_tokens\tjson\n" > $OUT
run() { # name gguf mode:max_tokens langs...
  local name=$1 g=$2 mode=${3%%:*} mt=${3##*:}; shift 3
  local todo=(); for l in "$@"; do grep -qP "^$name\t$l\t$mode\t$mt\t.*accuracy" $OUT || todo+=($l); done
  [ ${#todo[@]} -eq 0 ] && { echo "$name $mode: done"; return; }
  [ -s "$g" ] || { echo "$name: no file"; return; }
  for i in $(seq 1 60); do [ $(( $(cat $D/mem_info_vram_used)/1048576 )) -lt 500 ] && break; [ $i = 60 ] && { echo "$name: card busy"; return; }; sleep 10; done
  $B/bin/llama-server -m "$g" --host 127.0.0.1 --port $PORT -c 8192 -np 1 -ngl 99 -sm none -mg 0 >> $LOG 2>&1 </dev/null &
  local p=$!
  for i in $(seq 1 100); do curl -s -m 3 http://127.0.0.1:$PORT/health | grep -q ok && break; kill -0 $p 2>/dev/null || { echo "$name: server died"; return; }; sleep 3; done
  for l in "${todo[@]}"; do
    j=$(REC_RUN=$name timeout 9000 /root/evalvenv/bin/python /root/eval/eval_belebele_rec.py http://127.0.0.1:$PORT $mode $l $l 150 $mt 2>>$LOG | grep -o "{.*}" | tail -1)
    printf "%s\t%s\t%s\t%s\t%s\n" "$name" "$l" "$mode" "$mt" "${j:-{\}}" >> $OUT
    echo "[$(ts)] $name $l $mode: $(echo "$j" | grep -oE '"(accuracy|tokens_mean|truncated)": [0-9.]*' | tr '\n' ' ')"
  done
  kill $p; for i in $(seq 1 15); do kill -0 $p 2>/dev/null || break; sleep 2; done; kill -9 $p 2>/dev/null; sleep 3
}
P=$M/prelude-9b-sft-v3/prelude-9b-sft-v3-Q4_K_M.gguf
run prelude-9b-sft-v3-bf16 $M/prelude-9b-sft-v3-hf/bf16.gguf generate:1024 deu_Latn eng_Latn fra_Latn spa_Latn
run prelude-9b-sft-v3-bf16 $M/prelude-9b-sft-v3-hf/bf16.gguf logprob:1 deu_Latn eng_Latn
run prelude-9b-sft-v3 $P generate:1024 deu_Latn eng_Latn fra_Latn spa_Latn
run prelude-9b-sft-v3 $P thinking:4096 deu_Latn eng_Latn
run qwen3.5-9b $(ls $M/qwen3.5-9b/*Q4_K_M.gguf | head -1) thinking:4096 deu_Latn eng_Latn
echo "[$(ts)] CROSSCHECK DONE"
