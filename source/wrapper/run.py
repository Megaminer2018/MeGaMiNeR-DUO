"""HiveOS multi-GPU supervisor. The HTML and console share the same receipts."""
import asyncio
from contextlib import ExitStack
from datetime import datetime, timezone
import http.server
import json
import logging
import math
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from config import DEFAULT_Z0_PERCENT,commands,save
from header import PearlWindows
from status import pci_key,initial,observe_z0_stats,page,refresh_rates
from shell_view import ShellView, read_events, snapshot
from workers import run_workers
from scheduler_trace import SchedulerTrace

if os.name == "nt":
    import msvcrt
else:
    import fcntl

ROOT=Path(__file__).resolve().parent
def smi(*args):
    return subprocess.check_output(["nvidia-smi",*args,"--format=csv,noheader,nounits"],text=True,timeout=5,
                                   env=dict(os.environ,TZ="UTC")).strip()

def visible_cuda_uuids():
    """Ask CUDA to interpret the inherited mask in its original device order."""
    import ctypes
    from uuid import UUID

    driver = ctypes.WinDLL("nvcuda.dll") if os.name == "nt" else ctypes.CDLL("libcuda.so.1")

    def check(code):
        if code:
            raise RuntimeError(f"Could not enumerate visible CUDA devices (CUDA error {code})")

    check(driver.cuInit(0))
    count = ctypes.c_int()
    check(driver.cuDeviceGetCount(ctypes.byref(count)))
    visible = set()
    for ordinal in range(count.value):
        device = ctypes.c_int()
        check(driver.cuDeviceGet(ctypes.byref(device), ordinal))
        uuid = (ctypes.c_ubyte * 16)()
        check(driver.cuDeviceGetUuid_v2(ctypes.byref(uuid), device))
        visible.add("GPU-" + str(UUID(bytes=bytes(uuid))))
    return visible


def select_cards(selection):
    query = "--query-gpu=uuid,pci.bus_id,compute_cap,index"
    auto = selection == "all"
    if auto:
        rows = smi(query).splitlines()
    else:
        selectors = selection if isinstance(selection, list) else [selection]
        rows = [smi("-i", selector, query) for selector in selectors]

    visible = visible_cuda_uuids() if "CUDA_VISIBLE_DEVICES" in os.environ else None
    cards = []
    for row in rows:
        gpu, pci, arch, index = (part.strip() for part in row.split(","))
        if visible is not None and gpu not in visible:
            if auto:
                continue
            raise ValueError(f"GPU {index} is outside CUDA_VISIBLE_DEVICES")
        if arch not in {"8.6", "8.9", "12.0"}:
            if auto:
                continue
            raise ValueError("Select a compatible NVIDIA GeForce RTX 30, 40, or 50 series GPU")
        cards.append((pci, gpu, int(index)))
    if not cards:
        raise ValueError("No supported NVIDIA CUDA GPUs are visible to DUO")
    if len({gpu for _, gpu, _ in cards}) != len(cards):
        raise ValueError("Two selectors refer to the same GPU")
    return sorted(cards)


def sensor_sample(gpu):
    row = smi("-i", gpu, "--query-gpu=timestamp,temperature.gpu,fan.speed")
    try:
        stamp, temp, fan = (field.strip() for field in row.split(","))
        sampled = datetime.strptime(stamp, "%Y/%m/%d %H:%M:%S.%f")
        sampled = sampled.astimezone() if os.name == "nt" else sampled.replace(tzinfo=timezone.utc)
        temp_c = float(temp)
    except ValueError:
        raise RuntimeError("GPU temperature unavailable; stopping the miner") from None
    if not math.isfinite(temp_c):
        raise RuntimeError("GPU temperature unavailable; stopping the miner")
    timestamp = sampled.timestamp()
    if not 0 <= time.time() - timestamp < 20:
        raise RuntimeError("GPU sensor timestamp stale or in the future; stopping the miner")
    try:
        fan_percent = float(fan)
    except ValueError:
        fan_percent = None
    if fan_percent is not None and not math.isfinite(fan_percent):
        fan_percent = None
    return dict(temp=temp_c, fan=fan_percent, sensor_timestamp=timestamp)


class Tail:
    def __init__(self,path):
        self.path=path
        self.inode=None
        self.pos=0
    def poll(self):
        try:
            with self.path.open("rb") as f:
                stat=os.fstat(f.fileno())
                if stat.st_ino!=self.inode or stat.st_size<self.pos: self.pos=0
                self.inode=stat.st_ino
                f.seek(self.pos)
                for line in f:
                    if not line.endswith(b"\n"): break
                    self.pos+=len(line)
                    yield line.decode(errors="replace")
        except FileNotFoundError:
            return

def serve(status_dir):
    class View(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            filename={"/":"index.html","/status.json":"status.json"}.get(self.path)
            if not filename:
                self.send_error(404); return
            try: data=(status_dir/filename).read_bytes()
            except FileNotFoundError:
                self.send_error(503); return
            self.send_response(200)
            self.send_header("Content-Type","application/json" if filename.endswith("json") else "text/html; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def log_message(self,*args): pass
    server=http.server.HTTPServer(("127.0.0.1",4077),View)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server

def update_fee_display(row, clock, started_at):
    for key in ("fee","active_ms","fee_achieved_pct","fee_next_ms"):
        row.pop(key,None)
    try:
        if clock.stat().st_mtime < started_at:
            return
        pos,user,dev = json.loads(clock.read_text())
    except (OSError, ValueError, TypeError):
        return
    if not all(type(n) is int and n >= 0 for n in (pos,user,dev)) or pos>=1800000:
        return
    row.update(fee="2% "+row["phase"].lower(), active_ms=[user,dev],
               fee_achieved_pct=100*dev/(user+dev) if user+dev else None,
               fee_next_ms=0 if 882000<=pos<918000 else (882000-pos)%1800000)


async def main(cfg,dest):
    os.umask(0o077)
    stop=asyncio.Event()
    loop=asyncio.get_running_loop()
    if os.name == "nt":
        for sig in (signal.SIGINT, signal.SIGBREAK):
            signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))
    else:
        for sig in (signal.SIGINT,signal.SIGTERM,signal.SIGHUP): loop.add_signal_handler(sig,stop.set)
    cards = select_cards(cfg["gpu"])
    devices = [gpu for _, gpu, _ in cards]
    cfg = dict(cfg, gpu=devices)
    reservation=Path.home()/".local/state/megaminer/gpu-reservations"
    reservation.mkdir(mode=0o700,parents=True,exist_ok=True)
    with ExitStack() as stack:
        for gpu in devices:
            lock=stack.enter_context((reservation/gpu).open("a"))
            if os.name == "nt":
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            if smi("-i",gpu,"--query-compute-apps=pid"): raise RuntimeError("Selected GPU already has a compute process")
        os.environ.update(CUDA_DEVICE_ORDER="PCI_BUS_ID", CUDA_VISIBLE_DEVICES=",".join(devices))
        run=Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="dual-run-",dir=dest)))
        trace = SchedulerTrace(cards, run, dest) if os.getenv("DUO_SCHED_TRACE", "1") == "1" else None
        state=initial(cfg)
        state["buses"]=[int(pci.split(":")[-2],16) for pci,_,_ in cards]
        state["gpu_indices"]={pci_key(pci):index for pci,_,index in cards}
        state["bus"]=state["buses"][0]
        rig=socket.gethostname()
        log=logging.getLogger("mega-dual")
        log.setLevel(logging.INFO)
        handler=RotatingFileHandler(dest/"megaminer-dual.log",maxBytes=2**20,backupCount=2)
        log.addHandler(handler)
        stack.callback(handler.close)
        stack.callback(log.removeHandler,handler)
        start=time.monotonic()
        def publish():
            state.update(timestamp=int(time.time()),uptime=int(time.monotonic()-start))
            save(dest/"status.json",state)
            tmp=dest/"index.tmp"
            tmp.write_text(page(state,rig))
            tmp.replace(dest/"index.html")
        def check_temperature():
            state.update(temp=None,fan=None,sensor_timestamp=None)
            samples=[sensor_sample(gpu) for gpu in devices]
            state["temps"]=[sample["temp"] for sample in samples]
            state["fans"]=[sample["fan"] or 0 for sample in samples]
            state.update(temp=max(state["temps"]),fan=samples[0]["fan"],
                         sensor_timestamp=min(sample["sensor_timestamp"] for sample in samples))
            if state["temp"]>=80:
                raise RuntimeError("GPU reached the 80 C cutoff")
        state.update(running=False,temp=None,fan=None,sensor_timestamp=None)
        publish()
        check_temperature()
        state["running"]=True
        publish()
        http=serve(dest)
        stack.callback(http.server_close)
        stack.callback(http.shutdown)
        tails={c:Tail(run/f) for c,f in [("pearl","pearl.log"),("z0","z0-engine.log")]}
        last_fence={(i,c):start for i in range(len(devices)) for c in ("pearl","z0")}
        def fence(slot,coin):
            now = time.monotonic()
            if last_fence[slot,coin] == start:
                log.info("GPU %d %s first completed handoff at %.2f s", cards[slot][2], coin.upper(), now-start)
            last_fence[slot,coin] = now
        shell = ShellView(log)
        started_at = time.time()
        launched = {}
        def worker_started(coin):
            launched[coin] = time.monotonic()
        native = {}
        windows = PearlWindows()
        identity = cfg["pearl"]
        clock_key = "\0".join(identity[k] for k in ("pool","login","worker")).encode()
        filename = subprocess.check_output([ROOT/("duo-shell.exe" if os.name == "nt" else "duo-shell"),"--clock-name"],input=clock_key).decode().strip()
        clock = Path(os.environ.get("XDG_STATE_HOME",Path.home()/".local/state"))/"mega-pearl"/filename
        def update():
            nonlocal native
            events = list(read_events(tails, state))
            if trace and any("WARN Mining worker" in text and ": stalled" in text for _,text in events):
                trace.dump("mining worker reported stalled", "warning")
            try:
                z=json.loads((run/"z0-stats.json").read_text())
            except (FileNotFoundError,json.JSONDecodeError): z={}
            if isinstance(z, dict) and z:
                native = z
                observe_z0_stats(state["z0"], z)
            current = time.time()
            row = state["pearl"]
            windows.update(row["rate_timestamp"],row["hs"])
            row["averages"],row["complete"] = windows.averages(current)
            update_fee_display(row,clock,started_at)
            for coin, origin in launched.items():
                state[coin]["uptime"] = int(time.monotonic()-origin)
            refresh_rates(state, current)
            check_temperature()
            if any(time.monotonic()-v>120 for v in last_fence.values()):
                raise RuntimeError("GPU handoff stalled for 120 seconds")
            publish()
            return events
        async def watch():
            while not stop.is_set():
                if shell.child and shell.child.returncode is not None:
                    if shell.child.returncode not in (0, 75):
                        raise RuntimeError(f"DUO display exited with status {shell.child.returncode}")
                    break
                events = update()
                await shell.update(events, snapshot(native, state, rig, cfg["z0"]["login"]))
                try: await asyncio.wait_for(stop.wait(),5)
                except asyncio.TimeoutError: pass
        try:
            await shell.start(ROOT/("duo-shell.exe" if os.name == "nt" else "duo-shell"))
            if not shell.child: print("Dual rig dashboard  http://127.0.0.1:4077/",flush=True)
            await run_workers(run,commands(ROOT,run,cfg),watch,lambda _: None,z0_password=None if cfg["z0"]["pool"].startswith("https://") else cfg["z0"]["password"],
                              device_count=len(devices),on_device_fence=fence,on_start=worker_started, trace=trace,
                              z0_percent=cfg.get("z0_percent", DEFAULT_Z0_PERCENT))
        except (ChildProcessError, RuntimeError, asyncio.TimeoutError) as exc:
            elapsed = time.monotonic()
            for (slot, coin), last in last_fence.items():
                log.error("GPU %d %s last completed handoff: %s", cards[slot][2], coin.upper(),
                          "none this run" if last == start else f"{elapsed-last:.2f} seconds ago")
            log.error("DUO stopped: %s", exc)
            raise
        finally:
            for stamp, text in read_events(tails, state):
                log.info("%s %s", stamp, text)
            await shell.close()
            state["running"]=False
            for c in tails: state[c].update(hs=0,rates=[0]*len(devices),phase="Stopped")
            publish()
        return shell.child is not None and shell.child.returncode == 75 and not stop.is_set()
if __name__=="__main__":
    if asyncio.run(main(json.loads(Path(sys.argv[1]).read_text()),Path(sys.argv[2]).resolve())):
        os.execv(sys.executable, [sys.executable, *sys.argv])
