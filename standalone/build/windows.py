"""Build the Windows MSVC release from reviewed DUO source overlays."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "source"
TEMP = Path(os.environ["RUNNER_TEMP"]) / "duo-build"
TARGET = "x86_64-pc-windows-msvc"
NVRTC = "cuda_nvrtc-windows-x86_64-13.5.79-archive"
DIGEST = "0cba2291b38b84a7ef9b848ef55a31505694ad5df34391867cd5105d50c0c910"


def run(*command, cwd=None):
    subprocess.run(command, cwd=cwd, check=True)


def main():
    TEMP.mkdir()
    native = TEMP / "native"
    native.mkdir()
    run("rustup", "toolchain", "install", "1.99.0", "--profile", "minimal", "--target", TARGET)
    os.environ["CARGO_TARGET_DIR"] = str(TEMP / "cargo")
    os.environ["CARGO_INCREMENTAL"] = "0"
    components = json.loads((SOURCE/"components.json").read_text())
    for coin in ("z0", "pearl"):
        upstream = components[coin]
        base = TEMP / coin
        run("git", "init", "-q", str(base))
        run("git", "-c", "core.autocrlf=false", "fetch", "--quiet", "--depth=1",
            upstream["upstream"], upstream["commit"], cwd=base)
        run("git", "-c", "core.autocrlf=false", "checkout", "--quiet", "--detach", "FETCH_HEAD", cwd=base)
        commit = subprocess.check_output(["git","rev-parse","HEAD"], cwd=base, text=True).strip()
        if commit != upstream["commit"]:
            raise ValueError("Upstream commit mismatch")
        for filename in upstream["overlay_files"]:
            dest = base / filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE/"overlays"/coin/filename, dest)
        rel = "src/miner" if coin == "z0" else "crates/tominer-daemon/src"
        shutil.copyfile(SOURCE/"platform/windows/device_turn.rs", base/rel/"device_turn.rs")
        if coin == "z0":
            os.environ["Z0_RENDERER_SOURCE"] = str(base)
            binary, flags = "z0-miner", ["--no-default-features","--features","cuda"]
        else:
            binary, flags = "tominer", ["-p","tominer-daemon","--features","self-contained"]
            os.environ["TOMINER_EMBED_CUDA_PRLKB"] = str(SOURCE/"kernels/tominer-cuda.prlkb")
            os.environ["TOMINER_EMBED_HIP_PRLKB"] = "none"
        run("cargo","+1.99.0","build","--locked","--release","--target",TARGET,
            *flags,"--bin",binary,cwd=base)
        shutil.copyfile(TEMP/"cargo"/TARGET/"release"/(binary+".exe"), native/(coin+".exe"))
    run("cargo","+1.99.0","build","--locked","--release","--target",TARGET,cwd=SOURCE/"duo-shell")
    shutil.copyfile(TEMP/"cargo"/TARGET/"release/duo-shell.exe",native/"duo-shell.exe")
    url = "https://developer.download.nvidia.com/compute/cuda/redist/cuda_nvrtc/windows-x86_64/"
    archive = TEMP/"nvrtc.zip"
    run("curl.exe","--fail","--location","--retry","3",url+NVRTC+".zip","-o",archive)
    with archive.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest() != DIGEST:
            raise ValueError("NVRTC archive hash mismatch")
    dlls = TEMP/"nvrtc"
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(dlls)
    out = ROOT/"out"
    run(sys.executable, Path(__file__).with_name("package.py"),"--out",out,"--windows-native",native,"--nvrtc",dlls)
    with zipfile.ZipFile(next(out.glob("*.zip"))) as bundle:
        bundle.extractall(TEMP/"check")
    package, = (TEMP/"check").iterdir()
    run("cmd.exe","/d","/c","megaminer-duo.cmd","--check","--config","miner.example.json",cwd=package)
    run(package/"duo-shell.exe","--banner",cwd=package)
    for name in ("pearl", "z0"):
        run(package/(name+".exe"),"--version",cwd=package)
    run(sys.executable, TEMP/"z0/scripts/verify-runtime.py",package,cwd=TEMP/"z0")
    run(sys.executable,Path(__file__).with_name("test_channels.py"),package)


if __name__ == "__main__":
    main()
