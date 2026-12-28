"""Launch DUO with a user-owned configuration outside HiveOS."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parent

def config(path):
    from config import from_sheet
    fields = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(fields, dict):
        raise ValueError("Expected one JSON object")
    env = {"WORKER_NAME": socket.gethostname()}
    for name, key in (("pearl_login","CUSTOM_TEMPLATE"), ("pearl_pool","CUSTOM_URL"),
                      ("pearl_password","CUSTOM_PASS")):
        env[key] = fields.pop(name, "")
    if "pearl_worker" not in fields:
        raise ValueError("Set pearl_worker in the configuration")
    env["CUSTOM_USER_CONFIG"] = json.dumps(fields)
    return from_sheet(env)

def verify():
    for entry in (ROOT/"SHA256SUMS").read_text().splitlines():
        expected, name = entry.split("  ", 1)
        path = (ROOT/name).resolve()
        if not path.is_relative_to(ROOT):
            raise ValueError("Invalid package manifest")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError("Package checksum mismatch for "+name)

def main():
    parser = argparse.ArgumentParser(description="Mega-Duo v1.0.17")
    parser.add_argument("--config",type=Path,default=Path("miner.json"))
    parser.add_argument("--check",action="store_true",help="verify package and configuration, then exit")
    args = parser.parse_args()
    verify()
    cfg = config(args.config)
    if args.check:
        print("Mega-Duo v1.0.17 package and configuration verified")
        return
    state_base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else os.environ.get("XDG_STATE_HOME")
    directory = Path(state_base or Path.home()/".local/state")/"megaminer-duo"
    directory.mkdir(parents=True,mode=0o700,exist_ok=True)
    os.environ["XDG_STATE_HOME"] = str(directory/"state")
    os.environ["WORKER_NAME"] = cfg["pearl"]["worker"]
    from run import main as mine
    while True:
        executable = "duo-shell.exe" if os.name == "nt" else "duo-shell"
        subprocess.run([str(ROOT/executable),"--banner"],check=True)
        if not asyncio.run(mine(cfg,directory)): break

if __name__ == "__main__":
    try:
        main()
    except (OSError,KeyError,ValueError) as exc:
        sys.exit(str(exc))
