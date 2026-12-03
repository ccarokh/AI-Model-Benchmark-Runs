# Zero-App OS (llm.asm phase 06) in a KVM VM vs. llama.cpp on Linux — same model, same machine

Measured 2026-12-03, AMD Ryzen 9 5950X (16 cores, 2 CCDs, dual-channel DDR4), CPU only, GPU hidden.
Model: `alesha-pro/I-Deleted-Linux-ZeroApp-2B` rev `e3dd18c`, MiniCPM5-2B fine-tune, Q8_0 — the project's own `.zappm` for the kernel, the project's own GGUF for llama.cpp (2.49 GiB, 2.52 B params).
Kernel: the project's `zero-app-os.elf` (115,160 B), booted exactly as its README documents (`-enable-kvm -cpu host`, weights as a read-only NVDIMM). Prompt `flappy bird`: 125 prompt tokens, 1,595 generated tokens, identical output every run (the memorised reference program, 1,074 B).
llama.cpp: build 1b29621ba, `llama-bench -ngl 0 -p 125 -n 1595 -r 2`, CUDA hidden. Each run started only with the 1-minute load average below 2.5 (desktop machine). 3 repetitions per setting, alternating.

| threads / vCPUs | llama.cpp decode (tok/s) | Zero-App VM decode (tok/s) | VM vs. llama.cpp | llama.cpp prefill pp125 | VM prefill 125 tok |
|---|---|---|---|---|---|
| 16 | 18.21 / 17.25 / 17.27 (median 17.27) | 19.2 / 18.5 / 18.6 (median 18.6) | **+7.7 %** | 246 / 217 / 216 | 117 / 230 / 233 |
| 8 | 17.18 / 16.81 / 16.53 (median 16.81) | 17.6 / 17.4 / 17.3 (median 17.4) | **+3.5 %** | 153 / 158 / 162 | 133 / 139 / 145 |

- The kernel's own decode figure matches a host-side clock (serial bytes timestamped on the host): 19.0 / 18.5 / 18.5 and 17.4 / 17.3 / 17.2 tok/s.
- Decode reads the whole 2.68 GB file once per token: 18.6 tok/s ≈ 50 GB/s, 17.3 tok/s ≈ 46 GB/s. Both are close to what dual-channel DDR4 can deliver at all, so there is no room for a 2x gain on this machine, OS or not.
- The VM side still runs under a Linux host (KVM); real hardware without any OS was not tested.
- llama.cpp ran with defaults (no huge pages, no thread pinning).

Raw data: `llamacpp.jsonl` (llama-bench), `vm_t<N>_r<R>/serial.jsonl` (timestamped serial console incl. the kernel's summary line), `final.png` (screen at the end of each VM run), `run.log`.
Scripts: `scripts/hardware/zeroapp_vs_llamacpp.sh`, `scripts/hardware/zeroapp_vm_run.py`.
