"""集中设定（config.py 是唯一来源）、看板数据结构与前端容错、本机看板服务只绑 127.0.0.1、
警报与去重有效期的默认值。全部用 mock／临时目录，不触发真实采集。"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from analyzer import report  # noqa: E402


class ConfigSingleSourceTests(unittest.TestCase):
    def test_sector_names_single_source(self):
        self.assertEqual(list(config.SECTOR_NAMES), list(config.SECTORS))
        self.assertEqual(list(config.SECTORS), ["nasdaq", "us_semis", "ant", "crypto"])

    def test_crypto_sector(self):
        # 用户 2026-12-06：加密货币一组，BTC、ETH 两个子项
        self.assertEqual(config.SECTORS["crypto"]["symbols"], ["BTC", "ETH"])
        self.assertEqual(config.CRYPTO_SECTORS, {"crypto"})
        # 2026-12-13 用户：原有的保留、再加 usMSTR／MSTR、usTQQQ／TQQQ、usSOXL／SOXL
        self.assertEqual(config.GUBA_SECTORS["crypto"]["boards"], ["usIBIT", "usMSTR"])
        self.assertEqual(config.TIGER_SECTORS["crypto"]["symbols"], ["BTC", "ETH", "IBIT", "ETHA", "MSTR"])
        self.assertEqual(config.TIGER_SECTORS["nasdaq"]["symbols"], ["SPY", "QQQ", "TQQQ"])
        self.assertEqual(config.TIGER_SECTORS["ant"]["symbols"], ["ANT"])   # 没设 tiger_symbols：symbols 去掉指数
        self.assertEqual(config.MACRO_TICKERS["crypto"]["symbol"], "BTC-USD")

    def test_expected_sources_from_config(self):
        import pipeline
        self.assertIs(pipeline.EXPECTED_SOURCES, config.EXPECTED_SOURCES)   # 缺来源只在 pipeline 判断
        # 2026-12-04：小红书＋股吧
        self.assertEqual(config.EXPECTED_SOURCES["ant"], {"XHS", "GUBA"})
        self.assertEqual(config.EXPECTED_SOURCES["nasdaq"], {"XHS", "GUBA"})

    def test_guba_sectors_from_config(self):
        from collectors.guba_collector import SECTORS
        # 2026-12-04：股吧用东财美股吧，顺序为小红书 → 股吧。
        self.assertEqual(SECTORS, config.GUBA_SECTORS)
        self.assertEqual(config.COLLECTION_ORDER, ["xiaohongshu", "guba", "tiger"])  # 2026-12-04 加老虎社区（第三）
        self.assertEqual(SECTORS["ant"]["boards"], ["usANT"])
        self.assertEqual(SECTORS["nasdaq"]["boards"], ["usQQQ", "usSPY", "usTQQQ"])
        self.assertNotIn("nvda", SECTORS)

    def test_search_keywords_from_config(self):
        # 2026-12-04：只有小红书用搜寻词（股吧按代码分吧）。
        self.assertEqual(list(config.SEARCH_KEYWORDS), ["xiaohongshu"])
        kw = config.SEARCH_KEYWORDS["xiaohongshu"]
        self.assertEqual(list(kw), list(config.SECTORS))
        self.assertIn("加仓纳指", kw["nasdaq"])
        self.assertIn("半导体抄底", kw["us_semis"])

    def test_crawl_plan_rounds_and_trials(self):
        from tools.crawl_plan import plan
        jobs = plan()
        trials = {
            "nasdaq": ["纳指被套", "美股亏麻", "美股空仓"],
            "us_semis": ["英伟达加仓", "英伟达割肉", "SOXL抄底"],
            "ant": ["ANT割肉", "ANT抄底", "ANT还能买吗"],
            "crypto": ["比特币被套", "比特币割肉", "币圈抄底"],
        }
        words = jobs["xhs"]
        self.assertEqual(len(words), 61)
        self.assertEqual(len(set(map(tuple, words))), len(words))
        self.assertEqual([s for s, _ in words[:52]], list(trials) * 13)
        for sector, trial in trials.items():
            group = [word for s, word in words if s == sector]
            self.assertEqual(group, config.SEARCH_KEYWORDS["xiaohongshu"][sector])
            self.assertEqual(group[3:8:2], trial)
        self.assertEqual(jobs["xhs_comment_notes"], 3)

    def test_rounds_skip_disabled_words_and_keep_long_tail(self):
        from tools.crawl_plan import plan
        groups = {"a": ["ANT清仓", "甲"], "b": [], "c": [str(i) for i in range(100)]}
        with patch.dict(config.SEARCH_KEYWORDS, xiaohongshu=groups):
            self.assertEqual(plan()["xhs"], [["a", "甲"]] + [["c", str(i)] for i in range(100)])

    def test_board_page_limits(self):
        from tools import crawl_plan
        for default in (2, 4):
            with patch.object(crawl_plan, "GUBA_PAGES", default):
                pages = {j["board"]: j["pages"] for j in crawl_plan.plan()["guba"]}
            self.assertEqual(len(pages), 11)
            self.assertEqual([pages.pop(b) for b in ("usNVDA", "usAMD", "usANT")], [3, 3, 6])
            self.assertEqual(set(pages.values()), {default})

    def test_platform_marks_single_source(self):
        from collectors.common import PLATFORM_MARK
        self.assertEqual(PLATFORM_MARK, config.PLATFORM_MARKS)
        self.assertEqual(config.PLATFORM_MARKS,
                         {"guba": "GUBA", "xiaohongshu": "XHS", "tiger": "TIGER", "xhs_comment": "XHS评论"})

    def test_sectors_for_dashboard(self):
        sectors = config.sectors_for_dashboard()
        self.assertEqual([s["key"] for s in sectors], list(config.SECTORS))
        self.assertEqual(sectors[0]["name"], "美股大盘")
        self.assertEqual(sectors[0]["color"], "#06b6d4")
        self.assertEqual(sectors[1]["expected_sources"], ["XHS", "GUBA"])


class DashboardBaseTests(unittest.TestCase):
    def test_dashboard_base_structure(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = report.dashboard_base({"nasdaq": {"flow": {"label": "冲进"}, "voices": {"greed": [], "panic": []}}},
                                         "2026-12-04", tmp)
        self.assertEqual(set(data), {"latest", "data_notice", "sectors", "macro", "ant_macro_note"})
        self.assertEqual(data["latest"], {"date": "2026-12-04", "sectors": {
            "nasdaq": {"flow": {"label": "冲进"}, "voices": {"greed": [], "panic": []}}}})
        self.assertIsNone(data["macro"])   # 临时目录没有宏观档
        self.assertEqual([s["key"] for s in data["sectors"]], list(config.SECTORS))
        self.assertIn("真实", data["data_notice"])


class DashboardHtmlTests(unittest.TestCase):
    def test_more_keeps_only_four_parts(self):
        # 2026-12-04 用户：「更多」只留原声、搜索词命中率、运行资料；宏观收市价对照直接显示（在「更多」之前、不收起）。
        html = (ROOT / "frontend" / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn("<summary>更多：原声、搜索词命中率、运行资料</summary>", html)
        self.assertLess(html.index('id="macro"'), html.index('<details class="more"'))
        for kept in ("id=\"macro\"", "id=\"voices\"", "id=\"keyword-yield\"", "id=\"run-info\""):
            self.assertIn(kept, html)
        self.assertIn("escapeHtml", html)
        # 删函数时曾误删夹在中间的常量，页面报 FLOW_NAMES is not defined
        self.assertIn("const FLOW_NAMES", html)
        self.assertIn("const FLAG_NAMES", html)

    def test_dashboard_reads_config_sectors(self):
        html = (ROOT / "frontend" / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn("data.sectors", html)

    def test_dashboard_tolerates_missing_alerts(self):
        html = (ROOT / "frontend" / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn("data.alerts || []", html)



class DashboardDynamicTests(unittest.TestCase):
    """看板动态化与运行资讯。"""

    def setUp(self):
        self.html = (ROOT / "frontend" / "dashboard.html").read_text(encoding="utf-8")

    def test_dynamic_renders_present(self):
        for name in ("renderRunInfo", "renderFooter", "renderMacro", "renderVoices",
                     "renderKeywordYield", "SECTOR_INFO", "getElementById('run-info')"):
            self.assertIn(name, self.html)

    def test_run_info_tolerates_missing_manifest(self):
        self.assertIn("暂无运行纪录", self.html)

    def test_footer_reads_data_notice(self):
        self.assertIn("data-notice", self.html)
        self.assertIn("data.data_notice", self.html)

    def test_sectors_carry_symbols(self):
        sectors = config.sectors_for_dashboard()
        self.assertEqual(sectors[1]["symbols"], ["SOXX", "SMH", "AMD", "NVDA"])

    def test_manifest_summary_has_by_source(self):
        import pipeline
        summary = pipeline._manifest_summary({
            "run_id": "20261202T000000", "started_at": "2026-12-02T00:00:00",
            "status": "success",
            "counts": {"total": 10,
                       "by_source": {"XHS": 6, "GUBA": 4}},
            "missing_sources": [], "guba_verification_errors": 0,
            "alerts_fired": 0, "alerts_enabled": False,
            "raw_file": "2026-12-02T00-00-00.jsonl",
        })
        self.assertEqual(summary["by_source"], {"XHS": 6, "GUBA": 4})
        self.assertEqual(summary["total_posts"], 10)


class GitignoreTests(unittest.TestCase):
    def test_gitignore_covers_local_data(self):
        # data/ 不入库（每周资料库只有数字的档例外）；这里查 git 实际是否忽略，不查逐行写法。
        import subprocess
        for name in ("data/run_manifest.json", "data/run_manifest_history.jsonl", "data/alerts_latest.json",
                     "data/alert_history.jsonl", "data/dedup_seen.json", "data/raw/x.jsonl"):
            r = subprocess.run(["git", "check-ignore", "-q", name], cwd=ROOT)
            self.assertEqual(r.returncode, 0, name)
        # 每周总检资料库（2026-12-13）：含帖子原话的不入库，只有数字的入私有仓库
        db = "data/weekly review - database/"
        for name, ignored in ((db + "gold.csv", True), (db + "12-07-2026 - 12-13-2026/1. precision recall/recall/sample.csv", True),
                              (db + "12-07-2026 - 12-13-2026/1. precision recall/precision/report.md", True),
                              (db + "index.md", False), (db + "trend.md", False), (db + "history.jsonl", False),
                              (db + "12-07-2026 - 12-13-2026/2. vs market/report.md", False),
                              (db + "12-07-2026 - 12-13-2026/2. vs market/note.txt", False),
                              (db + "12-07-2026 - 12-13-2026/2. vs market/sample.csv", True),
                              (db + "12-07-2026 - 12-13-2026/notes.md", True)):
            r = subprocess.run(["git", "check-ignore", "-q", "--no-index", name], cwd=ROOT)
            self.assertEqual(r.returncode == 0, ignored, name)



class ServerTests(unittest.TestCase):
    def test_binds_localhost_without_cors(self):
        from frontend import server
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


class DefaultsTest(unittest.TestCase):
    def _py(self, code, **env):
        e = {k: v for k, v in os.environ.items() if k not in ("ALERTS_ENABLED", "POST_MAX_AGE_DAYS")}
        e.update(env)
        return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=e, capture_output=True, text=True).stdout.strip()

    def test_alerts_on_by_default_and_off_with_zero(self):
        # .env 若写了 ALERTS_ENABLED 会覆盖默认：这里只验「环境变量为 0 → 关」与源码默认值是 1
        self.assertEqual(self._py("import alerts; print(alerts.ALERTS_ENABLED)", ALERTS_ENABLED="0"), "False")
        with open(os.path.join(ROOT, "alerts.py"), encoding="utf-8") as f:
            self.assertIn('os.environ.get("ALERTS_ENABLED", "1")', f.read())

    def test_dedup_ttl_longer_than_window(self):
        self.assertEqual(self._py("import config; print(config.DEDUP_TTL_DAYS)", POST_MAX_AGE_DAYS="10"), "11")
        self.assertEqual(self._py("import config; print(config.DEDUP_TTL_DAYS)", POST_MAX_AGE_DAYS="7"), "8")


if __name__ == "__main__":
    unittest.main()
