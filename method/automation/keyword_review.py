"""
搜索词与词表周检（2026-12-04 用户：「搜索词命中率要 review、fix，每天还是每周？每次都要进 logging」；
2026-12-06 用户：每天记搜索词，每周一份总检——回测＋搜索词＋词表全表）。

为何每周不每天：一天里一个小红书搜索词只有 3–30 帖，
命中率一天 0%、一天 20% 很常见；合 7 天再判断才稳。每天的摘要只「标出」低的词，不换。

做法：小红书读最近 N 天（默认 7）的抓取档 data/capture/<日>/xhs.json——每个词搜回的帖都算在该词下
（与 pipeline 的 found_keywords 一致，2026-12-04 起同帖被几个词搜到时每个词都算）；同一词跨天同帖只算一次。
股吧、老虎读每天最后一次运行的 data/raw/*.jsonl（跨天同帖只算一次）。
用现行词表重新分类（analyzer.rule_analyzer.analyze_all）→ analyzer.flow.keyword_yield。
判断（默认值，属门槛，用户可改）：
  - 一周 < MIN_POSTS（20）帖：帖太少，不判。
  - 在用的小红书词「含看法」命中率 < LOW_PCT（10%）：建议加词（原词留，加同组同意思的新词；用户 2026-12-13）。
  - 停用的词 ≥ GOOD_PCT（15%）且 ≥ MIN_POSTS 帖：可换回。
  - 股吧吧、老虎代码是股票代码不是搜索词：只列出，不建议加词。
换词属判断项：报告只提建议；用户说可以才改 config.SEARCH_KEYWORDS，改了记 logging。
词表全表（analyzer.flow.WORD_LISTS）：每个词一周命中几帖，0 次的词列在一起——只列出，删不删、加不加词由用户决定。
同一天有回测周报（run_daily 每周先跑回测）时，报告开头带回测的一句话与报告位置。

用法：python3 method/automation/keyword_review.py [--days 7] [--log] [--date YYYY-MM-DD]
  输出 method/automation/keyword_reviews/<日期>.md；--log 在 logging/<日期>/log.md 加（或更新）一行。
"""
import argparse
import contextlib
import glob
import io
import json
import os
import sys
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from config import SEARCH_KEYWORDS, SECTOR_NAMES  # noqa: E402

MIN_POSTS = 20
LOW_PCT = 10.0
GOOD_PCT = 15.0
OUT_DIR = os.path.join(ROOT, "method", "automation", "keyword_reviews")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import weekly_db  # noqa: E402
WEEKLY_DB = weekly_db.DB   # 回测一句话在 <周>/2. vs market/note.txt（私有回测；公开版没有，就不带）
MARK = "搜索词周检"
NO_XHS = "小红书无抓取档，不判"


def latest_raw_per_day(data_dir: str, days: int, today: date) -> List[str]:
    by_day: Dict[str, str] = {}
    for path in sorted(glob.glob(os.path.join(data_dir, "raw", "*.jsonl"))):
        day = os.path.basename(path)[:10]
        try:
            d = datetime.strptime(day, "%Y-%m-%d").date()
        except ValueError:
            continue
        if 0 <= (today - d).days < days:
            by_day[day] = path  # 排序后最后一个＝当天最后一次运行
    return [by_day[k] for k in sorted(by_day)]


def load_posts(paths: List[str]) -> Dict[str, List[Dict]]:
    """跨天同帖（同板块同 id）只算一次，保留最早那天的。"""
    seen, out = set(), {}
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                p = json.loads(line)
                key = (p.get("sector"), p.get("id") or p.get("title"))
                if key in seen:
                    continue
                seen.add(key)
                out.setdefault(p.get("sector") or "", []).append(p)
    return out


def load_xhs_capture(data_dir: str, days: int, today: date) -> (Dict[str, List[Dict]], List[str]):
    """每个词搜回的帖都算在该词下；同一 (板块, 词, 帖) 跨天只算一次。停用词表（XHS_BAD_KEYWORDS）的列不算。"""
    from collectors.capture_collector import _xhs_post
    from config import XHS_BAD_KEYWORDS
    seen, out, used = set(), {}, []
    for i in range(days - 1, -1, -1):
        day = (today - timedelta(days=i)).isoformat()
        path = os.path.join(data_dir, "capture", day, "xhs.json")
        if not os.path.exists(path):
            continue
        used.append(f"capture/{day}/xhs.json")
        with open(path, encoding="utf-8") as f:
            rows = json.load(f).get("rows", [])
        for r in rows:
            if r.get("keyword") in XHS_BAD_KEYWORDS:
                continue
            if r.get("sector") not in SECTOR_NAMES:
                continue
            key = (r["sector"], r.get("keyword"), r.get("id"))
            if key in seen:
                continue
            p = _xhs_post(r)
            if p:
                seen.add(key)
                out.setdefault(r["sector"], []).append(p)
    return out, used


def review(data_dir: str, days: int = 7, today: Optional[date] = None) -> Dict:
    from analyzer.flow import keyword_yield, word_hits
    from analyzer.rule_analyzer import analyze_all
    today = today or date.today()
    paths = latest_raw_per_day(data_dir, days, today)
    posts = {s: [p for p in ps if p.get("platform") != "xiaohongshu"] for s, ps in load_posts(paths).items()}
    xhs, used = load_xhs_capture(data_dir, days, today)
    for s, ps in xhs.items():
        posts.setdefault(s, []).extend(ps)
    with contextlib.redirect_stdout(io.StringIO()):
        results = analyze_all(posts)
    rows = keyword_yield(results)
    hits = word_hits(results)
    current = {(s, k) for s, ks in SEARCH_KEYWORDS["xiaohongshu"].items() for k in ks}
    for r in rows:
        r["current"] = (r["sector"], r["keyword"]) in current if r["source"] == "XHS" else True
        if r["source"] != "XHS":
            r["verdict"] = "代码（只列出）"
        elif not r["current"]:
            r["verdict"] = "可换回" if r["posts"] >= MIN_POSTS and r["stance_yield_pct"] >= GOOD_PCT else "停用"
        elif r["posts"] < MIN_POSTS:
            r["verdict"] = "帖太少，不判"
        elif r["stance_yield_pct"] < LOW_PCT:
            r["verdict"] = "建议加词"
        else:
            r["verdict"] = "保留"
    # 在用但一周 0 帖的词（抓不到）。整周没有小红书抓取档（新下载的副本、整周没抓）时是缺来源、
    # 不是词的问题：标 NO_XHS，不算「建议加词」（2026-12-05：新副本第一天周检曾报「建议加词 28 个」）。
    have = {(r["sector"], r["keyword"]) for r in rows if r["source"] == "XHS"}
    for s, k in sorted(current - have):
        rows.append({"source": "XHS", "sector": s, "keyword": k, "posts": 0, "yield_pct": 0.0,
                     "stance_yield_pct": 0.0, "current": True, "verdict": NO_XHS if not used else "一周没帖"})
    return {"today": today.isoformat(), "days": days, "raw_files": [os.path.basename(p) for p in paths], "xhs_files": used,
            "posts": sum(len(v) for v in posts.values()), "rows": rows, "words": word_table(hits),
            "backtest": backtest_note(today.isoformat()),
            "rule": f"一周 ≥{MIN_POSTS} 帖才判；在用词「含看法」<{LOW_PCT:g}% 建议加词；停用词 ≥{GOOD_PCT:g}% 可换回"}


def word_table(hits: Dict[str, Dict[str, int]]) -> List[Dict]:
    """词表全表：每个词表的每个词一周命中几帖（含 0 次的词）。"""
    from analyzer.flow import FLOW_KW, WORD_LISTS
    from analyzer.rule_analyzer import EMOTION_FEAR, EMOTION_GREED
    lists = {**FLOW_KW, "EMOTION_GREED": EMOTION_GREED, "EMOTION_FEAR": EMOTION_FEAR}
    out = []
    for cat, groups in WORD_LISTS.items():
        for key, name in groups:
            words = [(w, (hits.get(cat) or {}).get(w, 0)) for w in lists.get(key, [])]
            out.append({"cat": cat, "key": key, "name": name, "words": sorted(words, key=lambda x: -x[1])})
    return out


def backtest_note(day: str) -> Optional[str]:
    path = weekly_db.market_note(day, WEEKLY_DB)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return f.readline().strip() or None


def zero_words(rv: Dict) -> int:
    return sum(1 for g in rv.get("words") or [] for _, n in g["words"] if not n)


def to_markdown(rv: Dict) -> str:
    L = [f"# {MARK} · {rv['today']}（最近 {rv['days']} 天）", ""]
    if rv.get("backtest"):
        L += [f"**本周回测**：{rv['backtest']}（报告 data/weekly review - database/<这一周>/{weekly_db.MARKET}/report.md）", ""]
    L += [f"资料：小红书 {len(rv['xhs_files'])} 天的抓取档（{'、'.join(rv['xhs_files']) or '无'}；每个词搜回的帖都算在该词下）；"
         f"股吧／老虎 {len(rv['raw_files'])} 天的 raw（跨天同帖只算一次）；共 {rv['posts']} 帖次，用现行词表重算。",
         f"规则：{rv['rule']}。换词要用户同意，改了记 logging。", ""]
    order = {"建议加词": 0, "一周没帖": 1, "可换回": 2, "帖太少，不判": 3, NO_XHS: 3, "保留": 4, "停用": 5, "代码（只列出）": 6}
    for sector in [s for s in SECTOR_NAMES if any(r["sector"] == s for r in rv["rows"])]:
        L += [f"## {SECTOR_NAMES.get(sector, sector)}", "",
              "| 来源 | 词／代码 | 帖 | 态度 % | 含看法 % | 判断 |", "|---|---|---|---|---|---|"]
        rows = sorted((r for r in rv["rows"] if r["sector"] == sector),
                      key=lambda r: (order.get(r["verdict"], 9), r["source"], -r["stance_yield_pct"]))
        for r in rows:
            L.append(f"| {r['source']} | {r['keyword']} | {r['posts']} | {r['yield_pct']} | {r['stance_yield_pct']} | {r['verdict']} |")
        L.append("")
    if rv.get("words"):
        L += [f"## 词表全表（最近 {rv['days']} 天每个词命中几帖；同帖只算一次，不计的帖不算）", "",
              "只列出：0 次的词删不删、要不要加新词，由用户决定；改了记 logging。", ""]
        for g in rv["words"]:
            hit = [f"{w} {n}" for w, n in g["words"] if n]
            zero = [w for w, n in g["words"] if not n]
            L.append(f"- **{g['cat']}·{g['name']}**（{g['key']}，{len(g['words'])} 个词，0 次 {len(zero)} 个）："
                     + ("、".join(hit) or "都没命中") + (f"。0 次：{'、'.join(zero)}" if zero else ""))
        L.append("")
    return "\n".join(L)


def summary_line(rv: Dict) -> str:
    if rv.get("xhs_files") == []:   # review() 读不到任何小红书抓取档
        return f"小红书最近 {rv['days']} 天没有抓取档，搜索词不判（缺来源，不是词的问题）"
    low = [r for r in rv["rows"] if r["verdict"] in ("建议加词", "一周没帖")]
    back = [r for r in rv["rows"] if r["verdict"] == "可换回"]
    parts = [f"建议加词 {len(low)} 个" + ("（" + "、".join(f"{r['keyword']} {r['stance_yield_pct']}%" for r in low) + "）" if low else "")]
    if back:
        parts.append("可换回 " + "、".join(f"{r['keyword']} {r['stance_yield_pct']}%" for r in back))
    if rv.get("words"):
        parts.append(f"词表 {zero_words(rv)} 个词一周 0 次（只列出）")
    return "；".join(parts)


def append_log(rv: Dict, report_rel: str, log_root: Optional[str] = None) -> str:
    """在 logging/<日期>/log.md 加一行；同日重跑就更新那一行（不重复）。"""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from logbook import upsert_row
    has_low = any(r["verdict"] in ("建议加词", "一周没帖") for r in rv["rows"])
    if rv.get("xhs_files") == []:   # review() 读不到任何小红书抓取档
        status = "**未修**：没有小红书抓取档，本周无法判断搜索词"
    else:
        status = "**未修（等用户决定）**" if has_low else "**已修**：无需换词"
    return upsert_row(rv["today"], MARK, f"（最近 {rv['days']} 天、{rv['posts']} 帖次）：{summary_line(rv)}",
                      f"{status}：报告 {report_rel}；换词要用户同意，改了另记一行", "config.py", log_root)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--log", action="store_true")
    ap.add_argument("--date")
    a = ap.parse_args(argv)
    today = datetime.strptime(a.date, "%Y-%m-%d").date() if a.date else date.today()
    rv = review(os.path.join(ROOT, "data"), a.days, today)
    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, f"{rv['today']}.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write(to_markdown(rv))
    rel = os.path.relpath(out, ROOT)
    print(f"{MARK}：{summary_line(rv)}  → {rel}")
    if a.log:
        print("已记 " + os.path.relpath(append_log(rv, rel), ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
