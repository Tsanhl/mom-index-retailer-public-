"""简讯发送（method/automation/notify.py，2026-12-04）：设定档在仓库外、可多方法、某个失败不影响其他。"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("notify", ROOT / "method" / "automation" / "notify.py")
notify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(notify)


class NotifyTests(unittest.TestCase):
    def test_default_is_claude_and_mac(self):
        self.assertEqual(notify.methods(Path("/nonexistent/notify.json")), [{"method": "claude"}, {"method": "mac"}])

    def test_settings_list_and_failure_isolated(self):
        with tempfile.TemporaryDirectory() as d:
            sp = Path(d) / "n.json"
            sp.write_text(json.dumps({"methods": [{"method": "webhook", "url": "http://x", "format": "discord"},
                                                  {"method": "none"}]}), encoding="utf-8")
            sent = []
            with mock.patch.object(notify, "_post", side_effect=lambda u, p: sent.append(p) or (_ for _ in ()).throw(OSError("down"))):
                res = notify.send("散户态度 12-04", "整体：偏冲进", sp, Path(d) / "m.log")
            log = (Path(d) / "m.log").read_text(encoding="utf-8")
        self.assertEqual(sent[0]["content"], "**散户态度 12-04**\n整体：偏冲进")
        self.assertEqual(res[0][0], "webhook")
        self.assertIn("down", res[0][1])
        self.assertEqual(res[1], ("none", None))
        self.assertIn("webhook 失败", log)
        self.assertNotIn("http://x", log)   # 链接不进日志

    def test_example_is_valid_and_has_no_secret(self):
        ex = json.loads((ROOT / "method" / "automation" / "notify.example.json").read_text(encoding="utf-8"))
        self.assertEqual(ex["methods"], [{"method": "claude"}, {"method": "mac"}])
        self.assertNotIn("password\"", json.dumps(ex))


if __name__ == "__main__":
    unittest.main()
