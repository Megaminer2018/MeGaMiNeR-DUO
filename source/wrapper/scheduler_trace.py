"""Bounded, monotonic-clock DUO scheduler and CUDA diagnostics."""
import asyncio
from collections import deque
import ctypes
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import struct
import tempfile
import time

# Matching fixed-size entries in cuda_trace.c. Sequence zero means incomplete.
CUDA_RECORD = struct.Struct("=QQQiiII32s96s")
RING_SIZE = 1024


def read_cuda_ring(path):
    data = path.read_bytes()
    confirm = path.read_bytes()
    records = []
    if len(data) != RING_SIZE * CUDA_RECORD.size or len(confirm) != len(data):
        return records
    for index, values in enumerate(CUDA_RECORD.iter_unpack(data)):
        seq, start, end, gpu, result, tid, correlation, event, operation = values
        offset = index * CUDA_RECORD.size
        if not seq or struct.unpack_from("=Q", confirm, offset)[0] != seq:
            continue
        records.append(dict(seq=seq, start_ns=start, end_ns=end or None, gpu_slot=gpu,
                            result=result, tid=tid, correlation=correlation,
                            event=event.partition(b"\0")[0].decode(errors="replace"),
                            operation=operation.partition(b"\0")[0].decode(errors="replace")))
    return sorted(records, key=lambda row: row["seq"])


class SchedulerTrace:
    def __init__(self, cards, run_dir, log_dir):
        self.run_dir = run_dir
        self.log_dir = log_dir
        self.gpus = []
        self.events = []
        self.dumps = set()
        self.stacks = deque(maxlen=2)
        for pci, uuid, index in cards:
            self.gpus.append(dict(pci=pci, uuid=uuid, index=index, owner=None, previous_owner=None,
                                  pending=[], grant_ns=None, last_handoff=None))
            self.events.append(deque(maxlen=RING_SIZE))

    def record(self, slot, engine, event):
        now = time.monotonic_ns()
        gpu = self.gpus[slot]
        if event == "rx:R":
            gpu["pending"].append(engine)
        elif event == "tx:G":
            gpu["pending"].remove(engine)
            gpu.update(owner=engine, grant_ns=now)
        elif event == "rx:D":
            gpu.update(previous_owner=engine, last_handoff=dict(engine=engine, at_ns=now,
                       duration_ns=now-gpu["grant_ns"]), grant_ns=None, owner=None)
        self.events[slot].append((now, engine, event))

    def sample_stacks(self, roots):
        library = ctypes.CDLL(str(Path(__file__).with_name("duo-stack-trace.so")))
        samples = {}
        for engine, child in roots.items():
            pending = [child.pid]
            while pending:
                pid = pending.pop()
                for path in Path(f"/proc/{pid}/task").glob("*/children"):
                    try:
                        pending.extend(map(int, path.read_text().split()))
                    except FileNotFoundError:
                        pass
                with tempfile.TemporaryFile(dir=self.run_dir) as stream:
                    rc = library.duo_sample(pid, stream.fileno())
                    stream.seek(0)
                    samples[f"{engine}-{pid}"] = dict(result=rc, frames=stream.read().decode(errors="replace"))
        return samples

    async def watch_grants(self, roots):
        # Sample at long holds only. Unwinding a thread briefly pauses that thread.
        # Snapshot in a worker thread so the scheduler continues servicing its sockets.
        while True:
            await asyncio.sleep(1)
            now = time.monotonic_ns()
            held = [(i, g["owner"], g["grant_ns"]) for i, g in enumerate(self.gpus)
                    if g["grant_ns"] is not None and now-g["grant_ns"] > 15_000_000_000]
            if held:
                try:
                    samples = await asyncio.get_running_loop().run_in_executor(None, self.sample_stacks, roots)
                except OSError as error:
                    samples = {"unavailable": str(error)}
                self.stacks.append(dict(at_ns=now, grants=held, processes=samples))
                await asyncio.sleep(8)

    def dump(self, reason, kind="failure"):
        if kind in self.dumps:
            return
        try:
            self.write_dump(reason)
        except (OSError, ValueError) as error:
            logging.error("Could not persist DUO trace: %s", error)
        else:
            self.dumps.add(kind)

    def write_dump(self, reason):
        stamp = time.monotonic_ns()
        states = [dict(g, elapsed_ownership_ns=stamp-g["grant_ns"] if g["grant_ns"] is not None else None,
                       socket_events=list(events)) for g, events in zip(self.gpus, self.events)]
        cuda = {p.name: read_cuda_ring(p) for p in sorted(self.run_dir.glob("cuda-*.ring"))}
        doc = dict(utc=datetime.now(timezone.utc).isoformat(), monotonic_ns=stamp,
                   reason=str(reason), gpus=states, cuda=cuda, host_samples=list(self.stacks))
        with tempfile.NamedTemporaryFile(mode="w", dir=self.log_dir, prefix=".trace-", delete=False) as f:
            json.dump(doc, f, separators=(",", ":"))
            f.flush()
            os.fsync(f.fileno())
        path = self.log_dir / f"scheduler-stall-{stamp}.json"
        os.replace(f.name, path)
        for old in sorted(self.log_dir.glob("scheduler-stall-*.json"), key=lambda f: f.stat().st_mtime_ns)[:-8]:
            old.unlink(missing_ok=True)
