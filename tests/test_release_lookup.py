import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/publish.py"
find_release = runpy.run_path(str(SCRIPT))["find_release"]

class DraftLookupTests(unittest.TestCase):
    def test_delayed_draft_is_reused(self):
        draft = {"id": 1, "draft": True}
        query = Mock(side_effect=[[], [], [draft]])
        with patch.dict(find_release.__globals__, releases=query), patch("time.sleep"):
            self.assertEqual(find_release("v1.0.17"), [draft])
        self.assertEqual(query.call_count, 3)

    def test_absent_release_has_bounded_lookup(self):
        query = Mock(return_value=[])
        with patch.dict(find_release.__globals__, releases=query), patch("time.sleep"):
            self.assertEqual(find_release("v1.0.17"), [])
        self.assertEqual(query.call_count, 5)
