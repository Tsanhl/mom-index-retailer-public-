"""今天要抓什么（给 Claude in Chrome 用，2026-12-04）：从 config 读出小红书搜索词与股吧 PLAN，免得手抄。

用法：python3 tools/crawl_plan.py
  xhs  ：[[sector, keyword], …]（按组轮流，组内按配置顺序，停用词不列）
  guba ：tools/guba_extract.js 的 PLAN —— [{sector, board, pages}, …]（按吧指定，缺省 GUBA_PAGES）
  xhs_comment_notes：小红书搜索完，每组开几篇热帖读评论区（tools/xhs_comments.js 的 PICK(n)）
"""
import json
import os
import sys
from itertools import zip_longest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import GUBA_BOARD_PAGES, GUBA_PAGES, GUBA_SECTORS, SEARCH_KEYWORDS, XHS_BAD_KEYWORDS, XHS_COMMENT_NOTES  # noqa: E402


def plan():
    groups = [[[sector, word] for word in words if word not in XHS_BAD_KEYWORDS]
              for sector, words in SEARCH_KEYWORDS["xiaohongshu"].items()]
    xhs = [item for cycle in zip_longest(*groups) for item in cycle if item is not None]
    guba = [{"sector": s, "board": b, "pages": GUBA_BOARD_PAGES.get(b, GUBA_PAGES)}
            for s, cfg in GUBA_SECTORS.items() for b in cfg["boards"]]
    return {"xhs": xhs, "guba": guba, "xhs_comment_notes": XHS_COMMENT_NOTES}


if __name__ == "__main__":
    print(json.dumps(plan(), ensure_ascii=False))
