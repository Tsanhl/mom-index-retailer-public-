"""时间窗口与旧资料清理（用户 2026-12-04：窗口外的帖去掉；>7 天资料自动删到废纸篓）。"""
import os
import sys
import tempfile
import unittest
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import config  # noqa: E402
from collectors.retention import cleanup_old_data, filter_by_age, old_data_paths  # noqa: E402

COLL = "2026-12-04T12:00:00"


def _p(pub, platform="xiaohongshu", **k):
    return dict({"published_at": pub, "collected_at": COLL, "platform": platform}, **k)


class FilterByAgeTests(unittest.TestCase):
    def test_drops_only_known_old_posts(self):
        posts = [_p("3天前"), _p("8天前"), _p("2026-11-20 10:00:00", "tiger"), _p(""),
                 _p("很久以前"), _p("2026-11-01"), _p("6天前")]
        kept, dropped = filter_by_age(posts, 7)
        self.assertEqual(dropped, 3)
        self.assertEqual([p["published_at"] for p in kept], ["3天前", "", "很久以前", "6天前"])

    def test_five_day_window(self):
        kept, dropped = filter_by_age([_p("4天前"), _p("6天前")], 5)
        self.assertEqual((len(kept), dropped), (1, 1))

    def test_guba_uses_china_time(self):
        # 北京 2026-11-27 13:00 = 本机较早或较晚都只差几小时；7 天＋3 小时前一定窗口外
        kept, dropped = filter_by_age([_p("2026-11-27 09:00:00", "guba")], 7)
        self.assertEqual(dropped, 1)

    def test_config_ttl_longer_than_window(self):
        self.assertGreater(config.DEDUP_TTL_DAYS, config.POST_MAX_AGE_DAYS)


class CleanupTests(unittest.TestCase):
    def _tree(self, d):
        for sub, names in {"raw": ["2026-11-20T10-00-00.jsonl", "2026-11-27T10-00-00.jsonl",
                                   "2026-12-04T10-00-00.jsonl", "notes.txt"],
                           "macro": ["2026-11-26.json", "2026-12-03.json"]}.items():
            os.makedirs(os.path.join(d, sub))
            for n in names:
                open(os.path.join(d, sub, n), "w").write("x")
        os.makedirs(os.path.join(d, "capture", "2026-11-25"))
        open(os.path.join(d, "capture", "2026-11-25", "xhs.json"), "w").write("{}")
        os.makedirs(os.path.join(d, "capture", "2026-12-04"))
        for n in ("history.json", "alert_state.json"):
            open(os.path.join(d, n), "w").write("{}")

    def test_moves_only_dated_files_older_than_keep(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as trash:
            self._tree(d)
            res = cleanup_old_data(d, 7, today=date(2026, 12, 4), trash_dir=trash)
            self.assertEqual(sorted(res["moved"]), sorted([
                os.path.join("raw", "2026-11-20T10-00-00.jsonl"),
                os.path.join("macro", "2026-11-26.json"),
                os.path.join("capture", "2026-11-25")]))
            self.assertEqual(res["errors"], {})
            # 刚好 7 天的留下；history.json／alert_state.json 不碰
            for rel in ("raw/2026-11-27T10-00-00.jsonl", "raw/notes.txt", "history.json",
                        "alert_state.json", "capture/2026-12-04", "macro/2026-12-03.json"):
                self.assertTrue(os.path.exists(os.path.join(d, rel)), rel)
            self.assertTrue(os.path.exists(os.path.join(trash, "2026-11-25", "xhs.json")))

    def test_name_clash_in_trash_keeps_both(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as trash:
            self._tree(d)
            open(os.path.join(trash, "2026-11-26.json"), "w").write("old")
            cleanup_old_data(d, 7, today=date(2026, 12, 4), trash_dir=trash)
            self.assertEqual(len([n for n in os.listdir(trash) if n.startswith("2026-11-26")]), 2)

    def test_nothing_old(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(old_data_paths(d, 7, today=date(2026, 12, 4)), [])


class PipelineWiringTests(unittest.TestCase):
    def test_pipeline_filters_after_raw_and_before_dedupe(self):
        src = open(os.path.join(ROOT, "pipeline.py"), encoding="utf-8").read()
        i_raw, i_age, i_dd = (src.index("save_raw(all_posts"), src.index("filter_by_age(all_posts"),
                              src.index("dedupe_posts_cross_day(all_posts"))
        self.assertLess(i_raw, i_age)
        self.assertLess(i_age, i_dd)
        self.assertIn("cleanup_old_data(DATA_DIR, DATA_KEEP_DAYS)", src)


if __name__ == "__main__":
    unittest.main()
