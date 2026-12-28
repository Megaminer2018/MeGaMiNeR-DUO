"""Regression checks for flight sheets shared by rigs with different GPU inventories."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source" / "wrapper"))
from config import from_sheet
from run import select_cards


class GpuSelection(unittest.TestCase):
    def setUp(self):
        caps = ("8.6", "8.9", "12.0")
        self.cards = [f"GPU-{i}, 0000:{i + 1:02x}:00.0, {caps[i % len(caps)]}, {i}" for i in range(8)]
        self.cards.append("GPU-8, 0000:09:00.0, 7.5, 8")
        self.enterContext(patch.dict(os.environ))
        os.environ.pop("CUDA_VISIBLE_DEVICES", None)
        self.enterContext(patch("run.smi", side_effect=self.inventory))

    def inventory(self, *args):
        if len(args) == 1:
            return "\n".join(reversed(self.cards))
        selector = args[1].removeprefix("GPU-")
        return self.cards[int(selector)]

    def test_default_uses_all_compatible_cards_in_pci_order(self):
        cfg = from_sheet(dict(CUSTOM_TEMPLATE="wallet.prl", CUSTOM_URL="prl.test:123",
                              WORKER_NAME="rig", CUSTOM_USER_CONFIG='{"z0_pool":"z.test:123","z0_login":"acct"}'))
        self.assertEqual([i for _, _, i in select_cards(cfg["gpu"])], list(range(8)))

    def test_subset_and_old_scalar(self):
        self.assertEqual([i for _, _, i in select_cards(["7", "2"])], [2, 7])
        self.assertEqual(select_cards("0")[0][2], 0)
        with self.assertRaisesRegex(ValueError, "same GPU"):
            select_cards(["2", "GPU-2"])
        with self.assertRaisesRegex(ValueError, "RTX 30, 40, or 50"):
            select_cards("8")

    def test_inherited_mask(self):
        with patch.dict(os.environ, CUDA_VISIBLE_DEVICES="4,2"), patch("run.visible_cuda_uuids", return_value={"GPU-2","GPU-4"}):
            self.assertEqual([i for _, _, i in select_cards("all")], [2, 4])
            with self.assertRaisesRegex(ValueError, "outside CUDA_VISIBLE_DEVICES"):
                select_cards("0")
        self.cards = [self.cards[-1]]
        with self.assertRaisesRegex(ValueError, "No supported NVIDIA CUDA"):
            select_cards("all")


if __name__ == "__main__":
    unittest.main()
