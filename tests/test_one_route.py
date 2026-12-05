"""只有一条路（用户 2026-12-04：「只要一条路」）：小红书、股吧都只用今日 Chrome 抓取档，
老虎在 pipeline 里 HTTP 读；没有抓取档的来源记缺来源，不补、不回退。"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pipeline  # noqa: E402
from collectors.guba_collector import missing_boards  # noqa: E402


def _run(d):
    with patch.object(pipeline, "DATA_DIR", d), \
         patch.object(pipeline, "has_capture", return_value=False), \
         patch.object(pipeline, "run_macro_step", return_value=None), \
         patch.object(pipeline, "collect_tiger", return_value={}), \
         patch.object(pipeline.alerts, "ALERTS_ENABLED", False), \
         contextlib.redirect_stdout(io.StringIO()):
        pipeline.run_pipeline()
    return json.load(open(os.path.join(d, "run_manifest.json"), encoding="utf-8"))


class OneRouteTests(unittest.TestCase):
    def test_no_capture_means_missing_not_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            m = _run(d)
        self.assertIn({"sector": "ant", "source": "XHS"}, m["missing_sources"])
        self.assertIn({"sector": "ant", "source": "GUBA"}, m["missing_sources"])
        self.assertEqual(m["source_modes"], {"xhs": "missing", "guba": "missing", "tiger": "http"})

    def test_no_http_or_raw_fallback_left(self):
        src = open(os.path.join(ROOT, "pipeline.py"), encoding="utf-8").read()
        for gone in ("collect_guba", "_guba_from_today_raw", "VERIFICATION_ERROR_SECTORS", "guba_fallback"):
            self.assertNotIn(gone, src)
        guba = open(os.path.join(ROOT, "collectors", "guba_collector.py"), encoding="utf-8").read()
        self.assertNotIn("import requests", guba)

    def test_missing_boards(self):
        rows = [{"sector": "us_semis", "keyword": "usNVDA"}, {"sector": "nasdaq", "keyword": "usQQQ"},
                {"sector": "nasdaq", "keyword": "usSPY"}, {"sector": "ant", "keyword": "usANT"}]
        miss = missing_boards(rows)
        self.assertNotIn("nasdaq", miss)
        self.assertIn("usAMD", miss["us_semis"])
        self.assertNotIn("usNVDA", miss["us_semis"])


if __name__ == "__main__":
    unittest.main()
