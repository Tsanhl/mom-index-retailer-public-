"""tools/capture_receiver.save_capture: overwrite vs merge (2026-12-04)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
from capture_receiver import save_capture  # noqa: E402

NOW = datetime(2026, 12, 4, 9, 0, 0)


def _rows(kw, n, sector="nasdaq"):
    return [{"id": f"{kw}{i}", "keyword": kw, "sector": sector, "title": "t"} for i in range(n)]


class SaveCaptureTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def _load(self):
        with open(os.path.join(self.d, "2026-12-04", "xhs.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_default_overwrites(self):
        save_capture("xhs", _rows("a", 3), capture_dir=self.d, now=NOW)
        save_capture("xhs", _rows("b", 2), capture_dir=self.d, now=NOW)
        self.assertEqual([r["keyword"] for r in self._load()["rows"]], ["b", "b"])

    def test_merge_keeps_checkpoint(self):
        save_capture("xhs", _rows("a", 3), capture_dir=self.d, now=NOW)
        _, total, replaced = save_capture("xhs", _rows("b", 2), merge=True, capture_dir=self.d, now=NOW)
        self.assertEqual((total, replaced), (5, 0))
        doc = self._load()
        self.assertEqual(len(doc["rows"]), 5)
        self.assertEqual([b["rows"] for b in doc["batches"]], [3, 2])

    def test_merge_replaces_recrawled_keyword(self):
        save_capture("xhs", _rows("a", 3) + _rows("b", 2), capture_dir=self.d, now=NOW)
        _, total, replaced = save_capture("xhs", _rows("b", 4), merge=True, capture_dir=self.d, now=NOW)
        self.assertEqual((total, replaced), (7, 2))

    def test_merge_without_file_creates_it(self):
        _, total, _ = save_capture("xhs", _rows("a", 1), merge=True, capture_dir=self.d, now=NOW)
        self.assertEqual(total, 1)

    def test_no_tmp_left(self):
        save_capture("xhs", _rows("a", 1), capture_dir=self.d, now=NOW)
        self.assertEqual(os.listdir(os.path.join(self.d, "2026-12-04")), ["xhs.json"])


if __name__ == "__main__":
    unittest.main()
