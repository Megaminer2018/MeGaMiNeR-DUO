"""Exercise both native scheduler clients on two synthetic GPU slots, without CUDA."""
import asyncio
import os
from pathlib import Path
import subprocess
import sys
import tempfile

RUST = """
mod device_turn;
use device_turn::DeviceTurn;
fn main() {
    let threads: Vec<_> = (0..2).map(|slot| std::thread::spawn(move || {
        let mut lane = DeviceTurn::connect(slot).expect("missing scheduler");
        loop {
            lane.acquire();
            std::thread::sleep(std::time::Duration::from_millis(3));
            lane.release();
        }
    })).collect();
    for thread in threads { thread.join().unwrap(); }
}
"""


async def test(package, temp):
    sys.path.insert(0, str(package))
    from workers import run_workers
    client = temp / "client.rs"
    client.write_text(RUST)
    source = Path(__file__).resolve().parents[2]/"source/platform/windows/device_turn.rs"
    (temp / "device_turn.rs").write_bytes(source.read_bytes())
    exe = temp / ("client.exe" if os.name == "nt" else "client")
    subprocess.run(["rustc","+1.99.0",client,"-o",exe], check=True)
    counts = {(slot,coin):0 for slot in range(2) for coin in ("pearl","z0")}
    ready = asyncio.Event()

    def complete(slot, coin):
        counts[slot,coin] += 1
        if min(counts.values()) >= 2:
            ready.set()

    await asyncio.wait_for(run_workers(temp,{c:[exe] for c in ("pearl","z0")},
        ready.wait,lambda _:None,device_count=2,on_device_fence=complete,z0_percent=7),30)
    if min(counts.values()) < 2:
        raise AssertionError("Both native clients must exchange grants on both slots")
    print("Two-slot native scheduler exchange passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        asyncio.run(test(Path(sys.argv[1]).resolve(), Path(temp)))
