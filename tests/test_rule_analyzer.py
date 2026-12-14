"""规则分析（analyzer/rule_analyzer.py＋analyzer/keywords.json）：情绪词表、英文词按词界、
中文单字排除复合词、真实例句、原话与代码提取。"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analyzer import rule_analyzer  # noqa: E402
from analyzer.rule_analyzer import analyze_post, _kw_in  # noqa: E402

KEYWORDS_PATH = ROOT / "analyzer" / "keywords.json"


class KeywordsFileTests(unittest.TestCase):
    def test_file_has_only_emotion_lists(self):
        data = json.loads(KEYWORDS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(set(data), {"SINGLE_CHAR_EXCLUSIONS", "_EMOTION_NOTE", "EMOTION_GREED",
                                     "EMOTION_FEAR", "ENTRY_KEYWORDS",
                                     "EMOTION_SKIP_PATTERNS"})  # 2026-12-05：情绪句式例外（就完了）
        self.assertEqual(data["EMOTION_GREED"], rule_analyzer.EMOTION_GREED)
        self.assertIn("梭哈", data["EMOTION_GREED"])
        self.assertIn("割肉", data["EMOTION_FEAR"])

    def test_index_signals_gone(self):
        for name in ("NEWBIE_SIGNALS", "PRO_SIGNALS", "NEWBIE_KEYWORDS", "PRO_KEYWORDS", "BUY_KEYWORDS",
                     "SELL_KEYWORDS", "_analyze_sentiment", "_generate_reasoning"):
            self.assertFalse(hasattr(rule_analyzer, name), name)
        r = analyze_post({"id": "a", "title": "今天梭哈纳指了", "platform": "xiaohongshu"}, "nasdaq")
        for gone in ("newbie_score", "sentiment_score", "intent", "reasoning"):
            self.assertFalse(hasattr(r, gone), gone)
        self.assertGreater(r.emotion, 0)

    def test_spam_still_filtered(self):
        r = analyze_post({"id": "b", "title": "我是冲着金条来的", "platform": "guba"}, "nasdaq")
        self.assertEqual(r.level, "垃圾帖")
        self.assertEqual(analyze_post({"id": "c", "title": "纳指加仓了", "platform": "guba"}, "nasdaq").level, "")

    def test_missing_file_raises_clear_error(self):
        # 把 rule_analyzer.py 复本放进无 keywords.json 的临时目录：须明确抛 FileNotFoundError，不得静默用空词表。
        tmp = tempfile.mkdtemp()
        try:
            shutil.copy(ROOT / "analyzer" / "rule_analyzer.py", tmp)
            spec = importlib.util.spec_from_file_location("rule_analyzer_nokeywords", os.path.join(tmp, "rule_analyzer.py"))
            module = importlib.util.module_from_spec(spec)
            with self.assertRaises(FileNotFoundError) as cm:
                spec.loader.exec_module(module)
            self.assertIn("keywords.json", str(cm.exception))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_rename_old_module_gone(self):
        self.assertFalse((ROOT / "analyzer" / "llm_analyzer.py").exists())
        with self.assertRaises(ModuleNotFoundError):
            import analyzer.llm_analyzer  # noqa: F401


class EnglishKeywordMatchTests(unittest.TestCase):
    """英文词按词界匹配，不分大小写，缩写不匹配单词内部。"""

    def test_acronym_not_inside_words(self):
        for text in ("OpenAI is huge", "people hope", "open the app", "heroes"):
            self.assertFalse(_kw_in("PE", text) or _kw_in("ROE", text), text)

    def test_acronym_still_matches_standalone_and_next_to_cjk(self):
        self.assertTrue(_kw_in("PE", "NVDA估值分析：PE与基本面"))
        self.assertTrue(_kw_in("PE", "the pe ratio is high"))
        self.assertTrue(_kw_in("ETF", "通信ETF是什么"))
        self.assertTrue(_kw_in("ETF", "two ETFs"))

    def test_short_last_word_needs_boundary(self):
        self.assertFalse(_kw_in("all in", "small investors"))
        self.assertFalse(_kw_in("all in", "fall in price"))
        self.assertTrue(_kw_in("all in", "跟着博主买的，all in，明天涨"))
        self.assertTrue(_kw_in("all in", "going All-In on NVDA"))
        self.assertFalse(_kw_in("should i", "should invest"))
        self.assertTrue(_kw_in("should i", "Should I sell?"))

    def test_inflections_kept_for_longer_words(self):
        self.assertTrue(_kw_in("newbie", "newbies here"))
        self.assertTrue(_kw_in("regret", "regretting it"))
        self.assertTrue(_kw_in("panic", "I panicked"))

    def test_emotion_words_case_insensitive(self):
        # 英文情绪词不分大小写。
        r = analyze_post({"title": "All in on NVDA, LFG", "content": "", "platform": "tiger"}, "us_semis")
        self.assertGreater(r.emotion, 0)


class ChineseSingleCharTests(unittest.TestCase):
    """单字词排除复合词，「止损」不计入恐慌。"""

    def test_excluded_compounds_do_not_match(self):
        self.assertFalse(_kw_in("冲", "中美贸易冲突，对冲一下"))
        self.assertFalse(_kw_in("追", "追问一下，追踪数据"))
        self.assertFalse(_kw_in("割", "又被收割了，交割日"))
        self.assertFalse(_kw_in("亏", "幸亏没买，多亏提醒"))

    def test_real_uses_still_match(self):
        self.assertTrue(_kw_in("冲", "对冲没用，冲冲冲"))
        self.assertTrue(_kw_in("追", "追问一下，追高了吗"))
        self.assertTrue(_kw_in("割", "被收割了，割了"))
        self.assertTrue(_kw_in("亏", "幸亏不多，亏了两千"))

    def test_stop_loss_not_fear(self):
        r = analyze_post({"title": "设好止损", "content": "", "platform": "guba"}, "nasdaq")
        self.assertEqual(r.fear_hits, [])


class EmotionAndVoicesTests(unittest.TestCase):
    """2026-12-03 用户目标：人的情绪与进场意欲（原声展示）。"""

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
        self.assertEqual(extract_symbols("$SOL crashing, TSLA too"), {"TSLA"})      # BTC、ETH 以外的币不算

    def test_crypto_symbols(self):
        from analyzer.symbols import extract_symbols
        self.assertEqual(extract_symbols("$BTC 和 以太坊 都跌了"), {"BTC", "ETH"})
        self.assertEqual(extract_symbols("比特币破5万，以太币也崩"), {"BTC", "ETH"})
        self.assertEqual(extract_symbols("IBIT 加仓，ETHA 清了"), {"BTC", "ETH"})      # 币的 ETF 算在币上
        self.assertEqual(extract_symbols("btc又跌了，Eth还行"), {"BTC", "ETH"})        # 币名不分大小写
        self.assertEqual(extract_symbols("bitcoin and ethereum"), {"BTC", "ETH"})
        self.assertEqual(extract_symbols("大饼跳水了"), {"BTC"})                      # 比特币俗称
        self.assertEqual(extract_symbols("method together"), set())                 # 英文单词里的 eth 不算
        self.assertEqual(extract_symbols("ETH Zurich 交换生"), set())                # 苏黎世联邦理工，不是以太坊
        self.assertEqual(extract_symbols("苏黎世读书，顺便买了以太坊"), {"ETH"})      # 中文名照算

    def test_crypto_group_drops_xhs_posts_without_a_coin(self):
        # 小红书模糊搜索：「比特币加仓」也带回「纳指大跌，继续加仓」——不是币帖（用户 2026-12-06）
        xhs = {"id": "xhs_c2", "title": "纳指大跌，继续加仓", "platform": "xiaohongshu", "published_at": "1小时前"}
        self.assertEqual(analyze_post(dict(xhs), "crypto").flow_excluded, "off_topic")
        # 股吧 IBIT 吧的帖本来就是比特币帖，不必提到币
        guba = {"id": "guba_c1", "title": "这是一个大机会，重仓买入必有后报", "platform": "guba", "keyword": "usIBIT",
                "published_at": "2026-12-05 21:15"}
        self.assertEqual(analyze_post(dict(guba), "crypto").flow_excluded, "")
        # MSTR 吧／页（2026-12-13 加）是公司股票帖：要提到币才算
        for kw, plat in (("usMSTR", "guba"), ("MSTR", "tiger")):
            mstr = {"id": f"m_{kw}", "title": "他们自己公司一直在抛售，清仓了", "platform": plat, "keyword": kw,
                    "published_at": "2026-12-05 21:15"}
            self.assertEqual(analyze_post(dict(mstr), "crypto").flow_excluded, "off_topic")
            mstr["title"] = "比特币要涨，MSTR加仓了"
            self.assertEqual(analyze_post(dict(mstr), "crypto").flow_excluded, "")

    def test_crypto_posts_count_only_in_crypto_sector(self):
        post = {"id": "xhs_c1", "title": "今天抄底了比特币，满仓", "platform": "xiaohongshu", "published_at": "1小时前"}
        self.assertEqual(analyze_post(dict(post), "crypto").flow, "rush")
        self.assertEqual(analyze_post(dict(post), "nasdaq").flow_excluded, "crypto")


if __name__ == "__main__":
    unittest.main()
