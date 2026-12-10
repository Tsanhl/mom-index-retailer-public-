"""搜索词命中率修正与每周周检（用户 2026-12-04：命中率要 review、fix，每次都进 logging）。"""
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from types import SimpleNamespace as NS
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "method", "automation"))

from analyzer.flow import keyword_yield  # noqa: E402
from collectors.capture_collector import load_capture  # noqa: E402
import keyword_review as kr  # noqa: E402
import config  # noqa: E402


def _cap(d, day, rows):
    p = os.path.join(d, "capture", day)
    os.makedirs(p, exist_ok=True)
    json.dump({"rows": rows}, open(os.path.join(p, "xhs.json"), "w", encoding="utf-8"), ensure_ascii=False)


def _row(i, kw, title, sector="ant"):
    return {"id": f"n{i}", "title": title, "time": "1小时前", "sector": sector, "keyword": kw}


def config_words(key):
    from analyzer.flow import FLOW_KW
    return FLOW_KW[key]


class FoundKeywordsTests(unittest.TestCase):
    def test_capture_keeps_all_keywords_of_a_duplicate(self):
        with tempfile.TemporaryDirectory() as d:
            _cap(d, "2026-12-04", [_row(1, "ANT持仓", "ANT止盈了"), _row(1, "ANT止损", "ANT止盈了"),
                                   _row(2, "ANT止损", "随便聊聊")])
            out = load_capture("xhs", "2026-12-04", data_dir=d)
        ps = {p["id"]: p for p in out["ant"]}
        self.assertEqual(ps["xhs_n1"]["found_keywords"], ["ANT持仓", "ANT止损"])
        self.assertNotIn("found_keywords", ps["xhs_n2"])

    def test_yield_counts_each_keyword(self):
        rs = {"ant": [NS(source_mark="XHS", keyword="A", found_keywords=["A", "B"], flow="flush", flow_excluded="", stance=""),
                      NS(source_mark="XHS", keyword="B", found_keywords=[], flow="none", flow_excluded="", stance="")]}
        y = {r["keyword"]: r for r in keyword_yield(rs)}
        self.assertEqual((y["A"]["posts"], y["A"]["yield_pct"]), (1, 100.0))
        self.assertEqual((y["B"]["posts"], y["B"]["yield_pct"]), (2, 50.0))  # 原本 B 只算 1 帖、0%


class ReviewTests(unittest.TestCase):
    def test_verdicts_and_cross_day_dedupe(self):
        with tempfile.TemporaryDirectory() as d:
            good = [_row(i, "ANT持仓", "ANT止盈了，落袋为安") for i in range(25)]
            bad = [_row(100 + i, "ANT止损", f"Anthropic 新闻 {i}") for i in range(25)]
            _cap(d, "2026-12-03", good + bad)
            _cap(d, "2026-12-04", good)                      # 同帖隔天再搜到：只算一次
            _cap(d, "2026-11-20", [_row(900, "ANT持仓", "旧")])  # 7 天外不读
            kws = {"xiaohongshu": {"ant": ["ANT持仓", "ANT止损", "Anthropic股价"]}}
            with patch.object(kr, "SEARCH_KEYWORDS", kws):   # 不依赖 config 现行词（周检后会换）
                rv = kr.review(d, 7, today=date(2026, 12, 4))
        v = {r["keyword"]: r for r in rv["rows"] if r["source"] == "XHS"}
        self.assertEqual(v["ANT持仓"]["posts"], 25)
        self.assertEqual(v["ANT持仓"]["verdict"], "保留")
        self.assertEqual(v["ANT止损"]["verdict"], "建议换")
        self.assertEqual(v["Anthropic股价"]["verdict"], "一周没帖")   # 在用但没抓到
        self.assertEqual(rv["xhs_files"], ["capture/2026-12-03/xhs.json", "capture/2026-12-04/xhs.json"])

    def test_no_xhs_capture_is_missing_source_not_bad_keywords(self):
        """整周没有小红书抓取档（新下载的副本第一天）：不报「建议换」，写明缺来源（2026-12-05）。"""
        with tempfile.TemporaryDirectory() as d:
            kws = {"xiaohongshu": {"ant": ["ANT持仓", "ANT止损"]}}
            with patch.object(kr, "SEARCH_KEYWORDS", kws):
                rv = kr.review(d, 7, today=date(2026, 12, 5))
            self.assertEqual(rv["xhs_files"], [])
            self.assertEqual({r["verdict"] for r in rv["rows"] if r["source"] == "XHS"}, {kr.NO_XHS})
            line = kr.summary_line(rv)
            self.assertNotIn("建议换", line)
            self.assertIn("没有抓取档", line)
            os.makedirs(os.path.join(d, "logs", "2026-12-05"))
            p = kr.append_log(rv, "r.md", log_root=os.path.join(d, "logs"))
            s = open(p, encoding="utf-8").read()
            self.assertIn("没有小红书抓取档", s)
            self.assertNotIn("等用户决定", s)
            self.assertIn("| " + kr.NO_XHS + " |", kr.to_markdown(rv))

    def test_log_row_added_once_and_updated(self):
        rv = {"today": "2026-12-04", "days": 7, "posts": 50,
              "rows": [{"source": "XHS", "sector": "ant", "keyword": "ANT止损", "stance_yield_pct": 4.0, "verdict": "建议换"}]}
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "2026-12-04"))
            p = os.path.join(d, "2026-12-04", "log.md")
            open(p, "w", encoding="utf-8").write("# 2026-12-04\n\n| 日期 | 问题 | 修复 / 未修 | 档案 |\n|---|---|---|---|\n"
                                                 "| 12-04 | 1. a | **已修** | x |\n| 12-04 | 2. b | **已修** | y |\n\n## 今日运行\n")
            kr.append_log(rv, "r.md", log_root=d)
            kr.append_log(rv, "r.md", log_root=d)
            s = open(p, encoding="utf-8").read()
        self.assertEqual(s.count(kr.MARK), 1)
        self.assertIn("| 12-04 | 3. 搜索词周检", s)
        self.assertIn("未修（等用户决定）", s)
        self.assertLess(s.index(kr.MARK), s.index("## 今日运行"))

    def test_word_table_lists_every_word(self):
        """词表全表：每个词都列（含 0 次），0 次的数进周检那一句（用户 2026-12-06：每周看词表全表）。"""
        with tempfile.TemporaryDirectory() as d:
            _cap(d, "2026-12-06", [_row(i, "ANT持仓", "我今天加仓了ANT") for i in range(3)])
            with patch.object(kr, "SEARCH_KEYWORDS", {"xiaohongshu": {"ant": ["ANT持仓"]}}), \
                 patch.object(kr, "BACKTEST_WEEKLY", d):
                open(os.path.join(d, "2026-12-06.note.txt"), "w", encoding="utf-8").write("回测：样本不足\n")
                rv = kr.review(d, 7, today=date(2026, 12, 6))
        rush = next(g for g in rv["words"] if g["key"] == "RUSH_DID")
        self.assertEqual(rush["words"][0], ("加仓", 3))
        self.assertEqual(len(rush["words"]), len(config_words("RUSH_DID")))
        md = kr.to_markdown(rv)
        self.assertIn("## 词表全表", md)
        self.assertIn("**态度·已冲进**（RUSH_DID", md)
        self.assertIn("**本周回测**：回测：样本不足", md)
        self.assertIn("个词一周 0 次（只列出）", kr.summary_line(rv))

    def test_run_daily_runs_weekly_review(self):
        sh = open(os.path.join(ROOT, "method", "automation", "run_daily.sh"), encoding="utf-8").read()
        self.assertIn("keyword_review.py", sh)


class SearchWordTests(unittest.TestCase):
    def test_no_bare_claude_and_no_x(self):
        # 2026-12-04：X 已移除；小红书 ant 搜寻词只搜股票相关，不搜「Claude」单词。
        self.assertNotIn("x", config.SEARCH_KEYWORDS)
        self.assertNotIn("Claude", config.SEARCH_KEYWORDS["xiaohongshu"]["ant"])


if __name__ == "__main__":
    unittest.main()
