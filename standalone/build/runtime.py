"""Install the release-pinned portable CPython runtime into a package at build time."""
import argparse
import hashlib
import os
from pathlib import Path, PurePosixPath
import shutil
import tarfile
import tempfile
from urllib.parse import quote
from urllib.request import urlopen

RELEASE = "20261215"
VERSION = "3.12.16"
BUILDS = {
    "linux": ("x86_64-unknown-linux-gnu", "482ab7e324d42b0701f9ae88a8a86e9591b84a9a89d69e91d760796474609aad"),
    "windows": ("x86_64-pc-windows-msvc", "51ce1061f62891598a63d3adefd55d4e6381ac82f2d2dbc7fe352511789831da"),
}

def runtime_file(platform, path):
    if not path.parts or path.parts[0] != "python":
        return False
    if any(part in {"site-packages", "__pycache__", "test", "tests", "idlelib", "tkinter", "ensurepip"} for part in path.parts):
        return False
    if platform == "windows":
        return (len(path.parts) == 2 and (path.name == "python.exe" or path.suffix == ".dll" or path.name == "LICENSE.txt")
                or path.parts[1:2] in (("Lib",), ("DLLs",)))
    return (str(path) == "python/bin/python3.12" or path.parts[1:3] == ("lib", "python3.12")
            or path.parts[1:2] == ("lib",) and path.name.startswith("libpython") and ".so" in path.name)

def install(stage, platform):
    target, expected = BUILDS[platform]
    name = f"cpython-{VERSION}+{RELEASE}-{target}-install_only_stripped.tar.gz"
    with tempfile.TemporaryDirectory() as tmp:
        cached = os.environ.get("DUO_RUNTIME_CACHE")
        if cached:
            archive = Path(cached) / name
        else:
            archive = Path(tmp) / name
            url = f"https://github.com/astral-sh/python-build-standalone/releases/download/{RELEASE}/{quote(name)}"
            with urlopen(url, timeout=120) as source, archive.open("wb") as output:
                shutil.copyfileobj(source, output)
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"CPython archive checksum mismatch for {platform}")
        with tarfile.open(archive, "r:gz") as bundle:
            files = (m for m in bundle if runtime_file(platform, PurePosixPath(m.name)))
            bundle.extractall(stage / "runtime", members=files, filter="data")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("platform", choices=BUILDS)
    args = parser.parse_args()
    install(args.stage, args.platform)
