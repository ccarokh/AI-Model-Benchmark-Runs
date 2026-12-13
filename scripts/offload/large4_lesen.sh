#!/bin/bash
# Nacht 12./13.12. auf .192 -- Mistral Large 4 (UD-IQ1_S, 233 GB) mit Auslagerung: Leseeinstellungen im Vergleich.
#   Befund 11./12.12.: ~2 GB SSD-Lesen je erzeugtem Token in ~4-KB-Seitenfehlern, effektiv nur 0,27-0,47 GB/s.
#   large4lesen  5 Varianten, je kalt (Seiten-Cache geleert): Server wie Lauf A (-ngl 99 -ncmoe 72 --fit off, ctx 8192),
#                Frage kurz + dieselbe nochmal, temperature 0, max_tokens 96.
#                basis    read_ahead_kb 128,  -t 8                       (Wiederholung von Lauf A)
#                t16      read_ahead_kb 128,  -t 16                      (mehr gleichzeitige Lesezugriffe)
#                ra4m     read_ahead_kb 4096, -t 8                       (groesseres Vorauslesen der SSD)
#                seq      read_ahead_kb 4096, -t 8,  MADV_SEQUENTIAL     (LD_PRELOAD madv_shim.so: grosse Bloecke je Seitenfehler)
#                seq_t16  read_ahead_kb 4096, -t 16, MADV_SEQUENTIAL
#                read_ahead_kb wird am Ende (auch bei Abbruch) auf den Ausgangswert zurueckgesetzt. Ab 05:30 startet keine neue Variante.
#                Ergebnis: /root/eval/large4_lesen_1212.jsonl
set -u
E=/root/eval; D=/opt/llm-infra/models/mistral-large-4
M=$D/Mistral-Large-4-1T-A52B-UD-IQ1_S-00001-of-00006.gguf
B=/opt/llama-cpp-master; OUT=$E/large4_lesen_1212.jsonl; LOG=$E/large4_server_1212.log
SHIM=$E/madv_shim.so; RA=/sys/block/nvme0n1/queue/read_ahead_kb
PORT=18212
ts() { date '+%d.%m. %H:%M:%S'; }
case "${1:-}" in
large4lesen)
  [ -f $M ] || { echo "large4lesen: Modell fehlt"; exit 1; }
  RA0=$(cat $RA); trap 'echo $RA0 > $RA; echo "[$(ts)] read_ahead_kb zurueck auf $RA0"' EXIT
  ssd_read() { awk '{print $3*512}' /sys/block/nvme0n1/stat; }
  majflt() { awk '/^pgmajfault/{print $2}' /proc/vmstat; }
  start_server() { # var threads shim
    local var=$1 thr=$2 shim=$3 pre=""
    [ "$shim" != - ] && pre="$SHIM"
    echo "== [$(ts)] Variante $var: ra=$(cat $RA) t=$thr shim=$shim" >> $LOG
    MADV_SHIM=$shim LD_PRELOAD=$pre LD_LIBRARY_PATH=$B/lib $B/bin/llama-server -m $M --host 127.0.0.1 --port $PORT -c 8192 --parallel 1 \
      --device Vulkan0 -t $thr --jinja -ngl 99 -ncmoe 72 --fit off </dev/null >> $LOG 2>&1 &
    SPID=$!
    for i in $(seq 1 360); do
      sleep 10
      kill -0 $SPID 2>/dev/null || { echo "[$(ts)] $var: Server beendet beim Laden"; return 1; }
      curl -s -m 5 http://127.0.0.1:$PORT/health | grep -q '"status":"ok"' && { echo "[$(ts)] $var: Server bereit nach $((i*10)) s"; return 0; }
    done
    echo "[$(ts)] $var: nicht bereit nach 60 min"; kill $SPID 2>/dev/null; sleep 20; kill -9 $SPID 2>/dev/null; return 1
  }
  stop_server() { kill $SPID 2>/dev/null; for i in $(seq 1 30); do kill -0 $SPID 2>/dev/null || return 0; sleep 2; done; kill -9 $SPID 2>/dev/null; }
  ask() { # var ra threads shim frage prompt
    local r0 f0 t0 r1 f1 t1 body resp
    r0=$(ssd_read); f0=$(majflt); t0=$(date +%s.%N)
    body=$(python3 -I -c 'import json,sys;print(json.dumps({"messages":[{"role":"user","content":sys.argv[1]}],"temperature":0,"max_tokens":96}))' "$6")
    resp=$(curl -s -m 5400 http://127.0.0.1:$PORT/v1/chat/completions -H 'Content-Type: application/json' -d "$body")
    r1=$(ssd_read); f1=$(majflt); t1=$(date +%s.%N)
    python3 -I -c '
import json,sys
var,ra,thr,shim,name,r0,r1,f0,f1,t0,t1=sys.argv[1:12]
try: j=json.loads(sys.stdin.read())
except Exception as e: j={"error":"no json"}
t=j.get("timings",{}); c=(j.get("choices") or [{}])[0].get("message",{})
print(json.dumps({"variante":var,"read_ahead_kb":int(ra),"threads":int(thr),"madvise":shim,"frage":name,"wand_s":round(float(t1)-float(t0),1),
 "ssd_gelesen_gb":round((int(r1)-int(r0))/1e9,2),"major_faults":int(f1)-int(f0),
 "prompt_n":t.get("prompt_n"),"prompt_tps":t.get("prompt_per_second"),"gen_n":t.get("predicted_n"),"gen_tps":t.get("predicted_per_second"),
 "denken":(c.get("reasoning_content") or "")[:200],"fehler":j.get("error")},ensure_ascii=False))' "$1" "$2" "$3" "$4" "$5" "$r0" "$r1" "$f0" "$f1" "$t0" "$t1" <<< "$resp" >> $OUT
    tail -1 $OUT | cut -c1-300
  }
  Q="Erkläre in drei Sätzen auf Deutsch, warum ein junger Hund an der Leine zieht."
  while read -r var ra thr shim; do
    grep -q "\"variante\": \"$var\", .*\"frage\": \"kurz_wiederholt\".*\"gen_tps\": [0-9]" $OUT 2>/dev/null && { echo "$var: liegt vor"; continue; }
    h=$(date +%H%M); [ "$h" -ge 0530 ] && [ "$h" -lt 1200 ] && { echo "[$(ts)] 05:30 erreicht, $var und folgende entfallen"; break; }
    echo $ra > $RA; sync; echo 3 > /proc/sys/vm/drop_caches
    start_server $var $thr $shim || continue
    grep "madv_shim" $LOG | tail -3
    ask $var $ra $thr $shim kurz "$Q"
    ask $var $ra $thr $shim kurz_wiederholt "$Q"
    stop_server
  done <<'VAR'
basis 128 8 -
t16 128 16 -
ra4m 4096 8 -
seq 4096 8 seq
seq_t16 4096 16 seq
VAR
  echo "[$(ts)] large4lesen fertig"
  ;;
*) echo "Schritt? large4lesen"; exit 2 ;;
esac
