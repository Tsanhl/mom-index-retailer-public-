"""准确率周检（method/automation/accuracy.py）：资料夹名、抽样、不覆盖已标的 gold、精确率／召回率算法；
每周总检资料库（weekly_db.py）：一周一个资料夹，1. precision recall＋2. vs market，index.md 一周一行。"""
import os
import sys
import tempfile
import unittest
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "method", "automation"))

import accuracy as acc  # noqa: E402


def post(i, flow="none", emotion="none", stance="none"):
    return {"key": f"nasdaq|p{i:04d}", "sector": "nasdaq", "source": "XHS", "rules": "test0001", "pred_flow": flow,
            "pred_emotion": emotion, "pred_stance": stance, "text": f"帖 {i}", "url": ""}


def pop_fixture():
    # 200 帖：规则判 rush 20、flush 10、greed 5、bull 5，其余 none
    pop = [post(i) for i in range(200)]
    for i in range(20):
        pop[i]["pred_flow"] = "rush"
    for i in range(20, 30):
        pop[i]["pred_flow"] = "flush"
    for i in range(30, 35):
        pop[i]["pred_emotion"] = "greed"
    for i in range(35, 40):
        pop[i]["pred_stance"] = "bull"
    return pop


def label_all(rows, flow="none", emotion="none", stance="none"):
    for r in rows:
        r["gold_flow"] = r["gold_flow"] or flow
        r["gold_emotion"] = r["gold_emotion"] or emotion
        r["gold_stance"] = r["gold_stance"] or stance


class AccuracyTests(unittest.TestCase):
    def test_week_folder(self):
        s, e = acc.week_range(date(2026, 12, 13))
        self.assertEqual(acc.week_folder(s, e), "12-07-2026 - 12-13-2026")

    def test_draw_caps_and_is_repeatable(self):
        pop = pop_fixture()
        p1, r1 = acc.draw(pop, "seed", per_label=8, n_random=50)
        p2, r2 = acc.draw(pop, "seed", per_label=8, n_random=50)
        self.assertEqual([r["key"] for r in p1], [r["key"] for r in p2])
        self.assertEqual([r["key"] for r in r1], [r["key"] for r in r2])
        picked = [t for r in p1 for t in r["picked_for"].split("、")]
        self.assertEqual(picked.count("flow:rush"), 8)       # 20 帖抽 8
        self.assertEqual(picked.count("emotion:greed"), 5)   # 不足 8 就全取
        self.assertEqual(len(r1), 50)

    def test_sample_keeps_existing_gold_and_carries_old_weeks(self):
        pop = pop_fixture()
        with tempfile.TemporaryDirectory() as d:
            acc.sample(date(2026, 12, 13), out_root=d, pop=pop)
            path = os.path.join(acc.paths(date(2026, 12, 13), 7, d)["recall"], "sample.csv")
            rows = acc.read_csv(path)
            label_all(rows, "none", "none", "none")
            rows[0]["gold_flow"], rows[0]["note"] = "rush", "人工"
            acc.write_csv(path, rows)
            s = acc.sample(date(2026, 12, 13), out_root=d, pop=pop)   # 重跑：已标的不覆盖
            again = {r["key"]: r for r in acc.read_csv(path)}
            self.assertEqual(again[rows[0]["key"]]["gold_flow"], "rush")
            self.assertEqual(again[rows[0]["key"]]["note"], "人工")
            # 下一周抽到同一帖：自动带入以前标的
            acc.sample(date(2026, 12, 14), out_root=d, pop=pop)
            nxt = {r["key"]: r for r in acc.read_csv(
                os.path.join(acc.paths(date(2026, 12, 14), 7, d)["recall"], "sample.csv"))}
            if rows[0]["key"] in nxt:
                self.assertEqual(nxt[rows[0]["key"]]["gold_flow"], "rush")
            self.assertGreater(s["todo"], 0)   # precision 样本还没标

    def test_score_refuses_missing_gold(self):
        with tempfile.TemporaryDirectory() as d:
            acc.sample(date(2026, 12, 13), out_root=d, pop=pop_fixture())
            with self.assertRaises(SystemExit):
                acc.score(date(2026, 12, 13), out_root=d, pop=pop_fixture())

    def test_metrics_math(self):
        counts = {"flow": {"rush": 20, "flush": 10, "none": 170}, "emotion": {"none": 200},
                  "stance": {"none": 200}}
        # precision：rush 抽 10，判对 8
        prec = [dict(post(i, "rush"), picked_for="flow:rush", gold_flow="rush" if i < 8 else "none",
                     gold_emotion="none", gold_stance="none") for i in range(10)]
        # recall：随机 100 帖，其中规则没判 rush 的 90 帖里有 9 帖其实是 rush
        rec = [dict(post(100 + i, "rush" if i < 10 else "none"), picked_for="random",
                    gold_flow="rush" if i < 10 or i >= 91 else "none", gold_emotion="none", gold_stance="none")
               for i in range(100)]
        m = acc.metrics(prec, rec, counts)["flow:rush"]
        self.assertAlmostEqual(m["precision"], 0.8)
        # TP ≈ 20 × 0.8 = 16；FN ≈ 180 × 9/90 = 18；召回 ≈ 16/34
        self.assertAlmostEqual(m["fn_est"], 18.0)
        self.assertAlmostEqual(m["recall"], 16 / 34)
        self.assertEqual((m["r_caught"], m["r_gold"]), (10, 19))
        self.assertEqual(len(m["wrong"]), 2)
        self.assertEqual(len(m["missed"]), 9)

    def test_score_writes_reports(self):
        pop = pop_fixture()
        with tempfile.TemporaryDirectory() as d:
            acc.sample(date(2026, 12, 13), out_root=d, pop=pop)
            dirs = acc.paths(date(2026, 12, 13), 7, d)
            for kind in ("precision", "recall"):
                path = os.path.join(dirs[kind], "sample.csv")
                rows = acc.read_csv(path)
                for r in rows:   # gold ＝ 规则判断（全对）
                    r["gold_flow"] = r["pred_flow"] if r["pred_flow"] != "mixed" else "none"
                    r["gold_emotion"], r["gold_stance"] = r["pred_emotion"], r["pred_stance"]
                acc.write_csv(path, rows)
            res = acc.score(date(2026, 12, 13), out_root=d, pop=pop)
            self.assertEqual(res["m"]["flow:rush"]["precision"], 1.0)
            self.assertEqual(res["m"]["flow:rush"]["recall"], 1.0)
            for kind in ("precision", "recall"):
                self.assertTrue(os.path.exists(os.path.join(dirs[kind], "report.md")))
            self.assertIn("冲进 P 100%／R 100%", acc.summary_line(res))


class WeeklyDbTests(unittest.TestCase):
    """用户 2026-12-13：data/weekly review - database/<周>/ 下 1. precision recall、2. vs market。"""

    def test_parts_share_one_week_folder(self):
        import weekly_db as w
        d = date(2026, 12, 13)
        self.assertTrue(acc.paths(d, 7, "/x")["precision"].endswith("12-07-2026 - 12-13-2026/1. precision recall/precision"))
        self.assertEqual(w.market_note("2026-12-13", "/x"), "/x/12-07-2026 - 12-13-2026/2. vs market/note.txt")
        self.assertTrue(w.DB.endswith(os.path.join("data", "weekly review - database")))

    def test_index_one_row_per_week(self):
        import json
        import weekly_db as w
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "12-07-2026 - 12-13-2026", w.MARKET))
            os.makedirs(os.path.join(d, "11-29-2026 - 12-05-2026", w.MARKET))
            open(os.path.join(d, "12-07-2026 - 12-13-2026", w.MARKET, "note.txt"), "w", encoding="utf-8").write("回测：样本不足\n")
            m = {"flow:rush": {"precision": 0.8, "recall": 0.72}}
            with open(os.path.join(d, "history.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"week": "12-07-2026 - 12-13-2026", "rules": "aaaa", "m": {"flow:rush": {"precision": 0.6}}}) + "\n")
                f.write(json.dumps({"week": "12-07-2026 - 12-13-2026", "rules": "bbbb", "m": m}) + "\n")
            md = open(w.build_index(d), encoding="utf-8").read()
        rows = [l for l in md.splitlines() if l.startswith("| 1")]
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[0].startswith("| 12-07-2026"))                 # 新的在上
        self.assertIn("规则 bbbb：冲进 80%／72%", rows[0])                    # 同一周取最后一次计分
        self.assertIn("回测：样本不足", rows[0])
        self.assertIn("| — | — |", rows[1])

    def test_index_uses_latest_score_even_when_updated_in_place(self):
        import json
        import weekly_db as w
        with tempfile.TemporaryDirectory() as d:
            week = "12-07-2026 - 12-13-2026"
            os.makedirs(os.path.join(d, week, w.PR))
            with open(os.path.join(d, "history.jsonl"), "w", encoding="utf-8") as f:
                for rules, hour in [("aaaa", "12"), ("bbbb", "10")]:
                    entry = {"week": week, "rules": rules, "scored_at": f"2026-12-13T{hour}:00:00",
                             "m": {"flow:rush": {"precision": 0.8, "recall": 0.72}}}
                    f.write(json.dumps(entry) + "\n")
            with open(w.build_index(d), encoding="utf-8") as f:
                md = f.read()
            self.assertIn("规则 aaaa：冲进 80%／72%", md)
            self.assertNotIn("规则 bbbb", md)


if __name__ == "__main__":
    unittest.main()
