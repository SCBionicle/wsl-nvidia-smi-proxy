#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${1:-/usr/local/bin/nvidia-smi-client}"

docker run --rm -v "${SCRIPT_DIR}":/src -w /src golang:1.23-alpine \
  sh -c 'CGO_ENABLED=0 go build -ldflags="-s -w" -o /src/nvidia-smi-client nvidia-smi-client.go'

sudo install -m 0755 "${SCRIPT_DIR}/nvidia-smi-client" "${OUT}"
rm -f "${SCRIPT_DIR}/nvidia-smi-client"
echo "Installed static client to ${OUT}"
