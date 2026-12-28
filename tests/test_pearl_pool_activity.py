from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source" / "wrapper"))
from shell_view import read_events
from status import initial


class PearlPoolActivity(unittest.TestCase):
    def test_utc_lifecycle_jobs_and_receipts(self):
        pools = {"pearl": "ca.pearlski.jetskipool.ai", "z0": "z0.rabidmining.com"}
        state = initial({coin: {"worker": "fixture", "pool": "stratum+tcp://" + host}
                         for coin, host in pools.items()})
        messages = [
            ("session", "authorized Pearl Stratum v2 session encoding=test"),
            ("failover", "Pearl authorized session payee=user"),
            ("session", "received new mining job job_number=3 diff=Some(2000000)"),
            ("share_writer", "share ACCEPTED by pool job_number=3 ack_ms=2.33"),
            ("failover", "Stratum session ended unexpectedly; scheduling reconnect error=private"),
            ("session", "unrelated diagnostic wallet=private"),
        ]
        lines = [f"2026-12-28T00:00:0{i}Z  INFO tominer_stratum::{source}: {msg}"
                 for i, (source, msg) in enumerate(messages)]
        events = list(read_events({"pearl": Mock(poll=lambda: lines),
                                   "z0": Mock(poll=lambda: ["1798416001 CONNECTED user"])}, state))
        pearl = [(t, line) for t, line in events if line.startswith("PEARL ")]
        self.assertEqual(len(pearl), 5)
        self.assertTrue(all(pools["pearl"] in line for _, line in pearl))
        self.assertIn("Connected via Pearl Stratum v2", pearl[0][1])
        self.assertIn("Authorized user session", pearl[1][1])
        self.assertIn("Diff 2.00M", pearl[2][1])
        self.assertIn("ACCEPTED user job #1 GPU — 2.33 ms", pearl[3][1])
        self.assertEqual(pearl[4], ("00:00:04", "PEARL " + pools["pearl"] + "  Pool session ended, reconnect scheduled"))
        self.assertFalse(any("private" in line for _, line in events))
        self.assertTrue(any(pools["z0"] in line for _, line in events))
        self.assertEqual(state["pearl"]["jobs"], 1)
        self.assertEqual(state["pearl"]["user"], [1, 0])
