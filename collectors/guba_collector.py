"""
东方财富股吧（美股吧）— 解析 Chrome 抓取的行（唯一路线，2026-12-04 用户：「只要一条路」）。

抓取：Claude in Chrome 按 tools/guba_extract.js 在股吧页同源读各吧各页的 `var article_list = {...}`，
经收档器存 data/capture/<日>/guba.json。本模块只把这些行转成统一帖子格式；不再有 HTTP 抓取、
也不再拿今日较早的 raw 补（2026-12-04 删）。某组或某吧没有抓到 → pipeline 记缺来源／缺吧，不当作零情绪。

- 美股吧代码 us＋代码：usQQQ、usSPY、usNVDA、usAMD、usSOXX、usSMH、usANT（各组见 config.SECTORS 的 guba_boards）。
- 只留散户帖：post_type 0；1 = 资讯、20 = 财富号专栏，丢弃并计数。
- 只留 POST_MAX_AGE_DAYS 天内（发帖时间是北京时间，换成本机时间比较）。
"""
import os
import sys as _sys
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from .common import cn_to_local, dedupe_posts, normalize_post

_sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import GUBA_SECTORS as SECTORS, POST_MAX_AGE_DAYS  # noqa: E402

BASE = "https://guba.eastmoney.com"
RETAIL_POST_TYPE = 0


def missing_boards(rows: List[Dict]) -> Dict[str, List[str]]:
    """config 里各组该抓的吧，今天抓取档里没有的（多半是遇「身份核实」中途停）。"""
    have = {(r.get("sector"), r.get("keyword") or r.get("stockbar_code")) for r in rows}
    out = {}
    for sec, cfg in SECTORS.items():
        miss = [b for b in cfg["boards"] if (sec, b) not in have]
        if miss:
            out[sec] = miss
    return out


def _as_int(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def to_posts(items: List[Dict], sector: str, board: str, now: Optional[datetime] = None,
             max_age_days: int = POST_MAX_AGE_DAYS, stats: Optional[Dict[str, int]] = None) -> List[Dict]:
    """只留散户帖（post_type 0）且在 max_age_days 日内者，转为统一帖子格式（collect_method guba_chrome）。"""
    now = now or datetime.now()
    cutoff = now - timedelta(days=max_age_days)
    st = stats if stats is not None else {}
    out = []
    for it in items:
        st["seen"] = st.get("seen", 0) + 1
        if _as_int(it.get("post_type")) != RETAIL_POST_TYPE:
            st["dropped_news"] = st.get("dropped_news", 0) + 1
            continue
        title = (it.get("post_title") or "").strip()
        pid = str(it.get("post_id") or "")
        if not title or not pid:
            st["dropped_empty"] = st.get("dropped_empty", 0) + 1
            continue
        published = (it.get("post_publish_time") or "").strip()
        try:
            if cn_to_local(datetime.strptime(published, "%Y-%m-%d %H:%M:%S")) < cutoff:  # 北京时间 → 本机
                st["dropped_old"] = st.get("dropped_old", 0) + 1
                continue
        except ValueError:
            pass  # 时间格式异常：保留，不当作旧帖
        bar = it.get("stockbar_code") or board
        out.append(normalize_post({
            "id": f"guba_{pid}",
            "title": title[:200],
            "content": "",
            "url": f"{BASE}/news,{bar},{pid}.html",
            "author": it.get("user_nickname") or "未知",
            "reads": _as_int(it.get("post_click_count")),
            "replies": _as_int(it.get("post_comment_count")),
            "comments_count": _as_int(it.get("post_comment_count")),
            "published_at": published,
            "tags": [board],
            "collect_method": "guba_chrome",
        }, platform="guba", sector=sector, keyword=board))
        st["kept"] = st.get("kept", 0) + 1
    return out


def from_capture_rows(rows: List[Dict], now: Optional[datetime] = None,
                      stats: Optional[Dict[str, Dict[str, int]]] = None) -> Dict[str, List[Dict]]:
    """Chrome 抓取（tools/guba_extract.js → data/capture/<日>/guba.json）的行 → {sector: [post…]}。
    行字段同股吧页内 article_list.re；只留散户帖、POST_MAX_AGE_DAYS 天内。"""
    st_all = stats if stats is not None else {}
    by: Dict[str, Dict[str, List[Dict]]] = {}
    for r in rows:
        sec, board = r.get("sector"), r.get("keyword") or r.get("stockbar_code") or ""
        if sec not in SECTORS:
            continue
        by.setdefault(sec, {}).setdefault(board, []).append(r)
    out: Dict[str, List[Dict]] = {}
    for sec, boards in by.items():
        st = st_all.setdefault(sec, {})
        posts: List[Dict] = []
        for board, items in boards.items():
            posts += to_posts(items, sec, board, now=now, stats=st)
        kept = dedupe_posts(posts)
        st["deduped"] = len(posts) - len(kept)
        out[sec] = kept
    return out
