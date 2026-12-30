#!/usr/bin/env python3
"""Unix-socket proxy that forwards nvidia-smi calls to Windows nvidia-smi.exe.

Runs on the WSL2 host to avoid the GPU-PV NVRM non-paged pool kernel leak
(microsoft/WSL#12756, microsoft/WSL#42371) triggered by Linux nvidia-smi / NVML.
"""
import json
import os
import socketserver
import subprocess

SOCK_DIR = "/run/nvidia-smi-proxy"
SOCK_PATH = f"{SOCK_DIR}/proxy.sock"
WIN_SMI = "/mnt/c/Windows/System32/nvidia-smi.exe"


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        line = self.rfile.readline()
        if not line:
            return
        try:
            args = json.loads(line.decode("utf-8"))
            if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
                raise ValueError("expected JSON array of string arguments")

            proc = subprocess.run(
                [WIN_SMI, *args],
                capture_output=True,
                text=True,
                timeout=10,
            )
            resp = {
                "code": proc.returncode,
                "stdout": proc.stdout.replace("\r\n", "\n"),
                "stderr": proc.stderr.replace("\r\n", "\n"),
            }
        except Exception as exc:
            resp = {"code": 1, "stdout": "", "stderr": f"proxy error: {exc}\n"}

        self.wfile.write((json.dumps(resp) + "\n").encode("utf-8"))


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


if __name__ == "__main__":
    os.makedirs(SOCK_DIR, exist_ok=True)
    if os.path.exists(SOCK_PATH):
        os.unlink(SOCK_PATH)
    with Server(SOCK_PATH, Handler) as srv:
        os.chmod(SOCK_PATH, 0o666)
        srv.serve_forever()
