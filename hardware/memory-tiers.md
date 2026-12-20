# Memory tiers: what a gigabyte costs when it is not on the card

**Measured 10.09.2026 — and both predictions were wrong.** The design below is left as written; the results follow it, so the wrongness stays visible.

## The wrong sort

This repository sorts models by size. The [size ceiling](../README.md#size-ceiling) says ~24 GB, and every model above it was set aside — including several whose *active* parameter count is a tenth of their total:

| Model | total / active | set aside because |
|---|---|---|
| MiniMax-M2.7 | 229B / **10B** | 229B |
| Inkling Small | 276B / **12B** | 276B |
| Motif 3 | 314B / **13.2B** | 314B |
| GLM-5.3-Flash | 320B / **18B** | 320B |
| Hy3 | 295B / **21B** | 295B |
| Qwen3.8-Flash-Next | 125B + 51B n-gram / **6B** | 119.6 GB — a figure that was itself wrong |

For a dense model the total size is the right sort: every parameter is read for every token. For a sparse one it is the wrong column, and this repository has been using it anyway.

The question that replaces it: **which part has to be fast, and which part only has to be present?**

## The dial

llama.cpp makes the split explicit, and for Qwen3.8-Flash-Next the flags are documented rather than improvised:

```
--override-tensor "per_layer_token_embd=CPU,ple_ngram_embd=CPU"
--n-cpu-moe N
```

The first places named tensor classes in host memory. The second moves the expert weights of the first N layers there — a dial from 0 to 48 on this model.

That dial is what makes this measurable at all. Until now the machine offered one question, *does it fit*, with two answers. A dial offers a curve, and every worthwhile result in this repository came from a curve rather than a yes.

## The questions, in the order they should be asked

**0. What is the slow tier actually worth?** Every prediction below divides by this number and it has never been measured here. The host is an i9-9900K, so DDR4 in two channels — 41.6 GB/s on the data sheet at DDR4-2666, and data sheets are not measurements. `dmidecode` returns nothing on this machine, so even the configured clock is unknown. **Measure it before predicting anything from it**, the same way the card's bandwidth was established rather than assumed.

**1. Does it load at all.** The published figure is 45.8 GB that must stay in fast memory. This machine has 24 GB on one card, 8 GB on the second and 15 GB of host memory. If this fails, questions 2 to 6 are void.

⏳ **Pending: host memory goes from 16 GB to 32 GB** (DDR4-3000 CL16, two modules replacing what is there rather than joining it — four populated slots on this platform typically cannot hold the rated clock). That moves fast memory from 39 GB to 56 GB and turns question 1 from a coin toss into a formality. It also raises the slow tier from 42.7 to 48.0 GB/s on paper — **only if XMP is enabled**, since the CPU's own specification stops at 2666 and the modules will quietly run there otherwise. Both numbers are still data sheets: question 0 stands.

**2. What does a gigabyte in slow memory cost?** Sweep `--n-cpu-moe` and record generation rate against the share of weights below the card. The answer is a number this repository does not have and could not previously obtain, and it is not specific to one model: it prices every future decision of the form *"it almost fits"*.

**3. Is the n-gram table really free to demote?** One variable: `ple_ngram_embd` on the card against in host memory, everything else identical. It is a deterministic lookup consulted once per token, so the claim is that it costs nothing. Claims of that shape are exactly what this repository exists to check.

**4. Does the bandwidth law survive a mixed tier?** [Generation scales almost exactly with memory bandwidth](../foreign/geerlingguy-ai-benchmarks.md#generation-scales-with-memory-bandwidth-almost-exactly) — measured so far only by comparing whole cards. A tier split runs one process across 960 GB/s and DDR4 in two channels — 41.6 GB/s on paper, unmeasured in practice, and realistically closer to 30 than to 40.

**Prediction: the rate follows the weighted mean of the two bandwidths, weighted by how much of the per-token read comes from each.** With DDR4 rather than DDR5 the ratio is roughly 1:27, not 1:12 — so the penalty for demoting a layer is steep, and the curve from question 2 should fall fast and early rather than gently. If it does, the law is stronger than the evidence so far justified. If it does not, this is where its boundary is, and that is the more interesting outcome.

**5. Prefill against generation.** Prefill is compute-bound, generation bandwidth-bound. **Prediction: the split costs generation several times what it costs prefill.** If both degrade equally the mechanism is not what we think it is, whatever the correlation in question 4 says.

**6. A third tier.** The model store now sits on an NVMe drive rather than the older disk. The n-gram table in host memory against `mmap` from NVMe is a third step on the same ladder — ~7 GB/s against DDR4 against 960.

## What this changes if it works

Not one model. **The sort.** Every entry on the [open list](../README.md#open) that was dismissed by total size gets re-read by active share, and the curve from question 2 predicts which of them are reachable before anybody downloads 200 GB to find out.

## What would make it a failure worth publishing

If question 1 fails, the honest result is a ceiling stated in the right units: not "24 GB" but "45.8 GB of fast memory is more than 24 + 8 + 15 provides". That is a better sentence than the one in the README today, and it costs one download to earn.


---

## Results, 10.09.2026

Three MoE models already on the machine, `--n-cpu-moe` from 0 to 48, pinned build b10273, `-p 512 -n 128 -r 2`, card pinned. Full table in [`data/testbench/tierkurve.tsv`](../data/testbench/tierkurve.tsv).

| `qwen3-30b-a3b` | layers on CPU | prefill t/s | generation t/s |
|---|---:|---:|---:|
| all on the card | 0 | 2 246 | **191.8** |
| | **4 of 48** | 858 | **94.5** |
| | 8 | 544 | 60.6 |
| | 16 | 268 | 42.5 |
| all on CPU | 48 | 104 | 19.7 |

**Four of 48 layers in host memory, and generation halves.** `gpt-oss-20b` and `qwen3.6-35b-a3b` trace the same curve. The control point holds: `gpt-oss-20b` has 24 layers and the curve goes flat from `--n-cpu-moe 24` on, because everything is already on the CPU.

### Prediction 4 was wrong: the cost adds, it does not average

The plan predicted the rate would follow the bandwidth-weighted mean of the two tiers. Moving 8 % of the weights from 960 GB/s to ~51 GB/s should then have left ~92 % of the rate. **Measured: 49 %.**

The reason is order, not bandwidth. Every token passes through every layer *in sequence*. A layer in host memory costs about **ten times** a layer on the card — 1.06 ms against 0.11 ms on this model — and those costs add up along the chain. A serial model of the same numbers predicts 111 t/s at four layers against 94.5 measured; close, and far closer than 92 %. The bandwidth law is still true per layer. It is not what a token experiences.

### Prediction 5 was wrong, and in the other direction

The plan predicted the split would cost generation several times what it costs prefill, because generation is bandwidth-bound and prefill is not. **Prefill lost more:** 21× against 10× at full offload.

Prefill is compute-bound, and the CPU is not merely slower at reading than the card — it is far slower at computing. A tier that is 19× slower on paper by bandwidth is 10× slower where bandwidth rules and 21× slower where compute does.

### What it settles

**More host memory lets a model load. It does not let it run.** Every layer that does not fit on the card costs an order of magnitude, and that cost sits in the chain of every token. The reframing that started this page — sort models by what has to be fast, not by total size — survives; the conclusion drawn from it, that the slow part can be slow, does not. **The active path is the whole chain**, and one slow link slows everything behind it.

The purchase question this was meant to inform is therefore answered before any purchase: host memory at 51 GB/s is not a tier a model can live in. It is where a model goes to be loadable, at ten times the cost. A platform with four or eight memory channels would move that to roughly three times — better, and still not a place to run from.

The second card is a different matter. It is measured in [multi-gpu.md](multi-gpu.md), and it is the only overflow on this machine that costs less than an order of magnitude.

### Does a newer build move the curve? (15.09.2026, one run, to be repeated)

Upstream merged a Vulkan change on 10.09. (#28618, jeffbolznv: when the card is idle, inputs from the CPU are written directly instead of copied by the GPU and waited for) that targets exactly the CPU→GPU crossings a host-resident layer creates. Three points of the `qwen3.6-35b-a3b` curve were measured again on the build the original curve used (b10273) and on master `7cf1c54a9` (14.09.), back to back in one session. Data: [`data/memory_tiers_builds.tsv`](../data/memory_tiers_builds.tsv).

| layers on CPU | b10273 prefill / generation | master prefill / generation | generation Δ |
|---:|---:|---:|---:|
| 0 | 1 951 / 131.9 | 2 068 / 132.7 | +1 % |
| 16 | 47.9 / 39.3 | 48.2 / 38.8 | −1 % |
| 32 | 27.3 / 20.4 | 36.8 / 28.4 | **+39 %** |

The 32-layer point moved by more than a third while the 16-layer point did not move at all. That shape does not fit a per-crossing saving of ~50 µs — it would show at 16 as well — so either something else in the CPU path changed between the builds, or the point is noise (CPU-bound runs on a serving host vary with what else the CPU is doing; `-r 2`, single night). **Measured once; not a result until the second night agrees.** Either way the order of magnitude stands: 28 t/s at 32 layers is still a fifth of the card.

**The second and third night did not agree — with the first build, not with master.** Repeated on 15./16.09. and 16./17.09. ([`data/memory_tiers_builds_repeat.tsv`](../data/memory_tiers_builds_repeat.tsv)), generation t/s:

| layers on CPU | b10273, night 1 | b10273, night 2 | master, nights 1 / 2 / 3 |
|---:|---:|---:|---:|
| 0 | 131.9 | 130.9 | 132.7 / 132.9 / 132.5 |
| 16 | 39.3 | **21.8** | 38.8 / 38.9 / 36.5 |
| 32 | 20.4 | 24.1 | 28.4 / 27.6 / 27.7 |

Master's three nights sit within 6 % of each other; the older build's two nights differ by 45 % at 16 layers. So the "+39 % at 32 layers" of the first night was not a build effect but the older build having a bad night — and **on this host the CPU-tier points are not reproducible to better than ±40 % between nights.** The likely reason is the machine itself: 15 GB of RAM, a 20 GB model of which 7–14 GB has to live in host memory when 16–32 expert layers are offloaded, and a page cache that is fought over by whatever else the host did that evening. A build comparison at the CPU tier cannot be made until the host has enough RAM to hold the offloaded part without contention — which is the [RAM question](../systems/system-a.md) again, from a different side. What the three master nights do say: at 32 layers master is consistently 27–28 t/s where b10273 was 20–24 — probably real, not provable here.

## With 64 GB of host memory (2026-09-27)

System A [v1.8](../systems/system-a.md#history): the same card, host memory raised from 16 to 64 GB DDR4-3200. Two models that never fit anywhere before are now in the nightly version watch, measured with `-ncmoe 99` — every expert in host memory, attention and shared weights on the card. Data: [`data/testbench/versionswacht.tsv`](../data/testbench/versionswacht.tsv).

| Model | File | Build | Prefill pp512 | **Generation tg128** |
|---|---:|---|---:|---:|
| Qwen3.8-Flash-Next UD-IQ1_S | 72.5 GB | master `95887577a` / `680a03628` | 14.7 / 14.5 | **12.9 / 13.0** |
| Qwen3-Coder-Next Q4_K_M | 48.4 GB | v0.2.0 / b10273 / master | 64.7 / 66.2 / 65.7 | **18.7 / 19.1 / 18.9** |

Before the upgrade Flash-Next could only be started by streaming from NVMe: **2.3 t/s** generation, 0.5 t/s prefill. From host memory it is **5.6× faster** and lands where the bandwidth estimate put it (~13 t/s: 6B active parameters at ~1.5 bit per weight, read from 51 GB/s). Qwen3-Coder-Next had been refused by the size guard outright.

**This refines the section above rather than contradicting it.** Host memory is still an order of magnitude below the card — 12.9 t/s is batch speed, not chat speed. But the question it answers has changed: it is no longer *can this model run here*, it is *is this model worth 13 t/s*. For an overnight task list, a 177B model at that rate is a working option; for anything a person waits on, it is not.

### What it changes day to day: the model swap

The production runtime loads models on demand and evicts others. The wait a user sees on the first request after a swap is the time from starting `llama-server` to `/health` answering — measured once with the page cache dropped (the file comes from NVMe) and once straight after (the file is in RAM). Production build v0.2.0, own server on its own port, card leased. Data: [`data/model_swap_time.tsv`](../data/model_swap_time.tsv), script [`scripts/hardware/wechselzeit.sh`](../scripts/hardware/wechselzeit.sh).

| Model | File | From NVMe | From RAM | Saved |
|---|---:|---:|---:|---:|
| Qwen3.5-9B (chat) | 5.2 GB | 5.6 s | **2.3 s** | 3.3 s |
| Gemma-4-12B (vision) | 6.6 GB | 6.7 s | **3.2 s** | 3.5 s |
| Qwen3-Coder-30B-A3B (coding) | 17.2 GB | 13.0 s | **5.7 s** | 7.3 s |

**A swap from RAM takes less than half the time.** What remains is the upload to the card and initialisation. The three together are 29 GB: with 16 GB of host memory the coding model alone did not fit into the page cache and came from NVMe on every swap; with 64 GB all three stay resident side by side.

### The tier curve again, on 64 GB (2026-09-28)

Same models, same steps, same build (b10273) as the curve at the top of this page. Data: [`data/testbench/tierkurve_v18.tsv`](../data/testbench/tierkurve_v18.tsv).

| `qwen3-30b-a3b`, layers on CPU | 16 GB: prefill / generation | 64 GB: prefill / generation |
|---:|---:|---:|
| 0 | 2 246 / 191.8 | 3 115 / 194.9 |
| 4 | 858 / 94.5 | 964 / 92.1 |
| 16 | 268 / 42.5 | 349 / 41.8 |
| 32 | 142 / 27.3 | 198 / 27.1 |
| 48 | 104 / 19.7 | 141 / 19.9 |

**Generation is unchanged at every step** — within 2 % on both models. More host memory does not make an offloaded layer cheaper: the cost is the CPU doing the work in sequence, not a shortage of room. The finding above stands as it was.

**Prefill rose by about 40 % — including at 0 layers, where host memory plays no part.** The first curve predates the driver step to Mesa 26.2.2 (System A v1.7), so most of that rise belongs to the stack, not to the memory; what share is the memory cannot be separated from these two curves.

### Cores or memory? (2026-09-28)

Qwen3-Coder-Next with every expert in host memory, `llama-bench -t 1,2,4,8,16` on the 8-core / 16-thread i9-9900K. Data: [`data/testbench/cpu_threads_offload.tsv`](../data/testbench/cpu_threads_offload.tsv), script [`scripts/hardware/threads_offload.sh`](../scripts/hardware/threads_offload.sh).

| Threads | Prefill | Generation | step |
|---:|---:|---:|---:|
| 1 | 18.0 | 5.9 | |
| 2 | 34.5 | 10.9 | × 1.86 |
| 4 | 45.7 | 16.0 | × 1.46 |
| **8** | **56.0** | **17.5** | × 1.10 |
| 16 | 45.8 | 11.6 | × 0.66 |

**The offloaded experts run on all cores, but the gain flattens from four cores on: the memory, not the cores, is what the eight threads wait on.** With hyperthreads it gets worse, not better — two threads share one core and the same memory path. llama.cpp's default of one thread per physical core is the right setting. For a faster host tier this points at memory bandwidth — a higher memory clock — rather than at CPU clock.


## Three levers against the host tier (2026-10-04)

Everything above treats one number as fixed: per generated token, the active weights are read once, so the slowest tier sets the pace. Three things in or near llama.cpp claim to bend that. Each was measured on this host, under the card lease, every arm in a fresh `llama-server` process. Data: [`data/testbench/mtp_qwen38_27b.tsv`](../data/testbench/mtp_qwen38_27b.tsv), [`data/testbench/flashnext_host_levers.tsv`](../data/testbench/flashnext_host_levers.tsv); scripts [`mtp_test.py`](../scripts/hardware/mtp_test.py), [`mtp_test2.py`](../scripts/hardware/mtp_test2.py), [`flashnext_test.py`](../scripts/hardware/flashnext_test.py). The card sits on PCIe 3.0 x8 (`LnkSta` 8 GT/s, x8 — downgraded from x16), which matters for anything that moves weights to it at run time.

### Multi-token prediction: one weight read, several tokens

Qwen3.8-27B ships one MTP layer in its GGUF (`nextn_predict_layers = 1`); llama.cpp verifies the drafted tokens in one pass (`--spec-type draft-mtp --spec-draft-n-max N`). Three code prompts, 512 tokens each, thinking off.

| Qwen3.8-27B Q4_K_M | Generation | | Drafts accepted |
|---|---:|---:|---:|
| on the card, no MTP | 38.6 t/s | | |
| MTP, 1 ahead | 63.9 t/s | +65 % | 95 % |
| **MTP, 2 ahead** | **80.4 t/s** | **+108 %** | 90 % |
| MTP, 3 ahead | 89.5 t/s | +132 % | 84 % |
| 13 of 65 layers in host memory, no MTP | 7.5 t/s | | |
| 13 of 65 layers in host memory, MTP 2 ahead | 17.1 t/s | × 2.3 | 91 % |
| production build v0.2.0, MTP 2 ahead | 79.6 t/s (from 37.6) | +112 % | 89 % |
| sampling at temperature 0.7, MTP 2 ahead | 74.7 t/s (from 38.0) | +97 % | 80 % |
| **4 requests at once, 4 slots, aggregate** | **67 t/s (from 91)** | **−27 %** | 78 % |

**For one request at a time it doubles generation on the card** — in the production build and with ordinary sampling too. **Under parallel load it costs**: four slots already keep the card busy, and rejected drafts are pure extra work. **Prose drafts worse than code**: the one German explanatory prompt (in the parallel arm) accepted 52 % against ~90 % for code (drafts accepted are summed over all prompts of an arm), so the gain for chat is smaller than the code figures. **It does not rescue a dense model in host memory**: with a fifth of the layers there, generation still falls by 81 %, and MTP brings back a factor of 2.3 of it, not the whole. Greedy speculation is meant to be exact; 3 of 15 outputs differed from their base arm, and so did one offloaded arm *without* MTP — a different batch shape changes the arithmetic, not MTP the text.

### On-demand reading of large tensors

Since 27.08. master reads tensors above 4 GiB on demand rather than keeping them resident (`--lazy-mode`, default `auto`); the n-gram table of Qwen3.8-Flash-Next is flagged for it. Flash-Next UD-IQ1_S, every expert in host memory (`-ncmoe 99`):

| `--lazy-mode` | Load | Resident memory | Generation |
|---|---:|---:|---:|
| auto (default) | **13 s** | **34–38 GiB** | 13.5 t/s |
| off | 32 s | 50 GiB | 14.1 t/s |

**13 GiB less resident and 19 s faster to load, for about 4 % of generation** — at the edge of the spread. The loader's "lazy read enabled" line did not appear in any log, so that the difference comes from this mechanism is inferred, not shown; the difference itself is measured. The default is the right one here: the freed memory is what a larger quantisation needs.

### A GPU cache for host-resident experts

[PR #27861](https://github.com/ggml-org/llama.cpp/pull/27861) (draft, not merged, built at `bccbacdb8`) keeps recently used experts of host-resident layers in VRAM (`--moe-expert-cache N` slots per layer); misses are computed on the CPU, so nothing waits on the PCIe link. It acts in decode only and is bypassed by MTP. Same model and setting as above.

| Slots per layer | Generation | | VRAM |
|---:|---:|---:|---:|
| 0 | 13.3 t/s | | 4.4 GB |
| 16 | 12.9 t/s | −3 % | 5.7 GB |
| 32 | 14.0 t/s | +5 % | 6.9 GB |
| 64 | 15.8 t/s | +18 % | 9.3 GB |
| 128 | 19.5 t/s | +46 % | 14.0 GB |
| **192** | **24.7 t/s** | **+86 %** | **18.8 GB** |

**Nearly double, and the curve has not flattened when the card runs out.** The routing has no fixed hot set — the PR's own measurement found a top-32 list learned on half a workload covering ~10 % of the other half — but strong locality in time, and that is what an LRU cache uses. It changes the conclusion above for MoE: host memory at 51 GB/s is still not a tier to run from, but **the card can hold the part of it that is in use right now**. A draft PR is a measurement tool, not something to run production on.

## A dedicated engine: Strata (2026-10-10)

[Strata](https://github.com/Niko1221/Strata) (MIT, `fb58e0d`, 08.10.) is an inference engine built for one model, Qwen3.8-Flash-Next, and the source of the "94 tokens/s on a 12 GB card" claims. Its setup compiles a HIP engine for gfx1100 from source and brings its own quantisation (`GSQ-RCO Q2_0`, 62 GB); it keeps the most-used experts on the card, all of them in host memory, computes the rest on the CPU and reads the n-gram table from the SSD. Measured exactly like the llama.cpp arms above: the same three prompts, 512 tokens each, greedy, thinking off, a fresh server per arm, timings in llama.cpp's names from Strata's own `/v1/status`. Data: [`data/testbench/strata_flashnext.tsv`](../data/testbench/strata_flashnext.tsv), script [`strata_test.py`](../scripts/hardware/strata_test.py).

| Flash-Next, RX 7900 XTX + 64 GB DDR4 | Generation | Drafts accepted |
|---|---:|---:|
| llama.cpp, UD-IQ1_S, every expert in host memory | 13.5 t/s | |
| llama.cpp, UD-Q2_K_XL, 32 layers' experts in host memory | 17.1 t/s | |
| llama.cpp + GPU expert cache (PR #27861), UD-IQ1_S, 192 slots | 24.7 t/s | |
| **Strata Q2_0, no speculation** | **59.5 t/s** | |
| Strata Q2_0, prompt-lookup drafts only | 61.4 t/s | 37 % |
| **Strata Q2_0, MTP drafts (setup's default)** | **100.8 t/s** | 79 % |

**Without any speculation Strata is 3.5× llama.cpp on the same card, the same host memory and a quantisation of the same size.** The headline figures are not a trick of drafting: drafting adds a further 1.7×, about what the project states. The engine, not the hardware, was what held this model back here — which revises the conclusion of the section on a GPU expert cache: on host memory at 51 GB/s a 125B MoE runs at reading speed, not batch speed, if the engine is built for it.

**What the comparison does and does not hold equal.** Card, host memory, prompts, settings and quantisation size are the same; the files are not (Strata's `GSQ-RCO Q2_0` against Unsloth's UD quants), and Strata fills the card (24.1 GB) where the llama.cpp arm left 2–3 GB free. Prompt speeds are not compared: the three prompts are 30–50 tokens. Strata found no hipBLASLt tuning table for this ROCm version, which affects prompt processing, not generation. One run per arm.

**The answers hold up (measured 11.10.).** Speed is worth nothing if the answers are wrong, so both engines answered the same 150 Belebele questions in four languages, free generation, thinking off, the same script as every model in the [language gap](../findings/language-gap.md) — Strata with setup's configuration, MTP drafting included:

| Qwen3.8-Flash-Next | DE | EN | FR | ES | all 600 | wall time |
|---|---:|---:|---:|---:|---:|---:|
| llama.cpp, UD-Q2_K_XL | 0.9733 | 0.9667 | 0.9667 | 0.9533 | **579** | 205 min |
| Strata, Q2_0 | 0.9467 | 0.9600 | 0.9600 | 0.9400 | **571** | 29 min |

Strata is lower in every language, by 1 to 4 questions of 150 — 8 of 600 in all. At this sample size that is inside the noise (two-proportion z ≈ 1.2); the run kept no per-question answers, so no paired test. What it supports: Strata's speed is not bought with a visible loss of quality. What it does not: that the two are equal — and a difference, if there is one, cannot be pinned on the engine, because the quantisation files differ too. Strata answered shorter (156 tokens per answer against 285) and finished the set 7× faster in wall time, 4.7× per token. Data in [`data/chat_belebele_multilingual.tsv`](../data/chat_belebele_multilingual.tsv).

## Mistral 5 Nano: a 95B MoE at 26 t/s, held back by prompt reading (2026-12-20)

Preview of 16.12., 95.2B parameters with 6.7B active, ggml-org's MXFP4 GGUF (53.4 GB), llama.cpp master, Vulkan, one slot of 32 768, RX 7900 XTX + 64 GB DDR4. Data: [`data/testbench/mistral5_nano_offload.tsv`](../data/testbench/mistral5_nano_offload.tsv), script [`mistral5_nano.py`](../scripts/offload/mistral5_nano.py).

| Layers with experts in host memory (`-ncmoe`) | VRAM | Generation | Reading a 10 354-token prompt |
|---|---:|---:|---:|
| all | 5891 MiB | 18.7–19.4 t/s | 59.8 t/s |
| 28 | 18 955 MiB | 23.3–24.6 t/s | 79.7 t/s |
| 26 | 20 589 MiB | 24.3–25.1 t/s | 84.2 t/s |
| 25 | 22 222 MiB | 24.9–26.2 t/s | 89.4 t/s |
| **24** | 23 854 MiB | **25.5–27.3 t/s** | **90.6 t/s** |
| 24, MTP, 1 draft token | 23 253 MiB | 26.7–33.1 t/s | 84.3 t/s |
| 24, MTP, 3 draft tokens | 23 265 MiB | 22.2–31.8 t/s | 84.3 t/s |

Ranges are the three prompts (35, 49 and 10 354 tokens), one run each.

- **Prompt reading is the limit.** A 10 000-token prompt waits about two minutes for its first token. Moving a third of the experts' weight onto the card raises generation by 40 % and prompt reading by half.
- **MTP helps short, predictable answers most:** 33.1 t/s where 18 of 19 drafts were accepted, 26.7 on free text with 78 of 123. Three draft tokens are slower than one on every prompt.
- **The answers are right on this backend.** Arithmetic and a fact hidden in the 10k prompt came out correct in all ten variants, with micro-batch 64, 512 and 2048, flash attention off and MTP on. The bugs reported upstream for this architecture concern ROCm and CUDA.

**Belebele, 150 questions per language.** The model has no mode without reasoning, only an effort setting:

| Reasoning effort | DE | EN | FR | ES | all 600 | tokens per answer |
|---|---:|---:|---:|---:|---:|---:|
| low | 0.9667 | 0.9800 | 0.9667 | 0.9600 | **581** | 94–120 |
| high | 0.9667 | 0.9733 | — | — | — | 228–313 |

581 is the highest total measured here, ahead of Flash-Next's 579 and Gemma-4-31B's 575 in the [language gap](../findings/language-gap.md). **The comparison is not even:** those ran with thinking off, and two questions of 600 are noise anyway. It belongs to the best readers, not in front of them. High effort spends two to three times the tokens and scores 291 of 300 against 292. Data: [`data/chat_belebele_mistral5_nano.tsv`](../data/chat_belebele_mistral5_nano.tsv), per question in [`data/chat_belebele_mistral5_nano_answers.tsv`](../data/chat_belebele_mistral5_nano_answers.tsv).

Its coding run has not been made yet.

## Qwen4-35B-A3B fits the card whole (2026-12-20)

Q4_K_M, 131 072 tokens of context over four slots, q8_0 cache, llama.cpp master. Data: [`data/testbench/expert_offload_probe.tsv`](../data/testbench/expert_offload_probe.tsv).

| Layers with experts in host memory | VRAM | Reading (2975 tokens) | Generation |
|---|---:|---:|---:|
| all | 4907 MiB | 85.9 t/s | 24.0 t/s |
| 20 | 13 578 MiB | 228.3 t/s | 35.8 t/s |
| 12 | 17 048 MiB | 378.2 t/s | 46.0 t/s |
| 4 | 20 518 MiB | 779.7 t/s | 70.3 t/s |
| **none** | 22 141 MiB | **1756.7 t/s** | **85.7 t/s** |

The last four layers alone are worth more than a doubling of prompt reading. Its coding score is in [coding](../use-cases/coding.md).
