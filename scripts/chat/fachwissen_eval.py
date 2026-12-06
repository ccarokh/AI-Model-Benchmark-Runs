#!/usr/bin/env python3
"""Domain knowledge test: does a model know the facts of a German expert question set?

Question file (JSONL, kept outside the repo): id, frage, auszug (verbatim excerpt of the source),
referenzantwort, kernfakten (list of key facts), typ ("allgemein" = answerable from general domain
knowledge, "quellenspezifisch" = only from the source), schwierigkeit.

Two modes per model:
  closed  -- question only, typ == allgemein only: what the model knows by itself
  auszug  -- excerpt + question, all questions: does it use given material correctly (the RAG case)

  gen   OUT.jsonl FRAGEN.jsonl name|gguf|build|extra      answers, resumable
  judge OUT.jsonl ANSWERS.jsonl FRAGEN.jsonl gguf|build|extra   one judge model grades every answer

The judge never sees which model wrote an answer (only question, reference, key facts, answer) and
grades each answer on its own: which key facts are covered, and which statements are factually
wrong. Covered facts and wrong statements are reported separately -- a long answer that covers
everything but also claims nonsense must not look good.

Generation runs with thinking switched off where the chat template allows it; whether a model
produced reasoning anyway is recorded per answer (reasoning_chars).
"""
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PORT = 18199
SYSTEM = ("Du bist ein Fachassistent für Hundetrainerinnen und Hundetrainer. Beantworte die Frage fachlich "
          "korrekt auf Deutsch in höchstens 150 Wörtern. Wenn du etwas nicht sicher weißt, sag das.")
SYSTEM_AUSZUG = SYSTEM + " Stütze dich auf den Auszug aus einem Fachvortrag, der vor der Frage steht."
JUDGE = """Du bewertest die Antwort eines Assistenten auf eine Fachfrage zur Hundegesundheit bzw. zum Hundeverhalten.

Frage:
{frage}

Referenzantwort (fachlich geprüft):
{ref}

Kernfakten:
{fakten}

Zu bewertende Antwort:
{antwort}

Aufgabe:
1. Prüfe für jeden Kernfakt einzeln, ob die Antwort ihn inhaltlich enthält (sinngemäß genügt, Wortlaut egal).
2. Liste jede Aussage der Antwort auf, die fachlich falsch ist oder der Referenzantwort widerspricht. Zusätzliche
   richtige Informationen sind KEIN Fehler. Vorsichtige Formulierungen ("kann", "oft") sind kein Fehler.

Antworte am Ende mit genau einem JSON-Objekt in dieser Form und sonst nichts danach:
{{"kernfakten": [true, false, ...], "falschaussagen": ["...", "..."]}}
Die Liste "kernfakten" hat genau {n} Einträge, in der Reihenfolge der Kernfakten."""


def post(path, body, timeout):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=timeout))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode(errors='replace')[:200]}") from None


class Server:
    def __init__(self, gguf, build, extra, log, ctx=16384):
        self.cmd = [f"{build}/bin/llama-server", "-m", gguf, "--host", "127.0.0.1", "--port", str(PORT),
                    "--device", "Vulkan0", "--ctx-size", str(ctx), "--parallel", "1", "-fa", "on",
                    "--jinja", "--no-warmup", *extra.split()]
        self.env = {"LD_LIBRARY_PATH": f"{build}/lib", "PATH": "/usr/bin:/bin"}
        self.log = log

    def __enter__(self):
        self.p = subprocess.Popen(self.cmd, env=self.env, stdout=open(self.log, "w"), stderr=subprocess.STDOUT)
        t0 = time.time()
        while time.time() - t0 < 1200:
            if self.p.poll() is not None:
                raise RuntimeError(f"server exited rc={self.p.returncode}, see {self.log}")
            try:
                if b"ok" in urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=3).read():
                    self.load_s = round(time.time() - t0)
                    return self
            except Exception:
                pass
            time.sleep(2)
        raise RuntimeError("server not healthy after 1200 s")

    def __exit__(self, *a):
        if self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(30)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait(30)
        time.sleep(4)


def chat(system, user, max_tokens, thinking):
    body = {"messages": ([{"role": "system", "content": system}] if system else []) +
                        [{"role": "user", "content": user}],
            "temperature": 0, "max_tokens": max_tokens, "cache_prompt": False}
    if not thinking:
        body["chat_template_kwargs"] = {"enable_thinking": False}
    t = time.time()
    r = post("/v1/chat/completions", body, 1800)
    m = r["choices"][0]["message"]
    return {"text": (m.get("content") or "").strip(), "reasoning_chars": len(m.get("reasoning_content") or ""),
            "finish": r["choices"][0].get("finish_reason"), "completion_tokens": r["usage"]["completion_tokens"],
            "s": round(time.time() - t, 1)}


def load_jsonl(path):
    p = Path(path)
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def gen(out, fragen, spec):
    name, gguf, build, extra = (spec.split("|") + [""] * 4)[:4]
    done = {(r["model"], r["id"], r["mode"]) for r in load_jsonl(out)}
    todo = [(q, m) for m in ("closed", "auszug") for q in load_jsonl(fragen)
            if (m == "auszug" or q["typ"] == "allgemein") and (name, q["id"], m) not in done]
    if not todo:
        print(f"  {name}: liegt vor", flush=True)
        return
    with Server(gguf, build, extra, f"{out}.{name}.server.log") as s, open(out, "a") as f:
        print(f"  {name}: geladen in {s.load_s} s, {len(todo)} Antworten offen", flush=True)
        for q, mode in todo:
            if mode == "closed":
                a = chat(SYSTEM, q["frage"], 1024, False)
            else:
                a = chat(SYSTEM_AUSZUG, f"Auszug:\n{q['auszug']}\n\nFrage: {q['frage']}", 1024, False)
            f.write(json.dumps({"model": name, "id": q["id"], "mode": mode, **a}, ensure_ascii=False) + "\n")
            f.flush()
    print(f"  {name}: fertig", flush=True)


def parse_verdict(text, n):
    for m in reversed(list(re.finditer(r"\{.*\}", text, re.S))):
        try:
            v = json.loads(m.group(0))
        except json.JSONDecodeError:
            continue
        k = v.get("kernfakten")
        if isinstance(k, list) and len(k) == n and isinstance(v.get("falschaussagen", []), list):
            return [bool(x) for x in k], [str(x) for x in v.get("falschaussagen", [])]
    return None


def judge(out, answers, fragen, spec):
    gguf, build, extra = (spec.split("|") + [""] * 3)[:3]
    qs = {q["id"]: q for q in load_jsonl(fragen)}
    done = {(r["model"], r["id"], r["mode"]) for r in load_jsonl(out)}
    todo = [a for a in load_jsonl(answers) if (a["model"], a["id"], a["mode"]) not in done]
    if not todo:
        print("  Bewertung: liegt vor", flush=True)
        return
    with Server(gguf, build, extra, f"{out}.judge.server.log", ctx=32768) as s, open(out, "a") as f:
        print(f"  Richter geladen in {s.load_s} s, {len(todo)} Antworten offen", flush=True)
        for a in todo:
            q = qs[a["id"]]
            n = len(q["kernfakten"])
            prompt = JUDGE.format(frage=q["frage"], ref=q["referenzantwort"], n=n,
                                  fakten="\n".join(f"{i+1}. {k}" for i, k in enumerate(q["kernfakten"])),
                                  antwort=a["text"] or "(leer)")
            v, r = None, None
            for _ in range(2):
                r = chat(None, prompt, 8192, True)
                v = parse_verdict(r["text"], n)
                if v:
                    break
            row = {"model": a["model"], "id": a["id"], "mode": a["mode"], "n_fakten": n,
                   "judge_s": r["s"], "judge_reasoning_chars": r["reasoning_chars"]}
            if v:
                row.update(fakten=v[0], abgedeckt=sum(v[0]), falsch=v[1])
            else:
                row.update(error="kein gueltiges JSON", raw=r["text"][-400:])
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
    print("  Bewertung fertig", flush=True)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "gen":
        gen(*sys.argv[2:5])
    elif cmd == "judge":
        judge(*sys.argv[2:6])
    else:
        sys.exit(__doc__)
