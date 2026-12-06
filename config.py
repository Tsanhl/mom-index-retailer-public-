"""
Retail Investor Motive（散户动向）— 集中設定檔

為什麼用 config.py 而不用 config.yaml：
- 無額外依賴：requirements 只有 requests，PyYAML 未安裝，
  加 YAML 會為一個靜態看板加一個解析器與一種格式。
- 前端是靜態 HTML，讀不到 YAML；設定到達前端的唯一可靠路徑是
  pipeline 生成的 dashboard_data.json（見 analyzer/report.py 的
  "sectors" 欄位），由 Python 序列化，YAML 並無優勢。
- 環境變數覆蓋已是 Python 邏輯（門檻、頁數、開關），放進 config.py
  可一次讀取、一次覆蓋，各模組只讀 config，不再各自讀環境變數。

使用規則：
- 板塊、名稱、顏色、預期來源、股吧代碼、搜尋關鍵詞、時間窗口、
  採集上限，全部只寫在這裡。
- 新增一個板塊：只改 SECTORS 一處（加一項，填名稱、顏色、預期來源、
  股吧美股吧代碼、小紅書搜尋詞）。程式內的 SECTOR_NAMES、
  EXPECTED_SOURCES、SECTORS、SEARCH_KEYWORDS 均為此檔的別名／衍生，
  不可再各自寫死一份。
- 分析詞表刻意不放進來：情緒詞在 analyzer/keywords.json，態度／看法詞在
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
        "guba_boards": ["usQQQ", "usSPY"],
    },
    "us_semis": {
        "name": "美股半导体",
        "symbols": ["SOXX", "SMH", "AMD", "NVDA"],
        "color": "#34d399",
        "expected_sources": ["XHS", "GUBA"],
        "guba_boards": ["usNVDA", "usAMD", "usSOXX", "usSMH"],
    },
    "ant": {
        "name": "Anthropic",
        "symbols": ["ANT"],
        "color": "#f472b6",
        "expected_sources": ["XHS", "GUBA"],
        "guba_boards": ["usANT"],
        # ANT 帖少，usANT 翻 6 页（用户 2026-12-04 批准；超过 7 天的页提早停）。其他组用 GUBA_PAGES。
        "guba_pages": 6,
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
        "guba_boards": ["usIBIT"],
        # 老虎社区：BTC、ETH 页（灰度迷你信托）＋ IBIT、ETHA 现货 ETF；ETF 的帖分别算 BTC、ETH。
        "tiger_symbols": ["BTC", "ETH", "IBIT", "ETHA"],
    },
}

# 板塊代碼順序（新增板塊只改 SECTORS，此處自動跟隨）。
SECTOR_KEYS: List[str] = list(SECTORS.keys())

# 舊別名：各模組曾各自寫死的 SECTOR_NAMES，現為衍生值，不可再寫死。
SECTOR_NAMES: Dict[str, str] = {k: v["name"] for k, v in SECTORS.items()}

# 各板塊預期的來源（alerts.EXPECTED_SOURCES 的唯一來源）。
EXPECTED_SOURCES: Dict[str, set] = {
    k: set(v["expected_sources"]) for k, v in SECTORS.items()
}

# 股吧板塊表（collectors/guba_collector.py 的 SECTORS 的唯一來源）。
GUBA_SECTORS: Dict[str, Dict] = {
    k: {"name": v["name"], "boards": list(v["guba_boards"]), "pages": v.get("guba_pages")}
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

# ------------------------------------------------------------------
# 小紅書搜尋詞（只有小紅書用關鍵詞；股吧按代碼分吧，不用關鍵詞）。
# 2026-12-04 改版（用戶批准）：目標是找「散戶個人買賣帖」，判斷冲进還是逃出。
#   - 核心詞：代碼／名稱與「还能买吗」類問句，保留覆蓋面。
#   - 動作詞（新增）：加仓、清仓、割肉、亏了、抄底、买了——直接搜到「已經做了」的人。
#   - 槓桿產品（新增）：TQQQ、SOXL——用槓桿的人是最急的冲进。
#   - 移除：「半导体ETF」（多為 A 股 ETF 帖）、「Anthropic上市」（多為新聞）、「SPY」（多為 ETF 介紹）。
# 每次運行 pipeline 按關鍵詞計「命中率」（manifest["keyword_yield"]，看板顯示）：
# 連續低命中的詞，向用戶建議替換，批准後才改這裡。
# ------------------------------------------------------------------
SEARCH_KEYWORDS: Dict[str, Dict[str, List[str]]] = {
    # 2026-12-04 第二次（用户：keywords issues all fix it）：早上命中率 0% 的泛词
    # （美股大跌、QQQ、标普500、英伟达、美股芯片、Anthropic股票、SOXX、SMH）换成「代码＋动作」。
    "xiaohongshu": {
        # 2026-12-04 第二次换词（用户：命中率低的词「fix」）：换掉命中率 <10% 的 15 个词。
        # 规律：「动作词＋大范围市场词」命中最高（加仓纳指 29%、美股抄底 27%、美股清仓 25%、半导体抄底 24%）；
        # 「代码＋动作」「还能买吗」偏低。ANT加仓（9.1%）是 Anthropic 组最好的，保留。
        # 2026-12-04 第一次搜索词周检（用户：可以换）：纳指（8.8%）换回美股亏了（本周 14.7%）。
        "nasdaq": ["美股抄底", "美股亏了", "加仓纳指", "美股清仓", "美股割肉",
                   "美股加仓", "纳指抄底", "美股减仓", "美股梭哈", "美股止损"],
        "us_semis": ["英伟达还能买吗", "抄底英伟达", "AMD加仓", "半导体抄底", "SOXL",
                     "英伟达清仓", "买入英伟达", "AMD抄底", "半导体加仓"],
        # 2026-12-04 第三次（用户：ANT 抓不到？试试是不是词的问题；多抓帖 yes）：实测 8 个新词＋补动作词后，
        # 按「态度＋看法」命中率取前 10（ANT持仓 21%、ANT股票 21%、ANT收益 21%、ANT美股 17%…）；
        # 换掉 <10% 的 ANT抄底、Anthropic加仓、Anthropic抄底。Claude股票（0%）、A社股票（3%）不用。
        # 2026-12-04 第一次搜索词周检（用户：可以换）：删 ANT止损（7.7%）；停用的 ANT 词没有 ≥10% 的，先 9 个词。
        "ant": ["ANT持仓", "ANT股票", "ANT收益", "ANT美股", "Anthropic割肉",
                "Anthropic股价", "ANT加仓", "做空ANT", "买ANT"],
        # 2026-12-06 试抓 16 个候选词，按「态度＋看法」命中率取前 10（比特币清仓 15%、以太坊加仓 14%、买以太坊 13%…
        # 买比特币 7%）；不用：比特币割肉 6%、币圈抄底 6%、币圈亏了 6%、BTC抄底 2%、加密货币抄底 2%、比特币抄底 0%。
        # 以太坊词搜回来多是比特币或大盘帖（本周小红书以太坊讨论少）。同日再试 8 个以太坊词（用户批准），
        # 每词约 50 帖里提到以太坊的：以太坊 6、以太坊定投／ETH爆仓／ETH加仓／以太坊行情 各 2、以太坊被套 1；
        # 以太坊亏了（0）换成以太坊。不用：ETH（多是苏黎世联邦理工 ETH Zurich）、姨太（多是影视剧）；
        # 股吧以太坊 ETF 吧（usETHA）近 7 天只有 1 帖，不加。
        "crypto": ["比特币清仓", "以太坊加仓", "买以太坊", "比特币加仓", "以太坊",
                   "以太坊清仓", "比特币亏了", "ETH抄底", "以太坊抄底", "买比特币"],
    },
}

# 停用的小红书搜索词：抓取档里这些词的列不计（load_capture 丢弃，manifest 记 capture_drop_detail.bad_keyword）。
# ANT清仓（2026-12-04）：小红书模糊搜索回来多是购物「清仓」帖（清仓福袋、清仓款半裙），不是股票帖。
XHS_BAD_KEYWORDS = {"ANT清仓": "回来多是购物清仓帖，不是股票帖"}

# ------------------------------------------------------------------
# 採集上限
# ------------------------------------------------------------------
GUBA_PAGES = _int_env("GUBA_PAGES", 2)          # 每個美股吧抓幾頁（tools/guba_extract.js 的 PLAN 用；組可另設 guba_pages）
# 时间窗口：三个来源共用一个值（2026-12-04 用户确认 7 天；说明见下方「时间窗口」段）。
POST_MAX_AGE_DAYS = _int_env("POST_MAX_AGE_DAYS", 7)
# 老虎社区（2026-12-04 用户：免费、不用登录就加，排在小红书、股吧之后）。各组代码＝SECTORS 的 symbols（去掉 ^NDX）。
TIGER_MAX_PAGES = _int_env("TIGER_MAX_PAGES", 10)   # 每个代码最多翻几页（每页约 8–20 帖）

# 執行順序（2026-12-04 用戶）：小紅書第一、股吧第二。X 已移除。
COLLECTION_ORDER = ["xiaohongshu", "guba", "tiger"]  # 2026-12-04：老虎社区第三（免登录）；富途要登录、长桥 403，不用

# 平台代碼 → 分來源標記（唯一來源；collectors/common.py 與
# pipeline.py 曾各寫一份，現只留此處）。
PLATFORM_MARKS = {"xiaohongshu": "XHS", "guba": "GUBA", "tiger": "TIGER"}


# ------------------------------------------------------------------
# 跨日去重有效期（2026-12-02 定 3 日；2026-12-04 用戶改 8 日——比 7 天抓取窗口長，
# 同一帖不會在窗口內被重算）。
# 語義（collectors/common.py）：帖文首次見到日期為 D，D+1…D+7 日
# 仍被濾掉，自 D+8 日起可重新計入（首次見到日期更新為當日）。
# 即 first_seen 與當日相差 >= 8 日者視為過期。寫入 seen 檔時已
# 過期的條目會被清理，避免 seen 檔無限增長。值只寫於此一處，
# common.py 讀此常數，不得寫死；鍵定義與狀態機語義仍屬程式邏輯。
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
# 宏觀收市價對照：每組一個對照標的（Yahoo 寫法），看板「宏觀收市價對照」與私有回測都用這裡。
# 來源：Yahoo Finance 公開 chart 接口（無須金鑰，附 User-Agent；query1 失敗時改試 query2）。
#   Yahoo 偶有短暫 429：collector 逐標的容錯，單一標的失敗不影響其他；全部失敗時 pipeline 只記缺失。
# note：看板與 dashboard_data.json 顯示的註明字串（有就必須如實寫明）。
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

# 市場壓力對照：VIX（不屬任何板塊，dashboard 的 macro.vix 單獨帶出）。
MACRO_VIX: Dict[str, str] = {"symbol": "^VIX", "name": "VIX 恐慌指数"}

# ANT 註明：get_dashboard_data() 以 "ant_macro_note" 帶出，看板宏觀區顯示。
ANT_MACRO_NOTE = "Anthropic 于 2026-11-19 在 Nasdaq 上市（ANT），对照其本身收市价"

# 宏觀取價：每標的請求逾時（秒）、標的之間停頓（秒，避免 Yahoo
# 突發 429）、chart 查詢窗口（取最近 5 個交易日，只用最後兩日
# 計漲跌幅）。
MACRO_TIMEOUT = 10
MACRO_FETCH_DELAY = 0.5
MACRO_RANGE = "5d"


def sectors_for_dashboard() -> List[Dict]:
    """供 dashboard_data.json 的 "sectors" 欄位：看板由此讀板塊清單（名稱、顏色、預期來源）。"""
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


