"""Publish or resume a versioned Mega-Duo GitHub release using gh."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
from urllib.request import urlopen

REPO = "Megaminer2018/MeGaMiNeR-DUO"
ROOT = Path(__file__).resolve().parents[1]

def run(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()

def releases(tag):
    pages = json.loads(run("gh", "api", "--paginate", "--slurp", f"repos/{REPO}/releases?per_page=100"))
    return [r for page in pages for r in page if r["tag_name"] == tag]

def find_release(tag):
    # GitHub can return a successful draft creation before the release appears
    # in its listing. Retry only the read, both before and after creation.
    for delay in (0, 1, 2, 4, 8):
        if delay:
            time.sleep(delay)
        matches = releases(tag)
        if matches:
            return matches
    return []

def digest(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()

def publish(dist):
    manifest = (ROOT / "source/wrapper/h-manifest.conf").read_text()
    version = re.search(r"^CUSTOM_VERSION=(\d+\.\d+\.\d+)$", manifest, re.M).group(1)
    tag = f"v{version}"
    package = dist / f"megaminer-dual-{version}.tar.gz"
    packages = (package, dist / f"Mega-Duo-{tag}-linux-x86_64.tar.gz", dist / f"Mega-Duo-{tag}-windows-x64.zip")
    assets = {}
    for archive in packages:
        checksum = dist / (archive.name + ".sha256")
        for path in (archive, checksum):
            with path.open("rb") as f:
                assets[path.name] = digest(f)
        if checksum.read_text().split() != [assets[archive.name], archive.name]:
            raise ValueError(f"Checksum file does not match {archive.name}")
    archived_manifest = run("tar", "-xOzf", str(package), "megaminer-dual/h-manifest.conf")
    if archived_manifest != manifest.strip():
        raise ValueError("Package and release manifest differ")
    if run("git", "status", "--porcelain"):
        raise ValueError("Use a clean release checkout")
    ref = f"refs/tags/{tag}"
    head = run("git", "rev-parse", "HEAD")
    remote = run("git", "ls-remote", "--tags", f"https://github.com/{REPO}.git", ref, ref + "^{}")
    refs = {name: sha for sha, name in (line.split() for line in remote.splitlines())}
    if refs.get(ref + "^{}", refs.get(ref)) != head:
        raise ValueError("The remote tag must point to the release checkout")
    matches = find_release(tag)
    if len(matches) > 1:
        raise ValueError("Multiple matching GitHub releases require review")
    common = ("--repo", REPO)
    if not matches:
        run("gh", "release", "create", tag, *common, "--draft", "--verify-tag", "--title",
            f"Mega-Duo {tag}", "--notes-file", str(ROOT / "RELEASE-NOTES.md"))
        matches = find_release(tag)
    if len(matches) != 1:
        raise ValueError("Could not identify a single release")
    release = matches[0]
    if release["prerelease"] or release["name"] != f"Mega-Duo {tag}" or (release["body"] or "").strip().replace("\r\n","\n") != (ROOT / "RELEASE-NOTES.md").read_text().strip():
        raise ValueError("Existing release metadata differs from the reviewed release")
    endpoint = f"repos/{REPO}/releases/{release['id']}"
    def uploaded():
        pages = json.loads(run("gh", "api", "--paginate", "--slurp", endpoint + "/assets?per_page=100"))
        return {asset["name"]:asset["digest"] for page in pages for asset in page}
    present = uploaded()
    if any(name not in assets or value != "sha256:" + assets[name] for name,value in present.items()):
        raise ValueError("Existing assets differ from the local files")
    for name in assets.keys() - present.keys():
        if not release["draft"]:
            raise ValueError("Published release is missing assets")
        run("gh", "release", "upload", tag, *common, str(dist / name))
    if uploaded() != {name:"sha256:" + value for name,value in assets.items()}:
        raise ValueError("Uploaded asset set failed verification")
    if release["draft"]:
        run("gh", "release", "edit", tag, *common, "--draft=false", "--latest")
    for name, value in assets.items():
        url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
        with urlopen(url, timeout=90) as stream:
            if digest(stream) != value:
                raise ValueError(f"Anonymous download digest mismatch for {name}")
        print(value, url)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, help="Directory containing the archive and its .sha256 file")
    publish(parser.parse_args().dist.resolve())
