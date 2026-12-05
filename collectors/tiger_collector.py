"""
老虎社区（laohu8.com）个股讨论采集器 — 普通 HTTP，无须登录、无须浏览器（2026-12-04 用户：
「老虎社区、富途牛牛、长桥免费不用登录就加；要登录就先小红书、股吧」）。

2026-12-04 实测：
- 老虎社区个股页 https://www.laohu8.com/stock/<代码> 不登录可看帖（登录只为评论）。
  「最新」列表来自 https://community-service.laohu8.com/v1/feed/stock_latest
  （symbol、pageSize、pageCount、startFromTime＝上一页的 nextStartFromTime），回 JSON，无须 cookie。
- 富途牛牛社区：跳到注册／登录页 → 不用。长桥：CloudFront 403 → 不用。

每帖：cardType TWEET 才收；cardData[0] 的 plainDigest（全文摘要，去掉 $名称(代码)$ 标签）、
author.name、likeCount、commentCount、viewCount、gmtCreate（毫秒）、tweetId。
只留 POST_MAX_AGE_DAYS（7）天内；每个代码最多 TIGER_MAX_PAGES 页（每页约 8–20 帖）。
"""
import os
import random
import re
import sys as _sys
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional

import requests

from .common import dedupe_posts, normalize_post

_sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import POST_MAX_AGE_DAYS, TIGER_MAX_PAGES, TIGER_SECTORS as SECTORS  # noqa: E402

API = "https://community-service.laohu8.com/v1/feed/stock_latest"
WEB = "https://www.laohu8.com"
_TAG = re.compile(r"\$[^$]{1,40}\$")
TIGER_TEXT_CHARS = 120
_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
       "Chrome/131.0.0.0 Safari/537.36")

LAST_STATS: Dict[str, Dict[str, int]] = {}


def fetch_page(symbol: str, page: int = 1, start_from: Optional[int] = None, timeout: int = 15) -> Dict:
    params = {"lang": "zh_CN", "lang_content": "all", "region": "USA", "appName": "laohu8",
              "vendor": "web", "platform": "web", "edition": "full",
              "symbol": symbol, "pageCount": page, "pageSize": 20}
    if start_from:
        params["startFromTime"] = start_from
    last = None
    for attempt in range(3):
        try:
            r = requests.get(API, params=params, timeout=timeout,
                             headers={"User-Agent": _UA, "Referer": WEB + "/"})
            if r.status_code == 200:
                d = r.json()
                if not d.get("success"):
                    raise RuntimeError(f"老虎 API 回 {d.get('code')} {d.get('message')}")
                return d.get("data") or {}
            last = RuntimeError(f"HTTP {r.status_code}")
        except (requests.RequestException, ValueError) as e:
            last = e
        time.sleep(2 ** attempt)
    raise RuntimeError(f"老虎 {symbol} 第{page}页 取页失败: {last}")


def clean_text(s: str) -> str:
    """去掉 $Anthropic(ANT)$ 这类代码标签与零宽字符；代码本身另由 keyword 记。"""
    s = (s or "").replace("‌", "").replace("​", "")
    return " ".join(_TAG.sub(" ", s).split())


def to_posts(items: List[Dict], sector: str, symbol: str, now: Optional[datetime] = None,
             max_age_days: int = POST_MAX_AGE_DAYS, stats: Optional[Dict[str, int]] = None) -> List[Dict]:
    now = now or datetime.now()
    cutoff = now - timedelta(days=max_age_days)
    st = stats if stats is not None else {}
    out = []
    for it in items:
        st["seen"] = st.get("seen", 0) + 1
        if it.get("cardType") != "TWEET":
            st["dropped_other"] = st.get("dropped_other", 0) + 1
            continue
        c = (it.get("cardData") or [{}])[0]
        text = clean_text(c.get("plainDigest") or c.get("title") or "")
        tid = str(c.get("tweetId") or "")
        if not text or not tid:
            st["dropped_empty"] = st.get("dropped_empty", 0) + 1
            continue
        ms = c.get("gmtCreate")
        dt = datetime.fromtimestamp(ms / 1000) if ms else None  # 本机时间
        if dt and dt < cutoff:
            st["dropped_old"] = st.get("dropped_old", 0) + 1
            continue
        out.append(normalize_post({
            "id": f"tiger_{tid}",
            # 只取前 TIGER_TEXT_CHARS 字（与小红书／股吧标题差不多长）：老虎有不少长文，
            # 文中深处的「买入／出了」多半在讲别人或行情，整篇算会误判（2026-12-04 核对原文）。
            "title": text[:TIGER_TEXT_CHARS],
            "content": "",
            "url": c.get("shareLink") or f"{WEB}/post/{tid}",
            "author": ((c.get("author") or {}).get("name")) or "未知",
            "likes": int(c.get("likeCount") or 0),
            "reads": int(c.get("viewCount") or 0),
            "replies": int(c.get("commentCount") or 0),
            "comments_count": int(c.get("commentCount") or 0),
            "published_at": dt.strftime("%Y-%m-%d %H:%M:%S") if dt else "",
            "tags": [symbol],
            "collect_method": "tiger_http",
        }, platform="tiger", sector=sector, keyword=symbol))
        st["kept"] = st.get("kept", 0) + 1
    return out


def collect_symbol(symbol: str, sector: str, now: Optional[datetime] = None,
                   max_pages: int = TIGER_MAX_PAGES, stats: Optional[Dict[str, int]] = None) -> List[Dict]:
    """翻页直到超过 7 天、到底（bottom）或满 max_pages 页。"""
    now = now or datetime.now()
    cutoff_ms = (now - timedelta(days=POST_MAX_AGE_DAYS)).timestamp() * 1000
    posts, start = [], None
    for page in range(1, max_pages + 1):
        if page > 1:
            time.sleep(random.uniform(1.0, 2.0))
        data = fetch_page(symbol, page, start)
        items = data.get("list") or []
        posts += to_posts(items, sector, symbol, now=now, stats=stats)
        times = [((it.get("cardData") or [{}])[0].get("gmtCreate") or 0) for it in items]
        start = data.get("nextStartFromTime")
        if data.get("bottom") or not items or not start or (times and min(times) < cutoff_ms):
            break
    return posts


def collect_all(now: Optional[datetime] = None) -> Dict[str, List[Dict]]:
    LAST_STATS.clear()
    result: Dict[str, List[Dict]] = {}
    for sector, cfg in SECTORS.items():
        st: Dict[str, int] = {}
        posts: List[Dict] = []
        for sym in cfg["symbols"]:
            try:
                posts += collect_symbol(sym, sector, now=now, stats=st)
            except Exception as e:  # noqa: BLE001 — 单个代码失败不影响其他
                st["errors"] = st.get("errors", 0) + 1
                print(f"  [老虎-{cfg['name']}] {sym} 失败: {e}")
        kept = dedupe_posts(posts)
        st["deduped"] = len(posts) - len(kept)
        LAST_STATS[sector] = st
        result[sector] = kept
        print(f"  [老虎-{cfg['name']}] {len(kept)} 条（{'、'.join(cfg['symbols'])}；"
              f"{POST_MAX_AGE_DAYS}日前旧帖丢弃 {st.get('dropped_old', 0)}，重复 {st['deduped']}）")
    return result


if __name__ == "__main__":
    data = collect_all()
    print({k: len(v) for k, v in data.items()}, LAST_STATS)
