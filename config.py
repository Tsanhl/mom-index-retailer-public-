"""
Retail Investor Motive（散户动向）— 集中设定档

为什么用 config.py 而不用 config.yaml：
- 无额外依赖：requirements 只有 requests，PyYAML 未安装，
  加 YAML 会为一个静态看板加一个解析器与一种格式。
- 前端是静态 HTML，读不到 YAML；设定到达前端的唯一可靠路径是
  pipeline 生成的 dashboard_data.json（见 analyzer/report.py 的
  "sectors" 栏位），由 Python 序列化，YAML 并无优势。
- 环境变数覆盖已是 Python 逻辑（门槛、页数、开关），放进 config.py
  可一次读取、一次覆盖，各模组只读 config。

使用规则：
- 板块、名称、颜色、预期来源、股吧代码、搜寻关键词、时间窗口、
  采集上限，全部只写在这里。
- 新增一个板块：只改 SECTORS 一处（加一项，填名称、颜色、预期来源、
  股吧美股吧代码、小红书搜寻词）。程式内的 SECTOR_NAMES、
  EXPECTED_SOURCES、SECTORS、SEARCH_KEYWORDS 均为此档的别名／衍生，
  不可再各自写死一份。
- 分析词表刻意不放进来：情绪词在 analyzer/keywords.json，态度／看法词在
  analyzer/flow_keywords.json。
"""

import os
from typing import Dict, List


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


# ------------------------------------------------------------------
# 板块：唯一来源，顺序即看板与程序的展示顺序。
#   美股大盘＝纳斯达克／SPY／QQQ；美股半导体＝SOXX／SMH／AMD／NVDA；Anthropic 单独一组（用户 2026-12-03）。
#   加密货币＝BTC、ETH 两个子项（用户 2026-12-06）；asset="crypto" 的组里，加密货币帖照算（其他组不计）。
# symbols：该组点名的代码（看板「个股」有 1 帖就列）；guba_boards：东财股吧代码（us＋代码）；
# tiger_symbols：老虎社区代码（缺省＝symbols 去掉指数）；expected_sources：缺了要报缺来源的来源；
# subsections：组下再分的子项（帖里提到该代码、或来自该代码的吧／页才算进子项）。
# ------------------------------------------------------------------
SECTORS: Dict[str, Dict] = {
    "nasdaq": {
        "name": "美股大盘",
        "symbols": ["SPY", "QQQ", "^NDX"],
        "color": "#06b6d4",
        "expected_sources": ["XHS", "GUBA"],
        # 2026-12-13 用户：原有的保留、再加——usTQQQ（7 天 8 帖个人帖）；老虎加 TQQQ（7 天 5 帖）。
        "guba_boards": ["usQQQ", "usSPY", "usTQQQ"],
        "tiger_symbols": ["SPY", "QQQ", "TQQQ"],
    },
    "us_semis": {
        "name": "美股半导体",
        "symbols": ["SOXX", "SMH", "AMD", "NVDA"],
        "color": "#34d399",
        "expected_sources": ["XHS", "GUBA"],
        # 2026-12-13 用户：原有的保留、再加——usSOXL（第一页 7 天 78 帖个人帖，最活跃）；老虎加 SOXL（7 天 13 帖）。
        "guba_boards": ["usNVDA", "usAMD", "usSOXX", "usSMH", "usSOXL"],
        "tiger_symbols": ["SOXX", "SMH", "AMD", "NVDA", "SOXL"],
    },
    "ant": {
        "name": "Anthropic",
        "symbols": ["ANT"],
        "color": "#f472b6",
        "expected_sources": ["XHS", "GUBA"],
        "guba_boards": ["usANT"],
    },
    "crypto": {
        "name": "加密货币",
        "symbols": ["BTC", "ETH"],
        "asset": "crypto",
        # 子项：看板与摘要在加密货币组下各列 BTC、ETH（自己的占比与原文）；组的整体计算照旧用全组的帖。
        "subsections": ["BTC", "ETH"],
        "color": "#f59e0b",
        "expected_sources": ["XHS", "GUBA"],
        # 东财没有币本身的吧：比特币现货 ETF（IBIT）吧最活跃（7 天约 60 帖，帖算 BTC）；期货 ETF（BITO）7 天 5 帖、
        # 以太坊 ETF 吧（ETHA、ETH）7 天几乎没帖，都不抓（2026-12-06 实测）。
        # 2026-12-13 用户：再加 usMSTR（微策略，比特币代理股；7 天 12 帖个人帖）。帖要提到币才进 BTC／ETH 子项。
        "guba_boards": ["usIBIT", "usMSTR"],
        # 老虎社区：BTC、ETH 页（灰度迷你信托）＋ IBIT、ETHA 现货 ETF；ETF 的帖分别算 BTC、ETH。2026-12-13 加 MSTR（7 天 9 帖）。
        "tiger_symbols": ["BTC", "ETH", "IBIT", "ETHA", "MSTR"],
        # 这些吧／页是币的代理股（MSTR 的帖多在讲公司股票）：帖要真的提到币才算，跟小红书一样（2026-12-13）。
        "need_coin": ["usMSTR", "MSTR"],
    },
}

# 板块代码顺序（新增板块只改 SECTORS，此处自动跟随）。
SECTOR_KEYS: List[str] = list(SECTORS.keys())

# 旧别名：各模组曾各自写死的 SECTOR_NAMES，现为衍生值，不可再写死。
SECTOR_NAMES: Dict[str, str] = {k: v["name"] for k, v in SECTORS.items()}

# 各板块预期的来源（alerts.EXPECTED_SOURCES 的唯一来源）。
EXPECTED_SOURCES: Dict[str, set] = {
    k: set(v["expected_sources"]) for k, v in SECTORS.items()
}

# 股吧板块表（collectors/guba_collector.py 的 SECTORS 的唯一来源）。
GUBA_SECTORS: Dict[str, Dict] = {
    k: {"name": v["name"], "boards": list(v["guba_boards"])}
    for k, v in SECTORS.items()
    if v.get("guba_boards")
}

# 老虎社区是附加来源：缺了不报缺来源（记 manifest collection_errors）。
# 代码表（collectors/tiger_collector.py 用）：tiger_symbols，缺省＝symbols 去掉指数（^NDX）。
TIGER_SECTORS: Dict[str, Dict] = {
    k: {"name": v["name"], "symbols": list(v.get("tiger_symbols") or [s for s in v["symbols"] if not s.startswith("^")])}
    for k, v in SECTORS.items()
}

# 加密货币组（asset="crypto"）：这些组里提到币的帖照算；其他组的纯币帖不计（analyzer/flow.classify_flow）。
CRYPTO_SECTORS = {k for k, v in SECTORS.items() if v.get("asset") == "crypto"}
# 加密货币组里帖要提到币才算的吧／页（小红书一律要；股吧、老虎只有这些）。
NEED_COIN_SOURCES = {b for v in SECTORS.values() for b in v.get("need_coin", [])}

# ------------------------------------------------------------------
# 小红书搜索词按组内优先级排列。tools/crawl_plan.py 每轮从各组各取一个词。
# 前三轮优先覆盖高命中词与不同方向，试用词放在各组第 4、6、8 位。
# 每日记录 keyword_yield，每周按含看法命中率复核。只加不删，改词须用户同意。
# ------------------------------------------------------------------
SEARCH_KEYWORDS: Dict[str, Dict[str, List[str]]] = {
    "xiaohongshu": {
        "nasdaq": ["加仓纳指", "美股清仓", "美股加仓",
                   "纳指被套", "美股抄底", "美股亏麻", "纳指抄底", "美股空仓",
                   "美股割肉", "美股减仓", "美股止损", "美股梭哈", "美股亏了"],
        "us_semis": ["抄底英伟达", "英伟达被套", "半导体加仓",
                     "英伟达加仓", "SOXL", "英伟达割肉", "英伟达还能买吗", "SOXL抄底",
                     "买入英伟达", "半导体抄底", "AMD加仓", "AMD抄底", "英伟达清仓",
                     "AMD还能买吗", "AMD被套"],
        "ant": ["ANT被套", "买ANT", "ANT止盈",
                "ANT割肉", "ANT收益", "ANT抄底", "ANT股票", "ANT还能买吗",
                "ANT持仓", "ANT美股", "Anthropic割肉", "Anthropic股价",
                "ANT加仓", "做空ANT", "Anthropic还能买吗", "ANT亏了"],
        "crypto": ["比特币清仓", "以太坊加仓", "买比特币",
                   "比特币被套", "大饼抄底", "比特币割肉", "以太坊清仓", "币圈抄底",
                   "买以太坊", "比特币加仓", "以太坊", "比特币亏了", "ETH抄底",
                   "以太坊抄底", "大饼被套", "币圈亏麻", "合约爆仓"],
    },
}

# 停用的小红书搜索词：抓取档里这些词的列不计（load_capture 丢弃，manifest 记 capture_drop_detail.bad_keyword）。
# ANT清仓（2026-12-04）：小红书模糊搜索回来多是购物「清仓」帖（清仓福袋、清仓款半裙），不是股票帖。
XHS_BAD_KEYWORDS = {"ANT清仓": "回来多是购物清仓帖，不是股票帖"}

# 小红书评论区（用户 2026-12-13：评论区很能反映人的想法，情绪强的要加上）：
# 搜索完，每组按赞数开前 XHS_COMMENT_NOTES 篇帖读一级评论（tools/xhs_comments.js）。
# 评论单独算一份「评论区」（态度／情绪／看法帖数＋情绪最强的原话），不并进帖子的三项判断——
# 一篇热帖几十条评论，并进去会压过别的帖；先单独看几周，准确率周检也会抽评论，再决定要不要并。
XHS_COMMENT_NOTES = 3
COMMENT_QUOTES = 3          # 每组评论区贪婪端、恐慌端各列几条原话

# ------------------------------------------------------------------
# 采集上限
# ------------------------------------------------------------------
GUBA_PAGES = _int_env("GUBA_PAGES", 2)  # 未单独指定的吧使用此页数。
GUBA_BOARD_PAGES = {"usNVDA": 3, "usAMD": 3, "usANT": 6}
# 时间窗口：三个来源共用一个值（2026-12-04 用户确认 7 天；说明见下方「时间窗口」段）。
POST_MAX_AGE_DAYS = _int_env("POST_MAX_AGE_DAYS", 7)
# 老虎社区（2026-12-04 用户：免费、不用登录就加，排在小红书、股吧之后）。各组代码＝SECTORS 的 symbols（去掉 ^NDX）。
TIGER_MAX_PAGES = _int_env("TIGER_MAX_PAGES", 10)   # 每个代码最多翻几页（每页约 8–20 帖）

# 执行顺序（2026-12-04 用户）：小红书第一、股吧第二。
COLLECTION_ORDER = ["xiaohongshu", "guba", "tiger"]  # 2026-12-04：老虎社区第三（免登录）；富途要登录、长桥 403，不用

# 平台代码 → 分来源标记（唯一来源；collectors/common.py 与
# pipeline.py 曾各写一份，现只留此处）。
PLATFORM_MARKS = {"xiaohongshu": "XHS", "guba": "GUBA", "tiger": "TIGER", "xhs_comment": "XHS评论"}


# ------------------------------------------------------------------
# 跨日去重有效期（2026-12-02 定 3 日；2026-12-04 用户改 8 日——比 7 天抓取窗口长，
# 同一帖不会在窗口内被重算）。
# 语义（collectors/common.py）：帖文首次见到日期为 D，D+1…D+7 日
# 仍被滤掉，自 D+8 日起可重新计入（首次见到日期更新为当日）。
# 即 first_seen 与当日相差 >= 8 日者视为过期。写入 seen 档时已
# 过期的条目会被清理，避免 seen 档无限增长。值只写于此一处，
# common.py 读此常数，不得写死；键定义与状态机语义仍属程式逻辑。
# 2026-12-05 审查：.env 把 POST_MAX_AGE_DAYS 调到 8 天以上时，有效期跟着变成「窗口＋1」，不会在窗口内重算。
# ------------------------------------------------------------------
DEDUP_TTL_DAYS = max(8, POST_MAX_AGE_DAYS + 1)

# ------------------------------------------------------------------
# 时间窗口（2026-12-04 用户：「设 timeframe，窗口外的去掉，>7 天的资料自动删」）。
# POST_MAX_AGE_DAYS：三个来源（小红书／股吧／老虎）统一只分析发帖 N 天内的帖；
#   raw 照存全部采集（复核用），过滤在存 raw 之后、跨日去重之前。发帖时间认不出的保留。
#   7 = 与小红书「一周内」筛选一致；要改 5 天：.env 设 POST_MAX_AGE_DAYS=5。
# DATA_KEEP_DAYS：data/raw/*.jsonl、data/capture/<日>/、data/macro/<日>.json 超过 N 天
#   的每次运行结束时移到废纸篓（~/.Trash，可「放回原处」）。alert_history.jsonl、
#   dedup_seen.json（自带 TTL）、run_manifest*.json 不动。
# DEDUP_TTL_DAYS 必须 > POST_MAX_AGE_DAYS，否则窗口内的旧帖会被重算。
# ------------------------------------------------------------------
DATA_KEEP_DAYS = _int_env("DATA_KEEP_DAYS", 7)

# ------------------------------------------------------------------
# 宏观收市价对照：每组一个对照标的（Yahoo 写法），看板「宏观收市价对照」与私有回测都用这里。
# 来源：Yahoo Finance 公开 chart 接口（无须金钥，附 User-Agent；query1 失败时改试 query2）。
#   Yahoo 偶有短暂 429：collector 逐标的容错，单一标的失败不影响其他；全部失败时 pipeline 只记缺失。
# note：看板与 dashboard_data.json 显示的注明字串（有就必须如实写明）。
# ------------------------------------------------------------------
MACRO_TICKERS: Dict[str, Dict] = {
    "nasdaq": {
        "symbol": "^NDX",
        "name": "纳斯达克 100 指数",
        "note": "",
    },
    "us_semis": {
        "symbol": "SOXX",
        "name": "美股半导体 ETF",
        "note": "",
    },
    "ant": {
        "symbol": "ANT",
        "name": "Anthropic",
        "note": "",
    },
    "crypto": {
        # 币本身（Yahoo BTC-USD），不是同名的灰度迷你信托 BTC；24 小时交易，日线收市按 UTC 0 点。
        "symbol": "BTC-USD",
        "name": "比特币（美元）",
        "note": "",
    },
}

# 市场压力对照：VIX（不属任何板块，dashboard 的 macro.vix 单独带出）。
MACRO_VIX: Dict[str, str] = {"symbol": "^VIX", "name": "VIX 恐慌指数"}

# ANT 注明：get_dashboard_data() 以 "ant_macro_note" 带出，看板宏观区显示。
ANT_MACRO_NOTE = "Anthropic 于 2026-11-19 在 Nasdaq 上市（ANT），对照其本身收市价"

# 宏观取价：每标的请求逾时（秒）、标的之间停顿（秒，避免 Yahoo
# 突发 429）、chart 查询窗口（取最近 5 个交易日，只用最后两日
# 计涨跌幅）。
MACRO_TIMEOUT = 10
MACRO_FETCH_DELAY = 0.5
MACRO_RANGE = "5d"


def sectors_for_dashboard() -> List[Dict]:
    """供 dashboard_data.json 的 "sectors" 栏位：看板由此读板块清单（名称、颜色、预期来源）。"""
    return [
        {
            "key": key,
            "name": cfg["name"],
            "color": cfg["color"],
            "expected_sources": cfg["expected_sources"],
            "symbols": cfg.get("symbols", []),
        }
        for key, cfg in SECTORS.items()
    ]


