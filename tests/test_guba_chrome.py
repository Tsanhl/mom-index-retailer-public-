"""股吧改用 Chrome 抓取（用户 2026-12-04）：收档器收 guba、抓取行转帖子、pipeline 优先用抓取档。"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from collectors.guba_collector import from_capture_rows, third_page_stats  # noqa: E402

NOW = datetime(2026, 12, 4, 12, 0, 0)


def _row(pid, title, board="usANT", sector="ant", ptype=0, when="2026-12-04 08:00:00", page=1):
    return {"post_id": pid, "post_title": title, "post_type": ptype, "user_nickname": "u",
            "post_click_count": 10, "post_comment_count": 1, "post_publish_time": when,
            "stockbar_code": board, "sector": sector, "keyword": board, "page": page}


class FromCaptureTests(unittest.TestCase):
    def test_page3_increment(self):
        def row(pid, page, board="usNVDA", **kwargs):
            return _row(pid, "今天我加仓了", board, "us_semis", page=page, **kwargs)

        rows = [row(1, 1), row(2, 2), row(2, 3), row(3, 3), row(3, 3), row(4, 3),
                row(5, 3, ptype=1), row(6, 3, when="2026-11-01 08:00:00"),
                row(7, 3), row(7, 1, "usSOXX")]
        posts = from_capture_rows(rows, now=NOW)
        # 模拟 4 已在前一天分析。2 和 7 在其他页也可抓到。
        posts["us_semis"] = [p for p in posts["us_semis"] if p["id"] != "guba_4"]
        stats = third_page_stats(rows, posts, NOW)
        self.assertEqual(stats["usNVDA"], {"personal": 4, "new": 1})
        self.assertIsNone(stats["usAMD"])
        rows += [row(8, 1, "usAMD"), row(9, 2, "usAMD"), row(3, 3, "usAMD")]
        self.assertEqual(third_page_stats(rows, posts, NOW)["usAMD"], {"personal": 1, "new": 0})

    def test_filters_like_http(self):
        rows = [_row(1, "要拉爆空头了"), _row(2, "ANT资讯", ptype=1),
                _row(3, "老帖", when="2026-11-01 08:00:00"), _row(1, "要拉爆空头了", page=2),
                _row(4, "继续加仓", board="usQQQ", sector="nasdaq"), _row(5, "x", sector="gold")]
        st = {}
        out = from_capture_rows(rows, now=NOW, stats=st)
        self.assertEqual(sorted(out), ["ant", "nasdaq"])
        self.assertEqual([p["title"] for p in out["ant"]], ["要拉爆空头了"])
        p = out["ant"][0]
        self.assertEqual((p["platform"], p["source_mark"], p["collect_method"], p["keyword"]),
                         ("guba", "GUBA", "guba_chrome", "usANT"))
        self.assertEqual((st["ant"]["dropped_news"], st["ant"]["dropped_old"], st["ant"]["deduped"]), (1, 1, 1))


class ReceiverTests(unittest.TestCase):
    def test_guba_rows_merge_by_board(self):
        from capture_receiver import save_capture
        d = tempfile.mkdtemp()
        save_capture("guba", [_row(1, "a"), _row(2, "b", board="usQQQ", sector="nasdaq")], merge=True, capture_dir=d, now=NOW)
        _, total, replaced = save_capture("guba", [_row(3, "c")], merge=True, capture_dir=d, now=NOW)
        self.assertEqual((total, replaced), (2, 1))  # 重送 usANT 只替换 usANT

    def test_route_accepts_guba(self):
        src = open(os.path.join(ROOT, "tools", "capture_receiver.py"), encoding="utf-8").read()
        self.assertIn('r"/capture/(xhs|xhs_comments|guba)"', src)

    def test_comments_merge_by_note(self):
        # 评论区一列＝一篇帖：同一词开了两篇，分两次送也都留着；同一篇重送才替换（2026-12-13）
        from capture_receiver import save_capture
        with tempfile.TemporaryDirectory() as d:
            note = lambda i: {"id": f"n{i}", "sector": "ant", "keyword": "ANT被套", "comments": [{"text": "被套了"}]}
            save_capture("xhs_comments", [note(1)], merge=True, capture_dir=d, now=NOW)
            save_capture("xhs_comments", [note(2)], merge=True, capture_dir=d, now=NOW)
            _, total, replaced = save_capture("xhs_comments", [note(2)], merge=True, capture_dir=d, now=NOW)
        self.assertEqual((total, replaced), (2, 1))


class PipelineUsesCaptureTests(unittest.TestCase):
    def test_capture_only_and_missing_boards_recorded(self):
        import pipeline
        today = datetime.now()
        when = (today - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
        rows = [_row(i + 1, f"ANT止盈了{i}", when=when) for i in range(3)]
        with tempfile.TemporaryDirectory() as d:
            cap = os.path.join(d, "capture", today.strftime("%Y-%m-%d"))
            os.makedirs(cap)
            with open(os.path.join(cap, "guba.json"), "w", encoding="utf-8") as f:
                json.dump({"rows": rows}, f, ensure_ascii=False)
            with patch.object(pipeline, "DATA_DIR", d), \
                 patch.object(pipeline, "has_capture", side_effect=lambda s, *a, **k: s == "guba"), \
                 patch.object(pipeline, "capture_path", side_effect=lambda s, *a, **k: os.path.join(cap, f"{s}.json")), \
                 patch.object(pipeline, "run_macro_step", return_value=None), \
                 patch.object(pipeline, "collect_tiger", return_value={}), \
                 patch.object(pipeline.alerts, "ALERTS_ENABLED", False):
                import contextlib, io
                with contextlib.redirect_stdout(io.StringIO()):
                    pipeline.run_pipeline()
            m = json.load(open(os.path.join(d, "run_manifest.json"), encoding="utf-8"))
        self.assertEqual(m["source_modes"]["guba"], "chrome_capture")
        self.assertEqual(m["counts"]["by_source"].get("GUBA"), 3)
        # 只抓了 ANT 吧：大盘、半导体整组没抓到 → 缺吧＋缺来源（不走 HTTP 补）
        self.assertIn("nasdaq", m["guba_missing_boards"])
        self.assertIn({"sector": "nasdaq", "source": "GUBA"}, m["missing_sources"])
        # 2026-12-05：抓取总数漏斗（抓回 3 → 有效 3 → 新帖 3；三帖都是「止盈了」＝逃出）
        cf = m["crawl_funnel"]
        self.assertEqual(cf["crawled"], {"xhs": 0, "guba": 3, "tiger": 0, "total": 3})
        self.assertEqual((cf["valid"], cf["new"], cf["seen_before"]), (3, 3, 0))
        self.assertEqual(cf["signals"]["attitude"], 3)


if __name__ == "__main__":
    unittest.main()
