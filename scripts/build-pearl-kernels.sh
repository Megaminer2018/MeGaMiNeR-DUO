#!/usr/bin/env bash
# Run from the pinned Pearl checkout after applying the DUO overlays.
set -euo pipefail
: "${TOMINER_EMBED_CUDA_PRLKB:?Set the output path for the CUDA bundle}"
cargo +1.99.0 run --locked -p xtask -- build-kernels --vendor cuda \
    --targets sm_86,sm_89,sm_120,sm_120a --no-clang-ptx --output "$TOMINER_EMBED_CUDA_PRLKB"
