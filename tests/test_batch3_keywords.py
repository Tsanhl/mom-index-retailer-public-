"""情绪词表独立成档 analyzer/keywords.json（第 16 号）。

2026-12-04 用户：「宝妈指数删掉」——小白／专业信号词（NEWBIE／PRO）与买卖词（BUY／SELL）只供指数用，已从词表与
rule_analyzer 删除；留下情绪词（EMOTION_GREED／EMOTION_FEAR）、想进场词（ENTRY_KEYWORDS）与单字排除表。
"""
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

from analyzer import rule_analyzer
from analyzer.rule_analyzer import analyze_post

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
        # 把 rule_analyzer.py 複本放進無 keywords.json 的臨時目錄：須明確拋 FileNotFoundError，不得靜默用空詞表。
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


if __name__ == "__main__":
    unittest.main()
