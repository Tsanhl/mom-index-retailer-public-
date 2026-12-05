"""
Collectors — common helpers.

Every collector must return the same post shape, so the analyzer,
the index calculator and the dashboard never have to guess which
source a post came from:

    {
      "id": str,            # source-unique, e.g. "guba_1804153544", "xhs_65f…"
      "title": str,         # card / list title
      "content": str,       # may be "" when only a title was grabbed (Guba list page)
      "platform": str,      # "xiaohongshu" | "guba"
      "source_mark": str,   # "XHS" | "GUBA" — shown in the dashboard / logs
      "sector": str,        # "nasdaq" | "us_semis" | "ant" (config.SECTORS)
      "keyword": str,       # the search keyword / board that produced this post
      "url": str,
      "author": str,
      "author_followers": int,
      "likes": int,
      "comments_count": int,
      "reads": int | str,
      "replies": int | str,
      "published_at": str,  # as reported by the source, "" if unknown
      "collected_at": str,  # ISO timestamp, set at collect time
      "tags": list[str],
    }

Rules:
- Dedupe is by (platform, id) first, then by (platform, title) as a
  fallback for sources that reuse ids.
- Raw grabs are saved as JSONL under data/raw/ before analysis, so a
  run can be re-analysed / audited without re-scraping.
"""
import json
import os
from datetime import datetime
from typing import Dict, List


def load_dotenv(path: str = "") -> str:
    """Load KEY=VALUE lines from a .env file into os.environ (no overwrite).

    No third-party dependency: plain parsing, so `pip install` needs
    nothing new. Looks for .env in, in order: the given path, the
    project root (parent of collectors/), the current working directory.
    Lines starting with # and blank lines are ignored; values may be
    quoted with " or '. Existing environment variables win — a real
    export in the terminal always beats .env.
    Returns the path loaded, or "" if none was found.
    """
    candidates = []
    if path:
        candidates.append(path)
    candidates.append(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))
    candidates.append(os.path.join(os.getcwd(), ".env"))
    for cand in candidates:
        if not cand or not os.path.isfile(cand):
            continue
        try:
            with open(cand, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, _, value = line.partition("=")
                    key = key.strip()
                    value = value.strip()
                    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                        value = value[1:-1]
                    if key and key not in os.environ:
                        os.environ[key] = value
            return cand
        except OSError:
            continue
    return ""


# Load .env on import, before any collector reads its API key at
# module level (ALERTS_ENABLED, POST_MAX_AGE_DAYS, …).
load_dotenv()

# 平台代碼 → 分來源標記，唯一來源為 config.PLATFORM_MARKS。
import sys as _sys
_sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import PLATFORM_MARKS as PLATFORM_MARK


def now_iso() -> str:
    return datetime.now().isoformat()


def normalize_post(post: Dict, platform: str, sector: str = "", keyword: str = "") -> Dict:
    """Fill defaults and stamp platform / source_mark / sector / keyword."""
    p = dict(post or {})
    p.setdefault("id", "")
    p.setdefault("title", "")
    p.setdefault("content", "")
    p["platform"] = platform
    p["source_mark"] = PLATFORM_MARK.get(platform, platform.upper())
    if sector:
        p.setdefault("sector", sector)
    if keyword:
        p.setdefault("keyword", keyword)
    p.setdefault("url", "")
    p.setdefault("author", "未知")
    p.setdefault("author_followers", 0)
    p.setdefault("likes", 0)
    p.setdefault("comments_count", 0)
    p.setdefault("reads", 0)
    p.setdefault("replies", 0)
    p.setdefault("published_at", p.get("date", "") or "")
    p.setdefault("collected_at", now_iso())
    p.setdefault("tags", [])
    return p


def dedupe_posts(posts: List[Dict]) -> List[Dict]:
    """Dedupe by (platform, id); (platform, title) only for posts WITHOUT an id. Keeps first.
    2026-12-04 review: Guba titles are the whole post and often short ("又来了", "做空"), so two
    different posts can share a title; with an id, the id alone decides."""
    seen_ids = set()
    seen_titles = set()
    out = []
    for p in posts:
        if p.get("id"):
            key = (p.get("platform"), p.get("id"))
            if key in seen_ids:
                continue
            seen_ids.add(key)
        else:
            title_key = (p.get("platform"), (p.get("title") or "").strip())
            if title_key[1] and title_key in seen_titles:
                continue
            if title_key[1]:
                seen_titles.add(title_key)
        out.append(p)
    return out


# ------------------------------------------------------------------
# 跨日去重（第 17 號）：同一真實帖文連續多日出現只計一次。
# 鍵定義沿用 dedupe_posts：(platform, id) 優先，後備 (platform, title)，
# 不另發明一套鍵。狀態持久化於 data/dedup_seen.json。
# ------------------------------------------------------------------
DEDUP_SEEN_FILENAME = "dedup_seen.json"


def _seen_state() -> Dict:
    """新建空的去重狀態：id 鍵與標題鍵各一組 dict，鍵 → 首次見到日期。

    另帶 "expired_readmitted" 計數（本輪因過期而重新計入的帖文數，
    供 pipeline 寫入 manifest；不存檔）。
    """
    return {"seen_ids": {}, "seen_titles": {}, "expired_readmitted": 0}


def _as_date(value) -> "date | None":
    """把 date／"YYYY-MM-DD" 字串轉為 date，轉不到回傳 None。"""
    from datetime import date as _date

    if isinstance(value, _date):
        return value
    if isinstance(value, str):
        try:
            return _date.fromisoformat(value.strip()[:10])
        except ValueError:
            return None
    return None


def _today(value=None) -> "date":
    """測試可注入的「當日」：預設為本地當日；可傳 date 或 ISO 字串。"""
    from datetime import date as _date

    parsed = _as_date(value)
    return parsed if parsed is not None else _date.today()


def _is_expired(first_seen, today, ttl_days: int) -> bool:
    """首次見到日期與當日相差 >= ttl_days 日者視為過期。

    例：TTL = 8（config.DEDUP_TTL_DAYS）時，首次見到 D，D+1…D+7 仍被濾，D+8 起可重新計入。
    日期缺失或無法解析者視為未過期（寧可多濾，不可誤放）。
    """
    seen_date = _as_date(first_seen)
    if seen_date is None:
        return False
    return (today - seen_date).days >= ttl_days


def _seen_today_or_later(first_seen, today) -> bool:
    """首次見到日期 >= 當日（即當日首見）時為 True；無法解析時為 False。"""
    seen_date = _as_date(first_seen)
    return seen_date is not None and seen_date >= today


def _load_seen_entries(entries, fallback_date):
    """讀一組 seen 條目為 {鍵: 首次見到日期字串}。

    新格式：[platform, key, "YYYY-MM-DD"]；舊格式（無 TTL 時存檔）：
    [platform, key]，首次見到日期取檔案的 "updated" 日期，取不到
    則取當日（視為未過期，行為與舊版一致）。
    """
    out = {}
    for entry in entries or []:
        try:
            if len(entry) == 3:
                platform, key, first_seen = entry
                seen_date = _as_date(first_seen)
            elif len(entry) == 2:
                platform, key = entry
                seen_date = _as_date(fallback_date)
            else:
                continue
        except (TypeError, ValueError):
            continue
        if not platform or not key:
            continue
        if seen_date is None:
            seen_date = _today()
        out[(str(platform), str(key))] = seen_date.isoformat()
    return out


def load_seen(data_dir: str) -> Dict:
    """讀 data/dedup_seen.json，缺檔或損壞時回傳空狀態（不拋錯）。

    檔案格式：{"updated": ISO時間, "ttl_days": 8,
    "seen_ids": [[platform, id, "YYYY-MM-DD"], ...],
    "seen_titles": [[platform, title, "YYYY-MM-DD"], ...]}。
    舊格式（無日期的二元條目）亦可讀，首次見到日期取 "updated"。
    注意：讀檔時不清理過期條目——過期判斷與重新計入計數由
    dedupe_posts_cross_day 負責；清理在 save_seen 時做。
    """
    seen = _seen_state()
    path = os.path.join(data_dir, DEDUP_SEEN_FILENAME)
    if not os.path.isfile(path):
        return seen
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        fallback = data.get("updated", "") if isinstance(data, dict) else ""
        seen["seen_ids"] = _load_seen_entries(data.get("seen_ids"), fallback)
        seen["seen_titles"] = _load_seen_entries(data.get("seen_titles"), fallback)
    except (OSError, ValueError, TypeError, AttributeError):
        return _seen_state()
    return seen


def save_seen(data_dir: str, seen: Dict, today=None, ttl_days: int = None) -> str:
    """把去重狀態寫入 data/dedup_seen.json（排序後存檔，方便 diff）。

    寫入時清理已過期條目（首次見到日期與當日相差 >= TTL 日），
    避免 seen 檔無限增長。today 可注入供測試；預設為本地當日。
    """
    from config import DEDUP_TTL_DAYS as _default_ttl

    if ttl_days is None:
        ttl_days = _default_ttl
    day = _today(today)
    os.makedirs(data_dir, exist_ok=True)
    path = os.path.join(data_dir, DEDUP_SEEN_FILENAME)

    def _pruned(entries: Dict) -> list:
        return sorted(
            [list(k) + [v] for k, v in entries.items()
             if not _is_expired(v, day, ttl_days)]
        )

    data = {
        "updated": now_iso(),
        "ttl_days": ttl_days,
        "seen_ids": _pruned(seen.get("seen_ids", {})),
        "seen_titles": _pruned(seen.get("seen_titles", {})),
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


def dedupe_posts_cross_day(posts: List[Dict], seen: Dict, today=None,
                           ttl_days: int = None) -> (List[Dict], Dict):
    """跨日去重：濾掉 seen 內未過期的帖，回傳（保留帖文，更新後 seen）。

    規則（第 17 號＋TTL 跟進，TTL = config.DEDUP_TTL_DAYS，現為 8 日；窗口調長時為窗口＋1）：
    - 更新 seen 時只寫入被保留的帖（被濾掉者早已在 seen 內，無須重寫）。
    - 鍵與 dedupe_posts 一致：(platform, id) 優先，後備 (platform, title)。
    - 過期：某鍵首次見到日期與當日相差 >= TTL 日，該帖可重新計入，
      首次見到日期更新為當日；seen["expired_readmitted"] 累計本輪
      因過期而重新計入的帖文數（供 pipeline 寫入 manifest）。
    - id 鍵與標題鍵各自獨立判斷過期：任一未過期鍵命中即濾掉。
    - 當日首次見到的鍵不濾（2026-12-02 修正）：只有首次見到日期早於
      當日者才算「前日已見」。否則同日重跑 pipeline 會把首輪已記入
      seen 的帖全部濾掉（實測 50／50 被濾），
      同一輪內跨板塊的同一帖亦會被後一板塊濾掉。TTL 語義不變：
      D 日首見，D+1…D+7 濾，D+8 起重新計入（TTL 8 時）。
    """
    from config import DEDUP_TTL_DAYS as _default_ttl

    if ttl_days is None:
        ttl_days = _default_ttl
    day = _today(today)
    today_iso = day.isoformat()
    kept = []
    for p in posts:
        key = (p.get("platform"), p.get("id"))
        title_key = (p.get("platform"), (p.get("title") or "").strip())
        # 當日首次見到（first_seen >= 當日）不算前日已見：同日重跑冪等。
        id_seen = bool(p.get("id")) and key in seen["seen_ids"] \
            and not _seen_today_or_later(seen["seen_ids"][key], day)
        id_expired = id_seen and _is_expired(seen["seen_ids"][key], day, ttl_days)
        title_seen = not p.get("id") and bool(title_key[1]) and title_key in seen["seen_titles"] \
            and not _seen_today_or_later(seen["seen_titles"][title_key], day)
        title_expired = title_seen and _is_expired(
            seen["seen_titles"][title_key], day, ttl_days)
        if (id_seen and not id_expired) or (title_seen and not title_expired):
            continue
        if id_expired or title_expired:
            seen["expired_readmitted"] = seen.get("expired_readmitted", 0) + 1
        if p.get("id"):
            seen["seen_ids"].setdefault(key, today_iso)
            if id_expired:
                seen["seen_ids"][key] = today_iso
        if title_key[1]:
            seen["seen_titles"].setdefault(title_key, today_iso)
            if title_expired:
                seen["seen_titles"][title_key] = today_iso
        kept.append(p)
    return kept, seen


def cn_to_local(dt: "datetime") -> "datetime":
    """把中国时间（Asia/Shanghai，无时区）换成本机时间（无时区）。股吧发帖时间是北京时间，
    本机可能在别的时区（2026-12-04 审查：伦敦时间下股吧帖年龄少算 8 小时）。"""
    try:
        from zoneinfo import ZoneInfo
        return dt.replace(tzinfo=ZoneInfo("Asia/Shanghai")).astimezone().replace(tzinfo=None)
    except Exception:  # noqa: BLE001 — 无时区数据时照原样
        return dt


def save_raw(posts_by_sector: Dict[str, List[Dict]], data_dir: str) -> str:
    """Append one JSONL file per run: data/raw/<YYYY-MM-DDTHH-MM-SS>.jsonl"""
    raw_dir = os.path.join(data_dir, "raw")
    os.makedirs(raw_dir, exist_ok=True)
    fname = datetime.now().strftime("%Y-%m-%dT%H-%M-%S") + ".jsonl"
    path = os.path.join(raw_dir, fname)
    with open(path, "w", encoding="utf-8") as f:
        for sector, posts in posts_by_sector.items():
            for p in posts:
                row = dict(p)
                row.setdefault("sector", sector)
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path


def load_jsonl(path: str) -> List[Dict]:
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows
