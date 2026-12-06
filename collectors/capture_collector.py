"""Posts captured in the user's own Chrome (Claude in Chrome crawl, 2026-12-03 onward).

Flow (the one daily route, see method/WORKFLOW.md):
  1. Claude opens Xiaohongshu search pages in the user's logged-in Chrome for the
     keywords in config.SEARCH_KEYWORDS and extracts the visible results
     (tools/xhs_extract.js). Guba is crawled the same way (tools/guba_extract.js → guba.json,
     parsed by collectors/guba_collector.from_capture_rows).
  2. The crawl tab hands the rows to tools/capture_receiver.py (127.0.0.1:8766), which
     writes data/capture/<YYYY-MM-DD>/xhs.json.
  3. pipeline.py uses today's capture file for that source when it exists; with no capture,
     XHS is reported missing (no fallback).

Row fields written by the crawl:
  xhs: sector, keyword, id, title, likes, (optional) content, author
Counts are parsed with parse_count ("1.2万" → 12000, "Like" → 0).
"""
import json
import os
import sys as _sys
from datetime import datetime
from typing import Dict, List, Optional

from .common import dedupe_posts, normalize_post

_sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import SECTOR_KEYS, XHS_BAD_KEYWORDS  # noqa: E402

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def capture_path(source: str, day: Optional[str] = None, data_dir: str = DATA_DIR) -> str:
    day = day or datetime.now().strftime("%Y-%m-%d")
    return os.path.join(data_dir, "capture", day, f"{source}.json")


def has_capture(source: str, day: Optional[str] = None, data_dir: str = DATA_DIR) -> bool:
    return os.path.exists(capture_path(source, day, data_dir))


def parse_count(v) -> int:
    """Like/reply counts as shown on the page: 12, "1,234", "1.2万", "3.4k", "1.1M"; "Like"/"" → 0."""
    if isinstance(v, (int, float)):
        return int(v)
    t = str(v or "").strip().replace(",", "").replace("+", "")
    mult = 1
    for suf, m in (("万", 10_000), ("w", 10_000), ("W", 10_000), ("k", 1_000), ("K", 1_000), ("M", 1_000_000), ("亿", 100_000_000)):
        if t.endswith(suf):
            t, mult = t[: -len(suf)], m
            break
    try:
        return int(round(float(t) * mult))
    except ValueError:
        return 0


def _xhs_post(r: Dict) -> Optional[Dict]:
    title = (r.get("title") or "").strip()
    if not title or not r.get("id"):
        return None
    return normalize_post({
        "id": f"xhs_{r['id']}",
        "title": title[:100],
        "content": (r.get("content") or "").strip(),
        "url": f"https://www.xiaohongshu.com/explore/{r['id']}",
        "author": r.get("author", "") or "",
        "likes": parse_count(r.get("likes")),
        # XHS 卡片只顯示相對時間（如「3天前」「12-01」），原樣保存，不換算。
        "published_at": r.get("published_at", "") or r.get("time", ""),
        "tags": [r.get("keyword", "")],
        "collect_method": "chrome_capture",
    }, platform="xiaohongshu", sector=r.get("sector", ""), keyword=r.get("keyword", ""))


def load_capture(source: str, day: Optional[str] = None, data_dir: str = DATA_DIR,
                 stats: Optional[Dict] = None) -> Dict[str, List[Dict]]:
    """Today's captured rows for one source, grouped by sector, deduped within the day.

    不靜默丟棄：不在現行板塊的列、無正文／無 id 的列丟棄，數目一律記入 stats
    （傳入 dict 會原地填入）：rows_total／dropped_unknown_sector／dropped_empty／deduped
    （日內去重數，`dedupe_posts` 按 (platform, id)／(platform, title) 計）
    ／dropped_bad_keyword（config.XHS_BAD_KEYWORDS 停用词的列）／rows_by_sector（各组抓回列数）／sectors。
    """
    with open(capture_path(source, day, data_dir), encoding="utf-8") as f:
        doc = json.load(f)
    make = _xhs_post  # 2026-12-04：X 已移除，只剩小紅書
    out: Dict[str, List[Dict]] = {}
    n_total = 0
    n_unknown = 0
    n_empty = 0
    n_bad_kw = 0
    by_sector: Dict[str, int] = {}
    for r in doc.get("rows", []):
        n_total += 1
        by_sector[r.get("sector") or ""] = by_sector.get(r.get("sector") or "", 0) + 1
        if r.get("keyword") in XHS_BAD_KEYWORDS:  # 停用词（config.XHS_BAD_KEYWORDS）
            n_bad_kw += 1
            continue
        sector = r.get("sector")
        if sector not in SECTOR_KEYS:
            n_unknown += 1
            continue
        p = make(r)
        if not p:
            n_empty += 1
            continue
        out.setdefault(sector, []).append(p)
    # 同帖被几个词搜到：去重后只留第一笔，另记全部词（found_keywords），命中率按每个词算（2026-12-04）。
    found: Dict[tuple, List[str]] = {}
    for s, ps in out.items():
        for p in ps:
            kws = found.setdefault((s, p.get("id")), [])
            if p.get("keyword") and p["keyword"] not in kws:
                kws.append(p["keyword"])

    def _dedupe(s, ps):
        kept = dedupe_posts(ps)
        for p in kept:
            kws = found.get((s, p.get("id"))) or []
            if len(kws) > 1:
                p["found_keywords"] = list(kws)
        return kept

    if stats is not None:
        deduped = {s: _dedupe(s, ps) for s, ps in out.items()}
        n_deduped = (sum(len(v) for v in out.values())
                     - sum(len(v) for v in deduped.values()))
        stats.update({
            "rows_total": n_total,
            "rows_by_sector": by_sector,
            "dropped_unknown_sector": n_unknown,
            "dropped_empty": n_empty,
            "dropped_bad_keyword": n_bad_kw,
            "deduped": n_deduped,
            "sectors": sorted(out),
        })
        return deduped
    return {s: _dedupe(s, ps) for s, ps in out.items()}
