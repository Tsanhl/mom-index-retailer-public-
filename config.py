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
- 2026-12-04 用戶：宝妈指数刪掉——指數權重、區間、小白分門檻、買賣子指數常數都已移除。
"""

import os
from typing import Dict, List


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


# ------------------------------------------------------------------
# 板塊：唯一來源。
# 2026-12-03 用戶指示（同日三次）：刪 CPO；只看美股（"we focus on us market"）；最後定為三組——
#   美股大盘 = 纳斯达克／SPY／QQQ（"spy qqq these are as a category for the broad"）
#   美股半导体 = SOXX／SMH／AMD／NVDA（"full section of semis"）
#   Anthropic 單獨一組（"ant as separate"）
# 黃金、A 股半導體 ETF 已刪。2026-12-04 用戶：來源改為「小紅書＋股吧」，X 移除；股吧用東財美股吧（guba_boards）。
# 鍵名 nasdaq 沿用（接舊記錄）；半導體用新鍵 us_semis，
# 不沿用舊 semiconductor（那是 A 股 ETF 512480，混在同一條歷史線會誤導）。
# symbols：該組包含的美股代碼，看板顯示，並供「其他高進場意欲標的」排除本組已有代碼。
# 順序即看板與程式的展示順序。
# ------------------------------------------------------------------
SECTORS: Dict[str, Dict] = {
    "nasdaq": {
        "name": "美股大盘",
        "symbols": ["SPY", "QQQ", "^NDX"],
        "color": "#06b6d4",
        "expected_sources": ["XHS", "GUBA"],  # 老虎社区是附加来源，缺了不发警报（记 manifest collection_errors）
        # 東財美股吧代碼（us＋代碼；2026-12-04 實測可讀）。
        "guba_boards": ["usQQQ", "usSPY"],
    },
    "us_semis": {
        "name": "美股半导体",
        "symbols": ["SOXX", "SMH", "AMD", "NVDA"],
        "color": "#34d399",
        "expected_sources": ["XHS", "GUBA"],  # 老虎社区是附加来源，缺了不发警报（记 manifest collection_errors）
        # 東財美股吧代碼（us＋代碼；2026-12-04 實測可讀）。
        "guba_boards": ["usNVDA", "usAMD", "usSOXX", "usSMH"],
    },
    "ant": {
        "name": "Anthropic",
        "symbols": ["ANT"],
        "color": "#f472b6",
        "expected_sources": ["XHS", "GUBA"],  # 老虎社区是附加来源，缺了不发警报（记 manifest collection_errors）
        # 東財美股吧代碼（us＋代碼；2026-12-04 實測可讀）。
        "guba_boards": ["usANT"],
        # 2026-12-04 用户批准多抓：ANT 帖少，usANT 翻 6 页（第 4 页已回到约 12 天前，
        # 超过 7 天的页会提早停）。其他组仍用 GUBA_PAGES。
        "guba_pages": 6,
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

# 老虎社区代码表（collectors/tiger_collector.py 用）：各组 symbols 去掉指数（^NDX）。
TIGER_SECTORS: Dict[str, Dict] = {
    k: {"name": v["name"], "symbols": [s for s in v["symbols"] if not s.startswith("^")]}
    for k, v in SECTORS.items()
}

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
# 宏觀收市價對照（第 13 號，2026-12-02）：每日收市價對照標的。
# 來源：Yahoo Finance 公開 chart 接口
#   https://query1.finance.yahoo.com/v8/finance/chart/<symbol>
#   （無須金鑰，附 User-Agent；query1 失敗時改試 query2 同一路徑）。
# 選源經過：首選 Stooq 每日 CSV
#   https://stooq.com/q/d/l/?s=<symbol>&i=d 於 2026-12-02 自 VM
#   驗證失敗——CSV 端點 30 秒空回應、首頁連線逾時（browser.open
#   亦因 URL 帶 & 參數無法開啟），故按任務後備規則改用 Yahoo；
#   Yahoo 三個對照符號（^NDX／SOXX／ANT）加 VIX（^VIX）同日驗證全部 200。
#   唯一來源為本檔 MACRO_TICKERS（舊版所引 _batch3_notes/macro_source.md
#   不在專案內，2026-12-03 已刪引用）。
#   Yahoo 偶有短暫 429（突發限速），collector 會逐標的容錯，
#   單一標的失敗不影響其他標的；全部失敗時 pipeline 只記缺失。
# 符號寫法為 Yahoo 寫法（^NDX、SOXX、ANT、^VIX）。
# proxy：近似對照（非該板塊專屬指數）；substitute：替代對照
#   （該公司／品種無上市價格，以其他標的代替）。note 為看板與
#   dashboard_data.json 顯示的註明字串，必須如實寫明、不可省略。
# ------------------------------------------------------------------
MACRO_TICKERS: Dict[str, Dict] = {
    "nasdaq": {
        "symbol": "^NDX",
        "name": "纳斯达克 100 指数",
        "proxy": False,
        "substitute": False,
        "note": "",
    },
    "us_semis": {
        "symbol": "SOXX",
        "name": "美股半导体 ETF",
        "proxy": False,
        "substitute": False,
        "note": "",
    },
    "ant": {
        # 2026-12-03：Anthropic 已於 2026-11-19 在 Nasdaq 上市（Yahoo ANT = "Anthropic, PBC"，
        # exchangeName NMS，firstTradeDate 2026-11-19；macro dashboard 亦以 ANT 收市價作對照）。
        # 舊版以 ^NDX 作替代對照，現改用 ANT 本身。
        "symbol": "ANT",
        "name": "Anthropic",
        "proxy": False,
        "substitute": False,
        "note": "",
    },
}

# 市場壓力對照：VIX（不屬任何板塊，dashboard 的 macro.vix 單獨帶出）。
MACRO_VIX: Dict[str, str] = {"symbol": "^VIX", "name": "VIX 恐慌指数"}

# ANT 註明：get_dashboard_data() 以 "ant_macro_note" 帶出，看板宏觀區顯示。
# 2026-12-03 起 ANT 用本身收市價（見上），註明只交代上市日，以免與舊記錄混淆。
ANT_MACRO_NOTE = "Anthropic 于 2026-11-19 在 Nasdaq 上市（ANT），对照其本身收市价；此前记录以纳指替代"

# 宏觀取價：每標的請求逾時（秒）、標的之間停頓（秒，避免 Yahoo
# 突發 429）、chart 查詢窗口（取最近 5 個交易日，只用最後兩日
# 計漲跌幅）。利率暫不做（第 13 號範圍外）。
MACRO_TIMEOUT = 10
MACRO_FETCH_DELAY = 0.5
MACRO_RANGE = "5d"


def sectors_for_dashboard() -> List[Dict]:
    """供 dashboard_data.json 的 "sectors" 欄位：看板由此讀板塊清單，
    不再只靠前端寫死（完整動態化屬第 11 號，見 WORKFLOW.md）。"""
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


