# Build Mega-Duo v1.0.17 for HiveOS

The public source contains the DUO wrapper, terminal and web interfaces, diagnostics, and changes to both native mining engines. For each engine, check out the upstream Git commit recorded in `source/components.json`. Copy the files from `source/overlays/<coin>/` into that checkout, preserving relative paths. The two engine hashes in the manifest identify the shipped Linux executables. The embedded Z0 engine retains its upstream protocol version.

Use Rust 1.99.0, a CUDA 13.5 toolkit, elfutils development headers and a glibc 2.35-compatible Linux x86-64 build environment. Set `MEGA_PEARL_RECEIVER_FILE` to the absolute path of a text file containing the intended public Pearl development-fee receiving address. Pool login details are flight-sheet inputs at runtime.

In the overlaid Pearl checkout, set `TOMINER_EMBED_CUDA_PRLKB` to the absolute path of the supplied `source/kernels/tominer-cuda.prlkb` and `TOMINER_EMBED_HIP_PRLKB=none`. To regenerate the bundle, run the first command, with the CUDA toolkit on PATH. Build the engine with the second command.

```sh
cargo +1.99.0 run --locked -p xtask -- build-kernels --vendor cuda --targets sm_86 --no-clang-ptx --output "$TOMINER_EMBED_CUDA_PRLKB"
CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_DEV_OPT_LEVEL=0 cargo +1.99.0 build --locked -p tominer-daemon --features self-contained --bin tominer
```

In the overlaid Z0 checkout, run the clock regressions and build the CUDA miner.

```sh
cargo +1.99.0 test --locked --lib --no-default-features --features cuda miner::fee::
CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_DEV_OPT_LEVEL=1 cargo +1.99.0 build --locked --no-default-features --features cuda --bin z0-miner
```

From the DUO checkout, set `Z0_RENDERER_SOURCE` to the absolute path of the Z0 checkout. Supply the resulting Pearl and Z0 executables to the packaging script.

```sh
scripts/package.sh /path/to/pearl/target/debug/tominer /path/to/z0/target/debug/z0-miner /path/to/dist
```

## Publish with the GitHub CLI

A maintainer needs GitHub CLI authentication with write access to this repository. The publication script uses Python 3.11+ and GitHub CLI with support for paginated JSON and release asset digests. Build and review the clean release commit and package, then push the commit and its matching version tag. Run the following command from that checkout. Keep the output directory outside the repository.

```sh
python3 scripts/publish.py /path/to/dist
```

The script checks the remote tag and package manifest, reconciles the draft, verifies the exact asset set, publishes the stable release and downloads each file anonymously to verify its SHA-256. Rerunning it with the same inputs verifies an existing release. A conflicting asset, tag, or release description requires maintainer review.
