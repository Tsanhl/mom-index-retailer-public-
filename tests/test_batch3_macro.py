"""第 3 批 13 號測試：宏觀收市價對照。

全部用 mock／臨時目錄，不真聯網、不觸發真實採集。
覆蓋：Yahoo chart JSON 解析、單一標的失敗不影響其他、
缺檔時看板數據（analyzer.report.dashboard_base）的 macro 為 None、pipeline 宏觀
步驟失敗不令整體失敗、data/macro 存檔與同日重跑覆寫。
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config
from collectors import macro_collector as macro
from analyzer import report


def _yahoo_payload(closes, symbol="NVDA", currency="USD"):
    """造一個 Yahoo chart JSON：5 個交易日，closes 為收市價清單
    （可含 None，模擬停牌日）。時間戳取 2026-12-01 起的 UTC 日。"""
    base = 1796083200  # 2026-12-01 00:00 UTC
    return {
        "chart": {
            "result": [{
                "meta": {"currency": currency, "symbol": symbol},
                "timestamp": [base + 86400 * i for i in range(len(closes))],
                "indicators": {"quote": [{"close": closes}]},
            }],
            "error": None,
        }
    }


class ParseYahooTests(unittest.TestCase):
    def test_parse_takes_last_two_closes(self):
        parsed = macro.parse_yahoo_chart(
            _yahoo_payload([150.0, 151.0, 152.0, 153.0, 156.67]))
        self.assertEqual(parsed["close"], 156.67)
        self.assertEqual(parsed["prev_close"], 153.0)
        self.assertEqual(parsed["date"], "2026-12-05")
        self.assertEqual(parsed["currency"], "USD")

    def test_parse_skips_none_close(self):
        # 中間一日收市為空（停牌）：仍取最後兩個有效收市價。
        parsed = macro.parse_yahoo_chart(
            _yahoo_payload([150.0, 151.0, None, 153.0, 156.67]))
        self.assertEqual(parsed["close"], 156.67)
        self.assertEqual(parsed["prev_close"], 153.0)

    def test_parse_rejects_error_and_short_series(self):
        bad = _yahoo_payload([150.0, 151.0])
        bad["chart"]["error"] = {"code": "Not Found"}
        with self.assertRaises(ValueError):
            macro.parse_yahoo_chart(bad)
        with self.assertRaises(ValueError):
            macro.parse_yahoo_chart({"chart": {"result": [], "error": None}})
        with self.assertRaises(ValueError):
            macro.parse_yahoo_chart(_yahoo_payload([150.0]))

    def test_change_pct(self):
        self.assertEqual(macro._change_pct(156.67, 153.0), 2.4)
        self.assertEqual(macro._change_pct(150.0, 150.0), 0.0)


class FetchSymbolTests(unittest.TestCase):
    def _resp(self, status, payload):
        resp = mock.Mock()
        resp.status_code = status
        resp.json.return_value = payload
        return resp

    def test_query1_ok_uses_timeout_10(self):
        payload = _yahoo_payload([150.0, 151.0, 152.0, 153.0, 156.67])
        with mock.patch("collectors.macro_collector.requests.get",
                         return_value=self._resp(200, payload)) as get:
            out = macro.fetch_symbol_close("NVDA")
        self.assertEqual(out["close"], 156.67)
        self.assertEqual(out["symbol"], "NVDA")
        _, kwargs = get.call_args
        self.assertEqual(kwargs["timeout"], 10)
        self.assertIn("User-Agent", kwargs["headers"])
        self.assertIn("query1.finance.yahoo.com", get.call_args[0][0])

    def test_query1_429_falls_back_to_query2(self):
        payload = _yahoo_payload([150.0, 151.0, 152.0, 153.0, 156.67])
        with mock.patch("collectors.macro_collector.requests.get",
                         side_effect=[self._resp(429, {}),
                                      self._resp(200, payload)]) as get:
            out = macro.fetch_symbol_close("NVDA")
        self.assertEqual(out["close"], 156.67)
        self.assertEqual(get.call_count, 2)
        self.assertIn("query2.finance.yahoo.com", get.call_args[0][0])

    def test_both_hosts_fail_raises(self):
        with mock.patch("collectors.macro_collector.requests.get",
                         side_effect=Exception("連線失敗")):
            with self.assertRaises(ValueError):
                macro.fetch_symbol_close("NVDA")


class FetchDailyClosesTests(unittest.TestCase):
    def _fake_fetch(self, symbol):
        closes = {
            "^NDX": (27523.77, 27000.0, "2026-12-01"),
            "GC=F": (3677.7, 3600.0, "2026-12-01"),
            "SOXX": (144.86, 140.0, "2026-12-01"),
            "NVDA": (156.67, 153.0, "2026-12-01"),
            "ANT": (110.76, 108.0, "2026-12-01"),
            "^VIX": (19.16, 19.5, "2026-12-01"),
        }
        close, prev, date = closes[symbol]
        return {"symbol": symbol, "close": close, "prev_close": prev,
                "date": date, "currency": "USD"}

    def test_all_symbols_present_and_shared_symbols_fetched_once(self):
        with mock.patch("collectors.macro_collector.fetch_symbol_close",
                         side_effect=self._fake_fetch) as fetch, \
             mock.patch("time.sleep"):
            data = macro.fetch_daily_closes()
        # 2026-12-03 美股聚焦：nasdaq（^NDX）＋us_semis（SOXX）＋ant（ANT）＋VIX＝4 個請求。
        self.assertEqual(fetch.call_count, 4)
        self.assertEqual(set(data["symbols"]), set(config.MACRO_TICKERS))
        self.assertEqual(data["symbols"]["ant"]["change_pct"], 2.56)
        self.assertEqual(data["symbols"]["ant"]["currency"], "USD")
        self.assertEqual(data["vix"]["symbol"], "^VIX")
        self.assertEqual(data["date"], "2026-12-01")
        self.assertEqual(data["source"], "yahoo")
        self.assertEqual(data["errors"], {})
        # 註明：cpo 為近似對照；ant 自 2026-12-03 用 ANT 本身收市價（2026-11-19 上市）。
        self.assertNotIn("cpo", data["symbols"])
        self.assertNotIn("substitute", data["symbols"]["ant"])
        self.assertIn("上市", data["ant_note"])

    def test_single_symbol_failure_does_not_affect_others(self):
        def flaky(symbol):
            if symbol == "^NDX":
                raise ValueError("HTTP 429")
            return self._fake_fetch(symbol)

        with mock.patch("collectors.macro_collector.fetch_symbol_close",
                         side_effect=flaky), \
             mock.patch("time.sleep"):
            data = macro.fetch_daily_closes()
        self.assertNotIn("nasdaq", data["symbols"])
        self.assertIn("^NDX", data["errors"])
        self.assertIn("ant", data["symbols"])
        self.assertIsNotNone(data["vix"])
        self.assertEqual(data["date"], "2026-12-01")

    def test_all_fail_returns_empty_with_errors(self):
        with mock.patch("collectors.macro_collector.fetch_symbol_close",
                         side_effect=ValueError("全斷")), \
             mock.patch("time.sleep"):
            data = macro.fetch_daily_closes()
        self.assertEqual(data["symbols"], {})
        self.assertIsNone(data["vix"])
        self.assertIsNone(data["date"])
        self.assertEqual(len(data["errors"]), 4)


class MacroArchiveTests(unittest.TestCase):
    def _sample(self):
        return {
            "date": "2026-12-01",
            "fetched_at": "2026-12-01T12:00:00+00:00",
            "source": "yahoo",
            "symbols": {"nvda": {"symbol": "NVDA", "name": "英偉達 NVDA",
                                  "close": 156.67, "prev_close": 153.0,
                                  "change_pct": 2.4, "currency": "USD"}},
            "vix": {"symbol": "^VIX", "name": "VIX 恐慌指數", "close": 19.16,
                    "prev_close": 19.5, "change_pct": -1.74, "currency": "USD"},
            "errors": {},
            "ant_note": config.ANT_MACRO_NOTE,
        }

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = macro.save_macro(self._sample(), tmp)
            self.assertEqual(os.path.basename(path), "2026-12-01.json")
            loaded = macro.load_latest_macro(tmp)
            self.assertEqual(loaded["symbols"]["nvda"]["close"], 156.67)
            self.assertEqual(loaded["vix"]["close"], 19.16)

    def test_same_day_rerun_overwrites_not_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            macro.save_macro(self._sample(), tmp)
            second = self._sample()
            second["symbols"]["nvda"]["close"] = 157.0
            macro.save_macro(second, tmp)
            names = os.listdir(os.path.join(tmp, "macro"))
            self.assertEqual(names, ["2026-12-01.json"])
            self.assertEqual(macro.load_latest_macro(tmp)["symbols"]["nvda"]["close"], 157.0)

    def test_load_latest_picks_newest_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            older = self._sample()
            macro.save_macro(older, tmp)
            newer = self._sample()
            newer["date"] = "2026-12-02"
            newer["symbols"]["nvda"]["close"] = 160.0
            macro.save_macro(newer, tmp)
            self.assertEqual(macro.load_latest_macro(tmp)["date"], "2026-12-02")

    def test_load_missing_dir_or_bad_json_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(macro.load_latest_macro(tmp))
            bad_dir = os.path.join(tmp, "macro")
            os.makedirs(bad_dir)
            with open(os.path.join(bad_dir, "2026-12-01.json"), "w") as f:
                f.write("{不是 json")
            self.assertIsNone(macro.load_latest_macro(tmp))

    def test_save_without_date_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(macro.save_macro({"symbols": {}}, tmp))
            self.assertFalse(os.path.exists(os.path.join(tmp, "macro")))


class UpdateMacroTests(unittest.TestCase):
    def test_update_macro_all_fail_is_missing_not_raise(self):
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch("collectors.macro_collector.fetch_daily_closes",
                        return_value={"date": None, "symbols": {}, "vix": None,
                                      "errors": {"NVDA": "全斷"}}):
            data, status, reason = macro.update_macro(tmp)
            self.assertIsNone(data)
            self.assertEqual(status, "missing")
            self.assertIn("NVDA", reason)
            self.assertFalse(os.path.exists(os.path.join(tmp, "macro")))

    def test_update_macro_ok_saves_file(self):
        sample = MacroArchiveTests()._sample()
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch("collectors.macro_collector.fetch_daily_closes",
                        return_value=sample):
            data, status, reason = macro.update_macro(tmp)
            self.assertEqual(status, "ok")
            self.assertTrue(os.path.exists(
                os.path.join(tmp, "macro", "2026-12-01.json")))


class DashboardMacroTests(unittest.TestCase):
    def test_dashboard_macro_none_when_no_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = report.dashboard_base({}, "2026-12-01", tmp)
        self.assertIsNone(data["macro"])
        self.assertIn("2026-11-19", data["ant_macro_note"])

    def test_dashboard_macro_reads_latest(self):
        sample = MacroArchiveTests()._sample()
        with tempfile.TemporaryDirectory() as tmp:
            macro.save_macro(sample, tmp)
            data = report.dashboard_base({}, "2026-12-01", tmp)
        self.assertEqual(data["macro"]["date"], "2026-12-01")
        self.assertEqual(data["macro"]["symbols"]["nvda"]["close"], 156.67)


class PipelineMacroStepTests(unittest.TestCase):
    def test_macro_step_failure_does_not_fail_pipeline(self):
        import pipeline
        manifest = {}
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch("pipeline.update_macro",
                        side_effect=RuntimeError("離線")):
            status, reason = pipeline.run_macro_step(manifest, tmp)
        self.assertEqual(status, "missing")
        self.assertEqual(manifest["macro_status"], "missing")
        self.assertIsNone(manifest["macro_file"])

    def test_macro_step_ok_fills_manifest(self):
        import pipeline
        sample = MacroArchiveTests()._sample()
        manifest = {}
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch("pipeline.update_macro",
                        return_value=(sample, "ok", "已存 2026-12-01.json")):
            status, reason = pipeline.run_macro_step(manifest, tmp)
        self.assertEqual(status, "ok")
        self.assertEqual(manifest["macro_status"], "ok")
        self.assertEqual(manifest["macro_file"], "2026-12-01.json")


class ConfigMacroTests(unittest.TestCase):
    def test_tickers_cover_all_sectors(self):
        self.assertEqual(set(config.MACRO_TICKERS), set(config.SECTOR_KEYS))

    def test_ant_is_listed_and_cpo_removed(self):
        self.assertNotIn("substitute", config.MACRO_TICKERS["ant"])   # 2026-12-06：替代对照的旧栏位已删
        self.assertEqual(config.MACRO_TICKERS["ant"]["symbol"], "ANT")
        self.assertNotIn("cpo", config.MACRO_TICKERS)
        self.assertIn("2026-11-19", config.ANT_MACRO_NOTE)
        self.assertEqual(config.MACRO_VIX["symbol"], "^VIX")


if __name__ == "__main__":
    unittest.main()
