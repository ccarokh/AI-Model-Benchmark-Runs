#!/usr/bin/env python3
"""Compare a GGUF's tokenizer with the original tokenizer.json, token by token, on real text.

    tokenizer_compare.py <tokenizer.json> <model.gguf> <llama.cpp bin dir> <llama.cpp source (for code samples)>

Text: Belebele passages, questions and answers in four languages, source code, Markdown, hand-written edge cases and a
chat-formatted prompt with special tokens. Exit code 0 only if every chunk is identical.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile

from datasets import load_dataset
from tokenizers import Tokenizer

tok_json, model, bindir, src = sys.argv[1:5]
hf = Tokenizer.from_file(tok_json)
CHUNK = 40_000

texts = {}
for lang in ("deu_Latn", "eng_Latn", "fra_Latn", "spa_Latn"):
    rows = load_dataset("facebook/belebele", lang, split="test")
    texts[lang] = "\n\n".join(
        f"{r['flores_passage']}\n{r['question']}\nA) {r['mc_answer1']}\nB) {r['mc_answer2']}\nC) {r['mc_answer3']}\nD) {r['mc_answer4']}"
        for r in rows)[:320_000]
texts["cpp"] = pathlib.Path(src, "src/llama-vocab.cpp").read_text()[:160_000]
texts["python"] = pathlib.Path(src, "conversion/base.py").read_text()[:120_000]
texts["markdown"] = pathlib.Path(src, "README.md").read_text()[:40_000]
texts["edge"] = ("  zwei Leerzeichen   drei\t\tTabs\r\nCRLF\n\n\n\nvier Umbrüche\n \n \t\n 1234567 3.141,59 € 12.500 € «Été» naïve Grüße ß ẞ "
                 "é ä 🐕 👩‍🔬 🏳️‍🌈 日本語 中文 العربية Ελληνικά Українська ქართული ​﻿ \x07 ▁echt▁ <0x41> x\n")
texts["chat"] = ("<|im_start|>system\nDu bist hilfreich.<|im_end|>\n<|im_start|>user\nWarum zieht ein junger Hund an der Leine?<|im_end|>\n"
                 "<|im_start|>assistant\n<think>\n\n</think>\n\n")

bad = chunks = tokens = 0
env = {**os.environ, "LD_LIBRARY_PATH": f"{bindir}/../lib"}
for name, text in texts.items():
    for i in range(0, len(text), CHUNK):
        part = text[i:i + CHUNK]
        want = hf.encode(part, add_special_tokens=False).ids
        with tempfile.NamedTemporaryFile("w", suffix=".txt", newline="", encoding="utf-8") as f:
            f.write(part)
            f.flush()
            r = subprocess.run([f"{bindir}/llama-tokenize", "-m", model, "-f", f.name, "--ids", "--no-bos", "--no-escape", "--log-disable"],
                               capture_output=True, text=True, env=env)
        try:
            got = json.loads(r.stdout.strip().splitlines()[-1])
        except (IndexError, ValueError):
            print(f"  {name}@{i}: llama-tokenize rc={r.returncode} {r.stderr[-300:]!r}")
            bad += 1; chunks += 1
            continue
        chunks += 1; tokens += len(want)
        if got != want:
            bad += 1
            k = next((j for j, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
            show = lambda ids: [hf.id_to_token(t) for t in ids[max(0, k - 2):k + 5]]
            print(f"  {name}@{i}: first difference at token {k}: gguf {show(got)} / original {show(want)}")
print(f"{'EXACT' if not bad else 'DIFFERENT'}: {chunks - bad} of {chunks} chunks identical, {tokens} tokens")
sys.exit(bool(bad))
