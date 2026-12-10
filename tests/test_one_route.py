"""只有一条路（用户 2026-12-04：「只要一条路」）：小红书、股吧都只用今日 Chrome 抓取档，
老虎在 pipeline 里 HTTP 读；没有抓取档的来源记缺来源，不补、不回退。"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pipeline  # noqa: E402
from collectors.guba_collector import missing_boards  # noqa: E402


def _run(d):
    with patch.object(pipeline, "DATA_DIR", d), \
         patch.object(pipeline, "has_capture", return_value=False), \
         patch.object(pipeline, "run_macro_step", return_value=None), \
         patch.object(pipeline, "collect_tiger", return_value={}), \
         patch.object(pipeline.alerts, "ALERTS_ENABLED", False), \
         contextlib.redirect_stdout(io.StringIO()):
        pipeline.run_pipeline()
    return json.load(open(os.path.join(d, "run_manifest.json"), encoding="utf-8"))


class OneRouteTests(unittest.TestCase):
    def test_no_capture_means_missing_not_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            m = _run(d)
        self.assertIn({"sector": "ant", "source": "XHS"}, m["missing_sources"])
        self.assertIn({"sector": "ant", "source": "GUBA"}, m["missing_sources"])
        self.assertEqual(m["source_modes"], {"xhs": "missing", "guba": "missing", "tiger": "http"})

    def test_no_http_or_raw_fallback_left(self):
        src = open(os.path.join(ROOT, "pipeline.py"), encoding="utf-8").read()
        for gone in ("collect_guba", "_guba_from_today_raw", "VERIFICATION_ERROR_SECTORS", "guba_fallback"):
            self.assertNotIn(gone, src)
        guba = open(os.path.join(ROOT, "collectors", "guba_collector.py"), encoding="utf-8").read()
        self.assertNotIn("import requests", guba)

    def test_missing_boards(self):
        rows = [{"sector": "us_semis", "keyword": "usNVDA"}, {"sector": "nasdaq", "keyword": "usQQQ"},
                {"sector": "nasdaq", "keyword": "usSPY"}, {"sector": "ant", "keyword": "usANT"}]
        miss = missing_boards(rows)
        self.assertNotIn("nasdaq", miss)
        self.assertIn("usAMD", miss["us_semis"])
        self.assertNotIn("usNVDA", miss["us_semis"])


class CaptureCollectorTests(unittest.TestCase):
    def test_load_capture_xhs(self):
        # 2026-12-04：X 已移除，capture 只剩小红书（xhs）。
        from collectors import capture_collector as cc
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "capture", "2026-12-03"))
            rows = [{"sector": "ant", "keyword": "Anthropic股票", "id": "1", "title": "ANT 梭哈了", "likes": "1.2万", "author": "a1"},
                    {"sector": "ant", "keyword": "ANT股票", "id": "1", "title": "ANT 梭哈了"},
                    {"sector": "ant", "keyword": "ANT股票", "id": "2", "title": ""},
                    {"sector": "bogus", "keyword": "x", "id": "3", "title": "t"},
                    {"sector": "nasdaq", "keyword": "纳指", "id": "abd", "title": "没赞的帖", "likes": "Like"},
                    {"sector": "ant", "keyword": "ANT清仓", "id": "9", "title": "宣宣清仓福袋~"}]
            with open(os.path.join(d, "capture", "2026-12-03", "xhs.json"), "w", encoding="utf-8") as f:
                json.dump({"rows": rows}, f, ensure_ascii=False)
            self.assertTrue(cc.has_capture("xhs", "2026-12-03", d))
            self.assertFalse(cc.has_capture("x", "2026-12-03", d))
            st = {}
            out = cc.load_capture("xhs", "2026-12-03", d, stats=st)
        # bogus 丢弃、无标题丢弃，数目记入 stats（旧 nvda→us_semis 映射已于 2026-12-04 删）。
        self.assertEqual(sorted(out), ["ant", "nasdaq"])
        self.assertEqual(len(out["ant"]), 1)
        self.assertEqual(out["ant"][0]["found_keywords"], ["Anthropic股票", "ANT股票"])
        # 停用词（config.XHS_BAD_KEYWORDS，如 ANT清仓 多是购物帖）的列丢弃并计数。
        by_sector = st.pop("rows_by_sector")
        self.assertEqual(sum(by_sector.values()), 6)                      # 各组抓回列数（整体扣加密货币组用）
        self.assertEqual(by_sector["bogus"], 1)
        self.assertEqual(st, {"rows_total": 6, "dropped_unknown_sector": 1,
                              "dropped_empty": 1, "dropped_bad_keyword": 1, "deduped": 1,
                              "sectors": ["ant", "nasdaq"]})
        p = out["ant"][0]
        self.assertEqual((p["id"], p["source_mark"], p["likes"], p["author"]),
                         ("xhs_1", "XHS", 12000, "a1"))
        self.assertEqual(out["nasdaq"][0]["likes"], 0)
        self.assertEqual(p["url"], "https://www.xiaohongshu.com/explore/1")


if __name__ == "__main__":
    unittest.main()
