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

# 平台代码 → 分来源标记，唯一来源为 config.PLATFORM_MARKS。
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
# 跨日去重：同一真实帖文连续多日出现只计一次。
# 键定义沿用 dedupe_posts：(platform, id) 优先，后备 (platform, title)，
# 不另发明一套键。状态持久化于 data/dedup_seen.json。
# ------------------------------------------------------------------
DEDUP_SEEN_FILENAME = "dedup_seen.json"


def _seen_state() -> Dict:
    """新建空的去重状态：id 键与标题键各一组 dict，键 → 首次见到日期。

    另带 "expired_readmitted" 计数（本轮因过期而重新计入的帖文数，
    供 pipeline 写入 manifest；不存档）。
    """
    return {"seen_ids": {}, "seen_titles": {}, "expired_readmitted": 0}


def _as_date(value) -> "date | None":
    """把 date／"YYYY-MM-DD" 字串转为 date，转不到回传 None。"""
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
    """测试可注入的「当日」：预设为本地当日；可传 date 或 ISO 字串。"""
    from datetime import date as _date

    parsed = _as_date(value)
    return parsed if parsed is not None else _date.today()


def _is_expired(first_seen, today, ttl_days: int) -> bool:
    """首次见到日期与当日相差 >= ttl_days 日者视为过期。

    例：TTL = 8（config.DEDUP_TTL_DAYS）时，首次见到 D，D+1…D+7 仍被滤，D+8 起可重新计入。
    日期缺失或无法解析者视为未过期（宁可多滤，不可误放）。
    """
    seen_date = _as_date(first_seen)
    if seen_date is None:
        return False
    return (today - seen_date).days >= ttl_days


def _seen_today_or_later(first_seen, today) -> bool:
    """首次见到日期 >= 当日（即当日首见）时为 True；无法解析时为 False。"""
    seen_date = _as_date(first_seen)
    return seen_date is not None and seen_date >= today


def _load_seen_entries(entries):
    """读一组 seen 条目 [platform, key, "YYYY-MM-DD"] 为 {键: 首次见到日期字串}；格式不对的条目略过。"""
    out = {}
    for entry in entries or []:
        try:
            platform, key, first_seen = entry
            seen_date = _as_date(first_seen)
        except (TypeError, ValueError):
            continue
        if not platform or not key:
            continue
        if seen_date is None:
            seen_date = _today()
        out[(str(platform), str(key))] = seen_date.isoformat()
    return out


def load_seen(data_dir: str) -> Dict:
    """读 data/dedup_seen.json，缺档或损坏时回传空状态（不抛错）。

    档案格式：{"updated": ISO时间, "ttl_days": 8,
    "seen_ids": [[platform, id, "YYYY-MM-DD"], ...],
    "seen_titles": [[platform, title, "YYYY-MM-DD"], ...]}。
    注意：读档时不清理过期条目——过期判断与重新计入计数由
    dedupe_posts_cross_day 负责；清理在 save_seen 时做。
    """
    seen = _seen_state()
    path = os.path.join(data_dir, DEDUP_SEEN_FILENAME)
    if not os.path.isfile(path):
        return seen
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        seen["seen_ids"] = _load_seen_entries(data.get("seen_ids"))
        seen["seen_titles"] = _load_seen_entries(data.get("seen_titles"))
    except (OSError, ValueError, TypeError, AttributeError):
        return _seen_state()
    return seen


def save_seen(data_dir: str, seen: Dict, today=None, ttl_days: int = None) -> str:
    """把去重状态写入 data/dedup_seen.json（排序后存档，方便 diff）。

    写入时清理已过期条目（首次见到日期与当日相差 >= TTL 日），
    避免 seen 档无限增长。today 可注入供测试；预设为本地当日。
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
    """跨日去重：滤掉 seen 内未过期的帖，回传（保留帖文，更新后 seen）。

    规则（TTL = config.DEDUP_TTL_DAYS，现为 8 日；窗口调长时为窗口＋1）：
    - 更新 seen 时只写入被保留的帖（被滤掉者早已在 seen 内，无须重写）。
    - 键与 dedupe_posts 一致：(platform, id) 优先，后备 (platform, title)。
    - 过期：某键首次见到日期与当日相差 >= TTL 日，该帖可重新计入，
      首次见到日期更新为当日；seen["expired_readmitted"] 累计本轮
      因过期而重新计入的帖文数（供 pipeline 写入 manifest）。
    - id 键与标题键各自独立判断过期：任一未过期键命中即滤掉。
    - 当日首次见到的键不滤（2026-12-02 修正）：只有首次见到日期早于
      当日者才算「前日已见」。否则同日重跑 pipeline 会把首轮已记入
      seen 的帖全部滤掉（实测 50／50 被滤），
      同一轮内跨板块的同一帖亦会被后一板块滤掉。TTL 语义不变：
      D 日首见，D+1…D+7 滤，D+8 起重新计入（TTL 8 时）。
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
        # 当日首次见到（first_seen >= 当日）不算前日已见：同日重跑幂等。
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
