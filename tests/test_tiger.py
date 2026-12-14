"""老虎社区第三来源（用户 2026-12-04：免费、不用登录就加）。不连网：只测转换。"""
import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from collectors.tiger_collector import clean_text, to_posts  # noqa: E402

NOW = datetime(2026, 12, 4, 12, 0, 0)


def _card(tid, text, when, kind="TWEET", likes=1):
    return {"cardType": kind, "cardData": [{"tweetId": tid, "plainDigest": text, "likeCount": likes,
                                            "commentCount": 2, "viewCount": 30, "author": {"name": "a"},
                                            "gmtCreate": int(when.timestamp() * 1000)}]}


class TigerTests(unittest.TestCase):
    def test_clean_text(self):
        self.assertEqual(clean_text("‌$Anthropic(ANT)$ ‌‌这是个三倍指数ETF吗？"), "这是个三倍指数ETF吗？")

    def test_to_posts_filters(self):
        st = {}
        items = [_card("1", "$Anthropic(ANT)$ 下周要上130了吧", datetime(2026, 12, 4, 7, 20)),
                 _card("2", "老帖", datetime(2026, 11, 20, 7, 0)),
                 _card("3", "新闻卡", datetime(2026, 12, 4, 8, 0), kind="NEWS"),
                 _card("4", "$Anthropic(ANT)$", datetime(2026, 12, 4, 8, 0))]
        ps = to_posts(items, "ant", "ANT", now=NOW, stats=st)
        self.assertEqual([p["title"] for p in ps], ["下周要上130了吧"])
        p = ps[0]
        self.assertEqual((p["platform"], p["source_mark"], p["keyword"], p["published_at"], p["likes"]),
                         ("tiger", "TIGER", "ANT", "2026-12-04 07:20:00", 1))
        self.assertEqual((st["dropped_old"], st["dropped_other"], st["dropped_empty"]), (1, 1, 1))

    def test_ticker_counts_page_symbol(self):
        from analyzer.rule_analyzer import analyze_post
        from analyzer.flow import ticker_flow
        ps = to_posts([_card("1", "下周要上130了吧", datetime(2026, 12, 4, 7, 20))], "ant", "ANT", now=NOW)
        r = analyze_post(ps[0], "ant")
        t = ticker_flow({"ant": [r]}, named=["ANT"])
        self.assertEqual(t[0]["symbol"], "ANT")

    def test_config(self):
        import config
        self.assertEqual(config.COLLECTION_ORDER, ["xiaohongshu", "guba", "tiger"])
        self.assertEqual(config.TIGER_SECTORS["nasdaq"]["symbols"], ["SPY", "QQQ", "TQQQ"])
        self.assertNotIn("TIGER", config.EXPECTED_SOURCES["ant"])  # 附加来源，缺了不发警报


if __name__ == "__main__":
    unittest.main()


class TigerNoiseTests(unittest.TestCase):
    def test_long_text_cut_and_chu_le(self):
        from analyzer.flow import classify_flow
        long = "今天应该是很多的朋友看到比较恶心的一天，因为英伟达又跌了三个点。" * 5 + "我卖出了"
        ps = to_posts([_card("9", long, datetime(2026, 12, 4, 7, 0))], "us_semis", "NVDA", now=NOW)
        self.assertLessEqual(len(ps[0]["title"]), 120)
        self.assertEqual(ps[0]["content"], "")
        self.assertEqual(classify_flow("12月1日，DeepSeek晒出了一组数据", "tiger")["flow"], "none")
        self.assertEqual(classify_flow("先清仓了！落袋为安！总收益15%+", "tiger")["flow"], "flush")
