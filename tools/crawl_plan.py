"""今天要抓什么（给 Claude in Chrome 用，2026-12-04）：从 config 读出小红书搜索词与股吧 PLAN，免得手抄。

用法：python3 tools/crawl_plan.py
  xhs  ：[[sector, keyword], …]（按 config.SEARCH_KEYWORDS["xiaohongshu"]，停用词不列）
  guba ：tools/guba_extract.js 的 PLAN —— [{sector, board, pages}, …]（各组 guba_pages，缺省 GUBA_PAGES）
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import GUBA_PAGES, GUBA_SECTORS, SEARCH_KEYWORDS, XHS_BAD_KEYWORDS  # noqa: E402


def plan():
    xhs = [[s, k] for s, ks in SEARCH_KEYWORDS["xiaohongshu"].items() for k in ks if k not in XHS_BAD_KEYWORDS]
    guba = [{"sector": s, "board": b, "pages": cfg.get("pages") or GUBA_PAGES}
            for s, cfg in GUBA_SECTORS.items() for b in cfg["boards"]]
    return {"xhs": xhs, "guba": guba}


if __name__ == "__main__":
    print(json.dumps(plan(), ensure_ascii=False))
