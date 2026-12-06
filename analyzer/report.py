"""看板数据（data/dashboard_data.json）的固定部分与原声。

只组看板要的东西（不算任何指数）：板块清单、今日各板块（态度／情绪／看法 flow ＋原声 voices）、宏观收市价、数据说明。
态度／情绪／看法本身由 analyzer/flow.py 算。
"""
from datetime import datetime
from typing import Dict, List
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import ANT_MACRO_NOTE, sectors_for_dashboard  # noqa: E402
from collectors.macro_collector import load_latest_macro  # noqa: E402

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
DATA_NOTICE = "数据为小红书、东方财富股吧、老虎社区的真实公开帖，只描述散户讨论，不构成投资建议。"
VOICES_PER_SIDE = 5  # 每板块贪婪端／恐慌端各展示几条原声


def _voice(r) -> Dict:
    return {
        "emotion": getattr(r, "emotion", 0),
        "text": getattr(r, "text", "") or r.title,
        "likes": getattr(r, "likes", 0),
        "author": "" if getattr(r, "author", "") in ("", "未知") else r.author,
        "url": getattr(r, "url", ""),
        "platform": r.platform,
        "entry": getattr(r, "entry_intent", False),
        "hits": (getattr(r, "greed_hits", []) or []) + (getattr(r, "fear_hits", []) or []),
    }


def voices(results: List) -> Dict:
    """贪婪端（情绪分最高，同分按赞数）与恐慌端（情绪分最低）各取 VOICES_PER_SIDE 条原声。
    不计的帖（新闻／机构、美股组里的纯币帖、教学）与垃圾帖不入原声。"""
    results = [r for r in results if not getattr(r, "flow_excluded", "") and getattr(r, "level", "") != "垃圾帖"]
    greed = sorted([r for r in results if getattr(r, "emotion", 0) > 0],
                   key=lambda r: (-r.emotion, -getattr(r, "likes", 0)))
    panic = sorted([r for r in results if getattr(r, "emotion", 0) < 0],
                   key=lambda r: (r.emotion, -getattr(r, "likes", 0)))
    return {"greed": [_voice(r) for r in greed[:VOICES_PER_SIDE]],
            "panic": [_voice(r) for r in panic[:VOICES_PER_SIDE]]}


def dashboard_base(sector_views: Dict[str, Dict], date: str = None, data_dir: str = DATA_DIR) -> Dict:
    """sector_views: {板块: {"flow": …, "voices": …}}。其余字段（flow_all、ticker_flow…）由 pipeline 加。"""
    return {
        "latest": {"date": date or datetime.now().strftime("%Y-%m-%d"), "sectors": sector_views},
        "data_notice": DATA_NOTICE,
        "sectors": sectors_for_dashboard(),
        "macro": load_latest_macro(data_dir),   # 缺档时为 None，看板显示「宏观数据暂无」
        "ant_macro_note": ANT_MACRO_NOTE,
    }
