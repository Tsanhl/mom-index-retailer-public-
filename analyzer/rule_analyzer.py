"""
散户态度规则分析（每帖）：垃圾帖过滤、情绪（贪婪／恐慌）、态度（冲进／逃出，见 analyzer/flow.py）、
看法（看多／看空）、帖子资料（原文、赞数、发布时间、搜索词）。

全部是规则与词表，不调用任何模型 API。
情绪词：analyzer/keywords.json（EMOTION_GREED／EMOTION_FEAR／ENTRY_KEYWORDS／SINGLE_CHAR_EXCLUSIONS）；
缺档时明确抛 FileNotFoundError，不静默用空词表。
"""
from typing import Dict, List, Optional
from dataclasses import dataclass, field
import json

import os as _os
import sys as _sys

_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))


_KEYWORDS_PATH = _os.path.join(_os.path.dirname(__file__), "keywords.json")
try:
    with open(_KEYWORDS_PATH, encoding="utf-8") as _f:
        _KEYWORDS = json.load(_f)
except FileNotFoundError:
    raise FileNotFoundError(
        f"关键词档案缺失：{_KEYWORDS_PATH}。"
        "analyzer/keywords.json 须与 rule_analyzer.py 同目录存放。"
    ) from None

# 单字中文关键词的排除复合词：「冲」不计 冲突／对冲／冲高 等，「追」不计 追问／追踪 等，
# 「割」不计 收割／交割 等，「亏」不计 幸亏／多亏 等。
SINGLE_CHAR_EXCLUSIONS = _KEYWORDS.get("SINGLE_CHAR_EXCLUSIONS", {})
# 2026-12-03 情绪分与进场意欲（见 keywords.json 的 _EMOTION_NOTE）。
EMOTION_GREED = _KEYWORDS.get("EMOTION_GREED", [])
EMOTION_FEAR = _KEYWORDS.get("EMOTION_FEAR", [])
ENTRY_KEYWORDS = _KEYWORDS.get("ENTRY_KEYWORDS", [])
# 2026-12-05：情绪词在这些句式里不是情绪（「直接干爆龙头就完了」＝这样就行），先遮掉再配。
import re as _re
EMOTION_SKIP_PATTERNS = [_re.compile(x) for x in _KEYWORDS.get("EMOTION_SKIP_PATTERNS", [])]


# ============================================================
# 关键词匹配（所有关键词组与情绪词一致）
# ============================================================
# 为什么：英文短词直接子串匹配会误中（"PE" 中 OpenAI／people，"all in" 中 small investors）。
# - 含英文字母的纯 ASCII 词：不分大小写；前面不可紧贴英文字母；
#   词内空格可配空格或连字号（all-in）；结尾：缩写（全大写，如 PE、ETF）
#   后面不可紧贴英文字母（容许复数 s）；末词 <= 3 字母（in、i、buy、lfg）
#   后面不可紧贴英文字母；其余容许词尾变化（newbies、regretting、panicked）。
#   中文字与数字不算英文字母，故「看PE估值」「通信ETF」照常命中。
# - 其他词（中文）：子串匹配；单字词先剔除排除复合词再匹配。
import re as _re

from analyzer.flow import _finditer, _negated, age_hours, classify_flow, classify_stance  # noqa: E402
from config import CRYPTO_SECTORS, NEED_COIN_SOURCES  # noqa: E402

_ASCII_LETTER = _re.compile(r"[A-Za-z]")
_PATTERN_CACHE: Dict[str, object] = {}


def _kw_pattern(kw: str):
    if kw in _PATTERN_CACHE:
        return _PATTERN_CACHE[kw]
    pattern = None
    if kw.isascii() and _ASCII_LETTER.search(kw):
        tokens = kw.split()
        body = r"[\s\-]+".join(_re.escape(t) for t in tokens)
        last = tokens[-1]
        if last.isupper() and len(last) >= 2:
            tail = r"s?(?![A-Za-z])"
        elif len(last) <= 3:
            tail = r"(?![A-Za-z])"
        else:
            tail = ""
        pattern = _re.compile(r"(?<![A-Za-z])" + body + tail, _re.IGNORECASE)
    _PATTERN_CACHE[kw] = pattern
    return pattern


def _kw_in(kw: str, text: str) -> bool:
    """关键词是否命中文本（规则见上）。"""
    if not kw or not text:
        return False
    pattern = _kw_pattern(kw)
    if pattern is not None:
        return pattern.search(text) is not None
    # 排除复合词：单字词（冲／追／割／亏）与 2026-12-04 起的多字词（「完了」不含「开完了」）。
    if kw in SINGLE_CHAR_EXCLUSIONS:
        for compound in SINGLE_CHAR_EXCLUSIONS[kw]:
            text = text.replace(compound, " ")
    return kw.lower() in text.lower()


# ============================================================
# 分析引擎
# ============================================================

@dataclass
class AnalysisResult:
    """单条帖子的完整分析结果"""
    post_id: str
    title: str
    platform: str
    sector: str

    level: str = ""              # "垃圾帖"（签到、领金条、广告）＝不计；其余为空


    # 2026-12-03 用户目标：情绪与进场意欲（原声展示用）
    emotion: int = 0             # -100(恐慌) ~ +100(贪婪)，见 emotion_score()
    entry_intent: bool = False   # 帖子表达想进场／刚进场，且情绪不为负
    greed_hits: List[str] = field(default_factory=list)
    fear_hits: List[str] = field(default_factory=list)
    entry_hits: List[str] = field(default_factory=list)
    text: str = ""               # 原声（最多 200 字）
    likes: int = 0
    author: str = ""
    url: str = ""
    # 冲进／逃出（2026-12-04，见 analyzer/flow.py）
    reads: int = 0
    keyword: str = ""
    # 同一帖被几个小红书词搜到时的全部词（2026-12-04：命中率按每个词算，不只算第一个词）
    found_keywords: List[str] = field(default_factory=list)
    source_mark: str = ""
    published_at: str = ""
    age_hours: Optional[float] = None
    # 小红书评论（2026-12-13）：原帖标题与 id
    parent: str = ""
    parent_id: str = ""
    flow: str = "none"            # rush / flush / ask / mixed / none
    flow_stage: str = ""          # did / want / ask
    flow_strength: int = 0
    flow_hits: List[str] = field(default_factory=list)
    flow_flags: List[str] = field(default_factory=list)
    flow_excluded: str = ""       # news / crypto / education（不计）
    stance: str = ""              # bull / bear / mixed / ""（看多／看空，2026-12-04）
    stance_hits: List[str] = field(default_factory=list)



def analyze_post(post: Dict, sector: str) -> AnalysisResult:
    """分析单条帖子，返回详细判定"""
    title = post.get("title", "")
    content = post.get("content", "")
    full_text = f"{title} {content}" if content else title
    
    # 0. 垃圾过滤
    SPAM_PATTERNS = [
        "我是冲着金条来的",
        "金条来的，你呢",
        "领金条",
        "签到",
        "打卡",
        "广告",
    ]
    # 「定投打卡」是定投的人在记账，不是签到灌水（2026-12-13 准确率周检：一周的定投打卡帖都被当垃圾帖）
    _spam_text = full_text.replace("定投打卡", "")
    for spam in SPAM_PATTERNS:
        if spam in _spam_text:
            result = AnalysisResult(
                post_id=post.get("id", ""),
                title=title[:80],
                platform=post.get("platform", "unknown"),
                sector=sector,
                **_post_meta(post, full_text),
                level="垃圾帖",
            )
            return result
    
    result = AnalysisResult(
        post_id=post.get("id", ""),
        title=title[:80],
        platform=post.get("platform", "unknown"),
        sector=sector,
        **_post_meta(post, full_text),
    )

    # 0b. 情绪分与进场意欲（2026-12-03）
    result.emotion, result.greed_hits, result.fear_hits = emotion_score(full_text)
    # 冲进／逃出：「想进场」跟随冲进分类——有否定（还好没抄底）、新闻／教学帖、美股组里的纯币帖不算。
    result.entry_hits = [w for w in ENTRY_KEYWORDS if _kw_in(w, full_text)]
    # 加密货币组：币帖照算；小红书帖、MSTR 这类代理股的吧／页还要真的提到币（IBIT 吧、币页本来就是该币的帖）。
    _crypto = sector in CRYPTO_SECTORS
    _flow = classify_flow(full_text, platform=post.get("platform", ""), crypto_ok=_crypto,
                          need_crypto=_crypto and (post.get("platform") == "xiaohongshu"
                                                   or post.get("keyword") in NEED_COIN_SOURCES))
    result.flow = _flow["flow"]
    result.flow_stage = _flow["stage"]
    result.flow_strength = _flow["strength"]
    result.flow_hits = _flow["hits"]
    result.flow_flags = _flow["flags"]
    result.flow_excluded = _flow["excluded"]
    _st = classify_stance(full_text, excluded=_flow["excluded"])
    result.stance, result.stance_hits = _st["stance"], _st["hits"]
    result.entry_intent = result.flow == "rush" and result.emotion >= 0  # 追进后裂开的人不算想进场

    return result


def _int(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _post_meta(post: Dict, full_text: str) -> Dict:
    return {
        "text": " ".join(full_text.split())[:200],
        "likes": _int(post.get("likes")),
        "reads": _int(post.get("reads")),
        "author": post.get("author") or "",
        "url": post.get("url") or "",
        "keyword": post.get("keyword") or "",
        "parent": post.get("parent") or "",
        "parent_id": post.get("parent_id") or "",
        "found_keywords": list(post.get("found_keywords") or []),
        "source_mark": post.get("source_mark") or "",
        "published_at": post.get("published_at") or "",
        "age_hours": age_hours(post.get("published_at") or "", post.get("collected_at") or "",
                               china_time=post.get("platform") == "guba"),
    }


def _all_negated(word: str, text: str) -> bool:
    """2026-12-04：「还好没抄底」「我没追」——情绪词每次出现前 3 字内都有否定词，就不算。
    只影响情绪与「想进场」。"""
    pos = _finditer(word, text)
    return bool(pos) and all(_negated(text, p) for p in pos)


def emotion_score(text: str):
    """每帖情绪分 -100(恐慌) ~ +100(贪婪)，2026-12-03 新增。

    方向 = (贪婪词数 - 恐慌词数) / 总命中数；强度按命中数：1 个 60，2 个 80，3 个或以上 100。
    理由（规则，未经回测）：只命中一个情绪词的帖子语气未必强烈，故不给满分；
    多个情绪词叠加才算极端。无命中为 0（中性）。"""
    for pat in EMOTION_SKIP_PATTERNS:
        text = pat.sub(lambda m: "＿" * len(m.group(0)), text or "")
    greed = [w for w in EMOTION_GREED if _kw_in(w, text) and not _all_negated(w, text)]
    fear = [w for w in EMOTION_FEAR if _kw_in(w, text) and not _all_negated(w, text)]
    n = len(greed) + len(fear)
    if n == 0:
        return 0, greed, fear
    strength = {1: 60, 2: 80}.get(n, 100)
    return int(round(strength * (len(greed) - len(fear)) / n)), greed, fear


# ============================================================
# 批量分析
# ============================================================

def analyze_sector(posts: List[Dict], sector: str) -> List[AnalysisResult]:
    """分析一个板块的所有帖子"""
    return [analyze_post(post, sector) for post in posts]


def analyze_all(sector_data: Dict[str, List[Dict]]) -> Dict[str, List[AnalysisResult]]:
    """分析所有板块"""
    all_results = {}
    for sector, posts in sector_data.items():
        print(f"  分析 {sector}: {len(posts)} 条帖子...")
        all_results[sector] = analyze_sector(posts, sector)
    return all_results
