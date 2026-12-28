"""Package clean native DUO build outputs and user-facing standalone launchers."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import zipfile

from runtime import install as install_runtime

STANDALONE = Path(__file__).resolve().parents[1]
SOURCE = STANDALONE.parent
VERSION = next(line.split("=", 1)[1] for line in (SOURCE / "source/wrapper/h-manifest.conf").read_text().splitlines() if line.startswith("CUSTOM_VERSION="))
NAME = f"Mega-Duo-v{VERSION}-"



def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def linux(stage, archive, temp):
    if archive.name != f"megaminer-dual-{VERSION}.tar.gz" or archive.with_name(archive.name + ".sha256").read_text().split() != [digest(archive), archive.name]:
        raise ValueError("HiveOS release candidate hash mismatch")
    with tarfile.open(archive, "r|gz") as bundle:
        bundle.extractall(temp, filter="data")
    original = temp / "megaminer-dual"
    subprocess.run(["sha256sum", "--check", "--status", "SHA256SUMS"], cwd=original, check=True)
    if (original / "h-manifest.conf").read_bytes() != (SOURCE / "source/wrapper/h-manifest.conf").read_bytes():
        raise ValueError("Mismatched HiveOS package version")
    for line in (original / "SHA256SUMS").read_text().splitlines():
        _, filename = line.split("  ", 1)
        relative = Path(filename)
        if relative.name in {"README.md", "h-run.sh", "h-config.sh", "h-stats.sh"}:
            continue
        p = original / relative
        dest = stage / relative
        if p.is_symlink():
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.symlink_to(os.readlink(p))
        else:
            copy(p, dest)
    copy(STANDALONE / "megaminer-duo", stage / "megaminer-duo")


def windows(stage, native, nvrtc):
    wrapper = SOURCE / "source/wrapper"
    for name in ("run.py", "config.py", "header.py", "workers.py", "shell_view.py", "status.py",
                 "scheduler_trace.py", "boundary_schedule.py", "dashboard.html", "h-manifest.conf"):
        copy(wrapper / name, stage / name)
    for name in ("pearl.exe", "z0.exe", "duo-shell.exe"):
        copy(native / name, stage / name)
    for name in ("nvrtc64_", "nvrtc-builtins64_"):
        dll, = [p for p in nvrtc.rglob(name + "*.dll") if "alt" not in p.name.lower()]
        copy(dll, stage / dll.name)
        if name == "nvrtc64_":
            copy(dll, stage / "nvrtc.dll")
    install_runtime(stage, "windows")
    shutil.copytree(SOURCE / "licenses", stage / "licenses")
    copy(STANDALONE / "megaminer-duo.cmd", stage / "megaminer-duo.cmd")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--hive-archive", type=Path)
    parser.add_argument("--windows-native", type=Path)
    parser.add_argument("--nvrtc", type=Path)
    args = parser.parse_args()
    if bool(args.hive_archive) == bool(args.windows_native) or bool(args.windows_native) != bool(args.nvrtc):
        parser.error("Select a HiveOS archive or Windows executables and NVRTC")
    args.out.mkdir(parents=True, exist_ok=True)
    name = NAME + ("linux-x86_64" if args.hive_archive else "windows-x64")
    out = args.out.resolve() / (name + (".tar.gz" if args.hive_archive else ".zip"))
    with tempfile.TemporaryDirectory(dir=args.out) as tmp:
        temp = Path(tmp)
        stage = temp / name
        stage.mkdir()
        if args.hive_archive:
            linux(stage, args.hive_archive, temp)
        else:
            windows(stage, args.windows_native, args.nvrtc)
        for f in ("miner.example.json", "README.md", "start.py"):
            copy(STANDALONE / f, stage / f)
        copy(SOURCE / "licenses/LICENSE.LACT", stage / "licenses/LICENSE.LACT")
        copy(SOURCE / "RELEASE-NOTES.md", stage / "RELEASE-NOTES.md")
        files = sorted(p for p in stage.rglob("*") if p.is_file())
        (stage / "SHA256SUMS").write_text("".join(
            f"{digest(p)}  {p.relative_to(stage).as_posix()}\n" for p in files), encoding="ascii")
        if args.hive_archive:
            subprocess.run(["tar", "--sort=name", "--mtime=@0", "--owner=0", "--group=0",
                            "--numeric-owner", "-czf", str(temp / out.name), "-C", str(temp), name], check=True)
        else:
            with zipfile.ZipFile(temp / out.name, "w", zipfile.ZIP_DEFLATED) as bundle:
                for p in [*files, stage / "SHA256SUMS"]:
                    bundle.write(p, p.relative_to(temp))
        os.replace(temp / out.name, out)
    out.with_name(out.name+".sha256").write_text(f"{digest(out)}  {out.name}\n", encoding="ascii")
    print(out)


if __name__ == "__main__":
    main()
