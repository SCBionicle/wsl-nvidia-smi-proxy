# wsl-nvidia-smi-proxy

A Unix-socket proxy that forwards container `nvidia-smi` calls on a WSL2 host to the Windows host's `nvidia-smi.exe`. This avoids the WSL2 `NVRM` non-paged pool kernel leak while keeping real-time GPU telemetry working for workloads that depend on it.

## Why This Exists

Every `nvmlInit`/`nvmlShutdown` cycle inside WSL2, including every `nvidia-smi` invocation, leaks `NVRM` kernel allocations in the Windows host's non-paged pool ([microsoft/WSL#12756](https://github.com/microsoft/WSL/issues/12756), [microsoft/WSL#42371](https://github.com/microsoft/WSL/issues/42371)). Those allocations are not freed on process exit or `wsl --shutdown` and continue accumulating until Windows is rebooted. Tools that poll `nvidia-smi` continuously (such as distributed inference routers like LocalAI SmartRouter, GPU exporters, or frequent container healthchecks) can grow the Windows non-paged pool by roughly 1 GB per day at ~1 poll per second.

Two common workarounds fall short here:

- **Blocking NVML with `LD_PRELOAD`:** Returning `NVML_ERROR_DRIVER_NOT_LOADED` breaks orchestrators that require live VRAM telemetry to schedule models.
- **Keeping an NVML session alive in-process:** Because `nvidia-smi` is spawned as a fresh subprocess on every poll, an in-process `LD_PRELOAD` keep-alive cannot persist across exits.

Calling `/mnt/c/Windows/System32/nvidia-smi.exe` from the WSL2 host does not leak host `NVRM` memory, since Windows-side NVML cleans up its allocations properly. Standard Docker containers do not have access to `/mnt/c` or WSL interop, so this proxy bridges that gap over a bind-mounted Unix socket.

## Architecture

```mermaid
flowchart LR
    C["GPU Container\n(Docker / Swarm)"] -->|"/usr/local/bin/nvidia-smi\n(static Go client)"| S["/run/nvidia-smi-proxy/proxy.sock\n(bind-mounted Unix socket)"]
    S --> P["nvidia-smi-proxy.py\n(WSL2 systemd service)"]
    P -->|"/mnt/c/Windows/System32/nvidia-smi.exe\n(0-leak host NVML)"| W["Windows Host Driver"]
```

1. **Host Proxy (`proxy/nvidia-smi-proxy.py`):** Runs as a `systemd` service on the WSL2 host, listens on `/run/nvidia-smi-proxy/proxy.sock`, executes `nvidia-smi.exe` with the requested arguments, normalizes CRLF (`\r\n`) to LF (`\n`), and returns `stdout`, `stderr`, and the exit code as JSON.
2. **Static Container Client (`client/nvidia-smi-client.go`):** Compiled with `CGO_ENABLED=0` so it has no `glibc` or `musl` dependencies across different container base images.
3. **Container Mounts:** The socket directory and static client are bind-mounted into the container, placing the client at `/usr/local/bin/nvidia-smi`. Mounting at `/usr/local/bin/nvidia-smi` instead of `/usr/bin/nvidia-smi` avoids colliding with the NVIDIA Container Toolkit's `/usr/bin/nvidia-smi` mount while still taking precedence in `$PATH`. Keeping these mounts in a separate Compose override file (`docker-compose.wsl.yaml`) leaves the main `docker-compose.yaml` portable for bare-metal Linux nodes.

## Contents

| Path | Purpose |
| --- | --- |
| `proxy/nvidia-smi-proxy.py` | Threaded Unix-socket server on the WSL2 host |
| `proxy/nvidia-smi-proxy.service` | `systemd` unit to run the proxy at WSL2 boot |
| `client/nvidia-smi-client.go` | Static Go CLI shim mounted into containers as `nvidia-smi` |
| `client/build.sh` | Builds the static client via `golang:1.23-alpine` and installs it to `/usr/local/bin/nvidia-smi-client` |

## Setup on the WSL2 Host

1. Install and start the host proxy:
   ```bash
   sudo install -m 0755 proxy/nvidia-smi-proxy.py /usr/local/bin/nvidia-smi-proxy.py
   sudo install -m 0644 proxy/nvidia-smi-proxy.service /etc/systemd/system/nvidia-smi-proxy.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now nvidia-smi-proxy
   ```

2. Build and install the static container client:
   ```bash
   chmod +x client/build.sh
   ./client/build.sh
   ```

3. Verify the proxy locally:
   ```bash
   /usr/local/bin/nvidia-smi-client --query-gpu=name,memory.total,memory.free --format=csv,noheader,nounits
   ```

4. Mount the socket and client into your container (for example, in a `docker-compose.wsl.yaml` override):
   ```yaml
   version: '3.9'

   services:
     your-gpu-service:
       volumes:
         - /run/nvidia-smi-proxy:/run/nvidia-smi-proxy
         - /usr/local/bin/nvidia-smi-client:/usr/local/bin/nvidia-smi:ro
   ```

   Deploy with both files (for Docker Swarm, `version:` must match your base Compose file):
   ```bash
   docker stack deploy -c docker-compose.yaml -c docker-compose.wsl.yaml <stack-name>
   ```

## Caveats and Migration

- **GPU Visibility:** `nvidia-smi.exe` on the Windows host reports all GPUs on the machine regardless of `CUDA_VISIBLE_DEVICES`. This is expected when the WSL2 node owns all GPUs on the host.
- **Bare-Metal Linux Migration:** Once the GPU node moves off WSL2 to bare-metal Linux, stop passing `-c docker-compose.wsl.yaml` at deploy time. No edits to the main `docker-compose.yaml` are needed.
- **Limited Mitigation:** This only addresses programs that call nvidia-smi directly. It does not address programs that use the NVML library directly. This does not enable per process VRAM usage profiling (didn't work inside WSL anyways).