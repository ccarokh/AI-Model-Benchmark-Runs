#!/usr/bin/env python3
"""Mistral 5 Nano (NemoChonk 95B-A7B) preview on a 24 GB card plus host memory, llama.cpp Vulkan.

speed      expert split (-ncmoe): which one is fastest at 32k context, memory used
check      does it compute correctly? same greedy prompts with different micro-batch sizes and flash attention on/off,
           including a fact hidden in a long text (other backends had reports of wrong answers)
mtp        the same prompts with the model's own multi-token prediction as draft
belebele   four languages at reasoning effort low, German and English at high; the model has no mode without reasoning

Every result is one line in mistral5_nano.jsonl; finished parts are skipped on a rerun.
"""
import json, os, re, subprocess, sys, time, urllib.request

E = os.environ.get("M5_DIR", "/opt/bench/eval")
B = os.environ.get("M5_BUILD", "/opt/llama-cpp-master")
D = os.environ.get("M5_MODELS", "/opt/llm-infra/models/mistral-5-nano")
PY = os.environ.get("M5_PY", "/root/evalvenv/bin/python")
VRAM = os.environ.get("M5_VRAM", "/sys/class/drm/card1/device/mem_info_vram_used")
GTT = VRAM.replace("vram_used", "gtt_used")
MODEL, MTP = f"{D}/NemoChonk-Nano-95B-A7B-Preview-MXFP4.gguf", f"{D}/mtp-NemoChonk-Nano-95B-A7B-Preview-MXFP4.gguf"
OUT, LOG, PORT = f"{E}/mistral5_nano.jsonl", f"{E}/mistral5_nano_server.log", 18219
LATEST = (6, 30)  # no new part after this time


def say(*a):
    print(time.strftime("[%d.%m. %H:%M:%S]"), *a, flush=True)


def rows():
    return [json.loads(l) for l in open(OUT)] if os.path.exists(OUT) else []


def done(**k):
    return any(all(r.get(a) == b for a, b in k.items()) and not r.get("error") for r in rows())


def put(**r):
    with open(OUT, "a") as f:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")


def mib(p):
    try:
        return int(open(p).read()) // 1048576
    except OSError:
        return None


def late():
    t = time.localtime()
    return LATEST <= (t.tm_hour, t.tm_min) < (12, 0)


class Server:
    def __init__(self, ncmoe, ctx=32768, extra=()):
        self.args = [f"{B}/bin/llama-server", "-m", MODEL, "--host", "127.0.0.1", "--port", str(PORT), "-c", str(ctx), "-np", "1",
                     "--device", "Vulkan0", "-ngl", "99", "-ncmoe", str(ncmoe), "--fit", "off", "-t", "8", "--jinja", *extra]
        self.p = None

    def __enter__(self):
        for _ in range(60):
            if (mib(VRAM) or 0) < 500:
                break
            time.sleep(10)
        else:
            raise RuntimeError("card busy")
        self.log = open(LOG, "a")
        self.log.write("\n== " + " ".join(self.args) + "\n"); self.log.flush()
        self.p = subprocess.Popen(self.args, stdin=subprocess.DEVNULL, stdout=self.log, stderr=self.log,
                                  env={**os.environ, "LD_LIBRARY_PATH": f"{B}/lib"})
        for _ in range(300):
            time.sleep(2)
            if self.p.poll() is not None:
                self.__exit__(); raise RuntimeError("server ended while loading: " + tail())
            try:
                if b'"ok"' in urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=5).read():
                    return self
            except OSError:
                pass
        self.__exit__(); raise RuntimeError("not ready after 10 min")

    def __exit__(self, *a):
        if self.p and self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(60)
            except subprocess.TimeoutExpired:
                self.p.kill(); self.p.wait()
        self.log.close(); time.sleep(5)


def tail():
    with open(LOG, errors="replace") as f:
        bad = [l.strip() for l in f.readlines()[-60:] if re.search(r"error|fail|unable|assert|unknown", l, re.I)]
    return " | ".join(bad[-3:])[:400]


def ask(prompt, effort="low", max_tokens=2048):
    body = {"messages": [{"role": "user", "content": prompt}], "temperature": 0, "max_tokens": max_tokens, "cache_prompt": False,
            "chat_template_kwargs": {"reasoning_effort": effort}}
    q = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    j = json.load(urllib.request.urlopen(q, timeout=1800))
    m, t = j["choices"][0]["message"], j.get("timings", {})
    return {"answer": m.get("content") or "", "reasoning": m.get("reasoning_content") or "", "finish": j["choices"][0].get("finish_reason"),
            "prompt_n": t.get("prompt_n"), "prompt_tps": t.get("prompt_per_second"), "gen_n": t.get("predicted_n"), "gen_tps": t.get("predicted_per_second"),
            "draft_n": t.get("draft_n"), "draft_accepted": t.get("draft_n_accepted")}


def long_text():
    """About 12k tokens of German Belebele passages with one invented fact two thirds in."""
    p = f"{E}/mistral5_nano_longtext.txt"
    if not os.path.exists(p):
        code = ("from datasets import load_dataset\n"
                "s=list(dict.fromkeys(r['flores_passage'] for r in load_dataset('facebook/belebele','deu_Latn',split='test')))[:80]\n"
                "s.insert(53,'Der Schlüssel zum Gartenhaus von Familie Brennecke liegt unter dem dritten blauen Blumentopf.')\n"
                f"open({p!r},'w').write('\\n\\n'.join(s))")
        subprocess.run([PY, "-c", code], check=True, env={**os.environ, "HF_HOME": "/root/hf_cache", "HF_DATASETS_OFFLINE": "1", "HF_HUB_OFFLINE": "1"})
    return open(p).read()


def prompts():
    return {
        "kurz": "Erkläre in drei Sätzen auf Deutsch, warum ein junger Hund an der Leine zieht.",
        "rechnen": "Ein Zug fährt um 14:35 Uhr ab und braucht 2 Stunden und 48 Minuten. Wann kommt er an? Antworte nur mit der Uhrzeit.",
        "fund": long_text() + "\n\nWo liegt der Schlüssel zum Gartenhaus von Familie Brennecke? Antworte in einem Satz.",
    }


def ok(name, a):
    return {"rechnen": "17:23" in a, "fund": "blauen Blumentopf" in a}.get(name)


def round_of(part, var, server):
    """All three prompts on one server setting."""
    with server:
        for name, p in prompts().items():
            r = ask(p)
            put(part=part, variant=var, question=name, correct=ok(name, r["answer"]), vram_mib=mib(VRAM), gtt_mib=mib(GTT), **r)
            say(part, var, name, "correct", ok(name, r["answer"]), "prompt t/s", r["prompt_tps"], "gen t/s", r["gen_tps"], "vram", mib(VRAM))


def attempt(part, var, server):
    if done(part=part, variant=var, question="fund"):
        return say(part, var, "present")
    if late():
        return say(part, var, "skipped, too late")
    try:
        round_of(part, var, server)
    except Exception as e:
        put(part=part, variant=var, error=str(e)[:500]); say(part, var, "ERROR", str(e)[:300])


def best_split():
    s = {}
    for r in rows():
        if r["part"] == "speed" and not r.get("error") and r["question"] == "fund":
            s[int(r["variant"][1:])] = r["gen_tps"]
    return max(s, key=s.get) if s else None


def belebele(n):
    ev = f"{E}/eval_belebele_rec.py"
    todo = [(l, "low", 4096) for l in ("deu_Latn", "eng_Latn", "fra_Latn", "spa_Latn")] + [(l, "high", 8192) for l in ("deu_Latn", "eng_Latn")]
    todo = [t for t in todo if not done(part="belebele", lang=t[0], effort=t[1])]
    if not todo or late():
        return say("belebele: nothing to do")
    with Server(n, ctx=16384):
        for lang, effort, mt in todo:
            if late():
                return say("belebele: too late for", lang, effort)
            r = subprocess.run([PY, ev, f"http://127.0.0.1:{PORT}", "thinking", lang, lang, "150", str(mt)], capture_output=True, text=True, timeout=4 * 3600,
                               env={**os.environ, "REC_RUN": f"mistral-5-nano-{effort}", "REC_FILE": f"{E}/mistral5_nano_answers.jsonl", "REASONING_EFFORT": effort,
                                    "HF_HOME": "/root/hf_cache", "HF_HUB_OFFLINE": "1", "HF_DATASETS_OFFLINE": "1"})
            m = re.findall(r"^\{.*\}$", r.stdout, re.M)
            if not m:
                put(part="belebele", lang=lang, effort=effort, error=r.stderr[-400:]); say("belebele", lang, effort, "ERROR", r.stderr[-200:]); continue
            j = json.loads(m[-1]); put(part="belebele", lang=lang, effort=effort, result=j)
            say("belebele", lang, effort, {k: j[k] for k in ("accuracy", "tokens_mean", "truncated", "request_errors")})


def main():
    if not os.path.exists(MODEL):
        return say("model not there (download unfinished or hash wrong)")
    for n in (99, 28, 26, 25, 24):
        attempt("speed", f"n{n}", Server(n))
    n = best_split()
    if n is None:
        return say("no split worked, stopping")
    say("fastest split: -ncmoe", n)
    for var, extra in (("ub64", ("-ub", "64")), ("ub2048", ("-ub", "2048", "-b", "2048")), ("fa_off", ("-fa", "off"))):
        attempt("check", var, Server(n, extra=extra))
    if os.path.exists(MTP):
        for k in (1, 3):
            # the draft layers need memory on the card as well
            attempt("mtp", f"draft{k}", Server(n + 2 if n < 98 else n, extra=("-md", MTP, "--spec-type", "draft-mtp", "--spec-draft-n-max", str(k))))
    good = [r["correct"] for r in rows() if r["part"] == "speed" and r.get("variant") == f"n{n}" and r.get("correct") is not None]
    say("checks at the fastest split:", good)
    if not all(good):
        return say("wrong answers at the fastest split, no Belebele")
    belebele(n)


main()
say("MISTRAL5 DONE")
