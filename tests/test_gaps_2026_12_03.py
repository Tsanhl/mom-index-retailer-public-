"""2026-12-03 審查待決 1–4 號修正的測試。"""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import MagicMock, patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "frontend"))

import config  # noqa: E402


class SearchWordTests(unittest.TestCase):
    def test_no_bare_claude_and_no_x(self):
        # 2026-12-04：X 已移除；小紅書 ant 搜尋詞只搜股票相關，不搜「Claude」單詞。
        self.assertNotIn("x", config.SEARCH_KEYWORDS)
        self.assertNotIn("Claude", config.SEARCH_KEYWORDS["xiaohongshu"]["ant"])


class ServerTests(unittest.TestCase):
    def test_binds_localhost_without_cors(self):
        import server
        env = {k: v for k, v in os.environ.items() if k != "MOTIVE_HOST"}
        with patch.dict(os.environ, env, clear=True):
            httpd = server.make_server(0)
        try:
            self.assertEqual(httpd.server_address[0], "127.0.0.1")
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            port = httpd.server_address[1]
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/dashboard.html", timeout=5) as r:
                self.assertEqual(r.status, 200)
                self.assertIsNone(r.headers.get("Access-Control-Allow-Origin"))
            # 2026-12-05 审查：刚下载的副本还没跑过 pipeline，data/ 是空的 → 404 才对；有档时要 200。
            if os.path.exists(os.path.join(server.DATA_DIR, "dashboard_data.json")):
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/data/dashboard_data.json", timeout=5) as r:
                    self.assertEqual(r.status, 200)
            else:
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/data/dashboard_data.json", timeout=5)
                self.assertEqual(cm.exception.code, 404)
        finally:
            httpd.shutdown()
            httpd.server_close()


def _post(pid, platform, sector, title):
    from collectors.common import normalize_post
    return normalize_post({"id": pid, "title": title}, platform, sector)


class MissingSourceAfterDedupTests(unittest.TestCase):
    """股吧列表頁全為前兩日已見帖時，manifest 與看板同樣報缺 GUBA。"""

    def test_manifest_uses_post_dedup_sources(self):
        import pipeline
        from collectors.common import save_seen, load_seen, dedupe_posts_cross_day
        from datetime import date, timedelta
        # 2026-12-04：股吧帖全為前一日已見帖 → 去重後報缺 GUBA。
        guba = [_post(f"g{i}", "guba", "nasdaq", f"美股吧帖 {i}") for i in range(3)]
        xhs = [_post(f"x{i}", "xiaohongshu", "nasdaq", f"美股还能买吗{i}") for i in range(2)]
        with tempfile.TemporaryDirectory() as d:
            seen = load_seen(d)
            _, seen = dedupe_posts_cross_day(guba, seen, today=date.today() - timedelta(days=1))
            save_seen(d, seen, today=date.today() - timedelta(days=1))
            empty = os.path.join(d, "guba_rows.json")
            with open(empty, "w", encoding="utf-8") as f:
                json.dump({"rows": []}, f)
            with patch.object(pipeline, "DATA_DIR", d), \
                 patch.object(pipeline, "has_capture", return_value=True), \
                 patch.object(pipeline, "load_capture", return_value={"nasdaq": xhs}), \
                 patch.object(pipeline, "capture_path", return_value=empty), \
                 patch.object(pipeline, "guba_from_capture", return_value={"nasdaq": guba}), \
                 patch.object(pipeline, "run_macro_step", return_value=None), \
                 patch.object(pipeline, "collect_tiger", return_value={}), \
                 patch.object(pipeline.alerts, "ALERTS_ENABLED", False):
                pipeline.run_pipeline()
            m = json.load(open(os.path.join(d, "run_manifest.json"), encoding="utf-8"))
        self.assertNotIn({"sector": "nasdaq", "source": "GUBA"}, m["missing_sources_collected"])
        self.assertIn({"sector": "nasdaq", "source": "GUBA"}, m["missing_sources"])
        self.assertEqual(m["dedup_cross_day"]["filtered_by_sector"]["nasdaq"], 3)



class CaptureCollectorTests(unittest.TestCase):
    def test_load_capture_xhs(self):
        # 2026-12-04：X 已移除，capture 只剩小紅書（xhs）。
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
        # bogus 丟棄、無標題丟棄，數目記入 stats（舊 nvda→us_semis 映射已於 2026-12-04 刪）。
        self.assertEqual(sorted(out), ["ant", "nasdaq"])
        self.assertEqual(len(out["ant"]), 1)
        self.assertEqual(out["ant"][0]["found_keywords"], ["Anthropic股票", "ANT股票"])
        # 停用词（config.XHS_BAD_KEYWORDS，如 ANT清仓 多是购物帖）的列丢弃并计数。
        self.assertEqual(st, {"rows_total": 6, "dropped_unknown_sector": 1,
                              "dropped_empty": 1, "dropped_bad_keyword": 1, "deduped": 1,
                              "sectors": ["ant", "nasdaq"]})
        p = out["ant"][0]
        self.assertEqual((p["id"], p["source_mark"], p["likes"], p["author"]),
                         ("xhs_1", "XHS", 12000, "a1"))
        self.assertEqual(out["nasdaq"][0]["likes"], 0)
        self.assertEqual(p["url"], "https://www.xiaohongshu.com/explore/1")


class EmotionAndVoicesTests(unittest.TestCase):
    """2026-12-03 用戶目標：人的情緒與進場意欲（原聲展示）。"""

    def test_screenshot_examples(self):
        from analyzer.rule_analyzer import analyze_post
        cases = [("外卖挣了9k刀，准备梭哈$ANT", 1, True), ("谁说ANT不能买？这可太能买了", 1, True),
                 ("110追进Anthropic现在到82我裂开了啊", -1, False),
                 ("反指标日记｜Ant上市，来一根大阴线亏麻了", -1, False),
                 ("Ant你们自己玩吧！我止损跑路了", -1, False), ("Anthropic 是什么公司", 0, False)]
        for text, sign, entry in cases:
            r = analyze_post({"id": text, "title": text}, "ant")
            self.assertEqual((r.emotion > 0) - (r.emotion < 0), sign, text)
            self.assertEqual(r.entry_intent, entry, text)
            self.assertTrue(-100 <= r.emotion <= 100)

    def test_voices_in_sector_output(self):
        from analyzer.rule_analyzer import analyze_post
        from analyzer.report import voices
        posts = [{"id": "a", "title": "准备梭哈ANT", "likes": 180, "author": "u1", "platform": "xiaohongshu"},
                 {"id": "b", "title": "追进现在裂开了亏麻了", "likes": 13, "platform": "xiaohongshu"},
                 {"id": "c", "title": "ANT 今天走势", "platform": "guba"}]
        res = [analyze_post(p, "ant") for p in posts]
        v = voices(res)
        self.assertEqual((len(v["greed"]), len(v["panic"])), (1, 1))
        self.assertEqual(v["greed"][0]["author"], "u1")
        self.assertEqual(v["greed"][0]["likes"], 180)
        self.assertTrue(v["greed"][0]["entry"])
        self.assertLess(v["panic"][0]["emotion"], 0)


class SymbolTests(unittest.TestCase):
    """帖里提到的代码（analyzer/symbols.py；个股表用）。"""

    def test_extract_symbols(self):
        from analyzer.symbols import extract_symbols
        self.assertEqual(extract_symbols("准备梭哈$pltr 和 英伟达"), {"PLTR", "NVDA"})
        self.assertEqual(extract_symbols("AI CEO says I should buy"), set())
        self.assertEqual(extract_symbols("$BTC crashing, TSLA too"), {"TSLA"})


if __name__ == "__main__":
    unittest.main()
