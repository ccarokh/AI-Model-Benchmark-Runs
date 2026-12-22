# Coding models

> **Correction (2026-11-25): no polyglot run up to 24.11. sent a thinking switch.** The aider harness reads `.aider.model.settings.yml` only with `--read-model-settings`, and the runs did not pass it; a recorded request carried model, messages and temperature, nothing else. Every run labelled "thinking off" or "thinking on" ran at the model's default. One coding prompt per setting: Qwen3.8-27B Q4_K_M on llama-server returned 3 640 tokens with 10 339 reasoning characters without the switch, 208 and 0 with `enable_thinking: false`. On the hosted FP8 server both models also reason without the switch. Scores stand as measured; labels and the conclusions drawn from them are corrected below. The first runs with thinking really off followed on 25.11. ([below](#thinking-really-off-qwen38-27b-loses-19-points-flash-next-on-strata-lands-at-the-same-score-2026-11-26)).

> Measured on **[System A](../systems/system-a.md) v1.0** (aider-polyglot) and
> **v1.1 → v1.2** (SWE-bench), quiet BIOS. The inference stack — llama.cpp b10098,
> Mesa 26.1.5 — was constant throughout; the hardware changed between the two parts,
> which is why they carry different version numbers.

**18 models on aider-polyglot, 5 on SWE-bench. The answer flipped when the harness got
harder — and the most interesting finding is not about code quality at all.**

## Summary

| Benchmark | Winner | Runner-up |
|---|---|---|
| aider-polyglot, 225 tasks, `diff` format | Qwen3-Coder-30B-A3B (speed) / Qwen3.6-27B (quality) | statistically tied |
| SWE-bench, 81 instances, realistic mode | **Qwen3.6-27B, 38.3 %** | Qwen3-Coder-30B-A3B, 13.6 % |

The first benchmark said the two were level and speed should decide. The second
said they are not remotely level. **The difference between the two benchmarks is
whether the model is told which file to edit.**

---

## Part 1 — aider-polyglot

225 tasks, 6 languages, run in the **`diff` format** on purpose: it requires exactly
matching SEARCH/REPLACE blocks and therefore measures whether a model can actually
be driven by an agent. The `whole` format is forgiving and does not measure it.

| Model | pass1 | pass2 | well-formed | malformed | s/case |
|---|---:|---:|---:|---:|---:|
| Qwen3.5-27B | 25.3 | 49.3 | 98.2 | 4 | 287.5 |
| ornith-35b | 24.9 | 43.1 | 97.8 | 5 | 91.9 |
| Qwen3.6-27B | 15.1 | 23.6 | **100.0** | **0** | 374.5 |
| **Qwen3-Coder-30B-A3B** | 12.9 | 22.7 | 98.7 | 4 | **40.5** |
| Qwen3.6-35B-A3B | 14.7 | 22.7 | **100.0** | **0** | 142.3 |
| ornith-9b | 7.6 | 20.4 | 96.0 | 9 | 74.9 |
| Kimi-Linear-48B-A3B | 4.9 | 12.0 | 90.7 | 38 | 72.7 |
| Qwen2.5-Coder-32B *(incumbent)* | 4.0 | 8.4 | 80.9 | 75 | 881.8 |
| Devstral-Small-2507 | 1.8 | 6.7 | 93.3 | 21 | 98.7 |
| Qwen2.5-Coder-14B | 2.2 | 5.8 | 85.3 | 108 | 62.9 |
| Yi-Coder-9B | 3.6 | 4.0 | 69.8 | 171 | 34.0 |
| Mistral-Small-3.2-24B | 1.8 | 4.0 | 86.2 | 54 | 79.7 |
| DeepCoder-14B | 0.9 | 2.7 | 88.4 | 54 | 188.8 |
| Codestral-22B | 1.8 | 2.2 | 83.6 | 43 | 140.2 |
| DeepSeek-Coder-V2-Lite | 1.3 | 1.8 | 20.9 | **633** | 221.9 |
| OlympicCoder-32B | *aborted* | | | | 2298 |
| Gemma-4-26B-A4B | *failed* | | | | 696 |
| Gemma-4-12B | *failed* | | | | >1740 |

### Three findings that outlive the model list

**Generation beats size.** Qwen3-Coder-30B-A3B (MoE, 3B active) takes apart
Qwen2.5-Coder-32B (dense) by a factor of 2.7 in quality and 22 in speed, in a
smaller memory footprint. The incumbent was two generations old and it showed.

**The edit format is the filter, not the intelligence.** DeepSeek-Coder-V2-Lite
fails on 79 % malformed diffs — 633 of them. Yi-Coder on 30 %. Inside a real
agent harness they are unusable no matter how good the code inside the broken
block might be.

**Reasoning models are the wrong class here.** OlympicCoder-32B needed ~38 minutes
per task; a single answer took 1172 s for 2405 tokens. Extrapolated to 6 days for
one model. Aborted.

**Both Gemma-4 variants failed this benchmark** on speed: 11.6 min (26B-A4B) and
>29 min (12B) per task against 40.5 s for the winner. The cause is verbosity —
single answers of 11 746 and **26 085 tokens** where other models write a few
hundred.

**This was measured under a clean configuration**: 49 152 tokens per slot, **zero
context overflows**, VRAM uncritical. It is not a truncation artifact, and it is not
the 8192-token problem described in the caveat below — the Gemma runs were given
room and used it.

**What that supports and what it does not:** on this benchmark, in this harness, both
models are unusable — measured, not in doubt. Whether a different harness, prompt or
sampling configuration would tame the verbosity, and what the underlying coding
ability looks like if it did, **was never measured**. So "Gemma-4 does not work in
this harness" is supported; "the Gemma-4 family is unsuitable for agentic coding" is
not.

Worth stating carefully because Gemma-4-12B is a strong chat and vision candidate on
the same hardware — which is the general rule again: **models are good at roles, not
in general.**

### Caveat that applies to the whole table

The default configuration `--ctx-size 32768 --parallel 4` gives each slot only
**8192 tokens**. Every model in the table had context overflows — from 15
(Mistral-Small) to **292 for Qwen3.6-27B**, which was truncated in 65 % of its
attempts and still posted the highest well-formed rate. Its true score is unknown
and higher. **Verbose models were systematically penalized**; read the mid-field
ordering with that in mind.

The `-slot32k` rows below were re-runs with a larger context. Their pass
rates are valid; the `s/case` values marked ⚠️ are **not** — those runs were above the f16
cache ceiling and measure PCIe latency, not the model. See
[METHODOLOGY.md](../METHODOLOGY.md#a-context-size-without-a-cache-type-is-not-a-specification).

| Model, 32k slots | pass1 | pass2 | s/case |
|---|---:|---:|---:|
| Qwen3.6-27B | 38.2 | 74.2 | 797.5 ⚠️ |
| Qwen3.6-35B-A3B | 28.9 | 62.7 | 311.3 ⚠️ |
| ornith-35b | 28.4 | 61.8 | 220.2 ⚠️ |
| ornith-1.5-35b | 24.9 | 54.2 | 361.0 |
| Qwen3-Coder-30B-A3B | 12.9 | 32.0 | 94.0 |

**Ornith 1.5 is not an upgrade** (04.10.2026). Same 32k slot, same thinking default as
the 1.0 run, q8_0 cache: **54.2 % against 61.8 %**. Paired on the same 225 tasks, 43 are
solved only by 1.0 and 26 only by 1.5 — exact McNemar p = 0.053, a drop that narrowly
misses the 5 % line. The safe statement is *not better*, the likely one *worse*. It also
writes 24 % more (1.79 M against 1.44 M completion tokens). Its `s/case` is valid, the 1.0
figure is not, so the two times are not compared.

Giving the models room to write triples the pass rate across the board. Whatever
else these numbers say, **the 8192-token slot was the dominant limitation of the
original run.**

**And it distorted the speed column in the opposite direction.** Re-run without the
cap, Qwen3.6-27B extrapolates to **~713 s per case against the 374.5 in the table** —
the truncation was not only costing it accuracy, it was **making it look twice as
fast as it is**. Anyone judging from the first run had it at half its real cost.

### Nemotron 3.5 Lightning and Nemotron 3 Nano do not work with aider's diff format — no coding score yet (2026-10-10)

**This is not a coding result.** The full 225-task run (32k slot, thinking at the model default, `diff` edit format) ended at 20.9 %, but in **107 of 225 tasks** aider could not apply at least one of its replies: **350 malformed replies**, against 3 in 3 tasks for Qwen3.6-35B-A3B in the same setup. A task that fails because the edit never reached the file says nothing about the code in it. Data: [`data/coding_polyglot_format_failures.tsv`](../data/coding_polyglot_format_failures.tsv).

What the replies get wrong, from the chat histories:

- **The filename goes into prose** ("First, `bank_account.h` - replacing the empty class …") instead of alone on the line before the fence. aider answers "Bad/missing filename" in 48 tasks.
- **The fence copies aider's own example.** aider's instructions show SEARCH/REPLACE blocks in ```` ```python ```` fences. Lightning labels C++ code `python` 223 times and `cpp` 81 times; Qwen3.6-35B-A3B labels it `cpp` 173 times and `python` never.
- **Correction does not stick.** After aider's error message it answers "You're right, I need to fix the formatting" and repeats the same mistake.

Among the 118 tasks without any format error it solved 31 (26 %), which points to weak coding as well — but that subset is not random, so it is a hint, not a score.

**Nemotron 3 Nano fails the same way, by a different mistake (2026-10-12).** Same setup, full 225 tasks: **103 tasks with malformed replies** (234 in all) and 24 solved (10.7 %) — again not a coding score. Nano gets the filename right (1 task with "Bad/missing filename"); what breaks is the block itself: in **81 tasks the SEARCH part does not match the file** it claims to quote, in 32 the block lacks its `=======` divider. Lightning shows both too (59 and 22 tasks), Qwen3.6-35B-A3B 3 and 0. Its fences are mixed rather than copied (`python` 145 times, `cpp` 136 times on C++). Among its 122 tasks without format errors it solved 12. Two models of the same family failing aider's diff format in about half of all tasks makes it a family trait rather than one model's slip.

**`whole` separates format from coding (2026-10-20).** Lightning with aider's `whole` edit format (the model returns whole files, no block syntax), otherwise the same setup, full 225 tasks: **6 tasks with malformed replies** instead of 107, and **pass@1 10.2 %, pass@2 28.0 %**. With the format out of the way this is a coding score, and it is weak — less than half of Qwen3.6-35B-A3B's 62.7 % at the same slot. **A second `diff` run gives the same picture (2026-10-21).** Full 225 tasks, same settings: **113 tasks with malformed replies** against 107, pass@2 19.1 %. It was meant to run with thinking off but did not, so the effect of thinking on the format drift is open. Nano gets no follow-up: `whole` showed the family's problem is not only the format.

### Kolibri-1: weak in every test, deleted (2026-10-20)

Aleph Alpha's model, Q4_K_M at 45 GB: its architecture runs only in a patched llama.cpp build, and on the 24 GB card the experts of 28 layers stay on the CPU (`-ncmoe 28`, from the night probe). One server slot, because at four every request shared the CPU experts four ways and the 1800 s timeout decided the tasks instead of the model.

| Test | Result |
|---|---|
| aider-polyglot, 32k slot, thinking at the model default, `diff` | **pass@1 8.0 %, pass@2 20.0 %** (225 / 225). In **90 tasks the 32k slot ran full** — thinking filled it before an answer — and 67 tasks had malformed replies. Median 21.3 min per task, 91 h for the run |
| the real project (Part 3's task, aider, 131 072 context) | cut off by the 2 h emergency stop. From about 25 minutes in it repeated one paragraph about rewriting a test — 85 times in the last hour. 14 files, 258 lines, `make test` never green. The independent acceptance check builds its image (233 MB, not root), but the service exits at start: `main.py` calls a `config.load()` that was never written |
| agility game, four agents, judged by a person | **0 of 4 playable.** crush's and OpenCode's games open but cannot be played; aider's and goose's do not open (for goose the automatic pre-check had already seen an empty canvas). Raw ratings: [`data/agility-game/urteile.tsv`](../data/agility-game/urteile.tsv) |

The real-project run is not a row in Part 3's table: Part 3 ran with the two broken setup details described there, this run with both fixed. In the game, **OpenCode ran 91 minutes against a 60-minute limit**: `timeout` stopped the docker client, but the agent inside the container runs as PID 1 and ignores the signal. Every harness now starts its container with `--init`; from the next run on the limit held. The same bug gave Qwen3.8-27B's OpenCode run 73 minutes on 04.09. The fifth agent, Qwen Code, is no result for any model: its first request alone is about 34 000 tokens, more than the 32k window, and it has stopped within seconds for every model in the series.

Model and build were deleted from the GPU host after these runs.

### Ministral 3 14B: 4.0 %, deleted (2026-10-26)

Mistral's dense 14B from December 2025 (Instruct-2512, official Q4_K_M GGUF, 8.2 GB, fits the card whole), in the same setup as the runs above: 32k slot, `diff`, four slots; the instruct model has no thinking mode. Full 225 tasks: **pass@1 1.8 %, pass@2 4.0 %**, 50 tasks with malformed replies (108 in all). C++ 0 of 26, the other languages 1 to 3 each. Median 98 s per task, 11 h for the run.

The low number is the model, not the setup: its edits apply cleanly, but it guesses the function signature the tests call and keeps the guess when the second attempt shows it the compiler errors (all-your-base: it declares `convert(string, int, int)`, the tests call `convert(int, vector<unsigned int>, int)`). That puts it level with Mistral-Small-3.2-24B in the table above (4.0 %) and below Nemotron 3 Nano (10.7 %). The 8B sibling was not run. The model was deleted from the GPU host.

### Qwen3.8-27B as FP8 on a 262k context: 78.2 % and 74.2 % in two runs (2026-11-06, follow-ups 2026-11-15, corrected 2026-11-25)

Hetzner's free Experiments inference serves both models as FP8 with a 262 144 token context, so the run needs no local card. Same exercises and aider settings as the runs above (`diff`, 2 tries, thinking at the model default); streaming on, 4 threads. The server, its engine and its defaults are not ours.

| Run | pass1 | pass2 | tasks with malformed replies | tasks that hit the context limit |
|---|---:|---:|---:|---:|
| **Qwen3.8-27B, FP8, 262k** | 29.8 | **78.2** | 4 | 3 |
| Qwen3.8-27B, Q4_K_M, 32k slot | 25.8 | 68.9 | 2 | 20 |
| Qwen3.8-27B, Q4_K_M, 32k slot, master build | 28.0 | 66.7 | 4 | 29 |
| Qwen3.6-35B-A3B, FP8, 262k | 32.0 | 68.9 | 1 | 10 |
| Qwen3.6-35B-A3B, Q4_K_M, 32k slot | 28.9 | 62.7 | 3 | 26 |

**The Qwen3.8-27B gap is larger than the spread between runs.** Paired on the same 225 tasks, the two local runs differ by 21 and 16 tasks (exact McNemar p = 0.51). The hosted run against them: 30 to 9 (p = 0.001) and 33 to 7 (p < 0.0001). For Qwen3.6-35B-A3B the difference is 30 to 16 (p = 0.054), which does not show a gain.

**The local context limit does not account for all of it.** On the tasks that did not hit the limit locally, the hosted run still leads: 166 to 150 tasks (24 to 8, p = 0.007) against the first local run, 158 to 147 (17 to 6, p = 0.035) against the second. A task can still benefit from more room without ever hitting the limit, so this does not rule the context out.

**Quantisation, context and server change together here, so this run does not say which one matters.** Earlier local data speaks against quantisation alone: Qwen3.6-27B reached 72.9 % as Q8 and 74.2 % as Q4. The hosted run also spends more per task, 31 861 tokens against 20 714 and 21 853. A local run of the Q4 file with one 131k slot, on the same total context and memory as four 32k slots, isolates the context.

#### Follow-up: one 131k slot locally, and the hosted runs a second time

Two runs were added to separate the causes. The Q4_K_M file ran locally with one slot of 131 072 tokens instead of four of 32 768, so the card holds the same amount of KV cache. Both hosted models also ran a second time at the same settings (under a second model alias of the server).

| Run | pass1 | pass2 | tasks with malformed replies | tasks that hit the context limit | tokens per task |
|---|---:|---:|---:|---:|---:|
| Qwen3.8-27B, FP8, 262k, first run | 29.8 | **78.2** | 4 | 3 | 31 862 |
| Qwen3.8-27B, FP8, 262k, second run | 32.0 | 74.2 | 0 | 2 | — |
| **Qwen3.8-27B, Q4_K_M, one 131k slot** | 31.1 | **71.6** | 5 | **0** | 32 898 |
| Qwen3.8-27B, Q4_K_M, 32k slot | 25.8 | 68.9 | 2 | 20 | 20 714 |
| Qwen3.6-35B-A3B, FP8, 262k, second run | 30.2 | 64.9 | 3 | — | — |

**The 131k slot removes the context limit; it trails the first hosted run.** Paired on the same 225 tasks it gains 27 to 21 and 30 to 19 against the two 32k runs (p = 0.47 and 0.15), so the gain is within the spread between runs. Against the hosted FP8 run it still loses, 16 to 31 (p = 0.040).

**The gain sits where it is expected.** 40 tasks hit the 32k limit in at least one local run. Of those, the 131k run solves 18, the 32k runs 12 and 9, the hosted run 23. On the other 185 tasks the 131k run solves 143, exactly as many as the first 32k run (141 for the second), against 153 for the hosted run. The token spend per task now matches the hosted run, so the extra tokens there came from the context, too.

**How much of the gap is context depends on which hosted run is the reference, so this series does not settle it.** Against the first hosted run (176 tasks) the 131k slot trails 16 to 31 (p = 0.040); against the second (167) it trails 21 to 27 (p = 0.47), no difference. The 32k runs trail the second hosted run 14 to 26 (p = 0.081) and 12 to 29 (p = 0.012). What remains between weights (Q4_K_M against FP8), server and context needs repeated runs per side or a local Q8 run.

**The hosted models' second runs show the spread, not an effect of thinking.** Qwen3.8-27B: 176 and 167 tasks (19 to 10, p = 0.14). Qwen3.6-35B-A3B: 155 and 146 (30 to 21, p = 0.26). The spread of nine tasks is the size to keep in mind when reading the 78.2 % above: against the second run, 74.2 %, the gap to the local runs is smaller.

---

### Qwen4-35B, Qwen3-Coder-Next and two Gemma-4 runs: none beats the dense 27B (2026-12-20, completed 2026-12-22)

Same exercises and aider settings as the runs above (`diff`, 2 tries, four slots of 32k, Q4_K_M, local card). Thinking is at the model default; Qwen3-Coder-Next has no thinking mode.

| Run | pass1 | pass2 | tasks with malformed replies | tasks that hit the context limit | median per task | completion tokens per task |
|---|---:|---:|---:|---:|---:|---:|
| Qwen3.8-27B *(reference)* | 25.8 | **68.9** | 2 | 20 | 740 s | 11 557 |
| **Qwen3-Coder-Next**, experts partly in host memory | **33.8** | **65.8** | 12 | 6 | 997 s | 3 615 |
| Qwen3.6-35B-A3B *(reference)* | 28.9 | 62.7 | 3 | 26 | 227 s | 11 294 |
| **Qwen4-35B-A3B** | 16.0 | **59.1** | 2 | 23 | 174 s | 9 106 |
| Gemma-4-12B | 2.7 | 4.0 | 0 | **221** | 1475 s | 860 |

**Qwen4-35B is not an upgrade.** 133 of 225 tasks. Against Qwen3.6-35B-A3B, its predecessor in size and shape, it is level: 36 to 44 on the same tasks (exact McNemar p = 0.43). Against Qwen3.8-27B it is behind, 18 to 40 (p = 0.005) and 22 to 39 (p = 0.040) for the two 32k runs. The first attempt is notably weak, 36 tasks against 65 for Qwen3.6-35B-A3B; the second one, with the test output in hand, recovers most of it. What it has is speed: the whole model fits the card and 223 of the 225 tasks took one night.

**The 32k slot costs Qwen4-35B something.** 23 tasks hit the limit and only 1 of them was solved; on the other 202 it solves 132, where Qwen3.6-35B-A3B solves 126. The subset is picked by Qwen4's own behaviour, so this is a hint that more room per slot would help, not a score.

**Qwen3-Coder-Next shows no difference to the 27B, without thinking.** 148 tasks against 155 and 150 for the two 32k runs of Qwen3.8-27B (29 to 36, p = 0.46; 33 to 35, p = 0.90), with under a third of the tokens. Against the models measured with thinking really off it is far ahead: 51 to 16 over Qwen3.8-27B and 58 to 22 over Flash-Next on Strata (p < 0.001 both). The catch is the 48 GB file: part of the experts sits in host memory, so a task still takes 997 s at the median. This run finished in October and had not been written up.

**Gemma-4-12B's 4.0 % says little about its coding.** 221 of 225 tasks ran the 32k slot full, all 9 solved ones included. The July attempt, with more room per slot, failed on time instead, with single answers of up to 26 085 tokens. What is measured is that the model is unusable in this setup at its default settings.

**Gemma-4-26B-A4B with thinking off is a format result, not a coding score (2026-12-22).** Full 225 tasks, 32k slot: pass@1 11.1 %, pass@2 30.2 %, but in **107 of 225 tasks** aider could not apply at least one of its replies (159 malformed replies), the same share as the two Nemotron models above. Among the 118 tasks without a format error it solved 38. Median 120 s per task. Recorded in [`data/coding_polyglot_format_failures.tsv`](../data/coding_polyglot_format_failures.tsv); the kind of error was not broken down. With thinking at its default, the July attempt solved 6 of 9 tasks without a format error, at 11.6 min per task.

### Thinking really off: Qwen3.8-27B loses 19 points, Flash-Next on Strata lands at the same score (2026-11-26)

With the settings file passed to the harness, the requests carry `enable_thinking: false`. Same exercises and aider settings as above (`diff`, 2 tries, 32k per slot), full 225 tasks each.

| Run | pass1 | pass2 | tasks with malformed replies | tasks that hit the context limit | median per task | completion tokens per task |
|---|---:|---:|---:|---:|---:|---:|
| Qwen3.8-27B, Q4_K_M, 4 × 32k, llama.cpp, **thinking off** | 16.4 | **50.2** | 18 | 1 | 142 s | 3 147 |
| Qwen3.8-27B, Q4_K_M, 4 × 32k, llama.cpp, thinking at the default (on) | 25.8 | 68.9 | 2 | 20 | 740 s | 11 557 |
| Qwen3.8-Flash-Next, Strata GSQ-RCO Q2_0, 3 × 32k, **thinking off** | 21.8 | **49.8** | 16 | 16 | 96 s | 2 480 |

**Thinking is worth about 19 points to Qwen3.8-27B here.** Paired on the same 225 tasks, the thinking-off run loses 15 to 57 against the first thinking run (p < 0.0001), 15 to 52 against the second and 13 to 61 against the 131k slot. It is also five times faster per task and writes a quarter of the tokens.

**Flash-Next on Strata without thinking scores the same as the 27B without thinking:** 112 against 113 tasks, 36 to 37 (p = 1). An earlier Strata run with thinking at its default (150 of 225 tasks, stopped) solved 76; on the same 150 tasks this run solves 75 (26 to 27). Thinking did not help on Strata because at 32k per slot it rarely finished: 93 of its replies ran out of room while still thinking and returned no answer.

**The llama.cpp Q2 run of Flash-Next is not a comparison partner yet.** It reasons at the default, uses a different 2-bit file (UD-Q2_K_XL instead of Strata's GSQ-RCO Q2_0) and stopped at 89 tasks; on those it solves 79 against 51 here (29 to 1). Engine, file and thinking all differ, so the gap is not attributed to any of them.

## Part 2 — SWE-bench

Real issues from real repositories. Run in two modes:

- **oracle** — the model is told which file contains the bug.
- **repomap** — the model gets a repository map and has to find it itself.

`repomap` is the realistic one. Both were measured because the difference between
them turned out to be the actual result.

### repomap, all repositories

| Model | pytest | pylint | astropy | requests | xarray | **Total** | Empty patches |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Qwen3.6-27B** | 10/19 | 1/10 | 8/22 | 2/8 | 10/22 | **31/81 = 38.3 %** | 16/81 = 19.8 % |
| Qwen3-Coder-30B-A3B | 2/19 | 0/10 | 4/22 | 3/8 | 2/22 | **11/81 = 13.6 %** | **40/81 = 49.4 %** |
| ornith-35b | 8/19 | 1/10 | — | — | — | 9/29 | 14/29 |
| Qwen3.6-35B-A3B | 7/19 | 1/10 | — | — | — | 8/29 | 11/29 |
| [Nanbeige4.2-3B](#a-4b-model-that-fails-on-format-not-on-diagnosis) | 4/19 | 0/10 | — | — | — | 4/29 | 16/29 |

### The finding

**Qwen3-Coder produced no patch at all in 49.4 % of its runs.** Half of its
failures were not wrong answers — they were non-answers.

The oracle mode explains why:

| Model | pytest oracle | pytest repomap |
|---|---:|---:|
| Qwen3-Coder-30B-A3B | **7/19** | **2/19** |
| Qwen3.6-27B | 9/19 | 10/19 |

**Tell Qwen3-Coder which file to edit and it triples its score. Qwen3.6-27B does
not care either way.**

So the gap is not code quality. It is the ability to navigate a repository it has
not been handed on a plate — to read a repo map, form a hypothesis about where the
bug lives, and go there. On the polyglot benchmark, where every task is a single
known file, that skill is never tested, and the two models look level.

This is the single most useful thing this series produced: **a benchmark that hands
the model its context measures a different capability than an agent working in a
real repository, and the ranking between the two is not stable.**

### What that means for the production choice

The original decision — Qwen3-Coder for its 9.2× speed advantage at equal quality —
was correct **for the benchmark it was based on**. Under the harder harness the
quality is not equal, and the choice is a genuine trade-off between a model that is
fast and one that finds its own way around a codebase.

### One caveat on these numbers

Per-repository differences of two or three instances sit **inside the noise band**
(see [METHODOLOGY.md](../METHODOLOGY.md#how-much-is-noise)). Only the totals carry
weight, and only where the gap is large. The 31 vs 11 is large. The 9 vs 8 between
ornith-35b and Qwen3.6-35B-A3B is not a result.

### ⚠️ One pylint instance is broken for every model

**`pylint-4551` produced an empty patch in all six runs ever made here** — every
model, every cache type, no exception. It is not a model failure: aider crashes
during the repository scan on a scipy/numpy incompatibility, first as
`ModuleNotFoundError: No module named 'numpy.char'`, and after the scipy upgrade
built to fix exactly that, as `No module named 'numpy.strings'`. The fix moved the
error rather than removing it.

**So pylint has 9 winnable instances, not 10**, and every published pylint figure in
this repository carries one guaranteed non-answer. The scores are low enough that
this does not reorder anything — the field spans 0 to 1 — but the `empty` column is
inflated by exactly one for all of them.

**The gold-patch calibration cannot catch this, by construction.** It applies a known
patch and runs the tests; it never starts an agent. The instance is broken precisely
where the gold patch does not look. `pylint 10/10` in the
[calibration table](../METHODOLOGY.md#prove-the-harness-can-succeed-before-blaming-the-model)
is true and misleading at the same time.

### A 4B model that fails on format, not on diagnosis

> [System A](../systems/system-a.md) v1.4, llama.cpp b10273. Vendor table:
> **SWE-bench Verified 63.6**, above Qwen3.5-9B and Gemma-4-12B. Measured here on
> `repomap`, q8_0: **4 of 19 on pytest**, against 10 of 19 for Qwen3.6-27B, and
> **0 of 10 on pylint**.

pylint decides nothing — the whole field scores 0 or 1 there. pytest is where the gap
is, and it is worth taking apart rather than reporting, because **the non-answers do
not all belong to the model.** Every empty patch in both runs was traced to a cause:

| Cause | pytest | pylint | Attributable to |
|---|---:|---:|---|
| **Edit format not followed** — the filename is missing from the line before the fence | 4 | 1 | model |
| model **asked for a file** instead of editing one | 1 | 3 | model |
| aider began scraping GitHub URLs the model had emitted | 1 | 1 | model, via harness behaviour |
| aider input-token limit | 2 | 1 | harness |
| `numpy.char` / `numpy.strings` import error during the repository scan | 1 | 1 | harness |
| **Total empty** | **9/19** | **7/10** | |

**Eleven of the sixteen are the model's, five are not.** Per instance in
[`data/coding_swebench_empty_causes.tsv`](../data/coding_swebench_empty_causes.tsv).

**The four format failures are the interesting ones.** In `pytest-5631` the model
diagnosed the bug correctly — `p.new in sentinels` returns an array rather than a
boolean for array-like objects, so it must become an identity check — wrote the
correct replacement, and lost the patch because the filename was not on its own line
before the code fence. The fix existed and the scaffold could not read it.

**So this measures the model in *our* aider scaffold, not its coding ability.** A
vendor number produced with a scaffold tuned to the model and this number can both be
true. What our harness shows is that a model has to be *fluent in the edit format* to
score in it at all — which is the same lesson as
[the harness variable](#three-findings-that-outlive-the-model-list), from the other
side.

One more observation, not a measurement: in `pytest-7982` the visible reasoning ran
into the answer body ("Let me check… Actually, wait - I need to be careful"). With
`--jinja` the think block does not appear to be separated cleanly. **Whether that
costs patches was not tested.**

---

---

## Part 3 — a real multi-file project

14 models, one 299-line specification, free choice of technology with a justification
requirement. Built with aider in `diff` format, `--auto-test`, in a container. This
was the attempt to measure what polyglot cannot: a whole project rather than
single-file puzzles.

### ⚠️ Read the caveat before the table

**Two setup errors invalidated the iteration phase:**

1. **`python` did not exist in the container** — only `python3`. Every Makefile
   calling `python` died with error 127, regardless of the code's quality.
2. **The reflection limit did not apply.** `max_reflections = 3` is a hard class
   attribute in aider; the environment variable set to raise it does nothing. Models
   got three attempts instead of the intended fifteen.

Both fixed and verified — **after** the series.

**What survives:** the six models that delivered nothing failed *before* the first
test run. That failure is real and not the setup's fault.
**What is compromised:** the achievable quality of the eight that did deliver.
**None of them got their tests green**, and with a broken test command that number
means nothing.

### Results

| Model | Commits | Files | Lines | Longest file | Entry point | Runtime | Status |
|---|---:|---:|---:|---:|---:|---:|---|
| Qwen3-Coder-30B-A3B | 3 | 17 | 1272 | **375** ❌ | 32 | 9m | delivered |
| Qwen3.6-27B | 3 | 21 | 662 | **147** ✅ | 33 | 36m | delivered |
| OlympicCoder-32B | 1 | 5 | 190 | 99 | **99** ❌ | 99m | delivered |
| DeepCoder-14B | 3 | 5 | 120 | 34 | 20 | 3m | delivered |
| Mistral-Small-3.2-24B | 3 | 2 | 105 | 83 | – | 11m | delivered |
| Gemma-4-12B | 2 | 6 | 77 | 25 | – | 13m | delivered |
| Qwen3.6-35B-A3B | 3 | 3 | 63 | 42 | 42 | 7m | delivered |
| DeepSeek-Coder-V2-Lite | 1 | 3 | **0** | 0 | 0 | 9m | **empty files** |
| Codestral-22B | 0 | – | – | – | – | 22m | **nothing** |
| Devstral-Small-2507 | 0 | – | – | – | – | 3m | **nothing** |
| Gemma-4-26B-A4B | 0 | – | – | – | – | 49m | **nothing** |
| Qwen2.5-Coder-14B | 0 | – | – | – | – | 1m | **nothing** |
| Qwen2.5-Coder-32B | 0 | – | – | – | – | 107m | **aborted** |
| Yi-Coder-9B | 0 | – | – | – | – | 32m | **nothing** |

**Six of fourteen produced nothing at all.** That is the finding that survives the
broken setup, and it is a large number for models that all score somewhere on
polyglot.

### Modularity: the prolific writer does not win

The specification required an entry point under 50 lines without business logic, and
no file over 300 lines (hard limit), target 150.

- **Qwen3.6-27B meets it**: longest file 147 lines, 21 files, entry point 33 lines.
  Price: 36 minutes instead of 9.
- **Qwen3-Coder-30B-A3B breaks the hard limit** with a 375-line handler — while
  producing by far the most code (1272 lines) four times faster.
- **OlympicCoder-32B put the entire business logic in a 99-line entry point.** The
  separation was not understood.

**This measurement needs repeating** with the container fixed. As it stands it
supports one claim — that six models delivered nothing — and nothing about the
quality of the rest.

---

## Operating parameters

Measured separately across 10 configurations for the production slot:

```
--ctx-size 131072 --cache-type-k q8_0 --cache-type-v q8_0 --parallel 1 \
--batch-size 512 --ubatch-size 512 -ngl 99 -fa auto --jinja
```

- **Context ceiling: 65 536 with f16, 131 072 with q8_0.** At 131k/q8_0 there are
  284 MiB of VRAM left, with 307 tok/s prefill and 44 tok/s decode.
- **`--parallel 1` is mandatory** — `--ctx-size` is the sum across all slots.

**Tool-call format holds up.**

| Sampling | Well-formed |
|---|---|
| temp 0.2 | **100.0 %** (80/80) |
| temp 0.7 / top_p 0.8 / top_k 20 (the model's own chat recommendation) | 98.8 % (79/80) |

The single failure was a **text fallback** — `tool_calls` came back `None` with the
call sitting in `content` as text. That is the same failure mode seen constantly on an
older coder model; here it occurred **once in 160 attempts, and never at temp 0.2**.

A control scenario — a pure knowledge question with tools registered — returned
**40/40** text answers with no tool call, so the model does not reach for a tool
reflexively.

**Run tool calls at temp 0.2.** It costs nothing and removes the fallback entirely.

## Scripts

- [`scripts/coding/swebench_run.sh`](../scripts/coding/swebench_run.sh) — one
  repository × model × mode × cache type
- [`scripts/coding/night_chain.sh`](../scripts/coding/night_chain.sh) — chains runs
  unattended with a deadline and a disk guard

## Qwen3.8-27B: finished 2026-09-16 — as good as Qwen3.6-27B, not better, and not twelve times slower

| | Result |
|---|---|
| SWE-bench `repomap`, pytest | **6 / 19** |
| SWE-bench `repomap`, pylint | **3 / 10** (one instance unwinnable for every model) |
| aider-polyglot, thinking at the model default, 32k slot | **pass@1 25.8 %, pass@2 68.9 %** (225 / 225); malformed 2; median 12.3 min per task |
| the same, only the 182 tasks without an API timeout | pass@1 28.6 %, **pass@2 74.2 %** |

**Against the dense sibling at the same slot:** Qwen3.6-27B-slot32k scored 38.2 / 74.2. Qwen3.8-27B lands at the same pass@2 on the clean subset and clearly below on pass@1 — the first attempt is worse, the second catches up. **No upgrade for the coding slot**, and the second-best pass@2 in the table behind Qwen3.6-27B's two runs (74.2, 72.9). Data row in [`data/coding_polyglot.tsv`](../data/coding_polyglot.tsv); an earlier partial run (61 of 225, same settings) stays marked partial.

**What the run actually cost, measured over all 225:** median 12.3 min per task, 9 min on the tasks without timeouts. The earlier "18.5 min against 1.5 for a 35B MoE" compared a 32k-slot run with the MoE's 8k-slot run — the wrong pair. At the same 32k slot the MoE (`qwen3.6-35b-a3b-slot32k`) took 5.2 min per task: the dense 27B costs **2.4×, not 12×**, and Qwen3.6-27B at the same slot cost 13.3 min — a dense 27B on this card at 32k simply costs that, 3.6 or 3.8. Where the time goes is the answer, not the prompt: **11 600 completion tokens per task on average** against 9 200 prompt tokens. The model reasons at its default, so those tokens include thinking, and 11 600 tokens at 34 t/s is 340 s of generation before four slots share the card.

**The run had to be split across evenings, and the splitting itself contaminated it.** The first 159 tasks ran in nightly windows with aider's default 600 s API timeout and a retry backoff doubling to 4096 s; 43 of them carry at least one timeout, and 23 of those failed. Whether they failed on the model or on the clock cannot be told apart afterwards, which is why both numbers stand above. From 15.09. the timeout is 1800 s; the last 59 tasks then ran in one night at 6.4 min each without a single timeout. Second lesson: aider's `--num-tests 30` picks 30 from the *whole* list and skips the finished ones inside that pick — the reason every window before that finished 4 to 17 tasks was the selection, not the speed.

**Stage 1 — the same run on a build with the GDN fix (2026-09-21):** upstream merged a correction to the gated-delta-net normalisation on 06.09. (#28068, unsloth: `x / max(sqrt(sum x²), eps)` → `x · rsqrt(sum x² + eps)`), which touches every Qwen3.5/3.6/3.8 model. The full 225 were run again on a pinned master snapshot from 17.09. (`972d2313b`), everything else identical, no timeouts, median 11.3 min per task: **pass@1 28.0 %, pass@2 66.7 %** against 25.8 / 68.9 on v0.2.0. Within noise both ways, per language ±2 tasks. **The build is not the reason** Qwen3.8-27B trails Qwen3.6-27B here. It writes even more on master: 13 200 completion tokens per task against 11 600.

**Stage 0 — what Q4_K_M costs this model (2026-09-20):** KL divergence against BF16 on 45 000 tokens of private, never-published Rust and Python (BF16 perplexity 3.10, so genuinely unseen), same pinned build. Q8_0 0.0013 mean KLD and 98.5 % same top token; UD-Q6_K 0.0022 / 98.1 %; **Q4_K_M 0.0092 / 96.4 %** — Q4 changes the most likely token on every 28th token, Q6 on every 54th. On a memorised text (llama.cpp's own source, perplexity 1.32) the same Q4 file showed 98.7 %; the number that matters is the unseen one. Data: [`data/kld_qwen38_27b.tsv`](../data/kld_qwen38_27b.tsv). Whether 3.6 % altered tokens account for the gap is the open stage-2 question — a polyglot run on Q6_K, which needs two slots instead of four to fit beside the 32k context.

**The thinking switch works at the server but was not in the polyglot requests:** `enable_thinking: false` returns 3 completion tokens and an empty reasoning field where `true` returns 50 and 120 characters. The two partial runs were within 3 % of each other in time per task because both used the model default.

| | Prefill | Generation |
|---|---:|---:|
| Qwen3.8-27B, dense | 821.7 t/s | 39.1 t/s |
| Qwen3.6-35B-A3B, MoE | 2 631.3 t/s | 138.5 t/s |
| Ratio | **3.2×** | **3.5×** |

⚠️ **For interactive and agentic use, where a person or a loop waits on each turn, 12 minutes a task is the wrong class.** Batch use — a task list in the evening, results in the morning — is now measured rather than untested: 59 tasks in 6 h 20 min, unattended, on the card that serves everything else by day.
