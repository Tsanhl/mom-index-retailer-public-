"""发布到公开仓库（method/automation/release_public.py，2026-12-05）：只发已提交、去掉本机资料、查个人资料。"""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "method", "automation"))
import release_public as rp  # noqa: E402


class ExcludeTest(unittest.TestCase):
    def test_private_stuff_never_released(self):
        for p in ("data/raw/a.jsonl", "data/dedup_seen.json", "logging/2026-12-05/log.md",
                  "logging/history_before_2026-12-04.md", "method/automation/summaries/x.md",
                  "method/automation/logs/x.log", "method/automation/keyword_reviews/x.md", ".env",
                  "method/backtest recording/backtest.py", "method/backtest recording/records/signals.jsonl",
                  "tests/test_backtest_recording.py"):
            self.assertTrue(rp.excluded(p), p)

    def test_project_files_released(self):
        for p in ("README.md", "SETUP.md", "logging/README.md", "docs/data/dashboard_data.json", "docs/index.html",
                  "method/AGENTS.md", "method/automation/run_daily.sh", ".env.example", "config.py"):
            self.assertFalse(rp.excluded(p), p)


class LeakTest(unittest.TestCase):
    def test_personal_marks_and_quotes_block_release(self):
        files = {"a.md": "路径 /Users/someuser/x".encode(), "b.md": "联系 Me@Example.com".encode(),
                 "docs/data/dashboard_data.json": b'{"public": true, "rush_quotes": [], "author": "x"}'}
        leaks = rp.find_leaks(files, ["someuser", "me@example.com"])
        self.assertTrue(any(l.startswith("a.md") for l in leaks))
        self.assertTrue(any(l.startswith("b.md") for l in leaks))
        self.assertTrue(any("_quotes" in l for l in leaks))
        self.assertTrue(any('"author"' in l for l in leaks))

    def test_clean_files_pass(self):
        files = {"README.md": "# 散户态度".encode(), "docs/data/dashboard_data.json": b'{\n "public": true,\n "flow_all": {}\n}'}
        self.assertEqual(rp.find_leaks(files, ["someuser"]), [])

    def test_private_export_is_refused(self):
        leaks = rp.find_leaks({"docs/data/dashboard_data.json": b'{"flow_all": {}}'}, [])
        self.assertTrue(leaks)


class SyncTest(unittest.TestCase):
    def test_adds_updates_removes(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            for name, body in (("old.txt", "x"), ("keep.txt", "1")):
                open(os.path.join(d, name), "w").write(body)
            subprocess.run(["git", "-C", d, "add", "-A"], check=True)
            files = {"keep.txt": {"data": b"2", "exec": False}, "new/run.sh": {"data": b"#!/bin/sh", "exec": True}}
            res = rp.sync(files, d)
            self.assertEqual(res, {"added": ["new/run.sh"], "changed": ["keep.txt"], "removed": ["old.txt"]})
            self.assertFalse(os.path.exists(os.path.join(d, "old.txt")))
            self.assertTrue(os.access(os.path.join(d, "new", "run.sh"), os.X_OK))


class TempCloneTest(unittest.TestCase):
    """2026-12-05 用户：公开版不用放在 Mac 上 → 不填 --dir 时用临时 clone，用完即丢。"""
    def test_default_uses_throwaway_dir(self):
        seen = []
        orig = rp.release
        rp.release = lambda d, push: seen.append((d, push, os.path.isdir(os.path.dirname(d)))) or 0
        try:
            self.assertEqual(rp.main([]), 0)
        finally:
            rp.release = orig
        d, push, existed = seen[0]
        self.assertFalse(push)
        self.assertTrue(existed)
        self.assertTrue(os.path.basename(os.path.dirname(d)).startswith("public-release-"))
        self.assertFalse(os.path.exists(os.path.dirname(d)))   # 结束后已丢
        self.assertFalse(hasattr(rp, "DEFAULT_DIR"))


if __name__ == "__main__":
    unittest.main()
