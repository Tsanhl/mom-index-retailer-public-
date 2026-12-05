"""2026-12-05 最终审查的修正：老虎整个连不上要报、小红书中途停要列出没帖的搜索词、摘要收非致命失败与每周一句、
警报默认开、去重有效期跟着窗口、同日重跑仍带周检一句（run_daily.sh）。"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pipeline  # noqa: E402
from config import SEARCH_KEYWORDS, SECTORS, XHS_BAD_KEYWORDS  # noqa: E402

spec = importlib.util.spec_from_file_location("summary_rf", os.path.join(ROOT, "method", "automation", "summary.py"))
summary = importlib.util.module_from_spec(spec)
spec.loader.exec_module(summary)


def _run(d, **over):
    patches = dict(has_capture=lambda s, *a, **k: False, run_macro_step=lambda *a, **k: None,
                   collect_tiger=lambda *a, **k: {})
    patches.update(over)
    with contextlib.ExitStack() as st:
        st.enter_context(patch.object(pipeline, "DATA_DIR", d))
        for name, fn in patches.items():
            st.enter_context(patch.object(pipeline, name, side_effect=fn))
        st.enter_context(patch.object(pipeline.alerts, "ALERTS_ENABLED", False))
        st.enter_context(contextlib.redirect_stdout(io.StringIO()))
        pipeline.run_pipeline()
    with open(os.path.join(d, "run_manifest.json"), encoding="utf-8") as f:
        return json.load(f)


class TigerOutageTest(unittest.TestCase):
    def test_all_symbols_failing_is_reported(self):
        n = sum(len(v["symbols"]) for v in SECTORS.values())

        def dead_tiger(*a, **k):
            pipeline.TIGER_LAST_STATS.clear()
            for s, cfg in SECTORS.items():
                pipeline.TIGER_LAST_STATS[s] = {"errors": len(cfg["symbols"]), "deduped": 0}
            return {}
        with tempfile.TemporaryDirectory() as d:
            m = _run(d, collect_tiger=dead_tiger)
        self.assertEqual(m["source_modes"]["tiger"], "missing")
        self.assertIn(f"{n}/{n}", m["collection_errors"]["tiger"])

    def test_partial_failure_keeps_http_mode(self):
        def half(*a, **k):
            pipeline.TIGER_LAST_STATS.clear()
            pipeline.TIGER_LAST_STATS["nasdaq"] = {"errors": 1, "seen": 3}
            return {}
        with tempfile.TemporaryDirectory() as d:
            m = _run(d, collect_tiger=half)
        self.assertEqual(m["source_modes"]["tiger"], "http")
        self.assertTrue(m["collection_errors"]["tiger"].startswith("1/"))


class XhsMissingKeywordsTest(unittest.TestCase):
    def test_partial_crawl_lists_missing_keywords(self):
        kws = [k for k in SEARCH_KEYWORDS["xiaohongshu"]["nasdaq"] if k not in XHS_BAD_KEYWORDS]
        when = (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
        posts = {"nasdaq": [{"id": f"xhs_{i}", "title": f"纳指加仓了{i}", "platform": "xiaohongshu", "source_mark": "XHS",
                             "sector": "nasdaq", "keyword": kws[i], "published_at": when} for i in range(2)]}

        def load(source, stats=None, **k):
            if stats is not None:
                stats["sectors"] = ["nasdaq"]
            return posts
        with tempfile.TemporaryDirectory() as d:
            m = _run(d, has_capture=lambda s, *a, **k: s == "xhs", load_capture=load)
        self.assertEqual(m["xhs_missing_keywords"]["nasdaq"], kws[2:])
        self.assertNotIn("us_semis", m["xhs_missing_keywords"])     # 整组没抓到另记缺来源
        self.assertIn({"sector": "us_semis", "source": "XHS"}, m["missing_sources"])


class SummaryExtrasTest(unittest.TestCase):
    DATA = {"latest": {"date": "2026-12-05", "sectors": {}}, "sectors": [{"key": "nasdaq", "name": "美股大盘"}],
            "flow_all": {"label": "偏冲进", "counts": {"rush": 6, "flush": 4}},
            "alerts": [{"message": "NVDA极度看多"}],
            "run_manifest": {"run_id": "r", "xhs_missing_keywords": {"nasdaq": ["纳指抄底", "美股清仓"]},
                             "crawl_funnel": {"crawled": {"total": 10}, "new": 5, "signals": {"attitude": 2}}}}

    def test_alert_first_missing_keywords_and_funnel_in_message(self):
        res = summary.build(self.DATA, extra_issues=["公开看板推送失败（看 log）"])
        md = res["markdown"]
        one = md[md.index("## 一句话"):]
        self.assertLess(one.index("警报"), one.index("整体"))
        self.assertIn("小红书 美股大盘 2 个搜索词没抓到：纳指抄底、美股清仓", md)
        self.assertIn("⚠️ 提醒：", res["message"])
        self.assertIn("公开看板推送失败", res["message"])
        self.assertNotIn("抓回", res["message"])          # 抓取总数只在完整摘要与看板

    def test_note_and_problem_flags(self):
        with tempfile.TemporaryDirectory() as d:
            data = os.path.join(d, "dash.json")
            with open(data, "w", encoding="utf-8") as f:
                json.dump(self.DATA, f, ensure_ascii=False)
            note = os.path.join(d, "note.txt")
            with open(note, "w", encoding="utf-8") as f:
                f.write("回测：记录 2 天，样本不足\n第二行不要\n")
            with contextlib.redirect_stdout(io.StringIO()):
                summary.main(["--data", data, "--out-dir", d, "--quiet", "--note", note, "--note", os.path.join(d, "none.txt"),
                              "--problem", "回测周报失败"])
            with open(os.path.join(d, "2026-12-05.message.txt"), encoding="utf-8") as f:
                msg = f.read()
            with open(os.path.join(d, "2026-12-05.md"), encoding="utf-8") as f:
                md = f.read()
        self.assertNotIn("回测：", msg)                     # 每周一句只放完整摘要
        self.assertIn("回测周报失败", msg)                  # 失败要处理 → 进简讯
        self.assertIn("## 每周检查", md)
        self.assertIn("- 回测：记录 2 天，样本不足", md)
        self.assertNotIn("第二行", md)

    def test_disclaimer_follows_private_folder(self):
        with patch.object(summary, "BACKTEST_DIR", "/nonexistent/backtest recording"):
            self.assertIn("规则未经回测", summary.build(self.DATA)["markdown"])
        with tempfile.TemporaryDirectory() as d, patch.object(summary, "BACKTEST_DIR", d):
            self.assertIn("规则还在回测", summary.build(self.DATA)["markdown"])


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


class RunDailyTest(unittest.TestCase):
    def test_rerun_keeps_weekly_and_reports_problems(self):
        with open(os.path.join(ROOT, "method", "automation", "run_daily.sh"), encoding="utf-8") as f:
            sh = f.read()
        self.assertIn('elif [ -f "method/automation/keyword_reviews/$DAY.md" ]; then', sh)
        self.assertIn('SUM_ARGS+=(--problem "$P")', sh)
        self.assertIn("run_daily 完成 $DAY：非致命问题", sh)
        self.assertLess(sh.index("publish_public.py --push --daily"), sh.index("method/automation/summary.py"))
        self.assertIn('[ -f "$BT" ]', sh)      # 回测资料夹只在私有本机：没有就整步跳过
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(ROOT, "method", "automation", "run_daily.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
