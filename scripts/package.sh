#!/usr/bin/env bash
set -euo pipefail
: "${Z0_RENDERER_SOURCE:?Set the path to the pinned Z0 source checkout}"
pearl=$(realpath "${1:?Supply the Pearl executable}")
z0=$(realpath "${2:?Supply the Z0 executable}")
out=$(realpath -m "${3:?Supply the output directory}")
root=$(cd "$(dirname "$0")/.." && pwd)
cuda=${CUDA_HOME:-/usr/local/cuda}
source "$root/source/wrapper/h-manifest.conf"
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
dest="$stage/$CUSTOM_NAME"
mkdir -p "$dest/lib" "$out"
cp -r "$root/source/wrapper/." "$dest/"
cp -r "$root/licenses" "$dest/"
cp "$root"/{README,PEARL-POOLS,RELEASE-NOTES}.md "$dest/"
python3 "$root/standalone/build/runtime.py" "$dest" linux
install -m755 "$pearl" "$dest/pearl"
install -m755 "$z0" "$dest/z0"
export CARGO_TARGET_DIR="$stage/renderer"
cargo +1.99.0 rustc --locked --release --target x86_64-unknown-linux-gnu --manifest-path "$root/source/duo-shell/Cargo.toml" -- -Copt-level=0 -Ccodegen-units=1
install -m755 "$CARGO_TARGET_DIR/x86_64-unknown-linux-gnu/release/duo-shell" "$dest/"
cc -O2 -fPIC -shared -Wno-deprecated-declarations -I"$cuda/include" "$root/source/diagnostics/cuda_trace.c" -L"$cuda/lib64" -lcupti -pthread -o "$dest/duo-cuda-trace.so"
cc -O2 -fPIC -shared "$root/source/diagnostics/trace_stacks.c" -l:libdw.so.1 -o "$dest/duo-stack-trace.so"
cp -L "$cuda/lib64/libcupti.so.13" "$dest/lib/"
cp -a "$cuda"/lib64/libnvrtc{,-builtins}.so* "$dest/lib/"
(cd "$dest" && find . \( -type f -o -type l \) ! -name SHA256SUMS -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > SHA256SUMS && sha256sum --quiet -c SHA256SUMS)
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -czf "$out/$CUSTOM_ARCHIVE" -C "$stage" "$CUSTOM_NAME"
(cd "$out" && sha256sum "$CUSTOM_ARCHIVE" > "$CUSTOM_ARCHIVE.sha256")
