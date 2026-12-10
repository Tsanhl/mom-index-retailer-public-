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
        self.assertEqual(config.GUBA_SECTORS["crypto"]["boards"], ["usIBIT"])
        self.assertEqual(config.TIGER_SECTORS["crypto"]["symbols"], ["BTC", "ETH", "IBIT", "ETHA"])
        self.assertEqual(config.TIGER_SECTORS["nasdaq"]["symbols"], ["SPY", "QQQ"])   # 没设 tiger_symbols：symbols 去掉指数
        self.assertEqual(config.MACRO_TICKERS["crypto"]["symbol"], "BTC-USD")
        self.assertEqual(len(config.SEARCH_KEYWORDS["xiaohongshu"]["crypto"]), 10)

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
        self.assertEqual(SECTORS["nasdaq"]["boards"], ["usQQQ", "usSPY"])
        self.assertNotIn("nvda", SECTORS)

    def test_search_keywords_from_config(self):
        # 2026-12-04：只有小红书用搜寻词（股吧按代码分吧）。
        self.assertEqual(list(config.SEARCH_KEYWORDS), ["xiaohongshu"])
        kw = config.SEARCH_KEYWORDS["xiaohongshu"]
        self.assertEqual(list(kw), list(config.SECTORS))
        self.assertIn("加仓纳指", kw["nasdaq"])
        self.assertIn("半导体抄底", kw["us_semis"])

    def test_platform_marks_single_source(self):
        from collectors.common import PLATFORM_MARK
        self.assertEqual(PLATFORM_MARK, config.PLATFORM_MARKS)
        self.assertEqual(config.PLATFORM_MARKS,
                         {"guba": "GUBA", "xiaohongshu": "XHS", "tiger": "TIGER"})

    def test_sectors_for_dashboard(self):
        sectors = config.sectors_for_dashboard()
        self.assertEqual([s["key"] for s in sectors], list(config.SECTORS))
        self.assertEqual(sectors[0]["name"], "美股大盘")
        self.assertEqual(sectors[0]["color"], "#06b6d4")
        self.assertEqual(sectors[1]["expected_sources"], ["XHS", "GUBA"])


class IndexRemovedTests(unittest.TestCase):
    """2026-12-04 用户：「宝妈指数删掉」。"""

    def test_index_code_and_settings_gone(self):
        self.assertFalse((ROOT / "analyzer" / "index_calculator.py").exists())
        for name in ("INDEX_WEIGHTS", "INDEX_BANDS", "BANDS", "BUY_SELL_HEAT_SCALE", "NEWBIE_SCORE_THRESHOLD"):
            self.assertFalse(hasattr(config, name), name)
        src = (ROOT / "pipeline.py").read_text(encoding="utf-8")
        for gone in ("compute_sector_with_sources", "add_record", "history.json\")", "\"indices\""):
            self.assertNotIn(gone, src)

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
        # 2026-12-04 用户：「更多」只留宏观行情、原声、搜索词命中率、运行资料；
        # 宝妈指数卡片／走势图／图例、其他标的、样本文本示例都从看板拿掉。
        html = (ROOT / "frontend" / "dashboard.html").read_text(encoding="utf-8")
        # 2026-12-04 再改：宏观收市价对照直接显示（在「更多」之前、不收起）。
        self.assertIn("<summary>更多：原声、搜索词命中率、运行资料</summary>", html)
        self.assertLess(html.index('id="macro"'), html.index('<details class="more"'))
        for gone in ("id=\"cards\"", "id=\"charts\"", "id=\"legend\"", "id=\"spotted\"", "id=\"top-posts\"",
                     "renderCards", "renderCharts", "参考：宝妈指数"):
            self.assertNotIn(gone, html)
        for kept in ("id=\"macro\"", "id=\"voices\"", "id=\"keyword-yield\"", "id=\"run-info\""):
            self.assertIn(kept, html)
        self.assertIn("escapeHtml", html)
        # 删函数时曾误删夹在中间的常量，页面报 FLOW_NAMES is not defined
        self.assertIn("const FLOW_NAMES", html)
        self.assertIn("const FLAG_NAMES", html)

    def test_dashboard_reads_config_sectors(self):
        html = (ROOT / "frontend" / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn("data.sectors", html)
        # 2026-12-04 清理：指数区间、卡片渐变已不上看板
        for gone in ("let BANDS", "bandFor", "SECTOR_GRADIENTS"):
            self.assertNotIn(gone, html)

    def test_dashboard_tolerates_missing_alerts(self):
        html = (ROOT / "frontend" / "dashboard.html").read_text(encoding="utf-8")
        self.assertIn("data.alerts || []", html)



class DashboardDynamicTests(unittest.TestCase):
    """看板动态化与运行资讯。"""

    def setUp(self):
        self.html = (ROOT / "frontend" / "dashboard.html").read_text(encoding="utf-8")

    def test_no_hardcoded_sector_cards_charts_legend(self):
        for fragment in ("chart-nasdaq", "chart-gold", "chart-cpo",
                         "chart-semiconductor", "chart-ant", "chart-nvda",
                         "legend-dot nasdaq", "card.nasdaq", "card.gold"):
            self.assertNotIn(fragment, self.html)

    def test_dynamic_renders_present(self):
        for name in ("renderRunInfo", "renderFooter", "renderMacro", "renderVoices",
                     "renderKeywordYield", "SECTOR_INFO", "getElementById('run-info')"):
            self.assertIn(name, self.html)

    def test_run_info_tolerates_missing_manifest(self):
        self.assertIn("暂无运行纪录", self.html)
        for gone in ("record_kind", "混合记录警告", "provenance", "synthetic"):
            self.assertNotIn(gone, self.html)

    def test_footer_dynamic_not_hardcoded_synthetic(self):
        self.assertIn("data-notice", self.html)
        self.assertIn("data.data_notice", self.html)
        # 页尾不再写死「当前展示为脱敏合成数据」。
        self.assertNotIn("当前展示为脱敏合成数据", self.html)

    def test_sectors_carry_symbols(self):
        sectors = config.sectors_for_dashboard()
        self.assertNotIn("gradient", sectors[0])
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


class AuditFollowUpTests(unittest.TestCase):
    """2026-12-02 审计跟进：xhs_posts.json 不再被写入、.gitignore 覆盖衍生档。"""

    def test_removed_collectors_are_gone(self):
        # 2026-12-04：X／小红书 API／Playwright 采集器已移入垃圾桶。
        for name in ("x_collector.py", "x_playwright.py", "xhs_collector.py",
                     "xhs_playwright.py", "anti_detection.py"):
            self.assertFalse((ROOT / "collectors" / name).exists(), name)

    def test_gitignore_covers_local_data(self):
        # 2026-12-06：.gitignore 以整个 data/ 排除；这里查 git 实际是否忽略，不查逐行写法。
        import subprocess
        for name in ("data/run_manifest.json", "data/run_manifest_history.jsonl", "data/alerts_latest.json",
                     "data/alert_history.jsonl", "data/dedup_seen.json", "data/raw/x.jsonl"):
            r = subprocess.run(["git", "check-ignore", "-q", name], cwd=ROOT)
            self.assertEqual(r.returncode, 0, name)

    def test_workflow_has_no_stale_x_tomorrow(self):
        text = (ROOT / "method" / "WORKFLOW.md").read_text(encoding="utf-8")
        self.assertNotIn("明日再做，现已暂停", text)
        self.assertNotIn("backup-ant-group/", text)
        self.assertNotIn("X（明日）", text)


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
