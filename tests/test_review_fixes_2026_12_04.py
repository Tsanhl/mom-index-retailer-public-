"""2026-12-04 全项目审查后的修正：计数去重、股吧验证页后备、无真实帖也报缺来源。"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import alerts  # noqa: E402
import pipeline  # noqa: E402


def _p(pid, platform, sector):
    return {"id": pid, "platform": platform, "source_mark": {"guba": "GUBA", "xiaohongshu": "XHS"}[platform],
            "sector": sector, "title": "t" + pid}


class CountTests(unittest.TestCase):
    def test_total_counts_cross_sector_post_once(self):
        c = pipeline._count_posts({"nasdaq": [_p("a", "xiaohongshu", "nasdaq"), _p("b", "guba", "nasdaq")],
                                   "us_semis": [_p("a", "xiaohongshu", "us_semis")]})
        self.assertEqual((c["total"], c["sector_sum"]), (2, 3))
        self.assertEqual(c["by_source"], {"XHS": 1, "GUBA": 1})
        self.assertEqual(c["by_sector"], {"nasdaq": 2, "us_semis": 1})


if __name__ == "__main__":
    unittest.main()
