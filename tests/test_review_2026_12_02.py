"""2026-12-02 項目審查修正的回歸測試（全部 mock／臨時目錄，不聯網）。

覆蓋：
1. 跨日去重：同日重跑不濾掉首輪已見的真實帖；同一輪內跨板塊同一帖
   兩邊都保留；TTL 語義（D 首見、D+1／D+2 濾、D+3 重新計入）不變。
2. 宏觀：Yahoo 日線末條屬未收市交易時段（即時價）時剔除；已收市或
   meta 無 currentTradingPeriod 時照舊。
3. 關鍵詞匹配：英文詞按詞界、不分大小寫；中文單字詞剔除排除複合詞。
（原 3–6 項的 Playwright／X／webhook 已隨功能刪除。）
"""
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collectors import macro_collector as macro  # noqa: E402
from collectors.common import (  # noqa: E402
    dedupe_posts_cross_day,
    load_seen,
    save_seen,
)


def _real(i, platform="guba"):
    return {"platform": platform, "id": f"{platform}_{i}", "title": f"帖{i}",
            "is_synthetic": False}


class SameDayRerunTests(unittest.TestCase):
    def test_same_day_rerun_keeps_all_real_posts(self):
        posts = [_real(i) for i in range(50)]
        with tempfile.TemporaryDirectory() as d:
            seen = load_seen(d)
            kept1, seen = dedupe_posts_cross_day(posts, seen, today=date(2026, 12, 2))
            save_seen(d, seen, today=date(2026, 12, 2))
            seen = load_seen(d)
            kept2, _ = dedupe_posts_cross_day(
                [dict(p) for p in posts], seen, today=date(2026, 12, 2))
        self.assertEqual(len(kept1), 50)
        self.assertEqual(len(kept2), 50)

    def test_same_post_in_two_sectors_same_run_kept_in_both(self):
        seen = load_seen("/nonexistent-dir-for-test")
        post = _real(1, platform="xiaohongshu")
        a, seen = dedupe_posts_cross_day([post], seen, today=date(2026, 12, 2))
        b, seen = dedupe_posts_cross_day([dict(post)], seen, today=date(2026, 12, 2))
        self.assertEqual((len(a), len(b)), (1, 1))

    def test_ttl_semantics_unchanged(self):
        seen = load_seen("/nonexistent-dir-for-test")
        post = _real(7)
        kept = []
        from datetime import timedelta
        from config import DEDUP_TTL_DAYS
        d0 = date(2026, 12, 1)
        for k_days in (0, 1, DEDUP_TTL_DAYS - 1, DEDUP_TTL_DAYS):
            k, seen = dedupe_posts_cross_day([dict(post)], seen, today=d0 + timedelta(days=k_days))
            kept.append(len(k))
        self.assertEqual(kept, [1, 0, 0, 1])
        self.assertEqual(seen["seen_ids"][("guba", "guba_7")],
                         (d0 + timedelta(days=DEDUP_TTL_DAYS)).isoformat())

    def test_yesterday_post_still_filtered_on_rerun(self):
        seen = load_seen("/nonexistent-dir-for-test")
        post = _real(3)
        dedupe_posts_cross_day([post], seen, today=date(2026, 12, 1))
        k1, seen = dedupe_posts_cross_day([dict(post)], seen, today=date(2026, 12, 2))
        k2, seen = dedupe_posts_cross_day([dict(post)], seen, today=date(2026, 12, 2))
        self.assertEqual((len(k1), len(k2)), (0, 0))
        # 首次見到日期不因被濾而改動
        self.assertEqual(seen["seen_ids"][("guba", "guba_3")], "2026-12-01")


def _payload(closes, base, period=None):
    meta = {"currency": "USD", "symbol": "GC=F"}
    if period is not None:
        meta["currentTradingPeriod"] = {"regular": {"start": period[0], "end": period[1]}}
    return {"chart": {"result": [{
        "meta": meta,
        "timestamp": [base + 86400 * i for i in range(len(closes))],
        "indicators": {"quote": [{"close": closes}]},
    }], "error": None}}


class MacroOpenSessionTests(unittest.TestCase):
    BASE = 1796083200 + 5 * 3600  # 2026-12-01 05:00 UTC，與 GC=F 日線時間戳同形

    def test_open_session_bar_dropped(self):
        last_ts = self.BASE + 2 * 86400
        payload = _payload([100.0, 101.0, 105.0], self.BASE,
                           period=(last_ts, last_ts + 86340))
        parsed = macro.parse_yahoo_chart(payload, now_ts=last_ts + 3600)
        self.assertEqual(parsed["close"], 101.0)
        self.assertEqual(parsed["prev_close"], 100.0)
        self.assertEqual(parsed["date"], "2026-12-02")

    def test_closed_session_bar_kept(self):
        last_ts = self.BASE + 2 * 86400
        payload = _payload([100.0, 101.0, 105.0], self.BASE,
                           period=(last_ts, last_ts + 86340))
        parsed = macro.parse_yahoo_chart(payload, now_ts=last_ts + 86400)
        self.assertEqual(parsed["close"], 105.0)

    def test_next_session_not_started_keeps_last_bar(self):
        last_ts = self.BASE + 2 * 86400
        payload = _payload([100.0, 101.0, 105.0], self.BASE,
                           period=(last_ts + 86400, last_ts + 2 * 86400))
        parsed = macro.parse_yahoo_chart(payload, now_ts=last_ts + 80000)
        self.assertEqual(parsed["close"], 105.0)

    def test_no_trading_period_meta_unchanged(self):
        parsed = macro.parse_yahoo_chart(_payload([100.0, 101.0, 105.0], self.BASE))
        self.assertEqual(parsed["close"], 105.0)


if __name__ == "__main__":
    unittest.main()


# ------------------------------------------------------------------
# 2026-12-02 用戶批准的待決項 1–4（第二輪修正）
# ------------------------------------------------------------------
from analyzer.rule_analyzer import _kw_in, analyze_post  # noqa: E402


def _prev(sectors):
    return {"date": "2026-12-01", "timestamp": "2026-12-01T20:00:00", "sectors": sectors}


class EnglishKeywordMatchTests(unittest.TestCase):
    """待決 2：英文詞按詞界、不分大小寫；縮寫不再命中單詞內部。"""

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
        # 2026-12-04：小白分、买卖意图、旧情绪分随宝妈指数删掉；英文情绪词仍不分大小寫。
        r = analyze_post({"title": "All in on NVDA, LFG", "content": "", "platform": "tiger"}, "us_semis")
        self.assertGreater(r.emotion, 0)


class ChineseSingleCharTests(unittest.TestCase):
    """待決 3：單字詞剔除排除複合詞；「止损」不再是恐慌詞。"""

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
