"""公开框架：数据说明写明真实来源、前端不载外部脚本、仓库里没有私人档。"""
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PublicFrameworkTests(unittest.TestCase):
    @unittest.skipUnless((ROOT / "data" / "dashboard_data.json").exists(),
                         "fresh clone: data/dashboard_data.json not generated yet (run pipeline.py)")
    def test_data_notice_states_real_sources(self):
        # data_notice 说明数据为真实帖、不构成投资建议。
        dashboard = json.loads((ROOT / "data" / "dashboard_data.json").read_text(encoding="utf-8"))
        self.assertIn("真实", dashboard["data_notice"])
        self.assertIn("不构成投资建议", dashboard["data_notice"])

    def test_frontend_loads_no_external_script(self):
        html = (ROOT / "frontend" / "dashboard.html").read_text(encoding="utf-8")
        # 看板不载外部脚本、不走外部 CDN。
        self.assertNotIn("cdn.jsdelivr.net", html)
        self.assertNotIn("<script src", html)
        self.assertFalse((ROOT / "frontend" / "chart.umd.min.js").exists())

    def test_private_artifacts_are_not_present(self):
        # 2026-12-02 审计修正：`.env` 是本机必备档（README 教用户建立，存金钥），
        # 旧断言把它列为禁止存在，Mac 上本测试因此每次失败（全过只在无 `.env`
        # 的暂存副本量得）。改为断言 `.env` 已被 `.gitignore` 排除、不会提交。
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
