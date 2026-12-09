#!/usr/bin/env python3
"""Context ceiling on the 24 GB card, found by trying -- with llama-server, as the coding runs use it.

The 12 GB bisection (scripts/testbench/tests/70_fit_ceiling.py) counts a size as fitting when the
allocation succeeds. That is not enough on the 7900 XTX: above the q8_0 ceiling the server starts
normally and generation collapses (44 -> 3 tok/s), because part of it now lives in host memory
(METHODOLOGY.md, "A context size without a cache type is not a specification"). So a size counts
as fitting here only if

  1. the server comes up healthy with --fit off (nothing adjusted behind our back),
  2. VRAM in use stays below SPILL_VRAM_MIB and GTT (host memory mapped for the card) grows by less
     than SPILL_GTT_MIB -- the expert-offload probe of 2026-10-04 collapsed at 24 224 MiB in use,
  3. a short generation is not slower than SLOW_SHORT x the one at the smallest size,

and the final ceiling is only accepted after the context has been FILLED to FILL_SHARE of its size
and generation at that depth still runs (no GTT growth, not below SLOW_FILL x the short rate).
If the fill fails, the candidate steps down by STEP_DOWN and is filled again.

The search is capped at the model's training context (n_ctx_train from the server log): a ceiling
equal to the cap means "the card holds the whole trained context", not that the card is full.

Output: one TSV, resumable -- probes already recorded are not repeated.
Usage: context_ceiling_server.py <tsv> <name|gguf|build|extra> ...
       FILL_ONLY=<cache>:<ctx> context_ceiling_server.py ...   -- only the filled run at that size
       WARMUP=1 ...   -- start the server WITH its warmup, as the production runtime does (default: --no-warmup)
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEV = "/sys/class/drm/card1/device"
PORT = 18198
FIRST = 16384
GRANULARITY = 4096
SPILL_VRAM_MIB = 24000
SPILL_GTT_MIB = 512
SLOW_SHORT = 0.6
SLOW_FILL = 0.2
FILL_SHARE = 0.9
STEP_DOWN = 8192
MAX_FILL_TRIES = 4
BUSY_MIB = 1500
HARD_STOP = 1_048_576  # only if n_ctx_train is missing from the log -- a stop, not a limit of the card
FILLER = sorted(Path("/opt/src/llama.cpp/src").glob("*.cpp"))
COLS = ["date", "model", "build", "extra", "cache", "ctx", "kind", "status", "reason",
        "load_s", "vram_mib", "gtt_delta_mib", "tg_short", "fill_tokens", "pp_fill", "tg_fill", "n_ctx_train"]


def mib(name):
    return int(Path(f"{DEV}/{name}").read_text()) // 1048576


def post(path, body, timeout):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=timeout))
    except urllib.error.HTTPError as e:  # keep the server's reason, e.g. "exceeds the available context size"
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode(errors='replace')[:160]}") from None


def slot_ctx():
    """Context the server actually gave the slot -- it may clamp the requested size (e.g. to n_ctx_train)."""
    props = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/props", timeout=10))
    return int(props["default_generation_settings"]["n_ctx"])


class Table:
    def __init__(self, path):
        self.path = Path(path)
        if not self.path.exists():
            self.path.write_text("\t".join(COLS) + "\n")
        self.rows = [dict(zip(COLS, l.rstrip("\n").split("\t")))
                     for l in self.path.read_text().splitlines()[1:] if l.strip()]

    def find(self, model, cache, ctx, kind):
        for r in self.rows:
            if (r["model"], r["cache"], r["ctx"], r["kind"]) == (model, cache, str(ctx), kind):
                return r
        return None

    def add(self, **kw):
        row = {c: str(kw.get(c, "-")) for c in COLS}
        row["date"] = time.strftime("%F %T")
        self.rows.append(row)
        with self.path.open("a") as f:
            f.write("\t".join(row[c] for c in COLS) + "\n")
        print("  " + " ".join(f"{c}={row[c]}" for c in ("model", "cache", "ctx", "kind", "status", "reason",
                                                        "vram_mib", "gtt_delta_mib", "tg_short", "tg_fill")),
              flush=True)
        return row


class Server:
    def __init__(self, gguf, build, extra, cache, ctx, log):
        self.cmd = [f"{build}/bin/llama-server", "-m", gguf, "--host", "127.0.0.1", "--port", str(PORT),
                    "--device", "Vulkan0", "--ctx-size", str(ctx), "--parallel", "1",
                    "--batch-size", "512", "--ubatch-size", "512", "-ngl", "99", "-fa", "on", "--fit", "off",
                    "--cache-type-k", cache, "--cache-type-v", cache,
                    *([] if os.environ.get("WARMUP") == "1" else ["--no-warmup"]), *extra.split()]
        self.env = {"LD_LIBRARY_PATH": f"{build}/lib", "PATH": "/usr/bin:/bin"}
        self.log = log

    def __enter__(self):
        self.gtt0 = mib("mem_info_gtt_used")
        self.t0 = time.time()
        self.p = subprocess.Popen(self.cmd, env=self.env, stdout=open(self.log, "w"), stderr=subprocess.STDOUT)
        return self

    def wait_healthy(self, limit=900):
        while time.time() - self.t0 < limit:
            if self.p.poll() is not None:
                return False
            try:
                if b"ok" in urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=3).read():
                    return True
            except Exception:
                pass
            time.sleep(2)
        return False

    def log_text(self):
        return Path(self.log).read_text(errors="replace")

    def __exit__(self, *a):
        if self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(30)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait(30)
        time.sleep(4)


def fail_reason(text, rc):
    m = re.search(r"(ErrorDeviceLost|failed to allocate[^\n]*|allocation of size \d+ failed[^\n]*|out of memory[^\n]*|"
                  r"failed to (create|init|load)[^\n]*|unable to (allocate|load)[^\n]*)", text, re.I)
    return (m.group(0) if m else f"server exited rc={rc}")[:110].replace("\t", " ")


def n_ctx_train(text):
    m = re.search(r"n_ctx_train\s*=\s*(\d+)", text)
    return int(m.group(1)) if m else None


def short_tg():
    r = post("/completion", {"prompt": "def fibonacci(n):", "n_predict": 48, "temperature": 0,
                             "ignore_eos": True, "cache_prompt": False}, 300)
    return round(r["timings"]["predicted_per_second"], 2)


def filler_text(chars):
    out, n = [], 0
    while n < chars:
        for f in FILLER:
            t = f.read_text(errors="replace")
            out.append(t)
            n += len(t)
            if n >= chars:
                break
    return "".join(out)[:chars]


def fill_prompt(target_tokens):
    chars = int(target_tokens * 3.2)
    for _ in range(6):  # the text is not uniformly dense: a proportional guess can over- or undershoot
        text = filler_text(chars)
        n = len(post("/tokenize", {"content": text}, 600)["tokens"])
        if 0.98 * target_tokens <= n <= target_tokens:
            return text
        chars = int(chars * target_tokens / n * 0.995)
    raise RuntimeError(f"filler {n} tokens, wanted {target_tokens}")


class Search:
    def __init__(self, table, name, gguf, build, extra):
        self.t, self.name, self.gguf, self.build, self.extra = table, name, gguf, build, extra
        self.cap = None
        self.base_tg = {}

    def rec(self, cache, ctx, kind, **kw):
        return self.t.add(model=self.name, build=self.build, extra=self.extra or "-", cache=cache, ctx=ctx,
                          kind=kind, n_ctx_train=self.cap or "-", **kw)

    def probe(self, cache, ctx, fill=False):
        kind = "fill" if fill else "probe"
        known = self.t.find(self.name, cache, ctx, kind)
        if known:
            if known["n_ctx_train"] not in ("-", ""):
                self.cap = int(known["n_ctx_train"])
            if not fill and known["status"] == "ok" and cache not in self.base_tg:
                self.base_tg[cache] = float(known["tg_short"])
            return known["status"] == "ok"
        if mib("mem_info_vram_used") > BUSY_MIB:
            raise RuntimeError(f"card busy: {mib('mem_info_vram_used')} MiB in use before start")
        with Server(self.gguf, self.build, self.extra, cache, ctx, f"/root/eval/kontextgrenze_server.log") as s:
            healthy = s.wait_healthy()
            load_s = round(time.time() - s.t0)
            text = s.log_text()
            self.cap = self.cap or n_ctx_train(text)
            if not healthy:
                self.rec(cache, ctx, kind, status="fail", reason=fail_reason(text, s.p.poll()), load_s=load_s)
                return False
            vram, gtt = mib("mem_info_vram_used"), mib("mem_info_gtt_used") - s.gtt0
            try:
                tg = short_tg()
            except Exception as e:
                self.rec(cache, ctx, kind, status="fail", reason=f"short request: {str(e)[:80]}",
                         load_s=load_s, vram_mib=vram, gtt_delta_mib=gtt)
                return False
            vram, gtt = max(vram, mib("mem_info_vram_used")), max(gtt, mib("mem_info_gtt_used") - s.gtt0)
            base = self.base_tg.get(cache)
            why = []
            if vram >= SPILL_VRAM_MIB:
                why.append(f"VRAM {vram} >= {SPILL_VRAM_MIB}")
            if gtt >= SPILL_GTT_MIB:
                why.append(f"GTT +{gtt} MiB")
            if base and tg < SLOW_SHORT * base:
                why.append(f"short tg {tg} < {SLOW_SHORT} x {base}")
            if not fill:
                ok = not why
                if ok and cache not in self.base_tg:
                    self.base_tg[cache] = tg
                self.rec(cache, ctx, kind, status="ok" if ok else "fail", reason="; ".join(why) or "-",
                         load_s=load_s, vram_mib=vram, gtt_delta_mib=gtt, tg_short=tg)
                return ok
            # Fill to FILL_SHARE of the context and generate at that depth.
            try:
                real = slot_ctx()
                if real < ctx:
                    why.append(f"server clamped ctx to {real}")
                prompt = fill_prompt(int(min(ctx, real) * FILL_SHARE))
                r = post("/completion", {"prompt": prompt, "n_predict": 64, "temperature": 0, "ignore_eos": True,
                                         "cache_prompt": False}, 3600)
                tm = r["timings"]
                ft, pp, tgf = tm["prompt_n"], round(tm["prompt_per_second"], 1), round(tm["predicted_per_second"], 2)
            except Exception as e:
                self.rec(cache, ctx, kind, status="fail", reason=f"fill: {str(e)[:90]}", load_s=load_s,
                         vram_mib=vram, gtt_delta_mib=gtt, tg_short=tg)
                return False
            vram, gtt = max(vram, mib("mem_info_vram_used")), max(gtt, mib("mem_info_gtt_used") - s.gtt0)
            if s.p.poll() is not None:
                why.append(fail_reason(s.log_text(), s.p.poll()))
            if vram >= SPILL_VRAM_MIB and not any(w.startswith("VRAM") for w in why):
                why.append(f"VRAM {vram} >= {SPILL_VRAM_MIB}")
            if gtt >= SPILL_GTT_MIB and not any(w.startswith("GTT") for w in why):
                why.append(f"GTT +{gtt} MiB")
            if tgf < SLOW_FILL * tg:
                why.append(f"tg at depth {tgf} < {SLOW_FILL} x short {tg}")
            ok = not why
            self.rec(cache, ctx, kind, status="ok" if ok else "fail", reason="; ".join(why) or "-", load_s=load_s,
                     vram_mib=vram, gtt_delta_mib=gtt, tg_short=tg, fill_tokens=ft, pp_fill=pp, tg_fill=tgf)
            return ok

    def run(self, cache):
        if any(r["model"] == self.name and r["cache"] == cache and r["kind"] == "ceiling" for r in self.t.rows):
            return
        good, bad, size = 0, None, FIRST
        while True:
            if self.cap and size >= self.cap:
                size = self.cap
            if self.probe(cache, size):
                good = size
                if (self.cap and size >= self.cap) or size >= HARD_STOP:
                    break
                size *= 2
            else:
                bad = size
                break
        while bad is not None and bad - good > GRANULARITY:
            mid = (good + bad) // 2 // 1024 * 1024
            if self.probe(cache, mid):
                good = mid
            else:
                bad = mid
        if good == 0:
            self.rec(cache, FIRST, "ceiling", status="none", reason=f"not even {FIRST} fits")
            return
        cand = good
        for _ in range(MAX_FILL_TRIES):
            if self.probe(cache, cand, fill=True):
                if bad is None:
                    note = ("whole training context fits" if self.cap and cand >= self.cap
                            else f"never failed up to {HARD_STOP}")
                elif cand == good:
                    note = f"first failure at {bad}"
                else:
                    note = f"allocates up to {good}, filled run passes only at {cand}"
                self.rec(cache, cand, "ceiling", status="ok", reason=f"{note}; filled to {int(FILL_SHARE*100)} %")
                return
            cand -= STEP_DOWN
            if cand < FIRST:
                break
            if not self.probe(cache, cand):
                break
        self.rec(cache, good, "ceiling", status="unverified", reason="allocates, but no filled run passed")


def main():
    table = Table(sys.argv[1])
    for spec in sys.argv[2:]:
        name, gguf, build, extra = (spec.split("|") + [""] * 4)[:4]
        print(f"== {name}", flush=True)
        s = Search(table, name, gguf, build, extra)
        if os.environ.get("FILL_ONLY"):  # e.g. FILL_ONLY=q8_0:262144 -- one filled run at a given size, no search
            cache, ctx = os.environ["FILL_ONLY"].split(":")
            s.probe(cache, int(ctx), fill=True)
            continue
        for cache in ("q8_0", "f16"):
            try:
                s.run(cache)
            except RuntimeError as e:
                print(f"  {name} {cache}: {e} -- stopping", flush=True)
                return 1
    print("FERTIG_KONTEXTGRENZE", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
