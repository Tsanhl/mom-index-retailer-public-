"""
准确率周检：精确率（precision）与召回率（recall）（用户 2026-12-13：每周总检加这一项，一周一周记下来，看怎么改进）。

规则（词表）给每帖三项判断：态度（冲进 rush／逃出 flush／在问 ask）、情绪（贪婪 greed／恐慌 fear）、
看法（看多 bull／看空 bear）。人工（Claude 照 method/AGENTS.md「什么算、什么不算」）给同一批帖标「正确答案」（gold），比对：
  - 精确率：规则判成 X 的帖里，真的是 X 的占几成（判出来的准不准）。
  - 召回率：真的是 X 的帖里，规则抓到几成（漏了多少）。

抽样（种子＝周的起讫日，同一周重跑同一份）：
  - precision 样本：规则（现行词表）判成每个标签的帖，各随机抽 ≤ PER_LABEL（25）帖（不足就全取）。
  - recall 样本：这一周全部帖随机抽 RANDOM（150）帖，不看规则怎么判（改词表后仍是同一批帖）。
  召回率按分层估计：TP ≈ 规则判 X 的帖数 × 精确率；FN ≈ 规则没判 X 的帖数 × recall 样本里「没判 X 但其实是 X」的比例；
  召回率 ≈ TP ÷ (TP + FN)。另列 recall 样本里的直接比例（帖少，只作参考）。

一帖＝（板块, 帖 id）：同一帖在两个板块各算一次（加密货币组的判法不同）。帖子范围与搜索词周检相同
（keyword_review：小红书读最近 7 天抓取档，股吧／老虎读每天最后一次 raw），用现行词表重算。
「不计」的帖（新闻、教程、只谈 A 股、垃圾帖…）规则判为 none；gold 也照「什么算」标，该不计就标 none。

gold 取值（空白＝还没标）：
  gold_flow    rush（本人买了／想买／加仓／抄底…）｜flush（本人卖了／想卖／割肉／被套扛不住…）｜ask（在问能不能买卖）｜none
  gold_emotion greed（个人帖里的兴奋、梭哈、怕踏空、赢麻）｜fear（个人帖里的亏麻、慌、扛不住、绝望）｜none
  gold_stance  bull（说会涨）｜bear（说会跌）｜none（问句、没表态、只说买卖不说涨跌）

改进的做法（用户 2026-12-13：「这就是我们以后改进的方法」）：
  1. 每周总检 sample → Claude 标 gold → score（记一行「改前」）。
  2. 看 report.md 的误判、漏判原文，提改词表建议；用户同意才改（规则 7），改了记 logging。
  3. 改完再跑 sample（precision 样本按新规则重抽；标过的帖自动带入，只标新抽到的）→ 标 → score --note "改了什么"。
  trend.md 一周一周、改前改后并排，看哪一项变好、哪一项变差。同一份样本改完再测会偏高（照着错例改的），
  真正的效果看下一周的新样本。

档案（data/weekly review - database/，用户 2026-12-13；样本和原文只在本机，汇总范围见 weekly_db.py）：
  <MM-DD-YYYY - MM-DD-YYYY>/1. precision recall/precision/sample.csv、report.md
  <MM-DD-YYYY - MM-DD-YYYY>/1. precision recall/recall/sample.csv、report.md
  （同一周的 2. vs market/ 是回测：散户情绪 vs 实际涨跌）
  gold.csv        所有标过的帖（重抽、下一周都从这里带入）
  history.jsonl、trend.md   每周每个规则版本的精确率／召回率；index.md 一周一行（准确率＋回测）
  sample.csv 用 Numbers／Excel 可开；标注只填 gold_* 三栏（可加 note）。

用法：
  python3 method/automation/accuracy.py sample [--end YYYY-MM-DD] [--days 7] [--log]
  python3 method/automation/accuracy.py score  [--end YYYY-MM-DD] [--days 7] [--note "改了什么"] [--log]
  --log 在 logging/<end>/log.md 加或更新「准确率周检」一行。
"""
import argparse
import contextlib
import csv
import glob
import io
import json
import os
import random
import sys
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import weekly_db  # noqa: E402
from weekly_db import week_folder, week_range  # noqa: E402,F401  （周的资料夹名与 backtest 共用）

OUT_ROOT = weekly_db.DB   # 用户 2026-12-13：data/weekly review - database/<周>/1. precision recall/
MARK = "准确率周检"
PER_LABEL = 25
RANDOM = 150
DIMS = {  # 维度 → (中文名, 要算的标签, 全部可填的值)
    "flow": ("态度", ("rush", "flush", "ask"), ("rush", "flush", "ask", "none")),
    "emotion": ("情绪", ("greed", "fear"), ("greed", "fear", "none")),
    "stance": ("看法", ("bull", "bear"), ("bull", "bear", "none")),
}
NAMES = {"rush": "冲进", "flush": "逃出", "ask": "在问", "greed": "贪婪", "fear": "恐慌",
         "bull": "看多", "bear": "看空", "none": "无", "mixed": "冲进逃出都有"}
GOLD = ("gold_flow", "gold_emotion", "gold_stance")
FIELDS = ["key", "sector", "source", "rules", "picked_for", "pred_flow", "pred_emotion", "pred_stance",
          *GOLD, "note", "text", "url"]
GOLD_FIELDS = ["key", *GOLD, "note", "text"]


def rules() -> str:
    from analyzer.flow import rules_version
    return rules_version()


def predict(r) -> Dict[str, str]:
    """一帖的规则判断（与看板、摘要计数同一套条件，见 analyzer/flow.py 的 aggregate_*）。"""
    from analyzer.flow import _personal
    counted = getattr(r, "level", "") != "垃圾帖" and not getattr(r, "flow_excluded", "")
    fl = getattr(r, "flow", "none") if counted else "none"
    emo = "none"
    if counted and _personal(r):
        e = getattr(r, "emotion", 0) or 0
        emo = "greed" if e > 0 else "fear" if e < 0 else "none"
    st = getattr(r, "stance", "") if counted else ""
    return {"flow": fl if fl in ("rush", "flush", "ask", "mixed") else "none",
            "emotion": emo, "stance": st if st in ("bull", "bear") else "none"}


def population(end: date, days: int = 7, data_dir: Optional[str] = None) -> List[Dict]:
    """这一周的全部帖（一帖＝板块＋帖 id），附现行规则的判断。"""
    from analyzer.rule_analyzer import analyze_all
    from keyword_review import latest_raw_per_day, load_posts, load_xhs_capture
    data_dir = data_dir or os.path.join(ROOT, "data")
    posts = {s: [p for p in ps if p.get("platform") != "xiaohongshu"]
             for s, ps in load_posts(latest_raw_per_day(data_dir, days, end)).items()}
    xhs, _ = load_xhs_capture(data_dir, days, end)
    for s, ps in xhs.items():
        posts.setdefault(s, []).extend(ps)
    # 小红书评论区（2026-12-13）：评论也抽，跟看板同一套（开过的帖补正文；加密货币组原帖没提币的评论不算）
    from collectors.capture_collector import has_capture, load_comments
    comments: Dict[str, List[Dict]] = {}
    for i in range(days):
        day = (end - timedelta(days=i)).isoformat()
        if has_capture("xhs_comments", day, data_dir):
            cs, bodies = load_comments(day, data_dir)
            for s, ps in cs.items():
                comments.setdefault(s, []).extend(ps)
            for s, ps in posts.items():
                for p in ps:
                    if not p.get("content") and bodies.get((s, p.get("id"))):
                        p["content"] = bodies[(s, p["id"])]
    with contextlib.redirect_stdout(io.StringIO()):
        results = analyze_all(posts)
        c_results = analyze_all(comments) if comments else {}
    off = {r.post_id for rs in results.values() for r in rs if r.flow_excluded == "off_topic"}
    for s, rs in c_results.items():
        results.setdefault(s, []).extend(r for r in rs if r.parent_id not in off)
    out, seen, ver = [], set(), rules()
    for sector, rs in results.items():
        for r in rs:
            key = f"{sector}|{r.post_id}"
            if key in seen:
                continue
            seen.add(key)
            pred = predict(r)
            out.append({"key": key, "sector": sector, "source": r.source_mark or r.platform, "rules": ver,
                        "pred_flow": pred["flow"], "pred_emotion": pred["emotion"], "pred_stance": pred["stance"],
                        "text": " ".join((r.text or r.title or "").split())[:200], "url": r.url})
    return sorted(out, key=lambda p: p["key"])


def draw(pop: List[Dict], seed: str, per_label: int = PER_LABEL, n_random: int = RANDOM) -> Tuple[List[Dict], List[Dict]]:
    """precision 样本（每个规则标签 ≤ per_label 帖）与 recall 样本（全部帖随机 n_random 帖）。
    两份各用自己的随机数：改词表后 precision 重抽，recall 仍是同一批帖。"""
    rng = random.Random(seed + "|precision")
    prec: Dict[str, Dict] = {}
    for dim, (_, labels, _) in DIMS.items():
        for lab in labels:
            pool = [p for p in pop if p[f"pred_{dim}"] == lab]
            for p in rng.sample(pool, min(per_label, len(pool))):
                row = prec.setdefault(p["key"], {**p, "picked_for": ""})
                row["picked_for"] = "、".join(filter(None, [row["picked_for"], f"{dim}:{lab}"]))
    rec = [{**p, "picked_for": "random"} for p in random.Random(seed + "|recall").sample(pop, min(n_random, len(pop)))]
    return sorted(prec.values(), key=lambda p: p["key"]), sorted(rec, key=lambda p: p["key"])


def read_csv(path: str) -> List[Dict]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: str, rows: List[Dict], fields: List[str] = FIELDS) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})


def labeled(r: Dict) -> bool:
    return all((r.get(g) or "").strip() for g in GOLD)


def load_gold(out_root: str) -> Dict[str, Dict]:
    """gold.csv（所有标过的帖）＋各周 sample.csv 里标齐的行（sample 里的较新）。"""
    gold = {r["key"]: r for r in read_csv(os.path.join(out_root, "gold.csv")) if labeled(r)}
    for path in sorted(glob.glob(os.path.join(out_root, "*", weekly_db.PR, "*", "sample.csv"))):
        for r in read_csv(path):
            if labeled(r):
                gold[r["key"]] = {k: (r.get(k) or "").strip() for k in GOLD_FIELDS}
    return gold


def save_gold(out_root: str, gold: Dict[str, Dict]) -> None:
    write_csv(os.path.join(out_root, "gold.csv"), [gold[k] for k in sorted(gold)], GOLD_FIELDS)


def paths(end: date, days: int, out_root: str) -> Dict[str, str]:
    base = weekly_db.part(end, weekly_db.PR, days, out_root)
    return {k: os.path.join(base, k) for k in ("precision", "recall")}


def sample(end: date, days: int = 7, out_root: str = OUT_ROOT, data_dir: Optional[str] = None,
           pop: Optional[List[Dict]] = None) -> Dict:
    """抽样并写 sample.csv；以前标过的帖（gold.csv、各周样本）自动带入，不会覆盖。改词表后重跑＝按新规则重抽 precision。"""
    start, _ = week_range(end, days)
    pop = pop if pop is not None else population(end, days, data_dir)
    prec, rec = draw(pop, f"{start.isoformat()}~{end.isoformat()}")
    gold = load_gold(out_root)
    save_gold(out_root, gold)
    dirs = paths(end, days, out_root)
    # 这一周已有样本：recall 一直用同一批帖；precision 规则没变就照旧（只刷新规则判断），规则变了才重抽
    by_key = {p["key"]: p for p in pop}
    ver = pop[0]["rules"] if pop else ""
    old_rec = read_csv(os.path.join(dirs["recall"], "sample.csv"))
    if old_rec:
        rec = [{**by_key[r["key"]], "picked_for": "random"} for r in old_rec if r["key"] in by_key]
    old_prec = read_csv(os.path.join(dirs["precision"], "sample.csv"))
    if old_prec and all(r.get("rules") == ver for r in old_prec):
        prec = [{**by_key[r["key"]], "picked_for": r["picked_for"]} for r in old_prec if r["key"] in by_key]
    for kind, rows in (("precision", prec), ("recall", rec)):
        for r in rows:
            old = gold.get(r["key"]) or {}
            for k in (*GOLD, "note"):
                r[k] = (old.get(k) or "").strip()
        write_csv(os.path.join(dirs[kind], "sample.csv"), rows)
    todo = len({r["key"] for r in prec + rec if not labeled(r)})
    return {"start": start, "end": end, "posts": len(pop), "precision": len(prec), "recall": len(rec),
            "todo": todo, "dirs": dirs, "counts": pred_counts(pop)}


def pred_counts(pop: List[Dict]) -> Dict[str, Dict[str, int]]:
    out: Dict[str, Dict[str, int]] = {}
    for dim in DIMS:
        c: Dict[str, int] = {}
        for p in pop:
            c[p[f"pred_{dim}"]] = c.get(p[f"pred_{dim}"], 0) + 1
        out[dim] = c
    return out


def check_gold(rows: List[Dict]) -> List[str]:
    bad = []
    for r in rows:
        for dim, (_, _, allowed) in DIMS.items():
            v = (r.get(f"gold_{dim}") or "").strip()
            if not v:
                bad.append(f"{r['key']} gold_{dim} 空白")
            elif v not in allowed:
                bad.append(f"{r['key']} gold_{dim}={v}（只能 {'／'.join(allowed)}）")
    return bad


def metrics(prec: List[Dict], rec: List[Dict], counts: Dict[str, Dict[str, int]]) -> Dict:
    """每个维度每个标签：精确率、估计召回率、样本数；误判、漏判清单（全部列出）。"""
    total = sum(counts["flow"].values())
    out = {}
    for dim, (_, labels, _) in DIMS.items():
        for lab in labels:
            n_pred = counts[dim].get(lab, 0)
            # 只用为这个标签抽的帖（为别的标签抽到的不是这一层的随机样本）
            ps = [r for r in prec if f"{dim}:{lab}" in (r.get("picked_for") or "").split("、")]
            ok = [r for r in ps if r[f"gold_{dim}"] == lab]
            p = len(ok) / len(ps) if ps else None
            not_l = [r for r in rec if r[f"pred_{dim}"] != lab]
            miss = [r for r in not_l if r[f"gold_{dim}"] == lab]
            gold_l = [r for r in rec if r[f"gold_{dim}"] == lab]
            caught = [r for r in gold_l if r[f"pred_{dim}"] == lab]
            tp = n_pred * p if p is not None else 0.0
            fn = (total - n_pred) * len(miss) / len(not_l) if not_l else None
            recall = tp / (tp + fn) if fn is not None and (tp + fn) > 0 else None
            out[f"{dim}:{lab}"] = {
                "dim": dim, "label": lab, "n_pred": n_pred, "p_n": len(ps), "p_ok": len(ok), "precision": p,
                "fn_est": fn, "recall": recall, "r_gold": len(gold_l), "r_caught": len(caught),
                "wrong": [r for r in ps if r[f"gold_{dim}"] != lab], "missed": miss,
            }
    return out


def pct(x: Optional[float]) -> str:
    return "—" if x is None else f"{x * 100:.0f}%"


def score(end: date, days: int = 7, out_root: str = OUT_ROOT, data_dir: Optional[str] = None,
          pop: Optional[List[Dict]] = None, note: str = "") -> Dict:
    start, _ = week_range(end, days)
    dirs = paths(end, days, out_root)
    prec = read_csv(os.path.join(dirs["precision"], "sample.csv"))
    rec = read_csv(os.path.join(dirs["recall"], "sample.csv"))
    if not prec and not rec:
        raise SystemExit(f"{MARK}：{week_folder(start, end)} 还没抽样，先跑 accuracy.py sample")
    gold = load_gold(out_root)   # 先把这次标的存进 gold.csv
    save_gold(out_root, gold)
    pop = pop if pop is not None else population(end, days, data_dir)
    ver = pop[0]["rules"] if pop else rules()
    stale = {r.get("rules") for r in prec + rec} - {ver}
    if stale:
        raise SystemExit(f"{MARK}：样本是旧规则（{'、'.join(sorted(stale))}）抽的，现行规则 {ver}；"
                         "先跑 accuracy.py sample 按新规则重抽，标完新抽到的帖再 score")
    bad = check_gold(prec + rec)
    if bad:
        raise SystemExit(f"{MARK}：gold 没标齐或有错（{len(bad)} 处）：\n  " + "\n  ".join(bad[:20]))
    counts = pred_counts(pop)
    m = metrics(prec, rec, counts)
    res = {"start": start, "end": end, "posts": len(pop), "counts": counts, "m": m, "dirs": dirs,
           "n_prec": len(prec), "n_rec": len(rec), "rules": ver, "note": note}
    with open(os.path.join(dirs["precision"], "report.md"), "w", encoding="utf-8") as f:
        f.write(precision_md(res))
    with open(os.path.join(dirs["recall"], "report.md"), "w", encoding="utf-8") as f:
        f.write(recall_md(res))
    record(out_root, res)
    return res


# ------------------------------------------------------------------
# 一周一周的记录：history.jsonl（每次 score 一行；同一周同一规则版本重算就更新那一行）→ trend.md
# ------------------------------------------------------------------
def record(out_root: str, res: Dict) -> None:
    path = os.path.join(out_root, "history.jsonl")
    rows = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            rows = [json.loads(x) for x in f if x.strip()]
    week = week_folder(res["start"], res["end"])
    entry = {"week": week, "end": res["end"].isoformat(), "rules": res["rules"],
             "scored_at": datetime.now().isoformat(timespec="seconds"), "posts": res["posts"],
             "n_prec": res["n_prec"], "n_rec": res["n_rec"],
             "note": res.get("note") or "",
             "m": {k: {f: v[f] for f in ("n_pred", "p_n", "p_ok", "precision", "recall", "r_gold", "r_caught")}
                   for k, v in res["m"].items()}}
    old = next((r for r in rows if r["week"] == week and r["rules"] == res["rules"]), None)
    if old is not None:
        entry["note"] = entry["note"] or old.get("note", "")
        rows[rows.index(old)] = entry
    else:
        rows.append(entry)
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(os.path.join(out_root, "trend.md"), "w", encoding="utf-8") as f:
        f.write(trend_md(rows))
    weekly_db.build_index(out_root)


def trend_md(rows: List[Dict]) -> str:
    L = [f"# {MARK} · 一周一周的精确率／召回率", "",
         "P＝精确率（判成这一项的帖里判对几成），R＝估计召回率（真的是这一项的帖里抓到几成）。",
         "同一周每个规则版本一行，重复计分更新该行。同一份样本改完再测会偏高（照着错例改的），",
         "真正的效果看下一周的新样本。误判、漏判的原文在各周 precision／recall 资料夹的 report.md（本机）。", ""]
    for dim, (name, labels, _) in DIMS.items():
        head = "| 周 | 规则版本 | 帖 | " + " | ".join(f"{NAMES[l]} P | {NAMES[l]} R" for l in labels) + " | 改了什么 |"
        L += [f"## {name}", "", head, "|" + "---|" * (4 + 2 * len(labels))]
        for r in rows:
            cells = []
            for lab in labels:
                x = r["m"].get(f"{dim}:{lab}") or {}
                cells += [f"{pct(x.get('precision'))}（{x.get('p_ok', 0)}/{x.get('p_n', 0)}）", pct(x.get("recall"))]
            L.append(f"| {r['week']} | {r['rules']} | {r['posts']} | " + " | ".join(cells) + f" | {r.get('note') or '—'} |")
        L.append("")
    return "\n".join(L)


# ------------------------------------------------------------------
# 报告（全部误判、漏判都列出，用户 2026-12-13：「哪些错了都要写下来」）
# ------------------------------------------------------------------
def _head(res: Dict, kind: str) -> List[str]:
    return [f"# {MARK} · {kind} · {week_folder(res['start'], res['end'])}", "",
            f"规则版本 {res['rules']}" + (f"（{res['note']}）" if res.get("note") else "") +
            f"。这一周 {res['posts']} 帖（板块＋帖 id；用现行词表重算）。precision 样本 {res['n_prec']} 帖、"
            f"recall 样本 {res['n_rec']} 帖，gold 由人工照 method/AGENTS.md「什么算、什么不算」标。"
            "做法见 method/automation/accuracy.py；各周对照见资料库根目录的 trend.md、index.md。", ""]


def _examples(rows: List[Dict], dim: str) -> List[str]:
    return [f"  - 「{r['text']}」— {r['source']} · {r['sector']} · 规则 {NAMES.get(r[f'pred_{dim}'], r[f'pred_{dim}'])}"
            f" · 应为 {NAMES.get(r[f'gold_{dim}'], r[f'gold_{dim}'])}" + (f" · {r['note']}" if r.get("note") else "")
            for r in rows]


def precision_md(res: Dict) -> str:
    L = _head(res, "精确率（判出来的准不准）")
    for dim, (name, labels, _) in DIMS.items():
        L += [f"## {name}", "", "| 规则判成 | 这周帖数 | 抽 | 判对 | 精确率 |", "|---|---|---|---|---|"]
        for lab in labels:
            x = res["m"][f"{dim}:{lab}"]
            L.append(f"| {NAMES[lab]} | {x['n_pred']} | {x['p_n']} | {x['p_ok']} | {pct(x['precision'])} |")
        L.append("")
        for lab in labels:
            x = res["m"][f"{dim}:{lab}"]
            if x["wrong"]:
                L += [f"### 判成「{NAMES[lab]}」但不对（{len(x['wrong'])} 帖）", ""] + _examples(x["wrong"], dim) + [""]
    return "\n".join(L)


def recall_md(res: Dict) -> str:
    L = _head(res, "召回率（漏了多少）")
    L += ["估计召回率 ≈ 规则判对的帖（帖数 × 精确率）÷（判对的 ＋ 估计漏掉的）；漏掉的＝规则没判这一项的帖数 × recall 样本里漏判的比例。",
          "「样本直接」＝recall 样本里真的是这一项的帖，规则抓到几帖（帖少，只作参考）。", ""]
    for dim, (name, labels, _) in DIMS.items():
        L += [f"## {name}", "", "| 标签 | 估计召回率 | 估计漏掉帖数 | 样本直接 |", "|---|---|---|---|"]
        for lab in labels:
            x = res["m"][f"{dim}:{lab}"]
            fn = "—" if x["fn_est"] is None else f"{x['fn_est']:.0f}"
            L.append(f"| {NAMES[lab]} | {pct(x['recall'])} | {fn} | {x['r_caught']}／{x['r_gold']} |")
        L.append("")
        for lab in labels:
            x = res["m"][f"{dim}:{lab}"]
            if x["missed"]:
                L += [f"### 漏判的「{NAMES[lab]}」（recall 样本里 {len(x['missed'])} 帖）", ""] + _examples(x["missed"], dim) + [""]
    return "\n".join(L)


def summary_line(res: Dict) -> str:
    parts = []
    for dim, (name, labels, _) in DIMS.items():
        parts.append(name + " " + "、".join(
            f"{NAMES[lab]} P {pct(res['m'][f'{dim}:{lab}']['precision'])}／R {pct(res['m'][f'{dim}:{lab}']['recall'])}"
            for lab in labels))
    return "；".join(parts)


def log_row(day: str, problem: str, status: str, log_root: Optional[str] = None) -> str:
    from logbook import upsert_row
    return upsert_row(day, MARK, problem, status, "data/weekly review - database/（本机）", log_root)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["sample", "score"])
    ap.add_argument("--end")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--note", default="")
    ap.add_argument("--log", action="store_true")
    a = ap.parse_args(argv)
    end = datetime.strptime(a.end, "%Y-%m-%d").date() if a.end else date.today()
    folder = week_folder(*week_range(end, a.days))
    if a.cmd == "sample":
        s = sample(end, a.days)
        msg = (f"（{folder}，{s['posts']} 帖）：抽样 precision {s['precision']} 帖、recall {s['recall']} 帖，"
               f"待标 {s['todo']} 帖")
        print(MARK + msg + f"  → data/weekly review - database/{folder}/{weekly_db.PR}/{{precision,recall}}/sample.csv")
        if a.log:
            status = ("**未修**：等 Claude 照「什么算」标 gold，再跑 accuracy.py score" if s["todo"]
                      else "**未修**：gold 已齐（以前标过），跑 accuracy.py score")
            print("已记 " + os.path.relpath(log_row(end.isoformat(), msg, status), ROOT))
        return 0
    res = score(end, a.days, note=a.note)
    line = summary_line(res)
    print(f"{MARK}（{folder}，规则 {res['rules']}）：{line}")
    if a.log:
        print("已记 " + os.path.relpath(log_row(
            end.isoformat(), f"（{folder}，{res['posts']} 帖，规则 {res['rules']}"
            + (f"，{a.note}" if a.note else "") + f"；P＝精确率、R＝估计召回率）：{line}",
            f"**已修**：报告 data/weekly review - database/{folder}/{weekly_db.PR}/（precision、recall 各一份 report.md），"
            "各周对照 trend.md、index.md；改词表要用户同意，改了另记一行"), ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
