"""公开看板导出：不放原帖原话、用户名、链接；占比和标签照留。

只用 unittest（2026-12-05：原本依赖 pytest，但 requirements.txt 只有 requests，
别人下载后照 README 跑 `python3 -m unittest discover -s tests` 会因缺 pytest 整档载入失败）。
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "method", "automation"))
import publish_public as pp  # noqa: E402

Q = {"text": "今天梭哈纳指了", "author": "某网友", "url": "https://www.xiaohongshu.com/explore/abc", "likes": 3}


def sample():
    flow = {"label": "偏冲进", "rush_share": 58.6, "counts": {"rush": 70, "flush": 47},
            "rush_quotes": [Q], "flush_quotes": [Q], "ask_quotes": [Q],
            "emotion": {"label": "分歧", "greed": 15, "fear": 16, "greed_quotes": [Q], "fear_quotes": [Q],
                        "greed_words": [["梭哈", 3]]},
            "stance": {"label": "偏看多", "bull": 34, "bear": 27, "bull_quotes": [Q], "bear_quotes": [Q]}}
    return {"latest": {"date": "2026-12-05", "sectors": {"nasdaq": {"flow": flow, "voices": {"greed": [Q], "panic": [Q]}}}},
            "flow_all": flow,
            "ticker_flow": [{"symbol": "NVDA", "label": "偏冲进", "rush": 9, "flush": 5, "rush_quotes": [Q]}],
            "alerts": [{"type": "EXTREME_BULL", "message": "NVDA极度看多：…（冲 9 : 逃 1）"}],
            "run_manifest": {"run_id": "x", "status": "success", "total_posts": 10, "raw_file": "a.jsonl",
                             "collection_errors": {"tiger": "/Users/a/b 超时"}}}


class PublicViewTest(unittest.TestCase):
    def test_strips_quotes_authors_links(self):
        out = pp.public_view(sample())
        s = json.dumps(out, ensure_ascii=False)
        for bad in ("某网友", "xiaohongshu.com", "今天梭哈纳指了", "_quotes", "voices", "/Users/", "raw_file"):
            self.assertNotIn(bad, s)
        self.assertTrue(out["public"] is True and out["public_notice"])

    def test_strips_quotes_in_subsections(self):   # 加密货币组的 BTC、ETH 子项也不放原话
        d = sample()
        d["latest"]["sectors"]["crypto"] = {"flow": d["flow_all"], "subs": {"BTC": d["flow_all"]}}
        out = pp.public_view(d)
        self.assertNotIn("_quotes", json.dumps(out, ensure_ascii=False))
        self.assertEqual(out["latest"]["sectors"]["crypto"]["subs"]["BTC"]["label"], "偏冲进")

    def test_drops_word_hits(self):   # 每日词表命中只给本机 logging 用
        d = sample()
        d["word_hits"] = {"态度": {"加仓": 3}}
        self.assertNotIn("word_hits", pp.public_view(d))

    def test_keeps_labels_and_numbers(self):
        out = pp.public_view(sample())
        f = out["latest"]["sectors"]["nasdaq"]["flow"]
        self.assertEqual((f["label"], f["rush_share"], f["counts"]["rush"]), ("偏冲进", 58.6, 70))
        self.assertEqual(f["emotion"]["label"], "分歧")
        self.assertEqual(f["emotion"]["greed_words"], [["梭哈", 3]])
        self.assertEqual(out["ticker_flow"][0]["label"], "偏冲进")
        self.assertEqual(out["alerts"][0]["type"], "EXTREME_BULL")
        self.assertEqual(out["run_manifest"]["collection_errors"], {"tiger": "出错"})

    def test_keeps_crawl_funnel(self):   # 2026-12-05：抓取总数只是数字，公开版也给
        d = sample()
        d["run_manifest"]["crawl_funnel"] = {"crawled": {"xhs": 3, "guba": 2, "tiger": 1, "total": 6}, "new": 4}
        self.assertEqual(pp.public_view(d)["run_manifest"]["crawl_funnel"]["crawled"]["total"], 6)

    def test_refuses_if_link_left(self):
        d = sample()
        d["alerts"][0]["message"] = "见 https://guba.eastmoney.com/news,usant,1.html"
        with self.assertRaises(ValueError):
            pp.public_view(d)

    def test_export_writes_docs(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "d.json")
            with open(src, "w", encoding="utf-8") as f:
                json.dump(sample(), f, ensure_ascii=False)
            page = os.path.join(tmp, "p.html")
            with open(page, "w", encoding="utf-8") as f:
                f.write("<html></html>")
            docs = os.path.join(tmp, "docs")
            path = pp.export(src, docs, page)
            with open(path, encoding="utf-8") as f:
                self.assertIs(json.load(f)["public"], True)
            self.assertTrue(os.path.exists(os.path.join(docs, "index.html")))
            self.assertTrue(os.path.exists(os.path.join(docs, ".nojekyll")))


class GuideTest(unittest.TestCase):
    def test_public_site_carries_usage_guide(self):
        out = pp.public_view(sample())
        titles = [g["title"] for g in out["public_guide"]]
        self.assertEqual(titles, ["怎么抓", "会不会自己改进", "怎么算", "GitHub 与公开看板"])
        readme = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md"),
                      encoding="utf-8").read()
        for g in out["public_guide"]:   # README「一页看懂」与公开看板同一份文字
            self.assertIn(g["text"], readme)


class OwnerRepoTest(unittest.TestCase):
    def test_owner_repo_only(self):
        for url in ("https://github.com/Tsanhl/mom-private-.git",
                    "git@github.com:Tsanhl/mom-private-.git",
                    "https://github.com/tsanhl/mom-private-"):
            self.assertTrue(pp.is_owner_repo(url), url)
        for url in ("https://github.com/someone/mom-private-.git",
                    "https://github.com/xtsanhl/mom-private-.git",
                    "https://github.com/Tsanhl/mom-private-fork.git", ""):
            self.assertFalse(pp.is_owner_repo(url), url)

    def test_daily_skips_in_someone_elses_copy(self):
        """别人下载的副本：--daily 不导出、不提交、不推送，返回 0（不发「推送失败」简讯）。"""
        called = []
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"PUBLIC_SITE": "1"}), \
                mock.patch.object(pp, "is_owner_repo", lambda url=None: False), \
                mock.patch.object(pp, "export", lambda *a, **k: called.append("export")), \
                mock.patch.object(pp, "push", lambda *a, **k: called.append("push")), \
                contextlib.redirect_stdout(buf):
            self.assertEqual(pp.main(["--push", "--daily"]), 0)
        self.assertEqual(called, [])
        self.assertIn("不是原仓库", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
