"""第 1 批修復（2026-12-02）的測試：模擬歷史刪除、單一數據源、運行紀錄。
全部用 mock／臨時目錄，不觸發真實採集。（2026-12-04：宝妈指数與 history.json 已刪，相關測試移除。）"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pipeline
from frontend import server as frontend_server


class TestNoSampleHistory(unittest.TestCase):
    def test_generate_sample_history_removed(self):
        """模擬歷史生成函數已刪除，不可再混入真實歷史。"""
        self.assertFalse(hasattr(pipeline, "generate_sample_history"))
        with open(pipeline.__file__, encoding="utf-8") as f:
            src = f.read()
        # 函數定義與調用已刪除；檔案開首註釋提及舊函數名作說明，不計在內。
        self.assertNotIn("def generate_sample_history", src)
        self.assertNotIn("generate_sample_history(", src)
        self.assertNotIn("生成30天模拟数据", src)


class TestRunManifest(unittest.TestCase):
    def test_count_posts(self):
        posts = {
            "nasdaq": [{"source_mark": "GUBA"}, {"source_mark": "XHS"}],
            "ant": [{"source_mark": "GUBA"}],
        }
        counts = pipeline._count_posts(posts)
        self.assertEqual(counts["total"], 3)
        self.assertNotIn("synthetic", counts)
        self.assertEqual(counts["by_source"], {"GUBA": 2, "XHS": 1})

    def test_missing_sources_detected(self):
        posts = {"nasdaq": [{"source_mark": "GUBA"}]}  # 2026-12-04：來源為 XHS＋GUBA
        missing = pipeline._missing_sources(posts)
        self.assertIn({"sector": "nasdaq", "source": "XHS"}, missing)
        self.assertIn({"sector": "ant", "source": "XHS"}, missing)
        self.assertIn({"sector": "ant", "source": "GUBA"}, missing)
        self.assertNotIn({"sector": "nasdaq", "source": "GUBA"}, missing)

    def test_write_manifest_fields(self):
        manifest = {
            "run_id": "20261202T000000",
            "started_at": "2026-12-02T00:00:00",
            "ended_at": "2026-12-02T00:00:10",
            "duration_seconds": 10.0,
            "status": "success",
            "failed_step": None,
            "error": None,
            "alerts_enabled": False,
            "counts": {"total": 3,
                       "by_source": {}, "by_sector": {}, "by_source_sector": {}},
            "missing_sources": [{"sector": "gold", "source": "XHS"}],
            "collection_errors": {},
            "guba_missing_boards": {"gold": ["usGLD"]},
            "raw_file": "2026-12-02T00-00-00.jsonl",
            "alerts_fired": 0,
        }
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(pipeline, "DATA_DIR", tmp):
                path = pipeline._write_manifest(manifest)
                saved = json.load(open(path, encoding="utf-8"))
                for key in ("run_id", "status", "counts", "missing_sources",
                            "guba_missing_boards", "raw_file",
                            "alerts_fired", "alerts_enabled"):
                    self.assertIn(key, saved)
                history_lines = open(
                    os.path.join(tmp, "run_manifest_history.jsonl"),
                    encoding="utf-8").read().strip().splitlines()
                self.assertEqual(len(history_lines), 1)
                self.assertEqual(json.loads(history_lines[0])["run_id"],
                                 "20261202T000000")
                summary = pipeline._manifest_summary(manifest)
                self.assertEqual(summary["status"], "success")
                self.assertEqual(summary["total_posts"], 3)


class TestSingleSource(unittest.TestCase):
    def test_server_whitelist_has_no_xhs_posts(self):
        self.assertEqual(
            frontend_server.PUBLIC_DATA_FILES,
            {"dashboard_data.json"})  # 2026-12-04：看板只读这一个档

    def test_no_frontend_data_copy(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assertFalse(os.path.isdir(os.path.join(root, "frontend", "data")))

    def test_pipeline_does_not_sync_to_frontend(self):
        with open(pipeline.__file__, encoding="utf-8") as f:
            src = f.read()
        # 複製迴圈已刪除（註釋提及 frontend/data/ 說明不再同步，不計在內）。
        self.assertNotIn("shutil.copy2", src)
        self.assertNotIn('for fname in ["dashboard_data.json"', src)


if __name__ == "__main__":
    unittest.main()
