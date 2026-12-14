"""冲进／逃出分类（2026-12-04，用户批准）。

用户问题：散户是在冲进（rush in）还是逃出（flush out）美股、加密货币和个别代码？

每帖分为：
  rush   冲进：加仓、梭哈、满仓、上车、抄底了、买了……（did＝已做）；想买、准备抄底……（want＝想做）
  flush  逃出：割肉、清仓、止损、卖了、跑了、减仓、爆仓、停手……（did）；想卖、扛不住、被套……（want）
  ask    犹豫：还能买吗、要不要卖、该不该割……（问，未做）
  mixed  同一帖冲进与逃出一样多（如「卖了 A 买了 B」）
  none   无买卖动作
另有 excluded（不计）：news 新闻／机构、crypto 加密货币（美股组里没提美股代码的币帖；加密货币组照算）、
off_topic 加密货币组里没提币的帖（小红书模糊搜索带回来的美股、杂谈帖）、education 教学／回测。

先后：did > ask > want。词表在 analyzer/flow_keywords.json。
否定：命中词前 3 字内有「没／不／别／还好没……」即不算（「还好没抄底」「我没追」）。
强度：did 2、want 1、ask 0；用杠杆产品（TQQQ、SOXL、期权…）+1；大额（全仓、梭哈、压岁钱、10w…）+1。
"""
import hashlib
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime
from typing import Dict, Iterable, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from collectors.common import cn_to_local
from analyzer.symbols import CRYPTO_TICKERS, canonical, extract_symbols  # noqa: E402

_PATH = os.path.join(os.path.dirname(__file__), "flow_keywords.json")
with open(_PATH, encoding="utf-8") as _f:
    FLOW_KW: Dict[str, List[str]] = {k: v for k, v in json.load(_f).items() if not k.startswith("_")}

_ASCII = re.compile(r"[A-Za-z]")
_AMOUNT = re.compile(r"\d+(?:\.\d+)?\s*(?:w|W|万|k|K|刀)(?![A-Za-z])")
NEG_WINDOW = 3


_GAP = "[^，。！？；,.!?;\\s]{0,4}?"  # 词里的「…」：中间可夹 0–4 个字，不跨标点（「开了三倍空单」）


def _finditer(kw: str, text: str):
    """命中位置。英文词不分大小写、前后不可紧贴英文字母；中文子串；词里的「…」见 _GAP。"""
    if "…" in kw:
        pat = re.compile(_GAP.join(re.escape(part) for part in kw.split("…")), re.I)
        return [m.start() for m in pat.finditer(text)]
    if kw.isascii() and _ASCII.search(kw):
        pat = re.compile(r"(?<![A-Za-z])" + re.escape(kw.strip()) + r"(?![A-Za-z])", re.I)
        return [m.start() for m in pat.finditer(text)]
    out, i = [], text.find(kw)
    while i >= 0:
        out.append(i)
        i = text.find(kw, i + 1)
    return out


def _negated(text: str, pos: int) -> bool:
    """前 NEG_WINDOW 字内有否定词即算否定；但「忍不住／没忍住／不得不／受不了…」这类
    含「不／没」的复合词不是否定（2026-12-04 审查：「忍不住加仓了」曾被判为没加仓）。"""
    pre = text[max(0, pos - NEG_WINDOW - 4):pos]
    for exc in FLOW_KW.get("NEG_EXCEPTIONS", []):
        pre = pre.replace(exc, "＿" * len(exc))
    window = pre[-NEG_WINDOW:]
    return any(n in window for n in FLOW_KW["NEGATIONS"])


def _hits(group: str, text: str, check_neg: bool = True) -> List[str]:
    out = []
    for kw in FLOW_KW[group]:
        positions = _finditer(kw, text)
        if not positions:
            continue
        if check_neg and all(_negated(text, p) for p in positions):
            continue
        out.append(kw)
    return out


def _any(group: str, text: str) -> List[str]:
    return [kw for kw in FLOW_KW[group] if _finditer(kw, text)]


def age_hours(published_at: str, collected_at: str = "", china_time: bool = False) -> Optional[float]:
    """发帖距抓取几小时。支持：N分钟前、N小时前、昨天 HH:MM、N天前、MM-DD、YYYY-MM-DD[ HH:MM:SS]。
    china_time=True（股吧）：完整日期时间按北京时间解读，再换成本机时间比较。认不出时回 None。"""
    s = (published_at or "").strip()
    try:
        base = datetime.fromisoformat(collected_at) if collected_at else datetime.now()
    except ValueError:
        base = datetime.now()
    if not s:
        return None
    m = re.match(r"^(\d+)\s*分钟前", s)
    if m:
        return int(m.group(1)) / 60
    m = re.match(r"^(\d+)\s*小时前", s)
    if m:
        return float(m.group(1))
    if s.startswith("刚刚"):
        return 0.0
    if s.startswith("昨天"):
        return 24.0
    if s.startswith("前天"):
        return 48.0
    m = re.match(r"^(\d+)\s*天前", s)
    if m:
        return int(m.group(1)) * 24.0
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s[:19], fmt)
            if china_time:
                dt = cn_to_local(dt)
            return max(0.0, (base - dt).total_seconds() / 3600)
        except ValueError:
            pass
    m = re.match(r"^(\d{1,2})-(\d{1,2})$", s)
    if m:
        try:
            d = datetime(base.year, int(m.group(1)), int(m.group(2)))
            if d > base:
                d = d.replace(year=base.year - 1)
            return (base - d).total_seconds() / 3600
        except ValueError:
            return None
    return None


_OTHER_SELF = re.compile(r"(?:说|他|她|它|人家|对方)自己")
# 股吧短帖（≤30 字）算发帖人自己的话（_personal、本人才算的词；2026-12-13）
GUBA_SHORT = 30


def classify_flow(text: str, platform: str = "", crypto_ok: bool = False, need_crypto: bool = False) -> Dict:
    """一帖的冲进／逃出分类。回传 dict：flow、stage、strength、hits、flags、excluded。"""
    t = " ".join((text or "").split())
    out = {"flow": "none", "stage": "", "strength": 0, "hits": [], "flags": [], "excluded": ""}
    if not t:
        return out

    # 「出卖了」「错过了买入」里的买／卖不是本人动作：先遮掉再找动作词（原文 t 不变）。
    t_act = t
    for comp in FLOW_KW.get("COMPOUND_SKIP", []):
        t_act = t_act.replace(comp, "＿" * len(comp))
    rush_did, flush_did = _hits("RUSH_DID", t_act), _hits("FLUSH_DID", t_act)
    ask = _hits("ASK", t, check_neg=False)
    rush_want, flush_want = _hits("RUSH_WANT", t), _hits("FLUSH_WANT", t_act)
    # 「富爸爸清崎说自己清仓了」「他自己割了」：这里的「自己」是别人，不算发帖人第一人称（2026-12-13）
    first_person = bool(_any("FIRST_PERSON", _OTHER_SELF.sub("", t)))
    # 本人：第一人称、股吧 30 字内的短帖、小红书评论（都是发言人自己的话；2026-12-13）
    self_said = first_person or platform == "xhs_comment" or (platform == "guba" and len(t) <= GUBA_SHORT)
    # 单独的「抄底」「梭哈」「上车」「定投」「做多」只在本人说时才算（用户 2026-12-04／12-06）：「抄底的思考」是内容帖，
    # 「这波我抄底」才算；「做空做多信手拈来」这类并列先遮掉（t_act）。
    if self_said:
        rush_want += [h for h in _hits("RUSH_WANT_SELF", t_act) if h not in rush_want]
        # 「爆仓」：「我爆仓了」才算逃出；「比特币单日爆仓」「无数人爆仓」是行情新闻（2026-12-13）
        flush_did += [h for h in _hits("FLUSH_DID_SELF", t_act) if h not in flush_did]
    # 做空（2026-12-04）：「开始空Ant」「空一波」直接算逃出；「空单平了」直接算冲进。
    short_open, short_close = _hits("SHORT_OPEN", t_act), _hits("SHORT_CLOSE", t_act)
    symbols = extract_symbols(t)

    # 不计：推广／荐股帖（不论第一人称；2026-12-05「以上是昨晚的减仓提醒…设为星标」）、
    # 加密货币（crypto_ok＝加密货币组照算；美股组里没提美股代码的币帖不计）、
    # 新闻／机构（无第一人称、无提问）、教学（无第一人称动作）。
    if _any("PROMO", t):
        out["excluded"] = "promo"
        return out
    # 币帖＝提到 BTC／ETH（symbols 认名字）或币圈泛称、其他币（CRYPTO 词表）。
    coin = bool(_any("CRYPTO", t) or symbols & CRYPTO_TICKERS)
    # 加密货币组的小红书帖要真的提到币（用户 2026-12-06：「纳指大跌，继续加仓」不是币帖）。
    if need_crypto and not coin:
        out["excluded"] = "off_topic"
        return out
    if not crypto_ok and coin and not (symbols - CRYPTO_TICKERS):
        out["excluded"] = "crypto"
        return out
    if platform != "guba" and _any("NEWS", t) and not first_person and not ask:
        out["excluded"] = "news"
        return out
    if _any("EDUCATION", t) and not (first_person and (rush_did or flush_did)):
        out["excluded"] = "education"
        return out
    if _any("A_SHARE", t) and not symbols:
        out["excluded"] = "a_share"
        return out

    # 「假如1999年买入英伟达」「如果当初清仓」「如果五年前买了…现在会怎样」：假设句，没有真的做（2026-12-04／12-05）。
    if _any("HYPOTHETICAL", t) or _hypothetical_when(t):
        rush_did, flush_did = [], []
        # 反事实的「想做」也不是真的想（「如果我是美国人，卖房卖车梭哈英伟达」，2026-12-13）
        rush_want, flush_want = [], []

    # 问句里的买卖词不是本人做了（2026-12-13 准确率周检：「可以抄底了吗」「会血亏吗？」「为什么一止损价格就反弹？」）；
    # 在问由 ASK 词表认。同一帖别的分句照算（「我抄底了，还能涨吗？」）。
    rush_did, flush_did, rush_want, flush_want, short_open, short_close = (
        [h for h in hs if not _in_question(t_act, h)]
        for hs in (rush_did, flush_did, rush_want, flush_want, short_open, short_close))

    # 「买了Anthropic股票的人开香槟了吗」：动作属于别人，不是发帖人自己做的。
    if not first_person:
        rush_did = [h for h in rush_did if not _about_others(t, h)]
        flush_did = [h for h in flush_did if not _about_others(t, h)]

    rush_did += [h for h in short_close if h not in rush_did]
    flush_did += [h for h in short_open if h not in flush_did]

    if rush_did or flush_did:
        stage = "did"
        r, f = len(rush_did), len(flush_did)
        hits = rush_did + flush_did
    elif ask:
        out.update(flow="ask", stage="ask", hits=ask)
        return _flags(out, t)
    elif rush_want or flush_want:
        stage = "want"
        r, f = len(rush_want), len(flush_want)
        hits = rush_want + flush_want
    else:
        return _flags(out, t)

    flow = "rush" if r > f else "flush" if f > r else "mixed"
    # 做空仓位方向反过来（用户 2026-12-04 决定）：止损／清仓空单＝回补＝冲进；买 SQQQ／SOXS、买 put＝逃出。
    if flow in ("rush", "flush") and _any("SHORT_BET", t) and not (short_open or short_close):
        flow = "flush" if flow == "rush" else "rush"
        out["short_flipped"] = True
    out.update(flow=flow, stage=stage, hits=hits, strength=2 if stage == "did" else 1)
    return _flags(out, t)


_CLAUSE_END = re.compile(r"[，,。！!；;？?\s～~…]")


def _in_question(t: str, kw: str) -> bool:
    """kw 每次出现都在问句分句里（分句以标点或空格分开，连同结尾的标点；含 吗／嘛／？／? 的分句算问句）。
    「谁说ANT不能买？这可太能买了」：后一分句不是问句，照算。"""
    pos = _finditer(kw, t)
    if not pos:
        return False
    for p in pos:
        a = max((m.end() for m in _CLAUSE_END.finditer(t, 0, p)), default=0)
        m = _CLAUSE_END.search(t, p + len(kw))
        if not _QUESTION.search(t[a:m.end() if m else len(t)]):
            return False
    return True


def _hypothetical_when(t: str) -> bool:
    """「如果／要是…」后 6 字内（同一分句）接「年前／当时／那时…」＝假设当时做了（2026-12-05）。
    「我三年前买的英伟达」没有「如果」，照算已做。"""
    for w in FLOW_KW.get("HYPOTHETICAL_IF", []):
        for pos in _finditer(w, t):
            clause = re.split(r"[，。！？,.!?；;]", t[pos + len(w):pos + len(w) + 8])[0]
            if any(x in clause for x in FLOW_KW.get("HYPOTHETICAL_WHEN", [])):
                return True
    return False


def _about_others(t: str, hit: str) -> bool:
    """动作词后同一分句 15 字内接「的人／的朋友…」，或紧前面是「你的／他的／主力…」＝说别人。"""
    for pos in _finditer(hit, t):
        if any(t[max(0, pos - len(pre)):pos] == pre for pre in FLOW_KW.get("OTHERS_PREFIX", [])):
            return True
        end = pos + len(hit.strip())
        clause = re.split(r"[，。！？,.!?；;]", t[end:end + 15])[0]
        if any(suf in clause for suf in FLOW_KW["OTHERS_SUFFIX"]):
            return True
    return False


def _flags(out: Dict, t: str) -> Dict:
    flags = []
    if _any("LEVERAGE", t):
        flags.append("leverage")
    if _any("SHORT_BET", t):
        flags.append("short_bet")
    if _any("NEWBIE", t):
        flags.append("newbie")
    if _any("BIG_MONEY", t) or _AMOUNT.search(t):
        flags.append("big_money")
    out["flags"] = flags
    if out["flow"] in ("rush", "flush"):
        out["strength"] += ("leverage" in flags) + ("big_money" in flags)
    return out


# ------------------------------------------------------------------
# 汇总
# ------------------------------------------------------------------
LABELS = [(0.65, "冲进"), (0.55, "偏冲进"), (0.45, "拉锯"), (0.35, "偏逃出"), (0.0, "逃出")]
MIN_SAMPLE = 5


SMALL_SAMPLE = 10  # 用户 2026-12-04：不足 10 帖时原文全列，并照样给平均占比


def flow_label(rush_w: float, flush_w: float, n_posts: int) -> Dict:
    """按加权（did 2、want 1）算冲进占比。不足 MIN_SAMPLE 帖时标「样本不足」，
    但占比照算（用户 2026-12-04：样本不足也要看平均，不必死守固定数字）。"""
    total = rush_w + flush_w
    if total == 0:
        return {"label": "样本不足", "rush_share": None}
    share = rush_w / total
    if n_posts < MIN_SAMPLE:
        return {"label": "样本不足", "rush_share": round(share * 100, 1)}
    for cut, label in LABELS:
        if share >= cut:
            return {"label": label, "rush_share": round(share * 100, 1)}
    return {"label": "逃出", "rush_share": round(share * 100, 1)}


def _quote(r) -> Dict:
    return {
        "text": getattr(r, "text", "") or getattr(r, "title", ""),
        "flow": getattr(r, "flow", ""),
        "stage": getattr(r, "flow_stage", ""),
        "strength": getattr(r, "flow_strength", 0),
        "flags": getattr(r, "flow_flags", []),
        "hits": getattr(r, "flow_hits", [])[:3],
        "likes": getattr(r, "likes", 0),
        "reads": getattr(r, "reads", 0),
        "author": getattr(r, "author", ""),
        "url": getattr(r, "url", ""),
        "platform": getattr(r, "platform", ""),
        "published_at": getattr(r, "published_at", ""),
        "age_hours": getattr(r, "age_hours", None),
        "sector": getattr(r, "sector", ""),
    }


def _age_bucket(r) -> int:
    age = getattr(r, "age_hours", None)
    if age is None:
        return 3
    return 0 if age <= 48 else (1 if age <= 24 * 7 else 2)


def _rank(r):
    """先新后旧（48 小时内 → 7 天内 → 更早），同一时段内动作越强（已做、杠杆、重仓）越前，再按赞／阅。
    2026-12-04 用户：原文要「最新、最有代表性」。"""
    return (_age_bucket(r), -getattr(r, "flow_strength", 0),
            -(getattr(r, "likes", 0) or 0) - (getattr(r, "reads", 0) or 0) / 100,
            getattr(r, "age_hours", None) or 1e9)


def pick_flow_quotes(results: Iterable, flow: str, limit: int = 5) -> List[Dict]:
    """选原文：按 _rank 排；一个来源最多占 ceil(limit*0.6) 条（另一来源有帖时），
    让小红书与股吧都有代表；不够再补满。同文只取一次。"""
    cands = [r for r in results if getattr(r, "flow", "") == flow]
    return [_quote(r) for r in _pick(cands, limit, _rank)]


def unique_results(results_by_sector: Dict[str, Iterable]) -> List:
    """各板块结果合并，同一帖（post_id）只留一次——整体（flow_all）用。"""
    seen, out = set(), []
    for results in results_by_sector.values():
        for r in results:
            pid = getattr(r, "post_id", "") or id(r)
            if pid in seen:
                continue
            seen.add(pid)
            out.append(r)
    return out


def aggregate_flow(results: Iterable, quotes: int = 5, emo_quotes: Optional[int] = None) -> Dict:
    """一组帖的冲进／逃出汇总（只计真实、非垃圾帖）。"""
    rs = [r for r in results if getattr(r, "level", "") != "垃圾帖"]
    counts = {k: 0 for k in ("rush", "flush", "ask", "mixed", "none")}
    did = {"rush": 0, "flush": 0}
    excluded: Dict[str, int] = {}
    flags = {"leverage": 0, "short_bet": 0, "newbie": 0, "big_money": 0}
    by_source: Dict[str, Dict[str, int]] = {}
    last48 = {"rush": 0, "flush": 0}
    rush_w = flush_w = 0.0
    for r in rs:
        ex = getattr(r, "flow_excluded", "")
        if ex:
            excluded[ex] = excluded.get(ex, 0) + 1
            continue
        fl = getattr(r, "flow", "none")
        counts[fl] = counts.get(fl, 0) + 1
        src = getattr(r, "source_mark", "") or getattr(r, "platform", "")
        by_source.setdefault(src, {"rush": 0, "flush": 0, "ask": 0, "posts": 0})
        by_source[src]["posts"] += 1
        if fl in ("rush", "flush", "ask"):
            by_source[src][fl] += 1
        if fl in ("rush", "flush"):
            w = 2 if getattr(r, "flow_stage", "") == "did" else 1
            if fl == "rush":
                rush_w += w
            else:
                flush_w += w
            if getattr(r, "flow_stage", "") == "did":
                did[fl] += 1
            age = getattr(r, "age_hours", None)
            if age is not None and age <= 48:
                last48[fl] += 1
            for f in getattr(r, "flow_flags", []) or []:
                if f in flags:
                    flags[f] += 1
    acted = counts["rush"] + counts["flush"]
    # 不足 SMALL_SAMPLE 帖：原文全列（每边最多 SMALL_SAMPLE 条）
    q_n = max(quotes, SMALL_SAMPLE) if acted < SMALL_SAMPLE else quotes
    out = {
        "basis": "real_only",
        "posts": len(rs),
        "counted": len(rs) - sum(excluded.values()),
        "counts": counts,
        "did": did,
        "excluded": excluded,
        "flags": flags,
        "last48h": last48,
        "by_source": by_source,
        "weights": {"rush": rush_w, "flush": flush_w},
        "small": acted < SMALL_SAMPLE,
        "rush_quotes": pick_flow_quotes(rs, "rush", q_n),
        "flush_quotes": pick_flow_quotes(rs, "flush", q_n),
        "ask_quotes": pick_flow_quotes(rs, "ask", 3),
        "emotion": aggregate_emotion(rs, quotes=emo_quotes if emo_quotes is not None else max(2, quotes // 2)),
        "stance": aggregate_stance(rs, quotes=emo_quotes if emo_quotes is not None else max(2, quotes // 2)),
    }
    out.update(flow_label(rush_w, flush_w, acted))
    return out


# ------------------------------------------------------------------
# 情绪（2026-12-04 用户：要看「散户态度＋情绪」）
# 每帖情绪分来自 rule_analyzer.emotion_score（贪婪词／恐慌词，analyzer/keywords.json）。
# 只计真实、个人帖（新闻／教程／加密／只谈 A 股的不计）；只作显示。
# ------------------------------------------------------------------
EMO_LABELS = [(0.65, "贪婪"), (0.55, "偏贪婪"), (0.45, "分歧"), (0.35, "偏恐慌"), (0.0, "恐慌")]


def emotion_label(greed: int, fear: int) -> Dict:
    """贪婪帖占（贪婪＋恐慌）帖的比例；有情绪的帖不足 MIN_SAMPLE 时不下结论。门槛同冲进／逃出（规则，未经回测）。"""
    n = greed + fear
    if n == 0:
        return {"label": "样本不足", "greed_share": None}
    share = greed / n
    if n < MIN_SAMPLE:
        return {"label": "样本不足", "greed_share": round(share * 100, 1)}
    for cut, label in EMO_LABELS:
        if share >= cut:
            return {"label": label, "greed_share": round(share * 100, 1)}
    return {"label": "恐慌", "greed_share": round(share * 100, 1)}


def _emo_rank(r):
    """先新后旧；同一时段内，本人真做了（已做）或用第一人称写的帖优先（「抄底的思考」这类标题靠后），
    再按情绪强度、赞／阅。"""
    own = getattr(r, "flow_stage", "") == "did" or bool(_any("FIRST_PERSON", getattr(r, "text", "") or getattr(r, "title", "")))
    return (_age_bucket(r), 0 if own else 1, -abs(getattr(r, "emotion", 0) or 0),
            -(getattr(r, "likes", 0) or 0) - (getattr(r, "reads", 0) or 0) / 100,
            getattr(r, "age_hours", None) or 1e9)


def _pick(cands: List, limit: int, rank) -> List:
    """按 rank 排、同文只取一次；一个来源最多占 ceil(limit*0.6) 条（另一来源有帖时），不够再补满。"""
    cands = sorted(cands, key=rank)
    uniq, seen = [], set()
    for r in cands:
        key = (getattr(r, "text", "") or getattr(r, "title", "")).strip()
        if key and key not in seen:
            seen.add(key)
            uniq.append(r)
    cap = max(1, -(-limit * 3 // 5))
    picked, per_src = [], {}
    for r in uniq:
        src = getattr(r, "platform", "")
        if per_src.get(src, 0) >= cap:
            continue
        picked.append(r)
        per_src[src] = per_src.get(src, 0) + 1
        if len(picked) >= limit:
            break
    for r in uniq:
        if len(picked) >= limit:
            break
        if r not in picked:
            picked.append(r)
    picked.sort(key=rank)
    return picked


def _emo_quote(r) -> Dict:
    q = _quote(r)
    q["emotion"] = getattr(r, "emotion", 0)
    q["emo_hits"] = (getattr(r, "greed_hits", []) if q["emotion"] > 0 else getattr(r, "fear_hits", []))[:3]
    return q


def _personal(r) -> bool:
    """个人帖：有冲进／逃出／在问动作，或用第一人称写，或是股吧短帖、小红书评论。
    「英伟达暴跌反转为什么是…」这类分析帖里的暴跌／暴涨是在描述行情，不是发帖人的情绪，故不计。"""
    if getattr(r, "flow", "none") in ("rush", "flush", "ask", "mixed"):
        return True
    t = getattr(r, "text", "") or getattr(r, "title", "")
    # 股吧的短帖（≤30 字）就是发帖人自己的话：「完蛋了」「还能不能让人活啊」（2026-12-13 准确率周检漏判）；
    # 小红书评论也是评论人自己的话（2026-12-13 加评论区）
    if getattr(r, "platform", "") == "xhs_comment" or (getattr(r, "platform", "") == "guba" and len(t) <= GUBA_SHORT):
        return True
    return bool(_any("FIRST_PERSON", t))


def aggregate_emotion(results: Iterable, quotes: int = 3) -> Dict:
    """一组帖的情绪汇总（只计个人帖，见 _personal）：贪婪／恐慌／平静帖数、判断、最常见情绪词、两端原文。"""
    rs = [r for r in results if getattr(r, "level", "") != "垃圾帖" and not getattr(r, "flow_excluded", "")
          and _personal(r)]
    greed = [r for r in rs if (getattr(r, "emotion", 0) or 0) > 0]
    fear = [r for r in rs if (getattr(r, "emotion", 0) or 0) < 0]
    gw: Dict[str, int] = {}
    fw: Dict[str, int] = {}
    for r in greed:
        for w in getattr(r, "greed_hits", []) or []:
            gw[w] = gw.get(w, 0) + 1
    for r in fear:
        for w in getattr(r, "fear_hits", []) or []:
            fw[w] = fw.get(w, 0) + 1
    top = lambda d: [[w, n] for w, n in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))[:5]]
    last48 = {"greed": sum(1 for r in greed if (getattr(r, "age_hours", None) or 1e9) <= 48),
              "fear": sum(1 for r in fear if (getattr(r, "age_hours", None) or 1e9) <= 48)}
    if len(greed) + len(fear) < SMALL_SAMPLE:
        quotes = max(quotes, SMALL_SAMPLE)
    out = {
        "posts": len(rs),
        "small": len(greed) + len(fear) < SMALL_SAMPLE,
        "greed": len(greed),
        "fear": len(fear),
        "calm": len(rs) - len(greed) - len(fear),
        "last48h": last48,
        "greed_words": top(gw),
        "fear_words": top(fw),
        "greed_quotes": [_emo_quote(r) for r in _pick(greed, quotes, _emo_rank)],
        "fear_quotes": [_emo_quote(r) for r in _pick(fear, quotes, _emo_rank)],
    }
    out.update(emotion_label(len(greed), len(fear)))
    return out


# ------------------------------------------------------------------
# 看多／看空（2026-12-04 用户批准）：帖子的看法（「今晚继续新高」「泡沫」），不是买卖动作；
# 与冲进／逃出分开计。词表 STANCE_BULL／STANCE_BEAR（flow_keywords.json）。
# 新闻／加密／教程／只谈 A 股的帖不计；问句（吗／？）不计；长词先配，配过的字遮掉
# （「不看好」只算看空）；命中词前 3 字有否定（「不会涨」）不算。规则，未经回测。
# ------------------------------------------------------------------
STANCE_LABELS = [(0.65, "看多"), (0.55, "偏看多"), (0.45, "分歧"), (0.35, "偏看空"), (0.0, "看空")]
_QUESTION = re.compile(r"[吗嘛？?]")


def classify_stance(text: str, excluded: str = "") -> Dict:
    t = " ".join((text or "").split())
    out = {"stance": "", "hits": []}
    if not t or excluded or _QUESTION.search(t):
        return out
    words = sorted([(w, "bull") for w in FLOW_KW.get("STANCE_BULL", [])]
                   + [(w, "bear") for w in FLOW_KW.get("STANCE_BEAR", [])], key=lambda x: -len(x[0]))
    bull, bear, masked = [], [], t
    for w in FLOW_KW.get("STANCE_SKIP", []):  # 「全网看空机器人，我凭什么敢低吸」：说的是别人的看法
        masked = masked.replace(w, "＿" * len(w))
    for w, side in words:
        pos = _finditer(w, masked)
        if not pos:
            continue
        if not all(_negated(masked, p) for p in pos):
            (bull if side == "bull" else bear).append(w)
        for p in pos:
            masked = masked[:p] + "＿" * len(w) + masked[p + len(w):]
    if len(bull) > len(bear):
        out["stance"] = "bull"
    elif len(bear) > len(bull):
        out["stance"] = "bear"
    elif bull:
        out["stance"] = "mixed"
    out["hits"] = bull + bear
    return out


def stance_label(bull: int, bear: int) -> Dict:
    n = bull + bear
    if n == 0:
        return {"label": "样本不足", "bull_share": None}
    share = bull / n
    if n < MIN_SAMPLE:
        return {"label": "样本不足", "bull_share": round(share * 100, 1)}
    for cut, label in STANCE_LABELS:
        if share >= cut:
            return {"label": label, "bull_share": round(share * 100, 1)}
    return {"label": "看空", "bull_share": round(share * 100, 1)}


def _stance_quote(r) -> Dict:
    q = _quote(r)
    q["stance_hits"] = (getattr(r, "stance_hits", []) or [])[:3]
    return q


def aggregate_stance(results: Iterable, quotes: int = 3) -> Dict:
    rs = [r for r in results if getattr(r, "level", "") != "垃圾帖" and not getattr(r, "flow_excluded", "")]
    bull = [r for r in rs if getattr(r, "stance", "") == "bull"]
    bear = [r for r in rs if getattr(r, "stance", "") == "bear"]
    n = len(bull) + len(bear)
    if n < SMALL_SAMPLE:
        quotes = max(quotes, SMALL_SAMPLE)
    bw: Dict[str, int] = {}
    for r in bull + bear:
        for w in getattr(r, "stance_hits", []) or []:
            bw[w] = bw.get(w, 0) + 1
    rank = lambda r: (_age_bucket(r), -(getattr(r, "likes", 0) or 0) - (getattr(r, "reads", 0) or 0) / 100,
                      getattr(r, "age_hours", None) or 1e9)
    out = {
        "posts": len(rs),
        "bull": len(bull),
        "bear": len(bear),
        "small": n < SMALL_SAMPLE,
        "last48h": {"bull": sum(1 for r in bull if (getattr(r, "age_hours", None) or 1e9) <= 48),
                    "bear": sum(1 for r in bear if (getattr(r, "age_hours", None) or 1e9) <= 48)},
        "words": [[w, k] for w, k in sorted(bw.items(), key=lambda kv: (-kv[1], kv[0]))[:6]],
        "bull_quotes": [_stance_quote(r) for r in _pick(bull, quotes, rank)],
        "bear_quotes": [_stance_quote(r) for r in _pick(bear, quotes, rank)],
    }
    out.update(stance_label(len(bull), len(bear)))
    return out


def _board_symbol(r) -> Optional[str]:
    kw = getattr(r, "keyword", "") or ""
    if getattr(r, "platform", "") == "guba" and kw.startswith("us"):
        return canonical(kw[2:])
    if getattr(r, "platform", "") == "tiger" and kw:  # 老虎社区：抓自哪个代码的讨论页
        return canonical(kw)
    return None


def post_symbols(r) -> set:
    """帖提到的代码，加上股吧／老虎帖所在的吧或页的代码（币的 ETF 已算到币上）。"""
    syms = set(extract_symbols(getattr(r, "text", "") or getattr(r, "title", "")))
    b = _board_symbol(r)
    if b:
        syms.add(b)
    return syms


def ticker_flow(results_by_sector: Dict[str, Iterable], min_posts: int = 3, limit: int = 12,
                named: Iterable[str] = ()) -> List[Dict]:
    """个股冲进／逃出：帖中提到的代码（股吧帖另计所在吧的代码），一帖只计一次。
    named（各组点名的代码，如 NVDA／AMD／ANT）有 1 帖就列（用户 2026-12-04：点名个股看大家平均怎么说，
    不必死守固定帖数）；其他代码仍要 min_posts 帖，免得一两帖的冷门代码占位。"""
    named = {s.upper() for s in named}
    seen = set()
    per: Dict[str, List] = {}
    for results in results_by_sector.values():
        for r in results:
            pid = getattr(r, "post_id", "")
            if pid in seen or getattr(r, "flow_excluded", ""):
                continue
            seen.add(pid)
            for s in post_symbols(r):
                per.setdefault(s, []).append(r)
    out = []
    for sym, rs in per.items():
        if len(rs) < (1 if sym.upper() in named else min_posts):
            continue
        agg = aggregate_flow(rs, quotes=3)
        out.append({
            "symbol": sym,
            "posts": len(rs),
            "rush": agg["counts"]["rush"],
            "flush": agg["counts"]["flush"],
            "ask": agg["counts"]["ask"],
            "label": agg["label"],
            "rush_share": agg["rush_share"],
            "rush_quotes": agg["rush_quotes"],
            "flush_quotes": agg["flush_quotes"],
            "small": agg["small"],
            "named": sym.upper() in named,
            "emotion": {k: agg["emotion"][k] for k in ("label", "greed", "fear", "greed_share")},
            "stance": {k: agg["stance"][k] for k in ("label", "bull", "bear", "bull_share")},
        })
    out.sort(key=lambda d: (not d["named"], -(d["rush"] + d["flush"]), -d["posts"], d["symbol"]))
    return out[:max(limit, sum(1 for d in out if d["named"]))]


def keyword_yield(results_by_sector: Dict[str, Iterable]) -> List[Dict]:
    """每个搜索词／股吧的命中率：搜回的帖中有多少是个人冲进／逃出／犹豫帖。
    stance＝另有看多／看空、但没有买卖动作的帖；stance_yield_pct 把它们也算进去（2026-12-04）。"""
    per: Dict[tuple, Dict] = {}
    for sector, results in results_by_sector.items():
        for r in results:
            src = getattr(r, "source_mark", "") or getattr(r, "platform", "")
            # 同帖被几个词搜到时每个词都算（2026-12-04：原本只算第一个词，后面的词被低估）
            for kw in (getattr(r, "found_keywords", None) or [getattr(r, "keyword", "") or ""]):
                d = per.setdefault((src, sector, kw), {"source": src, "sector": sector, "keyword": kw,
                                                       "posts": 0, "rush": 0, "flush": 0, "ask": 0, "stance": 0, "excluded": 0})
                d["posts"] += 1
                if getattr(r, "flow_excluded", ""):
                    d["excluded"] += 1
                elif getattr(r, "flow", "") in ("rush", "flush", "ask"):
                    d[getattr(r, "flow")] += 1
                elif getattr(r, "stance", "") in ("bull", "bear", "mixed"):
                    d["stance"] += 1
    out = []
    for d in per.values():
        personal = d["rush"] + d["flush"] + d["ask"]
        d["yield_pct"] = round(personal * 100 / d["posts"], 1) if d["posts"] else 0.0
        d["stance_yield_pct"] = round((personal + d["stance"]) * 100 / d["posts"], 1) if d["posts"] else 0.0
        out.append(d)
    out.sort(key=lambda d: (d["source"], d["sector"], -d["yield_pct"]))
    return out


def _comment_quote(r) -> Dict:
    return {"text": getattr(r, "text", "") or getattr(r, "title", ""), "likes": getattr(r, "likes", 0),
            "emotion": getattr(r, "emotion", 0), "url": getattr(r, "url", ""), "platform": "xhs_comment",
            "parent": getattr(r, "parent", ""),
            "hits": (getattr(r, "greed_hits", []) or []) + (getattr(r, "fear_hits", []) or [])}


def aggregate_comments(results: Iterable, quotes: int = 3) -> Dict:
    """小红书评论区（2026-12-13）：评论单独一份——态度／情绪／看法照同一套规则算帖数与判断，
    再列情绪最强的评论（贪婪端、恐慌端各 quotes 条：情绪分绝对值大的先，同分按赞数；同样的话只列一次）。不并进帖子的三项。"""
    rs = [r for r in results if getattr(r, "level", "") != "垃圾帖" and not getattr(r, "flow_excluded", "")]
    f = aggregate_flow(rs, quotes=0, emo_quotes=0)
    greed = sorted([r for r in rs if (getattr(r, "emotion", 0) or 0) > 0], key=lambda r: (-r.emotion, -(r.likes or 0)))
    fear = sorted([r for r in rs if (getattr(r, "emotion", 0) or 0) < 0], key=lambda r: (r.emotion, -(r.likes or 0)))
    return {"comments": len(rs), "notes": len({getattr(r, "parent_id", "") for r in rs}),
            "label": f["label"], "counts": f["counts"],
            "emotion": {k: f["emotion"][k] for k in ("label", "greed", "fear", "greed_share")},
            "stance": {k: f["stance"][k] for k in ("label", "bull", "bear", "bull_share")},
            "greed_quotes": [_comment_quote(r) for r in _distinct(greed, quotes)],
            "fear_quotes": [_comment_quote(r) for r in _distinct(fear, quotes)]}


def _distinct(rs: List, n: int) -> List:
    """前 n 条话不重复的评论（「跌跌跌」在几篇帖下都有时只列一次）。"""
    out, seen = [], set()
    for r in rs:
        key = " ".join((r.text or r.title or "").split())
        if key not in seen:
            seen.add(key)
            out.append(r)
        if len(out) == n:
            break
    return out


# 词表周检全表（method/automation/keyword_review.py）：每类列哪些词表、怎么叫。
WORD_LISTS = {
    "态度": [("RUSH_DID", "已冲进"), ("RUSH_WANT", "想冲进"), ("RUSH_WANT_SELF", "想冲进（本人说才算）"),
             ("FLUSH_DID", "已逃出"), ("FLUSH_DID_SELF", "已逃出（本人说才算）"),
             ("FLUSH_WANT", "想逃出／正在承受"), ("ASK", "犹豫（问）"),
             ("SHORT_OPEN", "开空（算逃出）"), ("SHORT_CLOSE", "平空（算冲进）")],
    "看法": [("STANCE_BULL", "看多"), ("STANCE_BEAR", "看空")],
    "情绪": [("EMOTION_GREED", "贪婪"), ("EMOTION_FEAR", "恐慌")],
}


def word_hits(results_by_sector: Dict[str, Iterable]) -> Dict[str, Dict[str, int]]:
    """每个词命中几帖（同帖只算一次；垃圾帖、不计的帖不算）：态度＝冲进／逃出／犹豫词，看法＝看多／看空词，
    情绪＝贪婪／恐慌词（只算个人帖，同情绪汇总）。每日 logging 记最常见的词，每周周检列全表（含 0 次的词）。"""
    out = {"态度": Counter(), "看法": Counter(), "情绪": Counter()}
    for r in unique_results(results_by_sector):
        if getattr(r, "level", "") == "垃圾帖" or getattr(r, "flow_excluded", ""):
            continue
        out["态度"].update(set(getattr(r, "flow_hits", []) or []))
        out["看法"].update(set(getattr(r, "stance_hits", []) or []))
        if _personal(r):
            out["情绪"].update(set((getattr(r, "greed_hits", []) or []) + (getattr(r, "fear_hits", []) or [])))
    return {k: dict(v.most_common()) for k, v in out.items()}


RULE_FILES = ("flow_keywords.json", "keywords.json", "flow.py", "rule_analyzer.py", "symbols.py")


def rules_version() -> str:
    """词表与分类代码的指纹（sha1 前 8 位）。回测每行记下，改词前后的信号可以分开看。"""
    h = hashlib.sha1()
    for name in RULE_FILES:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), "rb") as f:
            h.update(f.read())
    return h.hexdigest()[:8]


def overlap(posts_by_sector: Dict[str, List[Dict]]) -> Dict:
    """同一帖出现在多个板块（用户 2026-12-04：两边都算，并清楚标明）。"""
    where: Dict[str, List[str]] = {}
    for sector, posts in posts_by_sector.items():
        for p in posts:
            pid = p.get("id")
            if pid:
                where.setdefault(pid, [])
                if sector not in where[pid]:
                    where[pid].append(sector)
    multi = {pid: s for pid, s in where.items() if len(s) > 1}
    pairs: Dict[str, int] = {}
    for s in multi.values():
        key = "+".join(sorted(s))
        pairs[key] = pairs.get(key, 0) + 1
    by_sector = {k: sum(1 for s in multi.values() if k in s) for k in posts_by_sector}
    return {"posts": len(multi), "pairs": pairs, "by_sector": by_sector,
            "rule": "同一帖出现在多个板块时，每个板块都计入（用户 2026-12-04 决定）"}
