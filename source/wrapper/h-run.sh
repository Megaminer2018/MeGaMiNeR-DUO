#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
source ./h-manifest.conf
exec 9>.miner.lock
flock -n 9 || { echo 'Dual miner already running' >&2; exit 1; }
sha256sum --check --status SHA256SUMS
./duo-shell --banner
dir=$(dirname "$CUSTOM_LOG_BASENAME")
mkdir -p "$dir/state"
export XDG_STATE_HOME="$dir/state" LD_LIBRARY_PATH="$PWD/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PYTHONUNBUFFERED=1
exec ./runtime/python/bin/python3.12 -E -s -B ./run.py "$CUSTOM_CONFIG_FILENAME" "$dir"
