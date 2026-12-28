#!/bin/bash
(
set -eu
umask 077
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
source "$here/h-manifest.conf"
export CUSTOM_TEMPLATE CUSTOM_URL CUSTOM_PASS CUSTOM_USER_CONFIG WORKER_NAME RIG_CONF
python3 "$here/config.py" "$CUSTOM_CONFIG_FILENAME"
)
