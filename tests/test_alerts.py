"""警报：极度看多／极度看空（严格）——2026-12-04 用户：「extreme bull or bear and no conflicts」，选「严格」。"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import alerts  # noqa: E402


def _flow(a, e, s, rush=12, flush=3):
    return {"label": a, "counts": {"rush": rush, "flush": flush},
            "emotion": {"label": e, "greed": 8, "fear": 1}, "stance": {"label": s, "bull": 9, "bear": 2}}


class ExtremeAlertTests(unittest.TestCase):
    def test_strict_only_top_labels(self):
        t = alerts.targets_from(_flow("冲进", "贪婪", "看多"),
                                {"nasdaq": _flow("偏冲进", "贪婪", "看多"),        # 有「偏」→ 不算
                                 "ant": _flow("逃出", "恐慌", "看空", 2, 14),
                                 "us_semis": _flow("冲进", "分歧", "看多")},         # 情绪有冲突 → 不算
                                {"nasdaq": "美股大盘", "ant": "Anthropic", "us_semis": "美股半导体"},
                                [dict(symbol="NVDA", posts=20, rush=9, flush=1, label="冲进",
                                      emotion={"label": "贪婪", "greed": 5, "fear": 0},
                                      stance={"label": "看多", "bull": 6, "bear": 0}),
                                 dict(symbol="AMD", posts=3, rush=1, flush=0, label="样本不足",
                                      emotion={"label": "样本不足"}, stance={"label": "样本不足"})])
        got = {(a["scope"], a["key"], a["type"]) for a in alerts.evaluate(t, "2026-12-04")}
        self.assertEqual(got, {("overall", "_all", "EXTREME_BULL"), ("sector", "ant", "EXTREME_BEAR"),
                               ("ticker", "NVDA", "EXTREME_BULL")})
        msg = [a for a in alerts.evaluate(t, "2026-12-04") if a["key"] == "NVDA"][0]["message"]
        self.assertEqual(msg, "NVDA极度看多：态度冲进、情绪贪婪、看法看多（冲 9 : 逃 1；贪婪 5 : 恐慌 0；看多 6 : 看空 0）")

    def test_today_like_mixed_gives_nothing(self):
        t = alerts.targets_from(_flow("偏冲进", "分歧", "偏看多"), {}, {}, [])
        self.assertEqual(alerts.evaluate(t, "2026-12-04"), [])

    def test_run_writes_latest_and_history_once_per_day(self):
        t = alerts.targets_from(_flow("冲进", "贪婪", "看多"), {}, {}, [])
        with tempfile.TemporaryDirectory() as d:
            alerts.run_alerts(t, d, enabled=True)
            alerts.run_alerts(t, d, enabled=True)
            latest = json.load(open(os.path.join(d, "alerts_latest.json"), encoding="utf-8"))
            hist = open(os.path.join(d, "alert_history.jsonl"), encoding="utf-8").read().splitlines()
        self.assertEqual(len(latest["alerts"]), 1)
        self.assertEqual(len(hist), 1)

    def test_disabled_returns_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(alerts.run_alerts([], d, enabled=False), [])
            self.assertFalse(os.path.exists(os.path.join(d, "alerts_latest.json")))

    def test_missing_source_is_not_an_alert_any_more(self):
        self.assertFalse(hasattr(alerts, "SOURCE_NAMES"))
        self.assertEqual(set(alerts.RULES), {"EXTREME_BULL", "EXTREME_BEAR"})


if __name__ == "__main__":
    unittest.main()
