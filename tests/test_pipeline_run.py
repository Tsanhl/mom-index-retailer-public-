"""pipeline 一次运行：运行纪录（run_manifest）字段与计数、缺来源（去重后算）、老虎连不上、
小红书没帖的搜索词、看板只读 data/。全部用 mock／临时目录，不触发真实采集。"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pipeline  # noqa: E402
from frontend import server as frontend_server  # noqa: E402
from config import SEARCH_KEYWORDS, TIGER_SECTORS, XHS_BAD_KEYWORDS  # noqa: E402


class TestRunManifest(unittest.TestCase):
    def test_count_posts(self):
        posts = {
            "nasdaq": [{"source_mark": "GUBA"}, {"source_mark": "XHS"}],
            "ant": [{"source_mark": "GUBA"}],
        }
        counts = pipeline._count_posts(posts)
        self.assertEqual(counts["total"], 3)
        self.assertNotIn("synthetic", counts)
        self.assertEqual(counts["by_source"], {"GUBA": 2, "XHS": 1})

    def test_missing_sources_detected(self):
        posts = {"nasdaq": [{"source_mark": "GUBA"}]}  # 2026-12-04：来源为 XHS＋GUBA
        missing = pipeline._missing_sources(posts)
        self.assertIn({"sector": "nasdaq", "source": "XHS"}, missing)
        self.assertIn({"sector": "ant", "source": "XHS"}, missing)
        self.assertIn({"sector": "ant", "source": "GUBA"}, missing)
        self.assertNotIn({"sector": "nasdaq", "source": "GUBA"}, missing)

    def test_write_manifest_fields(self):
        manifest = {
            "run_id": "20261202T000000",
            "started_at": "2026-12-02T00:00:00",
            "ended_at": "2026-12-02T00:00:10",
            "duration_seconds": 10.0,
            "status": "success",
            "failed_step": None,
            "error": None,
            "alerts_enabled": False,
            "counts": {"total": 3,
                       "by_source": {}, "by_sector": {}, "by_source_sector": {}},
            "missing_sources": [{"sector": "gold", "source": "XHS"}],
            "collection_errors": {},
            "guba_missing_boards": {"gold": ["usGLD"]},
            "raw_file": "2026-12-02T00-00-00.jsonl",
            "alerts_fired": 0,
        }
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(pipeline, "DATA_DIR", tmp):
                path = pipeline._write_manifest(manifest)
                saved = json.load(open(path, encoding="utf-8"))
                for key in ("run_id", "status", "counts", "missing_sources",
                            "guba_missing_boards", "raw_file",
                            "alerts_fired", "alerts_enabled"):
                    self.assertIn(key, saved)
                history_lines = open(
                    os.path.join(tmp, "run_manifest_history.jsonl"),
                    encoding="utf-8").read().strip().splitlines()
                self.assertEqual(len(history_lines), 1)
                self.assertEqual(json.loads(history_lines[0])["run_id"],
                                 "20261202T000000")
                summary = pipeline._manifest_summary(manifest)
                self.assertEqual(summary["status"], "success")
                self.assertEqual(summary["total_posts"], 3)


class TestSingleSource(unittest.TestCase):
    def test_server_serves_only_dashboard_data(self):
        self.assertEqual(
            frontend_server.PUBLIC_DATA_FILES,
            {"dashboard_data.json"})  # 2026-12-04：看板只读这一个档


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


def _post(pid, platform, sector, title):
    from collectors.common import normalize_post
    return normalize_post({"id": pid, "title": title}, platform, sector)

class MissingSourceAfterDedupTests(unittest.TestCase):
    """股吧列表页全为前两日已见帖时，manifest 与看板同样报缺 GUBA。"""

    def test_manifest_uses_post_dedup_sources(self):
        import pipeline
        from collectors.common import save_seen, load_seen, dedupe_posts_cross_day
        from datetime import date, timedelta
        # 2026-12-04：股吧帖全为前一日已见帖 → 去重后报缺 GUBA。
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
        n = sum(len(v["symbols"]) for v in TIGER_SECTORS.values())    # 老虎实际抓的代码（不含 ^NDX，含 tiger_symbols）

        def dead_tiger(*a, **k):
            pipeline.TIGER_LAST_STATS.clear()
            for s, cfg in TIGER_SECTORS.items():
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


class OverallUsOnlyTest(unittest.TestCase):
    """用户 2026-12-06：整体只算美股；加密货币单独一组，抓取总数仍是各组合计。"""
    def test_crypto_not_in_overall_but_in_funnel(self):
        when = (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
        mk = lambda i, sec, t: {"id": f"xhs_{i}", "title": t, "platform": "xiaohongshu", "source_mark": "XHS",
                                "sector": sec, "keyword": "k", "published_at": when}
        posts = {"nasdaq": [mk(1, "nasdaq", "纳指加仓了")],
                 "crypto": [mk(2, "crypto", "比特币割肉了"), mk(3, "crypto", "以太坊清仓了")]}

        def load(source, stats=None, **k):
            if stats is not None:
                stats.update(sectors=["nasdaq", "crypto"], rows_by_sector={"nasdaq": 1, "crypto": 2})
            return posts
        with tempfile.TemporaryDirectory() as d:
            m = _run(d, has_capture=lambda s, *a, **k: s == "xhs", load_capture=load)
            with open(os.path.join(d, "dashboard_data.json"), encoding="utf-8") as f:
                dash = json.load(f)
        self.assertEqual(dash["flow_all"]["counts"]["rush"], 1)
        self.assertEqual(dash["flow_all"]["counts"]["flush"], 0)          # 币帖不进整体
        self.assertEqual(m["flow"]["crypto"]["counts"]["flush"], 2)        # 加密货币组自己照算
        cf = m["crawl_funnel"]
        self.assertEqual((cf["crawled"]["xhs"], cf["crawled_overall"]["xhs"]), (3, 1))
        # BTC、ETH 子项：只算提到该币的帖，各带原文
        subs = dash["latest"]["sectors"]["crypto"]["subs"]
        self.assertEqual((subs["BTC"]["counts"]["flush"], subs["ETH"]["counts"]["flush"]), (1, 1))
        self.assertIn("比特币割肉了", [q["text"] for q in subs["BTC"]["flush_quotes"]])
        self.assertEqual(m["flow"]["crypto"]["subs"]["ETH"]["counts"]["flush"], 1)
        self.assertEqual(cf["signals"]["attitude"], 3)                     # 漏斗：各组合计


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


class CommentsTest(unittest.TestCase):
    """用户 2026-12-13：小红书评论区单独一份（态度／情绪／看法＋情绪最强的原话），不并进帖子的三项；开过的帖补上正文。"""
    def test_comments_kept_apart(self):
        when = (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
        posts = {"nasdaq": [{"id": "xhs_n1", "title": "NVDA会像英特尔吗", "platform": "xiaohongshu", "source_mark": "XHS",
                             "sector": "nasdaq", "keyword": "k", "published_at": when}],
                 "crypto": [{"id": "xhs_c1", "title": "纳指今天怎么看", "platform": "xiaohongshu", "source_mark": "XHS",
                             "sector": "crypto", "keyword": "k", "published_at": when}]}
        mkc = lambda i, sec, parent, t, likes=0: {"id": f"xhsc_{i}", "title": t, "platform": "xhs_comment",
                                                   "source_mark": "XHS评论", "sector": sec, "keyword": "k",
                                                   "likes": likes, "parent": "p", "parent_id": parent}
        comments = {"nasdaq": [mkc(1, "nasdaq", "xhs_n1", "现在就割肉", 3), mkc(2, "nasdaq", "xhs_n1", "只能慢慢熬了，被套了的我", 9),
                               mkc(3, "nasdaq", "xhs_n1", "梭哈了，冲冲冲"), mkc(4, "nasdaq", "xhs_n1", "英伟达是ai央行")],
                    "crypto": [mkc(5, "crypto", "xhs_c1", "割肉了")]}   # 原帖没提币：评论也不算

        def load(source, stats=None, **k):
            if stats is not None:
                stats.update(sectors=["nasdaq", "crypto"], rows_by_sector={"nasdaq": 1, "crypto": 1})
            return posts

        def load_c(stats=None, **k):
            stats.update(notes=2, comments=5, by_sector={"nasdaq": 4, "crypto": 1})
            return comments, {("nasdaq", "xhs_n1"): "我觉得会，已经清仓了"}
        with tempfile.TemporaryDirectory() as d:
            m = _run(d, has_capture=lambda s, *a, **k: s in ("xhs", "xhs_comments"), load_capture=load,
                     load_comments=load_c)
            with open(os.path.join(d, "dashboard_data.json"), encoding="utf-8") as f:
                dash = json.load(f)
        c = dash["latest"]["sectors"]["nasdaq"]["comments"]
        self.assertEqual((c["comments"], c["emotion"]["fear"], c["emotion"]["greed"]), (4, 2, 1))
        self.assertEqual(c["fear_quotes"][0]["text"], "只能慢慢熬了，被套了的我")    # 同分按赞数
        self.assertEqual(dash["flow_all"]["counts"]["flush"], 1)        # 帖子：正文补上「已经清仓了」，评论不并进来
        self.assertEqual(dash["flow_all"]["counts"]["rush"], 0)
        self.assertEqual(dash["comments_all"]["comments"], 4)
        self.assertNotIn("comments", dash["latest"]["sectors"].get("crypto", {}))
        self.assertEqual(m["comments"]["bodies_filled"], 1)
        self.assertNotIn("fear_quotes", m["comments"]["flow"]["nasdaq"])   # 运行纪录不放原话


if __name__ == "__main__":
    unittest.main()
