"""每日摘要（method/automation/summary.py）与每日运行脚本（method/automation/run_daily.sh）。"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]



spec = importlib.util.spec_from_file_location("summary", ROOT / "method" / "automation" / "summary.py")
summary = importlib.util.module_from_spec(spec)
spec.loader.exec_module(summary)

Q = {"text": "纳指加仓了", "platform": "xiaohongshu", "stage": "did", "flags": ["big_money"], "likes": 12,
     "url": "https://www.xiaohongshu.com/explore/1", "published_at": "1小时前"}
FLOW = {"label": "偏冲进", "rush_share": 60.0, "counts": {"rush": 6, "flush": 4, "ask": 2},
        "did": {"rush": 3, "flush": 2}, "last48h": {"rush": 5, "flush": 3},
        "rush_quotes": [Q], "flush_quotes": [dict(Q, text="割肉了", platform="guba")]}
DATA = {
    "latest": {"date": "2026-12-04", "sectors": {
        "nasdaq": {"flow": FLOW},
        "ant": {}}},
    "sectors": [{"key": "nasdaq", "name": "美股大盘"}, {"key": "ant", "name": "Anthropic"}],
    "flow_all": FLOW,
    "ticker_flow": [{"symbol": "TSLA", "posts": 5, "rush": 3, "flush": 1, "ask": 1, "label": "冲进", "rush_quotes": [Q]},
                    {"symbol": "NVDA", "posts": 9, "rush": 2, "flush": 5, "ask": 2, "label": "逃出", "flush_quotes": [Q]}],
    "keyword_yield": [{"source": "XHS", "sector": "nasdaq", "keyword": "纳指", "posts": 40, "yield_pct": 5.0}],
    "overlap": {"posts": 3},
    "run_manifest": {"run_id": "r1", "total_posts": 100, "by_source": {"XHS": 60, "GUBA": 40},
                     "missing_sources": [{"sector": "ant", "source": "GUBA"}]},
}


class SummaryTests(unittest.TestCase):
    def test_sections_and_order(self):
        res = summary.build(DATA)
        md = res["markdown"]
        for h in ("# 散户现在的态度（今天最新）", "## 一句话", "## 1. 整体（美股）", "## 2. 各板块", "## 3. 个股", "## 4. 问题",
                  ):
            self.assertIn(h, md)
        self.assertLess(md.index("| NVDA ★"), md.index("| TSLA"))   # 点名个股排前
        self.assertIn("今天没有提到的帖：AMD、ANT", md)
        self.assertIn("「纳指加仓了」", md)
        self.assertIn("Anthropic 缺 GUBA", md)
        self.assertIn("纳指 5.0%", md)
        self.assertIn("说明：3 帖同时出现在多个板块（两边都算）", md)
        self.assertNotIn("两边都算", res["message"])   # 说明不是问题
        msg = res["message"]
        self.assertTrue(msg.startswith("**散户态度 2026-12-04**"))
        self.assertIn("**美股整体** 偏冲进60%（10帖）", msg)
        self.assertIn("**大盘** 偏冲进60%（10帖）", msg)
        self.assertIn("**个股** NVDA 逃出", msg)
        self.assertNotIn("\n\n", msg)
        self.assertNotIn("###", msg)
        self.assertIn("⚠️ Anthropic缺股吧", msg)
        # 简讯不要链接，每天低命中率的词只放完整摘要
        self.assertNotIn("http", res["message"])
        self.assertNotIn("纳指 5.0%", res["message"])

    def test_empty_data_does_not_crash(self):
        res = summary.build({})
        self.assertIn("暂无", res["markdown"])

    def test_main_writes_file_quietly(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "dash.json"
            p.write_text(json.dumps(DATA, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(summary.main(["--data", str(p), "--out-dir", d, "--quiet"]), 0)
            self.assertTrue((Path(d) / "2026-12-04.md").exists())
            self.assertTrue((Path(d) / "2026-12-04.message.txt").read_text(encoding="utf-8").startswith("**散户态度 2026-12-04"))

    def test_emotion_and_alerts(self):
        import copy
        d = copy.deepcopy(DATA)
        emo = {"label": "贪婪", "greed": 8, "fear": 2, "calm": 30, "greed_share": 80.0,
               "last48h": {"greed": 5, "fear": 1}, "greed_words": [["梭哈", 4]], "fear_words": [["割肉", 2]],
               "greed_quotes": [{"text": "尾盘梭哈了", "platform": "guba", "emo_hits": ["梭哈"]},
                                {"text": "纳指加仓了", "platform": "xiaohongshu"}],
               "fear_quotes": [{"text": "亏麻了", "platform": "xiaohongshu", "emo_hits": ["亏麻"]}]}
        d["flow_all"]["emotion"] = emo
        d["alerts"] = [{"type": "EXTREME_BULL", "message": "整体极度看多：态度冲进、情绪贪婪、看法看多"}]
        res = summary.build(d)
        md = res["markdown"]
        self.assertIn("**整体（美股）：偏冲进 60%，情绪贪婪 80%**", md)
        self.assertIn("**贪婪**（贪婪占 80.0%）", md)
        self.assertIn("贪婪词 梭哈 4", md)
        self.assertIn("😀 贪婪 「尾盘梭哈了」", md)
        self.assertNotIn("😀 贪婪 「纳指加仓了」", md)  # 冲进原文已列过的，情绪原文不重复
        self.assertIn("## 🔔 今日警报", md)
        lines = res["message"].split("\n")
        self.assertEqual(lines[1], "🔔 警报：整体极度看多：态度冲进、情绪贪婪、看法看多")   # 警报放简讯最前
        self.assertIn("**美股整体** 偏冲进60%（10帖）｜贪婪80%（8/10）", lines[2])
        self.assertNotIn("无极端警报", res["message"])

    def test_daily_log_row_once_per_day(self):
        res = summary.build(DATA)
        with tempfile.TemporaryDirectory() as d:
            summary.log_daily(res, log_root=d)
            summary.log_daily(res, "搜索词周检：不用换词", log_root=d)
            s = (Path(d) / "2026-12-04" / "log.md").read_text(encoding="utf-8")
        self.assertEqual(s.count("每日运行检查"), 1)
        self.assertIn("| 12-04 | 1. 每日运行检查（run r1）：Anthropic 缺 GUBA", s)
        self.assertIn("搜索词周检：不用换词", s)
        self.assertIn("**未修**", s)


class SubsectionTest(unittest.TestCase):
    """用户 2026-12-06：加密货币组下各列 BTC、ETH，带占比；原文按子项列。"""
    def test_btc_eth_lines(self):
        import copy
        d = copy.deepcopy(DATA)
        btc = dict(FLOW, label="逃出", rush_share=20.0, rush_quotes=[dict(Q, text="比特币加仓了")])
        d["latest"]["sectors"]["crypto"] = {"flow": FLOW, "subs": {"BTC": btc, "ETH": {"label": "样本不足", "counts": {}}}}
        d["sectors"].append({"key": "crypto", "name": "加密货币"})
        res = summary.build(d)
        lines = res["message"].splitlines()
        crypto = next(line for line in lines if line.startswith("**加密货币**"))
        self.assertIn("｜BTC 逃出80%", crypto)
        self.assertIn("｜ETH 暂无", crypto)
        md = res["markdown"]
        self.assertIn("#### 加密货币 · BTC", md)
        self.assertIn("比特币加仓了", md[md.index("#### 加密货币 · BTC"):])


    def test_no_duplicate_crypto_total(self):
        small = {"label": "样本不足", "counts": {"rush": 0, "flush": 3}}
        sector = {"flow": small, "subs": {"BTC": small, "ETH": {}}}
        msg = summary.build({"latest": {"sectors": {"crypto": sector}}})["message"]
        self.assertIn("BTC 0买3卖（样本少）｜ETH 暂无", msg)
        self.assertEqual(msg.count("0买3卖"), 1)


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
        self.assertIn("美股大盘缺2词", res["message"])
        self.assertIn("公开看板推送失败", res["message"])
        self.assertIn("采集10，去重新增5", res["message"])
        self.assertNotIn("纳指抄底", res["message"])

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


class BriefTest(unittest.TestCase):
    def test_analysis_order_and_samples(self):
        d = dict(DATA, run_manifest={"alerts_enabled": True,
                 "crawl_funnel": FunnelAndMixedTest.CF,
                 "missing_sources": [{"source": "GUBA", "sector": "ant"}],
                 "guba_missing_boards": {"ant": ["usANT"], "crypto": ["usIBIT"]}})
        d["flow_all"] = dict(FLOW, emotion={"label": "恐慌", "greed": 0, "fear": 5, "greed_share": 0},
                             stance={"label": "样本不足", "bull": 1, "bear": 0, "bull_share": 100})
        msg = summary.build(d, insights=["分开看情绪和买卖。"])["message"]
        self.assertIn("恐慌100%（5/5）", msg)
        self.assertIn("看多1、看空0（样本少）", msg)
        self.assertNotIn("看多100%", msg)
        headings = ["无极端警报", "**个股**", "**Agent 解读**", "分开看情绪", "**数据**", "采集2,727"]
        self.assertEqual([msg.index(x) for x in headings], sorted(msg.index(x) for x in headings))
        self.assertIn("态度44、情绪16、看法29", msg)
        self.assertEqual(msg.count("股吧"), 1)
        self.assertNotIn("\n\n", msg)
        self.assertEqual(len(msg.splitlines()), 8)
        self.assertIn("股吧缺 ANT、IBIT", msg)
        d["run_manifest"]["alerts_enabled"] = False
        msg = summary.build(d)["message"]
        self.assertIn("未启用警报", msg)
        self.assertNotIn("无极端警报", msg)
        self.assertNotIn("Agent 解读", msg)

    def test_finalize_matching_draft_once(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(summary, "_uses_discord", return_value=True), \
                patch.object(summary, "_send", return_value=0) as send, \
                patch.object(summary, "log_daily", return_value=tmp), patch.object(summary, "log_keywords"), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            data = Path(tmp) / "data.json"
            data.write_text(json.dumps(DATA))
            args = ["--data", str(data), "--out-dir", tmp, "--no-open"]
            msg = Path(tmp) / "2026-12-04.message.txt"
            self.assertEqual(summary.main(args + ["--draft", "--problem", "缺热帖评论"]), 0)
            pending = msg.read_text()
            for extra in (["--finalize", "wrong", "--insight", "旧批次"], ["--finalize", "r1"],
                          ["--finalize", "r1", "--insight", "长" * 2000]):
                with self.assertRaises(SystemExit):
                    summary.main(args + extra)
            self.assertEqual(msg.read_text(), pending)
            send.assert_not_called()
            finish = args + ["--finalize", "r1", "--insight", "大盘买入居多。", "--insight", "注意样本量。"]
            self.assertEqual(summary.main(finish), 0)
            text = msg.read_text().rstrip()
            self.assertIn("**Agent 解读** 大盘买入居多。注意样本量。", text)
            self.assertIn("缺热帖评论", text)
            self.assertNotIn("待代理", text)
            with self.assertRaises(SystemExit):
                summary.main(finish)
            send.assert_called_once_with(text)


class RunDailyTest(unittest.TestCase):
    def test_rerun_keeps_weekly_and_reports_problems(self):
        with open(os.path.join(ROOT, "method", "automation", "run_daily.sh"), encoding="utf-8") as f:
            sh = f.read()
        self.assertIn('[ "$LAST_REVIEW" != "$DAY" ]', sh)    # 同日重跑：每周总检刷新
        self.assertLess(sh.index('"$BT" weekly'), sh.index("keyword_review.py --log"))   # 回测先跑，周检报告才带得到
        self.assertNotIn("--if-due", sh)
        self.assertIn('SUM_ARGS+=(--problem "$P")', sh)
        self.assertIn("run_daily 完成 ${DAY}：非致命问题", sh)
        self.assertLess(sh.index("publish_public.py --push --daily"), sh.index("method/automation/summary.py"))
        self.assertIn('[ -f "$BT" ]', sh)      # 回测资料夹只在私有本机：没有就整步跳过
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(ROOT, "method", "automation", "run_daily.sh")]).returncode, 0)

    def test_daily_exit_status_with_chinese_punctuation(self):
        # 真实执行脚本，只用本地替身代替 Python 和端口检查，避免采集、推送和通知。
        with tempfile.TemporaryDirectory() as d:
            script = Path(d) / "method" / "automation" / "run_daily.sh"
            script.parent.mkdir(parents=True)
            script.write_bytes((ROOT / "method" / "automation" / script.name).read_bytes())
            for name, body in [("python3", 'if [ "$1" = pipeline.py ]; then exit "$STATUS"; fi'),
                               ("lsof", "exit 0")]:
                exe = Path(d) / name
                exe.write_text("#!/bin/sh\n" + body + "\n")
                exe.chmod(0o700)
            for status, label in [(0, "完成"), (7, "失败")]:
                env = dict(os.environ, PATH=d + os.pathsep + os.environ["PATH"], STATUS=str(status))
                run = subprocess.run(["bash", script], env=env, capture_output=True, text=True)
                self.assertEqual(run.returncode, status, run.stderr)
                self.assertRegex(run.stdout, rf"run_daily {label} \d{{4}}-\d{{2}}-\d{{2}}：")


class KeywordLogTest(unittest.TestCase):
    """每日搜索词与词表（用户 2026-12-06：每天记搜索词，持续改进）。"""
    DATA = {"latest": {"date": "2026-12-06", "sectors": {}}, "sectors": [{"key": "nasdaq", "name": "美股大盘"}],
            "keyword_yield": [{"source": "XHS", "sector": "nasdaq", "keyword": "美股抄底", "yield_pct": 30.0, "posts": 30, "stance_yield_pct": 30.0},
                              {"source": "XHS", "sector": "nasdaq", "keyword": "美股止损", "yield_pct": 6.0, "posts": 20, "stance_yield_pct": 6.0},
                              {"source": "XHS", "sector": "nasdaq", "keyword": "纳指", "yield_pct": 0.0, "posts": 3, "stance_yield_pct": 0.0},
                              {"source": "GUBA", "sector": "nasdaq", "keyword": "usQQQ", "yield_pct": 40.0, "posts": 50, "stance_yield_pct": 40.0}],
            "word_hits": {"态度": {"加仓": 9, "清仓": 4}, "看法": {"看好": 3}, "情绪": {}},
            "run_manifest": {"run_id": "r"}}

    def test_page3_in_local_review_only(self):
        data = dict(self.DATA, run_manifest={"guba_page3": {
            "usNVDA": {"personal": 22, "new": 21}, "usAMD": None}})
        res = summary.build(data)
        self.assertIn("usNVDA 第 3 页：窗口内个人帖 22 条，去重后新增 21 条", res["markdown"])
        self.assertIn("usAMD 第 3 页：未收齐三页，增量未知", res["markdown"])
        self.assertNotIn("第 3 页", res["message"])

    def test_lines_and_log_row(self):
        res = summary.build(self.DATA)
        self.assertEqual(res["keywords"][0], "搜索词·美股大盘：2 个词平均 18%（最高 美股抄底 30.0%，最低 美股止损 6.0%）")
        self.assertIn("词表·态度最常见：加仓 9、清仓 4", res["keywords"])
        self.assertIn("## 5. 搜索词与词表", res["markdown"])
        self.assertNotIn("加仓 9", res["message"])           # 只进完整摘要与 logging，不进简讯
        with tempfile.TemporaryDirectory() as d:
            summary.log_keywords(res, log_root=d)
            summary.log_keywords(res, log_root=d)
            s = open(os.path.join(d, "2026-12-06", "log.md"), encoding="utf-8").read()
        self.assertEqual(s.count(summary.KW_MARK), 1)        # 同日重跑只更新那一行
        self.assertIn("每日搜索词与词表：搜索词·美股大盘", s)


class WeeklyNoteTest(unittest.TestCase):
    """简讯里的搜索词周检一句（2026-12-05：整周没有小红书抓取档时不能说「建议加词」或「不用换词」）。"""

    def _note(self, table_rows):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "keyword_reviews").mkdir()
            (Path(d) / "keyword_reviews" / "2026-12-05.md").write_text(
                "| 来源 | 词／代码 | 帖 | 态度 % | 含看法 % | 判断 |\n" + table_rows, encoding="utf-8")
            old = summary.HERE
            summary.HERE = d
            try:
                return summary.weekly_note("2026-12-05")
            finally:
                summary.HERE = old

    def test_no_xhs_capture(self):
        note = self._note("| XHS | 美股抄底 | 0 | 0.0 | 0.0 | 小红书无抓取档，不判 |\n")
        self.assertIn("没有抓取档", note)
        self.assertNotIn("建议加词", note)
        self.assertNotIn("不用换词", note)

    def test_counts_suggestions(self):
        note = self._note("| XHS | 纳指 | 34 | 8.8 | 8.8 | 建议加词 |\n| XHS | ANT止损 | 0 | 0.0 | 0.0 | 一周没帖 |\n")
        self.assertIn("建议加词 2 个", note)


class FunnelAndMixedTest(unittest.TestCase):
    """2026-12-05 用户：抓取总数给参考；「偏恐慌却看多」要说明。"""
    CF = {"crawled": {"xhs": 1050, "guba": 1426, "tiger": 251, "total": 2727}, "valid": 1384, "new": 769,
          "seen_before": 615, "personal": 726, "signals": {"attitude": 44, "emotion": 16, "stance": 29}}

    def test_funnel_line(self):
        data = dict(DATA, run_manifest=dict(DATA["run_manifest"], crawl_funnel=self.CF))
        md = summary.build(data)["markdown"]
        self.assertIn("抓回 2727 条（小红书 1050／股吧 1426／老虎 251）", md)
        self.assertIn("今天新出现 769（另 615 条前几天已算过）", md)
        self.assertEqual(summary.funnel_line({}), "")   # 旧数据没有漏斗 → 不显示

    def test_mixed_note_only_when_directions_conflict(self):
        bear_flow = dict(FLOW, label="偏逃出", emotion={"label": "偏恐慌"}, stance={"label": "看多"})
        self.assertTrue(summary.mixed(bear_flow))
        self.assertIn(summary.MIXED_NOTE, summary.build(dict(DATA, flow_all=bear_flow))["markdown"])
        same = dict(FLOW, label="偏逃出", emotion={"label": "偏恐慌"}, stance={"label": "看空"})
        self.assertFalse(summary.mixed(same))
        self.assertFalse(summary.mixed(dict(FLOW, label="样本不足", stance={"label": "看多"})))
        self.assertFalse(summary.mixed(None))


class PercentTest(unittest.TestCase):
    """2026-12-05 用户：简讯加 %——标签后写该方向占比；拉锯／分歧写冲进（贪婪、看多）那边；帖太少不给 %。"""
    def test_percent_rules(self):
        self.assertEqual(summary._pl("偏逃出", 39.5, 18, 26, "冲进", "逃出"), "偏逃出 61%")
        self.assertEqual(summary._pl("冲进", 77.8, 4, 1, "冲进", "逃出"), "冲进 78%")
        self.assertEqual(summary._pl("分歧", 50.0, 3, 3, "贪婪", "恐慌"), "分歧（贪婪 50%）")
        self.assertEqual(summary._pl("样本不足", 100.0, 1, 0, "看多", "看空"), "帖太少（看多 1 : 看空 0）")
        self.assertEqual(summary._pl("看多", None, 0, 0, "看多", "看空"), "看多")


if __name__ == "__main__":
    unittest.main()
