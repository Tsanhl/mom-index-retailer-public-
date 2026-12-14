"""每日摘要：读 data/dashboard_data.json →
  method/automation/summaries/<日期>.md（完整摘要，含原文）
  method/automation/summaries/<日期>.message.txt（分板块简讯）→ 经 notify.py 发到用户选的地方
  logging/<日期>/log.md 记一行「每日运行检查」（有问题写问题，同日重跑只更新那一行）
  和一行「每日搜索词与词表」（各组搜索词命中率、今天最常见的词；换词、改词表看每周周检）

用法：
  python3 method/automation/summary.py            # 写摘要＋发简讯＋记 logging＋打开摘要档
  python3 method/automation/summary.py --no-open --draft  # 等代理看完摘要后再发
  python3 method/automation/summary.py --finalize 运行编号 --insight 解读  # 可重复传 --insight
  python3 method/automation/summary.py --quiet    # 只写摘要与简讯档（测试、无图形界面时；不发、不记 logging）

主题（用户 2026-12-04）：「散户现在的态度（今天最新）」——态度（冲进／逃出）＋情绪（贪婪／恐慌）。
一句话 → 今日警报（极度看多／极度看空）→ 1. 整体 → 2. 各板块 → 3. 个股 → 4. 问题 → 5. 搜索词与词表。
只读数据、不改数据。
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(ROOT, "data", "dashboard_data.json")
OUT_DIR = os.path.join(HERE, "summaries")

FOCUS = ["NVDA", "AMD", "ANT"]          # 用户点名的个股，排最前（BTC、ETH 列在加密货币组下面）
SRC = {"xiaohongshu": "XHS", "XHS": "XHS", "guba": "股吧", "GUBA": "股吧", "tiger": "老虎", "TIGER": "老虎",
       "xhs_comment": "XHS评论"}
FLAGS = {"leverage": "杠杆", "short_bet": "做空·方向已反转", "newbie": "新手", "big_money": "重仓"}
EXCL = {"news": "新闻", "crypto": "美股组里的币帖", "off_topic": "没提币（模糊搜索带回来）", "education": "教程", "a_share": "只谈 A 股／港股", "promo": "推广／荐股"}


def _quote(q: Dict) -> str:
    meta = [SRC.get(q.get("platform", ""), q.get("platform", "")),
            "已做" if q.get("stage") == "did" else ("想做" if q.get("stage") == "want" else "")]
    meta += [FLAGS.get(f, f) for f in q.get("flags") or []]
    if q.get("likes"):
        meta.append(f"{q['likes']} 赞")
    if q.get("reads"):
        meta.append(f"{q['reads']} 阅")
    if q.get("published_at"):
        meta.append(str(q["published_at"])[:16])
    text = (q.get("text") or "").replace("\n", " ").strip()
    link = f"（[原帖]({q['url']})）" if q.get("url") else ""
    return f"「{text}」— {' · '.join(m for m in meta if m)}{link}"


def _comment_lines(c: Optional[Dict], n_each: int = 2) -> List[str]:
    """小红书评论区（2026-12-13）：一行数字＋情绪最强的评论（贪婪、恐慌各 n_each 条）。"""
    if not c:
        return []
    e, st, n = c.get("emotion") or {}, c.get("stance") or {}, c.get("counts") or {}
    out = [f"- 评论区（{c.get('notes', 0)} 篇热帖、{c.get('comments', 0)} 条评论，单独算）：冲进 {n.get('rush', 0)}／逃出 {n.get('flush', 0)}"
           f"；情绪 {e.get('label', '')}（贪婪 {e.get('greed', 0)}／恐慌 {e.get('fear', 0)}）"
           f"；看法 {st.get('label', '')}（看多 {st.get('bull', 0)}／看空 {st.get('bear', 0)}）"]
    for icon, key in (("😀", "greed_quotes"), ("😨", "fear_quotes")):
        for q in (c.get(key) or [])[:n_each]:
            hits = "、".join(q.get("hits") or [])
            out.append(f"  - {icon} 「{(q.get('text') or '').strip()}」— 评论 · {q.get('likes', 0)} 赞"
                       + (f" · 情绪词 {hits}" if hits else "") + (f" · 原帖「{q['parent']}」" if q.get("parent") else ""))
    return out


def _share(prefix: str, label: Optional[str], share, n: int) -> str:
    """样本不足也给平均（用户 2026-12-04）；不足 10 帖注明原文全列。"""
    if share is None:
        return "暂无帖"
    if label == "样本不足":
        return f"只有 {n} 帖，平均{prefix} {share}%，原文全列"
    return f"{prefix} {share}%" + (f"，只有 {n} 帖，原文全列" if n < 10 else "")


def _lab(label: Optional[str], a, b, an: str, bn: str) -> str:
    """帖太少时直接写帖数（用户 2026-12-04：「平均贪婪0%」看不懂）。"""
    if label != "样本不足":
        return label or "—"
    if not ((a or 0) + (b or 0)):
        return "暂无"
    return f"帖太少（{an} {a or 0} : {bn} {b or 0}）"


def _flow_line(f: Optional[Dict]) -> str:
    if not f:
        return "暂无数据"
    c = f.get("counts", {})
    share = _share("冲进占", f.get("label"), f.get("rush_share"), c.get("rush", 0) + c.get("flush", 0))
    d = f.get("did", {})
    return (f"**{f.get('label', '—')}**（{share}）· 冲进 {c.get('rush', 0)}（已做 {d.get('rush', 0)}）"
            f" · 逃出 {c.get('flush', 0)}（已做 {d.get('flush', 0)}） · 在问 {c.get('ask', 0)}")


def _emo_line(f: Optional[Dict]) -> str:
    e = (f or {}).get("emotion")
    if not e:
        return "暂无数据"
    share = _share("贪婪占", e.get("label"), e.get("greed_share"), e.get("greed", 0) + e.get("fear", 0))
    words = []
    if e.get("greed_words"):
        words.append("贪婪词 " + "、".join(f"{w} {n}" for w, n in e["greed_words"][:4]))
    if e.get("fear_words"):
        words.append("恐慌词 " + "、".join(f"{w} {n}" for w, n in e["fear_words"][:4]))
    tail = f" · {'；'.join(words)}" if words else ""
    return (f"**{e.get('label', '—')}**（{share}）· 贪婪 {e.get('greed', 0)} · 恐慌 {e.get('fear', 0)}"
            f" · 平静 {e.get('calm', 0)}{tail}")


def _stance_line(f: Optional[Dict]) -> str:
    st = (f or {}).get("stance")
    if not st:
        return "暂无数据"
    share = _share("看多占", st.get("label"), st.get("bull_share"), st.get("bull", 0) + st.get("bear", 0))
    words = "、".join(f"{w} {n}" for w, n in (st.get("words") or [])[:5])
    return (f"**{st.get('label', '—')}**（{share}）· 看多 {st.get('bull', 0)} · 看空 {st.get('bear', 0)}"
            + (f" · 常见词 {words}" if words else ""))


def _quotes(f: Optional[Dict], n_each: int, n_emo: int = 0, n_st: int = 0) -> List[str]:
    """冲进／逃出原文各 n_each 条；再补情绪两端、看多／看空原文（已列过的不重复）。
    不足 10 帖的那一项原文全列（用户 2026-12-04）。"""
    if not f:
        return []
    if f.get("small"):
        n_each = max(n_each, 10)
    shown = set()
    out = []
    for icon, key in (("🟢 冲进", "rush_quotes"), ("🔴 逃出", "flush_quotes")):
        for q in (f.get(key) or [])[:n_each]:
            shown.add((q.get("text") or "").strip())
            out.append(f"- {icon} {_quote(q)}")
    e = f.get("emotion") or {}
    for icon, key in (("😀 贪婪", "greed_quotes"), ("😨 恐慌", "fear_quotes")):
        for q in [q for q in (e.get(key) or []) if (q.get("text") or "").strip() not in shown][:(10 if e.get("small") and n_emo else n_emo)]:
            shown.add((q.get("text") or "").strip())
            hits = "、".join(q.get("emo_hits") or [])
            out.append(f"- {icon} {_quote(q)}" + (f"（情绪词：{hits}）" if hits else ""))
    st = f.get("stance") or {}
    for icon, key in (("📈 看多", "bull_quotes"), ("📉 看空", "bear_quotes")):
        for q in [q for q in (st.get(key) or []) if (q.get("text") or "").strip() not in shown][:(10 if st.get("small") and n_st else n_st)]:
            hits = "、".join(q.get("stance_hits") or [])
            out.append(f"- {icon} {_quote(q)}" + (f"（词：{hits}）" if hits else ""))
    return out


def _pl(label: Optional[str], share, a, b, an: str, bn: str) -> str:
    """标签＋该方向占比（用户 2026-12-05：简讯加 %）：偏逃出 61%＝冲进／逃出里逃出占 61%；
    拉锯／分歧写冲进（贪婪、看多）那一边；帖太少照写帖数、不给 %（一两帖的 100% 没意义）。"""
    if not label or label == "样本不足" or share is None:
        return _lab(label, a, b, an, bn)
    r = lambda x: int(float(x) + 0.5)
    if an in label:
        return f"{label} {r(share)}%"
    if bn in label:
        return f"{label} {r(100 - float(share))}%"
    return f"{label}（{an} {r(share)}%）"


def _both(f: Optional[Dict]) -> str:
    if not f:
        return "—"
    e, st = f.get("emotion") or {}, f.get("stance") or {}
    c = f.get("counts") or {}
    out = _pl(f.get("label"), f.get("rush_share"), c.get("rush"), c.get("flush"), "冲进", "逃出")
    if e.get("label"):
        out += f"，情绪{_pl(e['label'], e.get('greed_share'), e.get('greed'), e.get('fear'), '贪婪', '恐慌')}"
    if st.get("label"):
        out += f"，看法{_pl(st['label'], st.get('bull_share'), st.get('bull'), st.get('bear'), '看多', '看空')}"
    return out


# 本机私有回测（method/backtest recording/，公开版没有）：有就说「还在回测」，没有照写「未经回测」。
BACKTEST_DIR = os.path.join(os.path.dirname(HERE), "backtest recording")
BACKTEST_NOTE = "规则还在回测（本机每天记录、每周比对实际涨跌，样本够了才下结论），不构成投资建议。"

MIXED_NOTE = ("三项方向不一致不是算错：态度看有没有在买／卖，情绪看用词，看法看说涨／说跌，多半出自不同的帖"
              "（例：一批人止损离场，另一批人没动作、只说长期看好）——代表散户分歧。")


def _dir(label, up: str, down: str) -> int:
    label = label or ""
    return 1 if up in label else -1 if down in label else 0


def mixed(fa: Optional[Dict]) -> bool:
    """态度／情绪／看法的方向有正有负（2026-12-05 用户：「偏恐慌却看多？」）。"""
    if not fa:
        return False
    d = [_dir(fa.get("label"), "冲进", "逃出"), _dir((fa.get("emotion") or {}).get("label"), "贪婪", "恐慌"),
         _dir((fa.get("stance") or {}).get("label"), "看多", "看空")]
    return 1 in d and -1 in d


def funnel_line(m: Dict) -> str:
    """抓取总数一行（2026-12-05 用户：抓了多少帖也给参考）。"""
    cf = m.get("crawl_funnel") or {}
    c, sg = cf.get("crawled") or {}, cf.get("signals") or {}
    if not c:
        return ""
    return (f"抓取总数：抓回 {c.get('total', 0)} 条（小红书 {c.get('xhs', 0)}／股吧 {c.get('guba', 0)}／老虎 {c.get('tiger', 0)}）"
            f" → 有效 {cf.get('valid', 0)} → 今天新出现 {cf.get('new', 0)}（另 {cf.get('seen_before', 0)} 条前几天已算过）"
            f" → 有表态：态度 {sg.get('attitude', 0)}、情绪 {sg.get('emotion', 0)}、看法 {sg.get('stance', 0)} 帖")


def _metric(item, share, pos, neg, up, down):
    """买卖按权重算，情绪与看法给出实际分母。样本不足时只列条数。"""
    counts = item.get("counts") or item
    a, b = counts.get(pos, 0), counts.get(neg, 0)
    if not a + b:
        return "暂无"
    label = item.get("label")
    if label == "样本不足":
        if pos == "rush":
            return f"{a}买{b}卖（样本少）"
        return f"{up}{a}、{down}{b}（样本少）"
    if label == "分歧":
        if a == b:
            return f"{up}、{down}各{a}"
        return f"{up}{a}、{down}{b}"
    text = _pl(label, item.get(share), a, b, up, down).replace(" ", "")
    if pos == "rush":
        return f"{text}（{a + b}帖）"
    n = b if down in (label or "") else a
    return f"{text}（{n}/{a + b}）"


def _attitude(f):
    return _metric(f or {}, "rush_share", "rush", "flush", "冲进", "逃出")


def _brief(f):
    f = f or {}
    values = [_attitude(f),
              _metric(f.get("emotion") or {}, "greed_share", "greed", "fear", "贪婪", "恐慌"),
              _metric(f.get("stance") or {}, "bull_share", "bull", "bear", "看多", "看空")]
    return "｜".join(v for v in values if v != "暂无") or "暂无"


def _quality(m, names, extras):
    cf = m.get("crawl_funnel") or {}
    stats = "暂无采集统计"
    if cf.get("crawled"):
        stats = f"采集{cf['crawled']['total']:,}，去重新增{cf['new']:,}"
        signals = cf.get("signals") or {}
        if signals:
            stats += "｜" + "、".join(f"{name}{signals[key]}" for key, name in
                                    (("attitude", "态度"), ("emotion", "情绪"), ("stance", "看法"))
                                    if key in signals)
    lines = ["**数据** " + stats]
    boards = m.get("guba_missing_boards") or {}
    missing = m.get("xhs_missing_keywords") or {}
    warnings = []
    for item in m.get("missing_sources") or []:
        k, source = item["sector"], item["source"]
        if source == "GUBA" and k in boards:
            continue
        warnings.append(f"{names.get(k, k)}缺" + {"GUBA": "股吧", "XHS": "小红书"}.get(source, source))
    for k, words in missing.items():
        warnings.append(f"小红书{names.get(k, k)}缺{len(words)}词")
    if boards:
        warnings.append("股吧缺 " + "、".join(b.removeprefix("us") for group in boards.values() for b in group))
    warnings += [f"{k} 抓取或存档出错" for k in m.get("collection_errors") or {}]
    warnings += [" ".join(x.split()) for x in extras or [] if x.strip()]
    if warnings:
        lines.append("⚠️ " + "｜".join(warnings))
    return lines


def _draft_marker(run):
    return f"【待代理解读 · {run}】"


def _insights(notes):
    return ["**Agent 解读** " + "".join(note.strip() for note in notes)]


def build(data: Dict, extra_issues: Optional[List[str]] = None, *, draft=False, insights=None) -> Dict:
    """返回完整摘要、简讯与日志所需资料；data 为 dashboard_data.json 内容。"""
    latest = data.get("latest") or {}
    date = latest.get("date") or datetime.now().strftime("%Y-%m-%d")
    names = {s["key"]: s.get("name", s["key"]) for s in data.get("sectors") or []}
    sectors = latest.get("sectors") or {}
    keys = [k for k in names if k in sectors] or list(sectors)
    m = data.get("run_manifest") or {}
    fa = data.get("flow_all")
    L: List[str] = [f"# 散户现在的态度（今天最新）· {date}", ""]
    run = m.get("run_id", "—")
    L.append(f"运行 {run} · 共 {m.get('total_posts', '—')} 帖 · 分来源 "
             + " · ".join(f"{k} {v}" for k, v in (m.get("by_source") or {}).items())
             + (f" · 其中 {m['dedup_cross_day']} 帖前几天已计、今日不重算" if m.get("dedup_cross_day") and not m.get("crawl_funnel") else "")
             + (f" · 只算 {m['age_window']['max_age_days']} 天内发的帖（窗口外去掉 {m['age_window'].get('dropped_total', 0)}）"
                if (m.get("age_window") or {}).get("max_age_days") else ""))
    if funnel_line(m):
        L += ["", funnel_line(m)]
    L.append("")
    L.append("> **态度**＝冲进还是逃出：按帖子里的买卖用词分类（已做算 2 倍）。**情绪**＝贪婪还是恐慌：按个人帖里的情绪词（梭哈、赢麻／割肉、亏麻…）。"
             "**看法**＝看多还是看空：帖子说会涨还是会跌（不是买卖，问句不算）。"
             "新闻、教程、只谈 A 股／港股的帖都不算（币帖只在加密货币组算，该组的小红书帖要提到币）。不足 5 帖标「样本不足」但照给平均，不足 10 帖原文全列。"
             + (BACKTEST_NOTE if os.path.isdir(BACKTEST_DIR) else "规则未经回测，不构成投资建议。"))
    L.append("")

    # 一句话
    al = data.get("alerts") or []
    L += ["## 一句话", ""]
    L += [f"- 🔔 **警报：{a.get('message', '')}**" for a in al]   # AGENTS 汇报格式：有警报先列
    L.append(f"- **整体（美股）：{_both(fa)}**")
    for k in keys:
        L.append(f"- {names.get(k, k)}：{_both((sectors.get(k) or {}).get('flow'))}")
        L += [f"  - {sym}：{_both(sf)}" for sym, sf in ((sectors.get(k) or {}).get("subs") or {}).items()]
    if mixed(fa):
        L.append(f"- {MIXED_NOTE}")
    L.append("")

    # 警报（只在本机）
    if al:
        L += ["## 🔔 今日警报（极度看多／极度看空）", ""] + [f"- {a.get('message', '')}" for a in al] + [""]

    # 1. 整体
    L += ["## 1. 整体（美股）", "", f"- 态度：{_flow_line(fa)}", f"- 情绪：{_emo_line(fa)}", f"- 看法：{_stance_line(fa)}"]
    if fa and fa.get("last48h"):
        e48 = (fa.get("emotion") or {}).get("last48h") or {}
        L.append(f"- 近 48 小时：冲进 {fa['last48h'].get('rush', 0)} · 逃出 {fa['last48h'].get('flush', 0)}"
                 f"；贪婪 {e48.get('greed', 0)} · 恐慌 {e48.get('fear', 0)}")
    if fa and fa.get("excluded"):
        L.append("- 已剔除（不算）：" + "、".join(f"{EXCL.get(k, k)} {v}" for k, v in fa["excluded"].items()))
    L += _comment_lines(data.get("comments_all"))
    L += ["", "原文（先新后旧）：", ""] + (_quotes(fa, 5, 2, 2) or ["- 暂无原文"])
    L.append("")

    # 2. 各板块
    L += ["## 2. 各板块", ""]
    for k in keys:
        s = sectors.get(k) or {}
        L.append(f"### {names.get(k, k)}")
        L.append(f"- 态度：{_flow_line(s.get('flow'))}")
        L.append(f"- 情绪：{_emo_line(s.get('flow'))}")
        L.append(f"- 看法：{_stance_line(s.get('flow'))}")
        L += _comment_lines(s.get("comments"))
        subs = s.get("subs") or {}
        if subs:   # 加密货币：组只给合计，原文按子项列（用户 2026-12-06）
            for sym, sf in subs.items():
                L += ["", f"#### {names.get(k, k)} · {sym}", f"- 态度：{_flow_line(sf)}", f"- 情绪：{_emo_line(sf)}",
                      f"- 看法：{_stance_line(sf)}"] + ["  " + q for q in _quotes(sf, 4, 2, 2)]
        else:
            L += ["  " + q for q in _quotes(s.get("flow"), 4, 2, 2)]
        L.append("")

    # 3. 个股
    tf = data.get("ticker_flow") or []
    by_sym = {t["symbol"]: t for t in tf}
    order = [s for s in FOCUS if s in by_sym] + [t["symbol"] for t in tf if t["symbol"] not in FOCUS]
    L += ["## 3. 个股", ""]
    if order:
        L += ["| 代码 | 帖 | 冲进 | 逃出 | 在问 | 态度 | 情绪 | 看法 | 代表原文 |", "|---|---|---|---|---|---|---|---|---|"]
        for sym in order:
            t = by_sym[sym]
            q = (t.get("rush_quotes") or t.get("flush_quotes") or [{}])[0]
            txt = (q.get("text") or "").replace("|", "／").replace("\n", " ")[:60]
            star = " ★" if sym in FOCUS else ""
            e, st = t.get("emotion") or {}, t.get("stance") or {}
            emo = _lab(e.get("label"), e.get("greed"), e.get("fear"), "贪婪", "恐慌")
            stl = _lab(st.get("label"), st.get("bull"), st.get("bear"), "看多", "看空")
            L.append(f"| {sym}{star} | {t['posts']} | {t['rush']} | {t['flush']} | {t['ask']} | "
                     f"{_lab(t['label'], t.get('rush'), t.get('flush'), '冲进', '逃出')} | {emo} | {stl} | {txt} |")
        for sym in [s for s in FOCUS if s in by_sym]:
            t = by_sym[sym]
            n = 10 if t.get("small") else 3
            qs = [f"  - 🟢 {_quote(q)}" for q in (t.get("rush_quotes") or [])[:n]]
            qs += [f"  - 🔴 {_quote(q)}" for q in (t.get("flush_quotes") or [])[:n]]
            if qs:
                L += ["", f"- **{sym}** 原文："] + qs
        missing = [s for s in FOCUS if s not in by_sym]
        if missing:
            L += ["", f"今天没有提到的帖：{'、'.join(missing)}"]
    else:
        L.append("暂无个股数据。")
    L.append("")

    # 4. 问题
    issues: List[str] = []
    for x in m.get("missing_sources") or []:
        issues.append(f"{names.get(x.get('sector'), x.get('sector'))} 缺 {x.get('source')}")
    for k, boards in (m.get("guba_missing_boards") or {}).items():
        issues.append(f"股吧 {names.get(k, k)} 没抓到：{'、'.join(boards)}（多半遇身份核实；不是零情绪）")
    for k, kws in (m.get("xhs_missing_keywords") or {}).items():   # 小红书中途停（多半滑块）：没抓到的搜索词
        issues.append(f"小红书 {names.get(k, k)} {len(kws)} 个搜索词没抓到：{'、'.join(kws[:8])}{'…' if len(kws) > 8 else ''}"
                      "（多半遇滑块中途停；不是零情绪）")
    for k, err in (m.get("collection_errors") or {}).items():
        issues.append(f"抓取／存档出错 {k}：{str(err)[:120]}")
    # 每天只「标出」（一天帖少、起伏大）；换不换看每周的搜索词周检（method/automation/keyword_review.py）。
    issues += [x for x in (extra_issues or []) if x]
    low = [k for k in data.get("keyword_yield") or [] if k.get("source") == "XHS" and k.get("current", True)
           and k.get("posts", 0) >= 10 and k.get("stance_yield_pct", k.get("yield_pct", 100)) < 10]
    if low:
        issues.append("今天「含看法」命中率低于 10% 的搜索词（只标出；换不换看每周的搜索词周检，换要用户同意）："
                      + "、".join(f"{k['keyword']} {k.get('stance_yield_pct', k['yield_pct'])}%（{k['posts']} 帖）" for k in low))
    L += ["## 4. 问题", ""] + ([f"- {i}" for i in issues] or ["- 无"])
    ov = data.get("overlap") or {}
    if ov.get("posts"):   # 是说明不是问题：不进简讯、不进 logging
        L.append(f"- 说明：{ov['posts']} 帖同时出现在多个板块（两边都算）")
    L.append("")
    kw = keyword_lines(data, names)
    L += ["## 5. 搜索词与词表（每天记录；换词、改词表看每周周检，要用户同意）", ""] + [f"- {x}" for x in kw] + [""]

    title = f"散户态度 {date}"
    if not al and m.get("alerts_enabled") is not None:
        title += "｜无极端警报" if m["alerts_enabled"] else "｜未启用警报"
    msg = [f"**{title}**"]
    msg += ["🔔 警报：" + a["message"] for a in al]
    msg.append(f"**美股整体** {_brief(fa)}")
    for k in keys:
        sector = sectors.get(k) or {}
        name = names.get(k, k).removeprefix("美股")
        overall = _brief(sector.get("flow"))
        subs = {sym: _brief(sub) for sym, sub in (sector.get("subs") or {}).items()}
        parts = [f"{sym} {value}" for sym, value in subs.items()]
        if not subs or [v for v in subs.values() if v != "暂无"] != [overall]:
            parts.insert(0, overall)
        msg.append(f"**{name}** " + "｜".join(parts))
    msg.append("**个股** " + "｜".join(f"{sym} {_attitude(by_sym.get(sym))}" for sym in FOCUS))
    if draft:
        msg.append(_draft_marker(run))
    elif insights:
        msg += _insights(insights)
    msg += _quality(m, names, extra_issues)
    return {"date": date, "markdown": "\n".join(L), "keywords": kw,
            "issues": issues, "message": "\n".join(msg), "run_id": m.get("run_id")}


KW_MARK = "每日搜索词与词表"
KW_MIN_POSTS = 5   # 今天搜回不到 5 帖的词不算进平均（太少，一两帖就跳很大）


def keyword_lines(data: Dict, names: Dict[str, str]) -> List[str]:
    """每天记一次：各组小红书搜索词「含看法」命中率（平均、最高、最低）＋今天最常见的态度／看法／情绪词。"""
    out = []
    by: Dict[str, List[Dict]] = {}
    for k in data.get("keyword_yield") or []:
        if k.get("source") == "XHS" and k.get("current", True) and k.get("posts", 0) >= KW_MIN_POSTS:
            by.setdefault(k.get("sector", ""), []).append(k)
    for sec in [s for s in names if s in by] + [s for s in by if s not in names]:
        ks = sorted(by[sec], key=lambda k: k.get("stance_yield_pct", 0))
        avg = sum(k.get("stance_yield_pct", 0) for k in ks) / len(ks)
        out.append(f"搜索词·{names.get(sec, sec)}：{len(ks)} 个词平均 {avg:.0f}%（最高 {ks[-1]['keyword']} {ks[-1].get('stance_yield_pct')}%，"
                   f"最低 {ks[0]['keyword']} {ks[0].get('stance_yield_pct')}%）")
    for board, stats in (data.get("run_manifest", {}).get("guba_page3") or {}).items():
        detail = ("未收齐三页，增量未知" if stats is None else
                  f"窗口内个人帖 {stats['personal']} 条，去重后新增 {stats['new']} 条")
        out.append(f"股吧·{board} 第 3 页：{detail}")
    wh = data.get("word_hits") or {}
    for cat in ("态度", "看法", "情绪"):
        top = list((wh.get(cat) or {}).items())[:6]
        if top:
            out.append(f"词表·{cat}最常见：" + "、".join(f"{w} {n}" for w, n in top))
    return out or ["今天没有搜索词／词表数据"]


def log_keywords(res: Dict, log_root: Optional[str] = None) -> str:
    """logging/<日期>/log.md 记一行「每日搜索词与词表」（同日重跑只更新那一行）。"""
    sys.path.insert(0, HERE)
    from logbook import upsert_row
    return upsert_row(res["date"], KW_MARK, "：" + "；".join(res.get("keywords") or []),
                      "**只记录**：换词、改词表看每周周检（要用户同意）", "config.py、analyzer/flow_keywords.json", log_root)


def log_daily(res: Dict, weekly: Optional[str] = None, log_root: Optional[str] = None) -> str:
    """logging/<日期>/log.md 记一行「每日运行检查」：有问题列问题（未修，Claude 排程任务能修的当场修、修了改这行），
    没问题记「无问题」。同日重跑只更新那一行。"""
    sys.path.insert(0, HERE)
    from logbook import upsert_row
    issues = list(res.get("issues") or [])
    if weekly:
        issues.append(weekly)
    prob = f"（run {res.get('run_id') or '—'}）：" + ("；".join(issues) if issues else "无问题")
    status = "**未修**：抓取／来源问题照写，代码问题由排程任务当场修并另记一行" if issues else "**已修**：无问题"
    return upsert_row(res["date"], "每日运行检查", prob, status, "method/automation/summaries/", log_root)


def weekly_note(date: str) -> Optional[str]:
    """今天跑了搜索词周检（run_daily 传 --weekly）就回一句（建议加词几个、报告在哪）。"""
    path = os.path.join(HERE, "keyword_reviews", f"{date}.md")
    if not os.path.exists(path):
        return None
    text = Path(path).read_text(encoding="utf-8")
    if "| 小红书无抓取档，不判 |" in text:   # 整周没有小红书抓取档：缺来源，不是词的问题
        return f"搜索词周检：小红书最近没有抓取档，本周不判（报告 method/automation/keyword_reviews/{date}.md）"
    n = text.count("| 建议加词 |") + text.count("| 一周没帖 |")
    return (f"搜索词周检：建议加词 {n} 个，等你决定（报告 method/automation/keyword_reviews/{date}.md）" if n
            else "搜索词周检：不用换词")


def _uses_discord():
    sys.path.insert(0, HERE)
    import notify
    return any(m.get("method") == "webhook" and m.get("format") == "discord" for m in notify.methods())


def _send(message):
    sys.path.insert(0, HERE)
    import notify
    title, body = message.split("\n", 1)
    # Discord 等渠道会自行加粗标题。
    results = notify.send(title.strip("*"), body)
    for k, error in results:
        if error:
            print(f"简讯 {k} 发送失败：{error}", file=sys.stderr)
    return int(any(error for _, error in results))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=DATA)
    ap.add_argument("--out-dir", default=OUT_DIR)
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--quiet", action="store_true", help="只写档：不发简讯、不记 logging、不打开")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--draft", action="store_true", help="写草稿和日志，等代理补充解读再发")
    mode.add_argument("--finalize", metavar="RUN_ID", help="只补充本次草稿的解读并发送，不重复跑分析")
    ap.add_argument("--insight", action="append", default=[], help="代理根据本次摘要撰写的一条解读")
    ap.add_argument("--weekly", action="store_true", help="今天 run_daily 跑了搜索词周检：简讯与 logging 带一句结果")
    ap.add_argument("--note", action="append", default=[], help="档案第一行加进完整摘要「每周检查」（如回测周报一句话）")
    ap.add_argument("--problem", action="append", default=[], help="run_daily 的非致命失败（周检、回测、公开推送）：进「问题」与 logging")
    a = ap.parse_args(argv)
    if (a.draft and a.insight) or (a.finalize is not None and (not a.finalize or not a.insight)):
        ap.error("解读请在定稿时提供")
    if any(not x.strip() or len(x.splitlines()) != 1 or "://" in x for x in a.insight):
        ap.error("每条解读须为一行非空文字，不带链接")
    if not os.path.exists(a.data):
        print(f"找不到 {a.data}，请先运行 pipeline.py", file=sys.stderr)
        return 1
    with open(a.data, encoding="utf-8") as f:
        data = json.load(f)
    run = (data.get("run_manifest") or {}).get("run_id")
    if (a.draft or a.finalize) and not run:
        ap.error("缺运行编号")
    if a.finalize:
        path = Path(a.out_dir) / f"{data['latest']['date']}.message.txt"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        marker = _draft_marker(run)
        if run != a.finalize or lines.count(marker) != 1:
            ap.error("没有匹配本次运行的待发草稿，未发送")
        i = lines.index(marker)
        lines[i:i + 1] = _insights(a.insight)
        message = "\n".join(lines)
        if len(message.encode("utf-16-le")) // 2 > 1990 and _uses_discord():
            ap.error("简讯超过 Discord 单条发送长度，请缩短解读或提醒后再定稿")
        path.write_text(message + "\n", encoding="utf-8")
        print(message)
        return 0 if a.quiet else _send(message)
    res = build(data, extra_issues=a.problem, draft=a.draft, insights=a.insight)
    wk = weekly_note(res["date"]) if a.weekly else None
    notes = [wk] if wk else []
    message = res["message"]
    if wk and "建议加词" in wk:   # 要用户决定的才进简讯
        message += f"\n⚠️ {wk}"
    for p in a.note:
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                first = f.readline().strip()
            if first:
                notes.append(first)
    if notes:   # 每周检查（周检、回测）放完整摘要
        res["markdown"] += "\n## 每周检查\n\n" + "\n".join(f"- {n}" for n in notes) + "\n"
    os.makedirs(a.out_dir, exist_ok=True)
    path = os.path.join(a.out_dir, f"{res['date']}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(res["markdown"] + "\n")
    with open(os.path.join(a.out_dir, f"{res['date']}.message.txt"), "w", encoding="utf-8") as f:
        f.write(message + "\n")
    print(f"摘要已写：{path}")
    print(message)
    if not a.quiet:
        if not a.draft:
            _send(message)
        print("已记 " + os.path.relpath(log_daily(res, wk), ROOT))
        log_keywords(res)
        if not a.no_open:
            subprocess.run(["open", path], check=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
