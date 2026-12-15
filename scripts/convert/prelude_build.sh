#!/bin/bash
# Prelude 9B SFT v3: try the tokenizer variants on a vocabulary-only GGUF, convert with the first exact one, quantise to Q4_K_M, check again.
set -u
M=/opt/llm-infra/models; H=$M/prelude-9b-sft-v3-hf; G=$M/prelude-9b-sft-v3; Q=$G/prelude-9b-sft-v3-Q4_K_M.gguf
S=/opt/src/llama.cpp; B=/opt/llama-cpp-master; P=/opt/llama-cpp; PY=/root/evalvenv/bin/python; E=/root/eval
export HF_HOME=/root/hf_cache HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1
ts() { date '+%d.%m. %H:%M:%S'; }
echo "[$(ts)] build start, llama.cpp source $(git -C $S log -1 --format=%h)"
ls $B/bin/llama-tokenize $P/bin/llama-tokenize $B/bin/llama-quantize
pass=""
for v in ${VARIANTS:-gemma4 sarvam-moe llama-hf}; do
  $PY $E/prelude_convert.py $S $v $H --vocab-only --outfile $H/vocab-$v.gguf > $E/prelude_vocab_$v.log 2>&1 || { echo "$v: conversion failed: $(tail -1 $E/prelude_vocab_$v.log)"; continue; }
  echo "== $v"; $PY $E/tokenizer_compare.py $H/tokenizer.json $H/vocab-$v.gguf $B/bin $S && { [ -z "$pass" ] && pass=$v; }
done
[ -z "$pass" ] && { echo "[$(ts)] NO EXACT VARIANT"; exit 1; }
echo "[$(ts)] converting with $pass"
$PY $E/prelude_convert.py $S $pass $H --outtype bf16 --outfile $H/bf16.gguf > $E/prelude_convert.log 2>&1 || { tail -3 $E/prelude_convert.log; echo "CONVERSION FAILED"; exit 1; }
LD_LIBRARY_PATH=$B/lib $B/bin/llama-quantize $H/bf16.gguf $Q.part Q4_K_M 8 > $E/prelude_quant.log 2>&1 || { tail -3 $E/prelude_quant.log; echo "QUANTISATION FAILED"; exit 1; }
mv $Q.part $Q; rm -f $H/bf16.gguf
echo "[$(ts)] $(stat -c %s $Q) $(sha256sum $Q)"
ok=1
for b in $B $P; do [ -x $b/bin/llama-tokenize ] || { echo "$b: no llama-tokenize"; continue; }
  echo "== final file, $b"; $PY $E/tokenizer_compare.py $H/tokenizer.json $Q $b/bin $S || ok=0; done
[ $ok = 1 ] && echo "TOKENIZER GLEICH ($pass)"
echo "[$(ts)] BUILD DONE"
