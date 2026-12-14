"""冲进／逃出分类（analyzer/flow.py，2026-12-04）。例句均为 2026-12-04 小红书真实标题。"""
import os
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from analyzer.flow import (  # noqa: E402
    age_hours, aggregate_flow, classify_flow, flow_label, keyword_yield, overlap, pick_flow_quotes,
    ticker_flow, unique_results,
)
from analyzer.rule_analyzer import analyze_post  # noqa: E402


class ClassifyTests(unittest.TestCase):
    CASES = [
        ("纳指第19次加仓日记：261204加仓10w", "rush", "did", ""),
        ("我妈让我把压岁钱一把子梭哈了", "rush", "did", ""),
        ("Anthropic $100跑了，下次80再见", "flush", "did", ""),
        ("美股一夜亏400美元，决定先停手了", "flush", "did", ""),
        ("昨天盯盘没睡好，干脆减仓清仓", "flush", "did", ""),
        ("AI反弹能抄底吗？", "ask", "ask", ""),
        ("英伟达还能买吗", "ask", "ask", ""),
        ("想抄底英伟达", "rush", "want", ""),
        ("被套了扛不住", "flush", "want", ""),
        ("卖了AMD买了英伟达", "mixed", "did", ""),
        ("突发比特币大跌，加密货币市场超万人爆仓", "none", "", "crypto"),     # 美股组：纯币帖不计
        ("比特币加仓了，NVDA也买了", "rush", "did", ""),                       # 提到美股代码照算
        ("大摩：不要犹豫，现在就是买入美股的时候", "none", "", "news"),
        ("vix抄底指南", "none", "", "education"),
        ("还好没抄底英伟达", "none", "", ""),
        ("SOXL一天蹦15%：我没追，等它回到哪儿再动手？", "none", "", ""),
        ("纳指这周走的不错，但【不是】买入信号", "none", "", ""),
        # 第 8 步核对原文后补（2026-12-04）
        ("买了Anthropic股票的人开香槟了吗？", "none", "", ""),
        ("持仓揭秘|木头姐11月操作, 卖飞英伟达", "none", "", "news"),
        ("场内纳指ETF怎么买？4步搞定🔥", "none", "", "education"),
        ("2026标普500&纳指100定投手册：买什么+怎么买", "none", "", "education"),
        ("AI看市｜大盘涨了，空单却在加仓", "none", "", "news"),
        ("想抄底又想保留现金？了解一下期权合成多头", "none", "", "education"),
        ("Claude新模型直接出卖了Anthorpic", "none", "", ""),
        ("错过了买入Anthropic…", "rush", "want", ""),
        ("主力为什么要打你的止损", "none", "", ""),
        # 做空仓位方向反转（用户 2026-12-04）
        ("soxs45.5止损了", "rush", "did", ""),
        ("清仓三倍做空半导体", "rush", "did", ""),
        ("今天买了SQQQ", "flush", "did", ""),
        ("卖了put", "rush", "did", ""),
        ("SOXL买入", "rush", "did", ""),
        ("做空ant爆仓位136有点慌啊兄弟们....", "none", "", ""),
        ("假如1999年买入100万英伟达", "none", "", ""),
        ("如果当初清仓就好了", "none", "", ""),
        # 单独的「抄底」「梭哈」只在本人说时才算（用户 2026-12-04 改词表）
        ("抄底的思考", "none", "", ""),
        ("梭哈之王VS复利之王", "none", "", ""),
        ("关键抄底信号已触发，史上高胜率指向底部", "none", "", ""),
        ("这波我抄底", "rush", "want", ""),
        ("尾盘梭哈了", "rush", "did", ""),
    ]

    def test_real_titles(self):
        for text, flow, stage, excluded in self.CASES:
            r = classify_flow(text, "xiaohongshu")
            self.assertEqual((r["flow"], r["stage"], r["excluded"]), (flow, stage, excluded), text)

    def test_flags_and_strength(self):
        r = classify_flow("48.2买入SOXS", "xiaohongshu")
        self.assertEqual(r["flow"], "flush")  # 买入做空 ETF＝逃出（2026-12-04 方向反转）
        self.assertTrue(r.get("short_flipped"))
        self.assertIn("leverage", r["flags"])
        self.assertIn("short_bet", r["flags"])
        self.assertEqual(r["strength"], 3)
        r = classify_flow("近期纳指加仓50W", "xiaohongshu")
        self.assertIn("big_money", r["flags"])
        r = classify_flow("我妈让我把压岁钱一把子梭哈了", "xiaohongshu")
        self.assertIn("newbie", r["flags"])

    def test_negation_exceptions(self):
        # 2026-12-04 审查：含「不／没」的复合词不是否定。
        for t in ("忍不住加仓了", "没忍住梭哈了", "不管了满仓"):
            self.assertEqual(classify_flow(t, "xiaohongshu")["flow"], "rush", t)
        self.assertEqual(classify_flow("不得不止损", "xiaohongshu")["flow"], "flush")
        r = classify_flow("实在扛不住清仓了", "xiaohongshu")
        self.assertEqual((r["flow"], r["stage"]), ("flush", "did"))
        self.assertEqual(classify_flow("还好没抄底英伟达", "xiaohongshu")["flow"], "none")

    def test_a_share_only_excluded(self):
        self.assertEqual(classify_flow("跌吧你，全仓了茅台，舒服", "guba")["excluded"], "a_share")
        self.assertEqual(classify_flow("A股疯起来，NVDA今天加仓了", "guba")["flow"], "rush")

    def test_guba_not_news_filtered(self):
        # 股吧已按 post_type 只留散户帖，不再按新闻词排除。
        self.assertEqual(classify_flow("听完黄仁勋听证我加仓了", "guba")["flow"], "rush")


class AgeTests(unittest.TestCase):
    BASE = "2026-12-04T10:00:00"

    def test_formats(self):
        self.assertAlmostEqual(age_hours("30分钟前", self.BASE), 0.5)
        self.assertEqual(age_hours("2小时前", self.BASE), 2.0)
        self.assertEqual(age_hours("昨天 19:08", self.BASE), 24.0)
        self.assertEqual(age_hours("3天前", self.BASE), 72.0)
        self.assertEqual(age_hours("2026-12-04 08:00:00", self.BASE), 2.0)
        self.assertEqual(age_hours("12-02", self.BASE), 58.0)
        self.assertIsNone(age_hours("", self.BASE))
        self.assertIsNone(age_hours("很久以前", self.BASE))

    def test_guba_beijing_time(self):
        # 股吧时间是北京时间；本机时区不同时要换算（2026-12-04 审查）。
        from collectors.common import cn_to_local
        local_base = cn_to_local(datetime(2026, 12, 4, 18, 0, 0)).isoformat()
        self.assertAlmostEqual(age_hours("2026-12-04 16:00:00", local_base, china_time=True), 2.0)


def _results(rows, sector="nasdaq"):
    now = datetime(2026, 12, 4, 10).isoformat()
    return [analyze_post({"id": f"{plat}_{i}", "title": t, "platform": plat, "keyword": kw,
                          "source_mark": {"xiaohongshu": "XHS", "guba": "GUBA"}[plat],
                          "published_at": "1小时前", "collected_at": now, "likes": i}, sector)
            for i, (t, plat, kw) in enumerate(rows)]


class CryptoFlowTests(unittest.TestCase):
    def test_crypto_ok_counts_coin_posts(self):
        self.assertEqual(classify_flow("我今天抄底了比特币", crypto_ok=True)["flow"], "rush")
        self.assertEqual(classify_flow("以太坊割肉了 亏麻了", crypto_ok=True)["flow"], "flush")
        self.assertEqual(classify_flow("以太坊割肉了 亏麻了")["excluded"], "crypto")

    def test_crypto_words(self):
        """加密货币用语（用户 2026-12-06 批准）。"""
        def f(t):
            r = classify_flow(t, "xiaohongshu", crypto_ok=True, need_crypto=True)
            return r["flow"], r["stage"]
        self.assertEqual(f("我一直在定投比特币"), ("rush", "did"))
        self.assertEqual(f("我在囤币 eth"), ("rush", "did"))
        self.assertEqual(f("开多 大饼"), ("rush", "did"))
        self.assertEqual(f("我准备做多 btc"), ("rush", "want"))
        self.assertEqual(f("勇敢做多 btc"), ("none", ""))             # 单独「做多」只在本人说时算
        self.assertEqual(f("我准备上车以太坊"), ("rush", "want"))
        self.assertEqual(f("带你上车比特币"), ("none", ""))            # 上车只在本人说时算
        self.assertEqual(f("停止定投比特币了"), ("flush", "did"))       # 不再算定投
        self.assertEqual(f("比特币空仓了"), ("flush", "did"))
        self.assertIn("leverage", classify_flow("合约空回本 btc", crypto_ok=True)["flags"])
        self.assertEqual(classify_flow("大饼跳水了，割肉")["excluded"], "crypto")   # 美股组：大饼也算币帖

    def test_stop_words_negate(self):
        self.assertEqual(classify_flow("停止加仓纳指了")["flow"], "none")

    def test_dca_and_long_words_need_action_or_self(self):
        """周检核对后收紧（2026-12-06）：单独「定投」「做多」多是内容帖或产品名。"""
        self.assertEqual(classify_flow("英伟达定投+1")["stage"], "did")
        self.assertEqual(classify_flow("定投第29周｜涨了一周，最后还是绿了")["flow"], "rush")
        self.assertEqual(classify_flow("VOO vs QQQM：定投10年，收益差多少")["flow"], "none")
        self.assertEqual(classify_flow("硅谷居士：定投还是梭哈？")["flow"], "none")
        self.assertEqual(classify_flow("三倍做多纳指TQQQ到底会不会清零？")["flow"], "none")
        self.assertEqual(classify_flow("特靠谱，英伟达，做多，做空，赚翻了")["flow"], "none")
        self.assertEqual(classify_flow("特朗普:今天我支持，明天我反对，做空做多信手拈来 NVDA")["flow"], "none")
        self.assertEqual(classify_flow("承接是真强继续做多 NVDA")["stage"], "did")
        self.assertEqual(classify_flow("2月1号做空仓位和价格 NVDA")["flow"], "none")   # 「做空仓位」不是空仓

    def test_crypto_etf_board_counts_as_btc(self):
        rs = _results([("IBIT 今天又加仓了", "guba", "usIBIT"), ("割肉了，比特币扛不住", "xiaohongshu", "比特币清仓")],
                      sector="crypto")
        tf = {d["symbol"]: d for d in ticker_flow({"crypto": rs}, named=["BTC", "ETH"])}
        self.assertEqual(tf["BTC"]["posts"], 2)
        self.assertNotIn("IBIT", tf)


class WordHitsTest(unittest.TestCase):
    def test_counts_each_post_once_and_skips_excluded(self):
        from analyzer.flow import rules_version, word_hits
        rs = _results([("我加仓了纳指，看好", "xiaohongshu", "纳指"), ("加仓加仓QQQ", "xiaohongshu", "纳指"),
                       ("华尔街大摩加仓纳指", "xiaohongshu", "纳指")])
        wh = word_hits({"nasdaq": rs, "us_semis": rs[:1]})          # 同帖两组都有：只算一次
        self.assertEqual(wh["态度"]["加仓"], 2)                      # 新闻帖不算
        self.assertEqual(wh["看法"].get("看好"), 1)
        self.assertRegex(rules_version(), r"^[0-9a-f]{8}$")


class AggregateTests(unittest.TestCase):
    def test_label_thresholds(self):
        self.assertEqual(flow_label(8, 2, 6)["label"], "冲进")
        self.assertEqual(flow_label(5, 5, 6)["label"], "拉锯")
        self.assertEqual(flow_label(1, 9, 6)["label"], "逃出")
        self.assertEqual(flow_label(3, 0, 2)["label"], "样本不足")

    def test_aggregate(self):
        rs = _results([("加仓纳指了", "xiaohongshu", "加仓纳指"), ("满仓QQQ", "xiaohongshu", "QQQ"),
                       ("清仓了", "guba", "usQQQ"), ("还能买吗", "xiaohongshu", "纳指"),
                       ("华尔街大佬喊多", "xiaohongshu", "纳指"), ("买了SPY", "guba", "usSPY"),
                       ("抄底了纳指", "xiaohongshu", "纳指")])
        agg = aggregate_flow(rs)
        self.assertEqual(agg["counts"]["rush"], 4)
        self.assertEqual(agg["counts"]["flush"], 1)
        self.assertEqual(agg["counts"]["ask"], 1)
        self.assertEqual(agg["excluded"], {"news": 1})
        self.assertEqual(agg["label"], "冲进")
        self.assertEqual(agg["by_source"]["GUBA"]["flush"], 1)
        self.assertEqual(agg["last48h"], {"rush": 4, "flush": 1})
        self.assertTrue(1 <= len(agg["rush_quotes"]) <= 5)

    def test_ticker_flow_counts_guba_board(self):
        rs = _results([("今晚继续新高，加仓了", "guba", "usNVDA"), ("割肉了", "guba", "usNVDA"),
                       ("英伟达满仓", "xiaohongshu", "英伟达")], sector="us_semis")
        tf = {d["symbol"]: d for d in ticker_flow({"us_semis": rs})}
        self.assertEqual((tf["NVDA"]["posts"], tf["NVDA"]["rush"], tf["NVDA"]["flush"]), (3, 2, 1))

    def test_keyword_yield(self):
        rs = _results([("加仓纳指了", "xiaohongshu", "加仓纳指"), ("纳指走势", "xiaohongshu", "加仓纳指")])
        ky = keyword_yield({"nasdaq": rs})
        self.assertEqual(ky[0]["yield_pct"], 50.0)

    def test_unique_results_counts_each_post_once(self):
        a = _results([("加仓纳指了", "xiaohongshu", "纳指")])
        b = _results([("加仓纳指了", "xiaohongshu", "英伟达")], sector="us_semis")  # 同 id xiaohongshu_0
        self.assertEqual(len(unique_results({"nasdaq": a, "us_semis": b})), 1)

    def test_quotes_latest_first_and_both_sources(self):
        rs = _results([(f"加仓纳指了{i}", "xiaohongshu", "纳指") for i in range(6)]
                      + [("今天加仓了", "guba", "usQQQ")])
        rs[0].age_hours = 200.0  # 旧帖排后
        qs = pick_flow_quotes(rs, "rush", 5)
        self.assertEqual(len(qs), 5)
        self.assertIn("guba", [q["platform"] for q in qs])          # 一个来源最多 3 条
        self.assertNotIn("加仓纳指了0", [q["text"] for q in qs])     # 7 天前的旧帖让位

    def test_overlap_counts_both_sides(self):
        ov = overlap({"nasdaq": [{"id": "a"}, {"id": "b"}], "us_semis": [{"id": "a"}], "ant": []})
        self.assertEqual(ov["posts"], 1)
        self.assertEqual(ov["pairs"], {"nasdaq+us_semis": 1})
        self.assertEqual(ov["by_sector"], {"nasdaq": 1, "us_semis": 1, "ant": 0})


class AccuracyWeek1Fixes(unittest.TestCase):
    """2026-12-13 准确率周检第一周的误判、漏判（用户：照这个方法改）。"""

    def test_questions_are_not_actions(self):
        self.assertEqual(classify_flow("可以抄底了吗🤔兄弟们", "xiaohongshu")["flow"], "ask")
        self.assertEqual(classify_flow("可以做空了吗", "guba")["flow"], "ask")
        self.assertEqual(classify_flow("年年买在市场最高点，会血亏吗？", "xiaohongshu")["flow"], "none")
        self.assertEqual(classify_flow("SMC聪明钱是什么？为什么一止损价格就反弹？", "xiaohongshu")["flow"], "none")
        # 别的分句照算
        self.assertEqual(classify_flow("我抄底了，还能涨吗？", "xiaohongshu")["flow"], "rush")
        self.assertEqual(classify_flow("谁说ANT不能买？这可太能买了", "xiaohongshu")["flow"], "rush")

    def test_new_action_words(self):
        self.assertEqual(classify_flow("大一定投纳指第52天记录", "xiaohongshu")["flow"], "rush")
        self.assertEqual(classify_flow("定投打卡📈｜纳指620✅", "xiaohongshu")["flow"], "rush")
        self.assertEqual(classify_flow("卖早了", "guba")["flow"], "flush")
        self.assertEqual(classify_flow("SOXL又破前低，今天能不能接？", "xiaohongshu")["flow"], "ask")

    def test_advice_others_and_stop_settings(self):
        self.assertEqual(classify_flow("下周一，又是个适合加仓的好时机", "xiaohongshu")["flow"], "none")
        self.assertEqual(classify_flow("来吧！大阴线我已经设置止损280，", "xiaohongshu")["flow"], "none")
        self.assertEqual(classify_flow("如果我是美国人，卖房卖车梭哈英伟达！猛干", "guba")["flow"], "none")

    def test_stance_words(self):
        from analyzer.flow import classify_stance
        self.assertEqual(classify_stance("又tm出利空了")["stance"], "")
        self.assertEqual(classify_stance("美股纳指，利空落地，加仓等新行情了")["stance"], "bull")
        self.assertEqual(classify_stance("比特币4w已见底，熊市结束！")["stance"], "bull")
        self.assertEqual(classify_stance("大盘还没跌完，周三见分晓")["stance"], "bear")
        self.assertEqual(classify_stance("又买贵了，草")["stance"], "")


class AccuracyWeek1Round2(unittest.TestCase):
    """2026-12-13 第二轮（用户：这周的改进做完、扩词表）：看法、恐慌的漏判。"""

    def _a(self, t, sec="ant", plat="guba"):
        from analyzer.rule_analyzer import analyze_post
        return analyze_post({"id": t, "title": t, "platform": plat, "published_at": "2026-12-10 10:00"}, sec)

    def test_stance_predictions(self):
        from analyzer.flow import classify_stance
        for t in ("今天必定新低的", "有望破新低！加油！", "要开始无量下跌了。", "120强压，可以空了", "十万亿rmb什么概念，就等基金接盘了"):
            self.assertEqual(classify_stance(t)["stance"], "bear", t)
        for t in ("又要新高了……", "新高的走势", "世界属于民主党这叫投名状预计会炒到五万亿市值。"):
            self.assertEqual(classify_stance(t)["stance"], "bull", t)
        self.assertEqual(classify_stance("要创新低吗")["stance"], "")          # 问句不算
        self.assertEqual(classify_stance("美股｜ANT上新高")["stance"], "")     # 描述行情不算

    def test_short_guba_posts_are_personal(self):
        from analyzer.flow import _personal
        self.assertTrue(_personal(self._a("完蛋了")))
        self.assertLess(self._a("还能不能让人活啊").emotion, 0)
        self.assertFalse(_personal(self._a("完蛋了", plat="xiaohongshu")))   # 小红书标题照旧要第一人称

    def test_dca_checkin_not_spam(self):
        r = self._a("定投打卡📈｜纳指620✅", "nasdaq", "xiaohongshu")
        self.assertEqual((r.level, r.flow), ("", "rush"))
        self.assertEqual(self._a("每日签到打卡").level, "垃圾帖")

    def test_liquidation_news_and_short_close(self):
        self.assertEqual(classify_flow("比特币凌晨闪崩至41541美元 单日爆仓", "xiaohongshu")["flow"], "none")
        self.assertEqual(classify_flow("刷到无数人BTC爆仓一夜归零返贫的感受", "xiaohongshu")["flow"], "none")
        self.assertEqual(classify_flow("我爆仓了", "xiaohongshu")["flow"], "flush")
        self.assertEqual(classify_flow("爆仓了", "guba")["flow"], "flush")                # 股吧短帖＝本人
        self.assertEqual(classify_flow("不做空了，改做多了", "guba")["flow"], "rush")
        self.assertEqual(classify_flow("115设了止损线。应该到不了吧", "guba")["flow"], "none")

    def test_market_words_not_greed(self):
        self.assertEqual(self._a("kimi概念起飞").greed_hits, [])
        self.assertEqual(self._a("终于暴涨了").greed_hits, [])
        self.assertIn("梭哈", self._a("准备梭哈了").greed_hits)

    def test_disclaimer_not_panic(self):
        self.assertEqual(self._a("股票投资风险极大，严禁加杠杆，随时会有巨亏的风险。").fear_hits, [])
        self.assertIn("巨亏", self._a("巨亏，死在了spx跳水前5分钟").fear_hits)


class AccuracyWeek1Round3(unittest.TestCase):
    """2026-12-13 第三轮（用户：再改一轮）＋评论区常见说法。"""

    def _a(self, t, plat="guba"):
        from analyzer.rule_analyzer import analyze_post
        return analyze_post({"id": t, "title": t, "platform": plat}, "us_semis")

    def test_someone_elses_self(self):
        self.assertEqual(classify_flow("富爸爸清崎说自己清仓了", "xiaohongshu")["flow"], "none")
        self.assertEqual(classify_flow("我自己清仓了", "xiaohongshu")["flow"], "flush")

    def test_liquidation_words(self):
        self.assertEqual(classify_flow("爆仓了", "xiaohongshu")["flow"], "flush")
        self.assertEqual(classify_flow("我115爆仓位，你能秒我", "guba")["flow"], "none")
        self.assertEqual(self._a("我115爆仓位").fear_hits, [])

    def test_market_words_and_others_views(self):
        from analyzer.flow import classify_stance
        self.assertEqual(self._a("制造恐慌来维持股价，崩盘是必然的").fear_hits, [])
        self.assertEqual(classify_stance("制造恐慌来维持股价，崩盘是必然的")["stance"], "bear")   # 崩盘仍是看空
        self.assertEqual(classify_stance("space和克劳德必须活一个。大家看好吧。")["stance"], "")
        self.assertEqual(classify_stance("虽然市场看空占绝大部分，但流通盘少")["stance"], "")

    def test_trapped_at_the_top(self):
        self.assertIn("半山腰", self._a("我被挂在半山腰了", "xhs_comment").fear_hits)
        self.assertIn("站岗", self._a("又在山顶站岗", "xhs_comment").fear_hits)


class CommentQuotesTest(unittest.TestCase):
    """评论区（2026-12-13）：情绪最强的评论，同样的话只列一次。"""

    def test_same_words_listed_once(self):
        from analyzer.flow import aggregate_comments
        from analyzer.rule_analyzer import analyze_post
        rs = [analyze_post({"id": f"c{i}", "title": t, "platform": "xhs_comment", "likes": 9 - i, "parent_id": f"xhs_n{i}"},
                           "us_semis") for i, t in enumerate(["我被挂在半山腰了", "我被挂在半山腰了", "被套了，只能熬"])]
        c = aggregate_comments(rs, quotes=3)
        self.assertEqual([q["text"] for q in c["fear_quotes"]], ["我被挂在半山腰了", "被套了，只能熬"])
        self.assertEqual(c["comments"], 3)
        self.assertEqual(c["notes"], 3)


if __name__ == "__main__":
    unittest.main()


class EmotionTests(unittest.TestCase):
    """2026-12-04 用户：看散户态度＋情绪。情绪只计个人帖。"""

    def _r(self, title, sector="nasdaq"):
        return analyze_post({"id": title, "title": title, "platform": "xiaohongshu",
                             "source_mark": "XHS", "published_at": "1小时前"}, sector)

    def test_only_personal_posts_count(self):
        from analyzer.flow import aggregate_emotion
        rs = [self._r("尾盘梭哈了"), self._r("梭哈特斯拉，我赢麻了！"),
              self._r("我在也不敢玩Mrvl财报了，亏麻了"),
              self._r("英伟达暴跌反转为什么是末日期权的圣杯时刻")]  # 分析帖：暴跌是描述行情
        e = aggregate_emotion(rs)
        self.assertEqual((e["greed"], e["fear"]), (2, 1))
        self.assertEqual(e["label"], "样本不足")
        self.assertEqual(e["greed_words"][0], ["梭哈", 2])
        self.assertEqual(len(e["greed_quotes"]), 2)

    def test_quotes_prefer_own_posts(self):
        from analyzer.flow import aggregate_emotion
        # 2026-12-13：「抄底」不再算贪婪（准确率周检），改用「梭哈」
        rs = [self._r("梭哈的思考"), self._r("11月25日我梭哈了！")]
        e = aggregate_emotion(rs, quotes=1)
        self.assertEqual(e["greed_quotes"][0]["text"], "11月25日我梭哈了！")

    def test_label(self):
        from analyzer.flow import emotion_label
        self.assertEqual(emotion_label(22, 10)["label"], "贪婪")
        self.assertEqual(emotion_label(5, 5)["label"], "分歧")
        self.assertEqual(emotion_label(1, 9)["label"], "恐慌")
        self.assertEqual(emotion_label(2, 1)["label"], "样本不足")

    def test_flow_carries_emotion(self):
        agg = aggregate_flow([self._r("尾盘梭哈了")])
        self.assertIn("emotion", agg)
        self.assertEqual(agg["emotion"]["greed"], 1)


class AntGapTests(unittest.TestCase):
    """2026-12-04 用户：「ANT 抓不到？试试是不是词的问题」。例句均为当日小红书／股吧 ANT 真实标题。"""

    def test_missed_action_words(self):
        for t, flow in [("ANT止盈了", "flush"), ("ANT：110落袋为安，接下来怎么做", "flush"),
                        ("感恩节前接的飞刀：78的ANT，142的NVDA。", "rush"),
                        ("12月3日全网看空机器人，我凭什么敢低吸", "rush"),
                        ("啊 ANT 这波什么时候跑", "flush")]:
            self.assertEqual(classify_flow(t, "xiaohongshu")["flow"], flow, t)

    def test_short_open_close_not_flipped(self):
        self.assertEqual(classify_flow("这个位置开始空Ant", "xiaohongshu")["flow"], "flush")
        self.assertEqual(classify_flow("冲早浪前空一波臭克劳德", "xiaohongshu")["flow"], "flush")
        self.assertEqual(classify_flow("我做空了纳指", "xiaohongshu")["flow"], "flush")
        # 2026-12-10：「已做空」；「开了…空单」中间可夹几个字，不跨标点
        self.assertEqual(classify_flow("AMD已做空。这轮必须看到380", "guba")["flow"], "flush")
        self.assertEqual(classify_flow("AMD和nvda一样直接开了三倍空单", "guba")["flow"], "flush")
        self.assertEqual(classify_flow("我开了空单 NVDA", "xiaohongshu")["flow"], "flush")
        self.assertNotIn("开了…空单", classify_flow("NVDA开了，空单还拿着吗", "guba")["hits"])
        r = classify_flow("幸亏把空单平了", "xiaohongshu")
        self.assertEqual(r["flow"], "rush")
        self.assertFalse(r.get("short_flipped"))
        # 原有反转不变：买 SOXS＝逃出
        self.assertEqual(classify_flow("48.2买入SOXS", "xiaohongshu")["flow"], "flush")


class StanceTests(unittest.TestCase):
    def test_classify(self):
        from analyzer.flow import classify_stance
        for t, st in [("不耽误今晚继续新高", "bull"), ("要拉爆空头了", "bull"),
                      ("估计还要下跌。感觉股价合理下跌95%", "bear"), ("都是噱头，又来割韭菜了", "bear"),
                      ("我不看好 Anthropic", "bear"),          # 长词先配：不算「看好」
                      ("Anthropic真的贵吗", ""),               # 问句不算
                      ("12月3日全网看空机器人，我凭什么敢低吸", ""),  # 别人的看法
                      ("Anthropic将纳入纳指100", "")]:
            self.assertEqual(classify_stance(t)["stance"], st, t)
        self.assertEqual(classify_stance("继续看好", excluded="news")["stance"], "")

    def test_small_sample_gives_average_and_all_quotes(self):
        from analyzer.flow import aggregate_stance, stance_label
        self.assertEqual(stance_label(2, 1), {"label": "样本不足", "bull_share": 66.7})
        self.assertEqual(stance_label(0, 0)["bull_share"], None)
        rs = _results([("不耽误今晚继续新高", "guba", "usANT"), ("要拉爆空头了", "guba", "usANT"),
                       ("流通股太少，容易拉升", "guba", "usANT"), ("都是噱头，又来割韭菜了", "guba", "usANT")], "ant")
        st = aggregate_stance(rs, quotes=2)
        self.assertEqual((st["bull"], st["bear"], st["label"], st["bull_share"]), (3, 1, "样本不足", 75.0))
        self.assertTrue(st["small"])
        self.assertEqual(len(st["bull_quotes"]), 3)  # 不足 10 帖：原文全列，不受 quotes=2 限制

    def test_flow_carries_stance_and_small_share(self):
        rs = _results([("ANT止盈了", "xiaohongshu", "ANT"), ("感恩节前接的飞刀：78的ANT", "xiaohongshu", "ANT"),
                       ("这个位置开始空Ant", "xiaohongshu", "ANT")], "ant")
        f = aggregate_flow(rs, quotes=1)
        self.assertEqual(f["label"], "样本不足")
        self.assertIsNotNone(f["rush_share"])      # 样本不足也给平均
        self.assertEqual(len(f["flush_quotes"]), 2)  # 不足 10 帖原文全列
        self.assertIn("stance", f)

    def test_named_ticker_listed_with_one_post(self):
        rs = _results([("ANT止盈了", "xiaohongshu", "ANT")], "ant")
        self.assertEqual(ticker_flow({"ant": rs}), [])
        t = ticker_flow({"ant": rs}, named=["ANT"])
        self.assertEqual((t[0]["symbol"], t[0]["posts"], t[0]["named"]), ("ANT", 1, True))
        self.assertIn("stance", t[0])


class AntReviewTests(unittest.TestCase):
    def test_others_blowup_and_income_high(self):
        from analyzer.flow import classify_stance
        self.assertEqual(classify_flow("爆仓的AI股神写了一封167页长信：信仰不变", "xiaohongshu")["flow"], "none")
        self.assertEqual(classify_stance("唠嗑：这个月的收入又再创新高了")["stance"], "")


class MisclassFixes20261205(unittest.TestCase):
    """2026-12-05 抽查今日原文的误判（用户：修正误判）。例句是当天真实标题；另附「照算」的对照句。"""

    def test_hypothetical_if_years_ago(self):
        self.assertEqual(classify_flow("如果五年前买了1万元英伟达，现在会怎样？", "xiaohongshu")["flow"], "none")
        self.assertEqual(classify_flow("要是三年前梭哈了AMD", "xiaohongshu")["flow"], "none")
        # 没有「如果」：真的做了
        r = classify_flow("我三年前买的英伟达，今天清仓了", "xiaohongshu")
        self.assertEqual((r["flow"], r["stage"]), ("flush", "did"))
        # 「如果」后面不是时间：照常判断
        self.assertEqual(classify_flow("如果明天还跌我就加仓了，今天先买了一点", "xiaohongshu")["flow"], "rush")

    def test_crowd_and_fund_posts_are_not_own_action(self):
        self.assertEqual(classify_flow("八大巨头喊换锁！13万人爆仓！🍉", "xiaohongshu")["flow"], "none")
        self.assertEqual(classify_flow("华宝致远调仓变激进了，买了3倍做多半导体", "xiaohongshu")["excluded"], "news")
        # 第一人称照算
        self.assertEqual(classify_flow("我爆仓了，13万没了", "xiaohongshu")["flow"], "flush")
        self.assertEqual(classify_flow("纳指基金加仓了", "xiaohongshu")["flow"], "rush")

    def test_promo_posts_excluded_even_with_first_person(self):
        t = "以上是昨晚盘中的减仓提醒，当时SPX在7415附近一直冲不上去。大家可以把我设为星标 / 常读（特别关注），可以优先收到我的新文章"
        self.assertEqual(classify_flow(t, "tiger")["excluded"], "promo")
        self.assertEqual(classify_flow("今天减仓了一半，心里踏实了", "tiger")["flow"], "flush")

    def test_sarcastic_stance(self):
        from analyzer.flow import classify_stance
        self.assertEqual(classify_stance("这股邪门了，不管什么利空，就一个字，涨，md")["stance"], "bull")
        self.assertEqual(classify_stance("这还高估啊，周一啦10个点直接干爆龙头就完了")["stance"], "bull")
        self.assertEqual(classify_stance("12.4 存储大涨 但便宜的背后往往是陷阱")["stance"], "bear")
        self.assertEqual(classify_stance("这波是空头陷阱")["stance"], "bull")
        # 原本的判断不变（「利空」2026-12-13 起不算看法：多是报消息）
        self.assertEqual(classify_stance("利空太多了")["stance"], "")
        self.assertEqual(classify_stance("英伟达估值高估了")["stance"], "bear")
        self.assertEqual(classify_stance("现在很便宜")["stance"], "bull")


class EmotionSkip20261205(unittest.TestCase):
    """「就完了」＝这样就行，不是恐慌（用户 2026-12-05：修正误判）。"""

    def test_just_do_it_is_not_fear(self):
        from analyzer.rule_analyzer import emotion_score
        for t in ("这还高估啊，周一啦10个点直接干爆龙头就完了", "纯靠消息面拉股价，空就完了", "拿着就完了"):
            self.assertEqual(emotion_score(t)[2], [], t)
        for t in ("时图死叉的话，后面几天就完了", "完了完了，明天又一根", "美股也是完了"):
            self.assertIn("完了", emotion_score(t)[2], t)
