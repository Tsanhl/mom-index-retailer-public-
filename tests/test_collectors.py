"""Collector tests — all network calls are mocked, no real scraping.
2026-12-04：X／小红书 API／Playwright 采集器已移除；股吧改读美股吧页内 article_list JSON。
Run: python3 -m unittest discover -s tests -v
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collectors.common import dedupe_posts, load_dotenv, load_jsonl, normalize_post, save_raw  # noqa: E402
from collectors import guba_collector  # noqa: E402

NOW = datetime(2026, 12, 4, 18, 0, 0)


def _item(pid, title, post_type=0, published="2026-12-04 10:00:00", nick="股友A", clicks=10, comments=1):
    return {"post_id": pid, "post_title": title, "post_type": post_type, "post_publish_time": published,
            "user_nickname": nick, "post_click_count": clicks, "post_comment_count": comments,
            "stockbar_code": "usNVDA"}


def _page(items):
    body = json.dumps({"re": items, "count": len(items), "bar_code": "usNVDA"}, ensure_ascii=False)
    return f"<html><script>var article_list={body};    var other_list=[];</script></html>"


GUBA_PAGE = _page([
    _item(1001, "加仓英伟达了，满仓干"),
    _item(1002, "英伟达资讯：黄仁勋出席听证", post_type=1, nick="英伟达资讯"),
    _item(1003, "专栏：AI 硬件怎么看", post_type=20, nick="财富号"),
    _item(1004, "去年的置顶旧帖", published="2026-10-01 09:00:00"),
    _item(1005, "割肉了，不玩了", clicks=99, comments=7),
])


def _resp(status=200, text="", json_data=None, headers=None):
    m = MagicMock()
    m.status_code = status
    m.text = text
    m.headers = headers or {}
    m.encoding = "utf-8"
    m.json.return_value = json_data if json_data is not None else {}
    m.raise_for_status.side_effect = None if status < 400 else Exception(f"HTTP {status}")
    return m


class TestCommon(unittest.TestCase):
    def test_normalize_and_dedupe(self):
        p = normalize_post({"id": "1", "title": "hi"}, platform="xiaohongshu", sector="ant")
        self.assertEqual(p["source_mark"], "XHS")
        self.assertEqual(p["sector"], "ant")
        self.assertNotIn("is_synthetic", p)   # 合成样本 2026-12-04 删掉
        posts = [p, dict(p), normalize_post({"id": "2", "title": "hi"}, platform="xiaohongshu")]
        # second is same id -> dropped; third has its own id -> kept even with the same title
        # (2026-12-04 review: short Guba titles like "又来了" are shared by different posts)
        self.assertEqual(len(dedupe_posts(posts)), 2)
        no_id = [normalize_post({"id": "", "title": "又来了"}, platform="guba") for _ in range(2)]
        self.assertEqual(len(dedupe_posts(no_id)), 1)  # title is only the fallback key

    def test_guba_mark(self):
        self.assertEqual(normalize_post({"id": "g"}, platform="guba")["source_mark"], "GUBA")

    def test_save_raw_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path = save_raw({"ant": [normalize_post({"id": "a1", "title": "t"}, platform="guba", sector="ant")]}, d)
            rows = load_jsonl(path)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["sector"], "ant")


class TestDotenv(unittest.TestCase):
    def test_load_dotenv_sets_keys_and_env_wins(self):
        with tempfile.TemporaryDirectory() as d:
            env = Path(d) / ".env"
            env.write_text('MOM_TEST_KEY=test-key\n', encoding="utf-8")
            os.environ.pop("MOM_TEST_KEY", None)
            self.assertEqual(load_dotenv(str(env)), str(env))
            self.assertEqual(os.environ["MOM_TEST_KEY"], "test-key")
            os.environ["MOM_TEST_KEY"] = "terminal"
            load_dotenv(str(env))
            self.assertEqual(os.environ["MOM_TEST_KEY"], "terminal")
            os.environ.pop("MOM_TEST_KEY", None)


class TestGuba(unittest.TestCase):
    """股吧只解析 Chrome 抓取的行（2026-12-04 起没有 HTTP 抓取）。行字段＝股吧页内 article_list.re。"""

    @staticmethod
    def _items():
        import re as _re
        m = _re.search(r"var\s+article_list\s*=\s*(\{.*?\})\s*;\s*var\s", GUBA_PAGE, _re.S)
        return json.loads(m.group(1))["re"]

    def test_to_posts_keeps_recent_retail_only(self):
        st = {}
        posts = guba_collector.to_posts(self._items(), "us_semis", "usNVDA", now=NOW, stats=st)
        self.assertEqual([p["id"] for p in posts], ["guba_1001", "guba_1005"])
        self.assertEqual(st, {"seen": 5, "dropped_news": 2, "dropped_old": 1, "kept": 2})
        p = posts[1]
        self.assertEqual(p["source_mark"], "GUBA")
        self.assertEqual(p["collect_method"], "guba_chrome")
        self.assertEqual(p["reads"], 99)
        self.assertEqual(p["replies"], 7)
        self.assertEqual(p["keyword"], "usNVDA")
        self.assertEqual(p["url"], "https://guba.eastmoney.com/news,usNVDA,1005.html")
        self.assertEqual(p["published_at"], "2026-12-04 10:00:00")


if __name__ == "__main__":
    unittest.main()
