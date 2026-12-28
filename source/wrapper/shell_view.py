"""Feed native Z0 telemetry and chronological pool events to the DUO display."""
import asyncio
from datetime import datetime
import json
import os
import sys
import time
from urllib.parse import urlsplit

from status import observe, rate
from header import display_event, display_terms, header


def event_time(coin, line, receipt):
    first = line.partition(" ")[0]
    try:
        if coin == "z0":
            return int(first)
        return datetime.fromisoformat(first.replace("Z", "+00:00")).timestamp()
    except (ValueError, OverflowError):
        return receipt


def read_events(tails, state):
    observed = []
    for coin, tail in tails.items():
        for line in tail.poll():
            observed.append((event_time(coin, line, time.time()), coin, line.rstrip()))
    for _, coin, line in sorted(observed, key=lambda entry: entry[0]):
        entry = observe(state, coin, line)
        row = state[coin]
        host = urlsplit(row["pool"]).hostname
        if entry:
            stamp, _, kind, session = entry
            if coin == "z0":
                detail = line.partition(" ")[2] if line.split(" ", 1)[0].isdigit() else line
            else:
                detail = session
            yield stamp, f"{coin.upper()} {host}  {display_terms(detail)}"
        elif coin == "z0":
            stamp, _, detail = line.partition(" ")
            if stamp.isdigit() and len(stamp) == 10:
                yield time.strftime("%H:%M:%S", time.gmtime(int(stamp))), f"Z0 {host}  {display_terms(detail)}"


def snapshot(native, state, rig, z0_login=None):
    pearl = state["pearl"]
    now = time.time()
    p = dict(pearl, hs=pearl["rates"], rate=rate(pearl["hs"]))
    for source, field in (("job_time","job_age"), ("accepted_time","share_age"), ("connected_since","connection_secs")):
        if p.get(source) is not None:
            p[field] = max(0, now-p[source])
    if p.get("connected") and now-max(p.get("connected_since") or 0,p["rate_timestamp"]) >= 20:
        p.update(connected=None, connection_secs=None)
    view = dict(native, hs=state["z0"]["rates"], rig=native.get("rig") or rig,
                z0_uptime=state["z0"].get("uptime"),
                worker_name=os.environ.get("WORKER_NAME") or native.get("rig") or rig,
                pool=native.get("pool") or urlsplit(state["z0"]["pool"]).netloc,
                wallets={c:state[c].get("wallet") for c in ("z0","pearl")},
                uptime=state["uptime"], pearl=p)
    view["header"] = header(view, z0_login)
    return view



class ShellView:
    def __init__(self, log):
        self.log = log
        self.child = None
        self.feed = None

    async def start(self, path):
        terminal = os.name == "nt" or os.getenv("TERM") not in (None, "", "unknown", "dumb")
        if sys.stdin.isatty() and sys.stdout.isatty() and terminal and os.getenv("Z0_CONSOLE") != "plain":
            if os.name == "nt":
                self.child = await asyncio.create_subprocess_exec(str(path), "--after-banner", stdin=asyncio.subprocess.PIPE)
                self.feed = self.child.stdin
                return
            read_fd, write_fd = os.pipe()
            try:
                self.child = await asyncio.create_subprocess_exec(str(path), "--after-banner",
                                                                  str(read_fd), pass_fds=(read_fd,))
            except BaseException:
                os.close(write_fd)
                raise
            finally:
                os.close(read_fd)
            self.feed = os.fdopen(write_fd, "wb")

    def send(self, packets):
        for packet in packets:
            self.feed.write(json.dumps(packet, separators=(",", ":")).encode() + b"\n")
        self.feed.flush()

    def plain(self, line):
        self.log.info(line)
        if self.child is None:
            print(line, flush=True)

    async def update(self, events, stats):
        messages = []
        for stamp, text in events:
            text = display_event("".join(c for c in text if c.isprintable()))
            self.plain(stamp + " " + text)
            messages.append({"event": [stamp, text]})
        for fields in stats["header"]:
            self.plain(" | ".join(fields))
        if self.child is None:
            return
        try:
            if os.name == "nt":
                for packet in [*messages, stats]:
                    self.feed.write(json.dumps(packet, separators=(",", ":")).encode()+b"\n")
                await self.feed.drain()
            else:
                await asyncio.get_running_loop().run_in_executor(None, self.send, [*messages, stats])
        except (BrokenPipeError, ConnectionResetError):
            await self.child.wait()

    async def close(self):
        if self.child is not None and self.child.returncode is None:
            try:
                self.child.terminate()
                await asyncio.wait_for(self.child.wait(), 3)
            except asyncio.TimeoutError:
                self.child.kill()
                await self.child.wait()
            except ProcessLookupError:
                await self.child.wait()
        if self.feed is not None:
            try:
                self.feed.close()
            except BrokenPipeError:
                pass
