"""公开框架：数据说明写明真实来源、前端不载外部脚本、仓库里没有私人档。"""
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PublicFrameworkTests(unittest.TestCase):
    @unittest.skipUnless((ROOT / "data" / "dashboard_data.json").exists(),
                         "fresh clone: data/dashboard_data.json not generated yet (run pipeline.py)")
    def test_data_notice_states_real_sources(self):
        # 2026-12-04：合成樣本已移除，data_notice 說明數據為小紅書與股吧真實帖、不構成投資建議。
        dashboard = json.loads((ROOT / "data" / "dashboard_data.json").read_text(encoding="utf-8"))
        self.assertIn("真实", dashboard["data_notice"])
        self.assertIn("不构成投资建议", dashboard["data_notice"])
        # xhs_posts.json、frontend/data 是已删的旧档，不应再出现。
        self.assertFalse((ROOT / "data" / "xhs_posts.json").exists())
        self.assertFalse((ROOT / "frontend" / "data").exists())

    def test_frontend_loads_no_external_script(self):
        html = (ROOT / "frontend" / "dashboard.html").read_text(encoding="utf-8")
        # 2026-12-04：看板不画图，不载图表库（chart.umd.min.js 已删）；不得走外部 CDN。
        self.assertNotIn("cdn.jsdelivr.net", html)
        self.assertNotIn("<script src", html)
        self.assertFalse((ROOT / "frontend" / "chart.umd.min.js").exists())

    def test_private_artifacts_are_not_present(self):
        # 2026-12-02 審計修正：`.env` 是本機必備檔（README 教用戶建立，存金鑰），
        # 舊斷言把它列為禁止存在，Mac 上本測試因此每次失敗（全過只在無 `.env`
        # 的暫存副本量得）。改為斷言 `.env` 已被 `.gitignore` 排除、不會提交。
        forbidden_names = {
            "xhs_auth.json", "raw_posts.json", "cookies.json",
            "llm_refiner.py", "calibrator.py", "market_calibrator.py",
        }
        present = {path.name for path in ROOT.rglob("*") if path.is_file()}
        self.assertTrue(forbidden_names.isdisjoint(present))
        ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn(".env", [line.strip() for line in ignored])


if __name__ == "__main__":
    unittest.main()
