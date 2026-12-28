# Build Mega-Duo v1.1.0

The public source contains the DUO wrapper, terminal and web interfaces, diagnostics, and changes to both native mining engines. For each engine, check out the upstream Git commit recorded in `source/components.json`. Copy the files from `source/overlays/<coin>/` into that checkout, preserving relative paths. The two engine hashes in the manifest identify the shipped Linux executables. The embedded Z0 engine retains its upstream protocol version.

The reference driver is NVIDIA driver 620.73.04. The release targets the GeForce RTX 30, 40, and 50 series. Use Rust 1.99.0, a CUDA 13.5 toolkit, elfutils development headers and a glibc 2.35-compatible Linux x86-64 build environment. Set `MEGA_PEARL_RECEIVER_FILE` to the absolute path of a text file containing the intended public Pearl development-fee receiving address. Pool login details are flight-sheet inputs at runtime.

In the overlaid Pearl checkout, set `TOMINER_EMBED_CUDA_PRLKB` to the absolute path of the supplied `source/kernels/tominer-cuda.prlkb` and `TOMINER_EMBED_HIP_PRLKB=none`. To regenerate the bundle, run the first command, with the CUDA toolkit on PATH. Build the engine with the second command.

```sh
/path/to/MeGaMiNeR-DUO/scripts/build-pearl-kernels.sh
CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_DEV_OPT_LEVEL=0 cargo +1.99.0 build --locked -p tominer-daemon --features self-contained --bin tominer
```

In the overlaid Z0 checkout, build the CUDA miner.

```sh
CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_DEV_OPT_LEVEL=1 cargo +1.99.0 build --locked --no-default-features --features cuda --bin z0-miner
```

From the DUO checkout, set `Z0_RENDERER_SOURCE` to the absolute path of the Z0 checkout. Supply the resulting Pearl and Z0 executables to the packaging script.

```sh
scripts/package.sh /path/to/pearl/target/debug/tominer /path/to/z0/target/debug/z0-miner /path/to/dist
```

The packaging scripts fetch the pinned portable CPython archive and verify its SHA-256. For offline packaging, set `DUO_RUNTIME_CACHE` to the directory containing the archive named by `standalone/build/runtime.py`. The miner uses its local runtime after extraction.

## Standalone Linux and Windows

Package the Linux launcher and native engines with Python 3.12 or newer. Supply the HiveOS archive and its adjacent SHA-256 file.

```sh
python3 standalone/build/package.py --out /path/to/dist --hive-archive /path/to/dist/megaminer-dual-1.1.0.tar.gz
```

For Windows, use the **Build Mega-Duo for Windows x64** workflow with the intended public Pearl fee address configured as the Actions secret `DUO_PEARL_RECEIVER`. It builds MSVC executables from the same pinned source and CUDA bundle and packages them with the Windows NVRTC runtime. Retrieve the archive and checksum from the workflow artifact.

## Publish with the GitHub CLI

A maintainer needs GitHub CLI authentication with write access to this repository. The publication script uses Python 3.11+ and GitHub CLI with support for paginated JSON and release asset digests. Build and review the clean release commit and package, then push the commit and its matching version tag. Run the following command from that checkout. Keep the output directory outside the repository.

```sh
python3 scripts/publish.py /path/to/dist
```

The script checks the remote tag and package manifest, reconciles the draft, verifies the exact asset set, publishes the stable release and downloads each file anonymously to verify its SHA-256. Rerunning it with the same inputs verifies an existing release. A conflicting asset, tag, or release description requires maintainer review.
