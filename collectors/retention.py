"""
时间窗口与旧资料清理（2026-12-04 用户：「设 timeframe，窗口外的去掉；>7 天资料自动删」）。

- filter_by_age：只留发帖 POST_MAX_AGE_DAYS 天内的帖（三个来源统一）；时间认不出的保留。
- cleanup_old_data：data/raw、data/capture、data/macro 超过 DATA_KEEP_DAYS 天的档案
  移到 ~/.Trash（不硬删，可放回）。只认档名开头的日期 YYYY-MM-DD；
  dedup_seen.json、alert_history.jsonl、run_manifest* 等其他档一律不碰。
"""
import os
import re
import shutil
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple

from analyzer.flow import age_hours

_DAY = re.compile(r"^(\d{4}-\d{2}-\d{2})")
SUBDIRS = ("raw", "capture", "macro")


def filter_by_age(posts: List[Dict], max_days: int) -> Tuple[List[Dict], int]:
    """回 (留下的帖, 丢掉的数目)。时间认不出的帖保留。"""
    limit = max_days * 24.0
    kept, dropped = [], 0
    for p in posts:
        age = age_hours(p.get("published_at") or "", p.get("collected_at") or "",
                        china_time=p.get("platform") == "guba")
        if age is not None and age > limit:
            dropped += 1
            continue
        kept.append(p)
    return kept, dropped


def _trash_target(trash: str, name: str) -> str:
    dst = os.path.join(trash, name)
    if not os.path.exists(dst):
        return dst
    stamp = datetime.now().strftime("%H-%M-%S")
    base, ext = os.path.splitext(name)
    return os.path.join(trash, f"{base} retail-investor-motive {stamp}{ext}")


def old_data_paths(data_dir: str, keep_days: int, today: Optional[date] = None) -> List[str]:
    """data/raw|capture|macro 里日期早于（今天 − keep_days）的档案／日资料夹。"""
    today = today or date.today()
    out = []
    for sub in SUBDIRS:
        d = os.path.join(data_dir, sub)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            m = _DAY.match(name)
            if not m:
                continue
            try:
                day = datetime.strptime(m.group(1), "%Y-%m-%d").date()
            except ValueError:
                continue
            if (today - day).days > keep_days:
                out.append(os.path.join(d, name))
    return out


def cleanup_old_data(data_dir: str, keep_days: int, today: Optional[date] = None,
                     trash_dir: Optional[str] = None) -> Dict:
    """把旧档移到废纸篓。回 {moved: [相对路径], errors: {路径: 错误}}；单个失败不影响其他。"""
    trash = trash_dir or os.path.expanduser("~/.Trash")
    res: Dict = {"keep_days": keep_days, "moved": [], "errors": {}}
    for path in old_data_paths(data_dir, keep_days, today):
        rel = os.path.relpath(path, data_dir)
        try:
            os.makedirs(trash, exist_ok=True)
            shutil.move(path, _trash_target(trash, os.path.basename(path)))
            res["moved"].append(rel)
        except Exception as e:  # noqa: BLE001
            res["errors"][rel] = str(e)
    return res
