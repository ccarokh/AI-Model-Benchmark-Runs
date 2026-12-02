#!/usr/bin/env python3
"""Run one generation in the llm.asm phase-06 "Zero-App OS" kernel under QEMU/KVM and record its speed.

Boots the kernel exactly as its README documents (KVM, -cpu host, model as a read-only NVDIMM),
waits for the shell, types one prompt over the serial console and records:
  - every serial chunk with a host timestamp (the generated tokens are echoed to COM1),
  - framebuffer screenshots via QMP every SHOT_EVERY seconds (the kernel shows its own
    prefill and decode tok/s only on screen: "AI PREFILL ...", "... | N tok | X tok/s",
    and at the end "AI APP RUNNING (X tok/s)").
After the app starts it sends ESC, waits for the shell and powers the VM off.

Usage: zeroapp_vm_run.py KERNEL_ELF MODEL_ZAPPM VCPUS PROMPT OUT_DIR
Writes OUT_DIR/serial.jsonl, OUT_DIR/shot_NNN.png, OUT_DIR/meta.json.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

SHOT_EVERY = 1e9  # the kernel prints "[ai] Generated N tok in X ms (... decode Y tok/s)" on COM1; one shot at start and end is enough
BOOT_TIMEOUT = 300
GEN_TIMEOUT = 1800


class Qmp:
    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        for _ in range(200):
            try:
                self.s.connect(path)
                break
            except OSError:
                time.sleep(0.05)
        self.s.settimeout(30)
        self.buf = b""
        self._msg()
        self.cmd("qmp_capabilities")

    def _msg(self):
        while b"\n" not in self.buf:
            c = self.s.recv(65536)
            if not c:
                raise EOFError("qmp closed")
            self.buf += c
        line, self.buf = self.buf.split(b"\n", 1)
        return json.loads(line)

    def cmd(self, ex, args=None):
        req = {"execute": ex}
        if args is not None:
            req["arguments"] = args
        self.s.sendall((json.dumps(req) + "\n").encode())
        while True:
            m = self._msg()
            if "event" in m:
                continue
            if "error" in m:
                raise RuntimeError(f"{ex}: {m['error']}")
            return m.get("return")

    def key(self, qcode):
        for down in (True, False):
            self.cmd("input-send-event", {"events": [{"type": "key", "data": {
                "down": down, "key": {"type": "qcode", "data": qcode}}}]})
            time.sleep(0.05)


def main():
    elf, zappm, vcpus, prompt, out = sys.argv[1:6]
    vcpus = int(vcpus)
    os.makedirs(out, exist_ok=False)
    sock_dir = tempfile.mkdtemp(prefix="zeroapp-", dir=os.environ.get("XDG_RUNTIME_DIR") or None)
    ser_path = os.path.join(sock_dir, "serial.sock")
    qmp_path = os.path.join(sock_dir, "qmp.sock")
    size = os.path.getsize(zappm)
    cmd = ["qemu-system-x86_64", "-enable-kvm", "-cpu", "host", "-machine", "pc,nvdimm=on",
           "-smp", str(vcpus), "-m", "3G,slots=2,maxmem=8G", "-vga", "std", "-display", "none",
           "-serial", f"unix:{ser_path},server=on,wait=off",
           "-qmp", f"unix:{qmp_path},server=on,wait=off",
           "-object", f"memory-backend-file,id=zmodel,mem-path={zappm},size={size},readonly=on",
           "-device", "nvdimm,id=nv1,memdev=zmodel,unarmed=on",
           "-kernel", elf]
    meta = {"cmd": cmd, "prompt": prompt, "vcpus": vcpus, "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=open(os.path.join(out, "qemu.err"), "w"))
    meta["qemu_pid"] = proc.pid

    ser = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    for _ in range(200):
        try:
            ser.connect(ser_path)
            break
        except OSError:
            time.sleep(0.05)
    qmp = Qmp(qmp_path)

    log = open(os.path.join(out, "serial.jsonl"), "w")
    text = []
    last_rx = [time.monotonic()]
    lock = threading.Lock()
    stop = threading.Event()

    def reader():
        ser.settimeout(0.2)
        while not stop.is_set():
            try:
                c = ser.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            if not c:
                break
            t = time.monotonic()
            s = c.decode("utf-8", errors="replace")
            with lock:
                text.append(s)
                last_rx[0] = t
                log.write(json.dumps({"t": t, "s": s}) + "\n")
                log.flush()

    threading.Thread(target=reader, daemon=True).start()

    def joined():
        with lock:
            return "".join(text)

    def wait_for(needle, start, timeout):
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            if needle in joined()[start:]:
                return True
            time.sleep(0.1)
        return False

    try:
        if not wait_for("zero-app> ", 0, BOOT_TIMEOUT):
            meta["error"] = "no shell prompt"
            return
        meta["boot_log"] = joined()
        mark = len(joined())
        ser.sendall((prompt + "\n").encode())
        meta["t_send"] = time.monotonic()
        n = 0
        t_last = 0.0
        t0 = time.monotonic()
        running_seen = None
        while time.monotonic() - t0 < GEN_TIMEOUT:
            now = time.monotonic()
            if now - t_last >= SHOT_EVERY:
                qmp.cmd("screendump", {"filename": os.path.join(out, f"shot_{n:03d}.ppm")})
                n += 1
                t_last = now
            tail = joined()[mark:]
            with lock:
                t_rx = last_rx[0]
            idle = len(tail) > 200 and now - t_rx > 20
            if running_seen is None and ("[uasm] assembled" in tail or "EXIT code" in tail
                                         or "\nzero-app> " in tail or idle):
                running_seen = now
            if running_seen is not None and now - running_seen > 4:
                break
            time.sleep(0.1)
        qmp.cmd("screendump", {"filename": os.path.join(out, "final.ppm")})
        qmp.key("esc")
        wait_for("zero-app> ", mark, 20)
        meta["t_end"] = time.monotonic()
    finally:
        stop.set()
        try:
            qmp.cmd("quit")
        except Exception:
            pass
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
        meta["exit"] = proc.returncode
        with open(os.path.join(out, "meta.json"), "w") as f:
            json.dump(meta, f, indent=1)
        for p in (ser_path, qmp_path):
            if os.path.exists(p):
                os.unlink(p)
        os.rmdir(sock_dir)


if __name__ == "__main__":
    main()
