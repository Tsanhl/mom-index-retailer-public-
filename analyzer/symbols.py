"""帖子里提到哪些代码（个股表 analyzer.flow.ticker_flow 用）：美股代码，加上 BTC、ETH 两个币。

怎么认（不靠猜裸词）：
  - $NVDA、$pltr 这类 cashtag（1–5 个字母；BTC、ETH 以外的币丢弃）；
  - NAME_MAP 里的中文名（英伟达 → NVDA、比特币 → BTC …）；
  - 不带 $ 的大写代码只认 KNOWN_TICKERS 里的（所以 AI、I、CEO 不算）；
  - 币名不分大小写：btc、Eth、bitcoin、ethereum（前后不能紧贴英文字母）；
  - 帖里有「苏黎世／联邦理工／Zurich」时，英文的 ETH 是学校（ETH Zurich），不算以太坊；
  - 币的 ETF 算在币上（SAME_AS：IBIT、BITO → BTC，ETHA → ETH）。
"""
import re
from typing import Set


NAME_MAP = {
    "英伟达": "NVDA", "辉达": "NVDA", "超威": "AMD", "特斯拉": "TSLA", "苹果股票": "AAPL",
    "微软": "MSFT", "谷歌": "GOOGL", "亚马逊": "AMZN", "台积电": "TSM", "博通": "AVGO",
    "美光": "MU", "甲骨文": "ORCL", "英特尔": "INTC", "高通": "QCOM", "阿斯麦": "ASML",
    "闪迪": "SNDK", "帕兰提尔": "PLTR", "奈飞": "NFLX", "网飞": "NFLX", "微策略": "MSTR",
    "礼来": "LLY", "伯克希尔": "BRK.B", "罗素2000": "IWM", "标普500": "SPY", "标普": "SPY",
    "纳指": "QQQ", "纳斯达克": "QQQ", "Anthropic": "ANT", "anthropic": "ANT",
    "比特币": "BTC", "以太坊": "ETH", "以太币": "ETH", "大饼": "BTC",
}

KNOWN_TICKERS = {
    "NVDA", "AMD", "TSLA", "AAPL", "MSFT", "GOOGL", "GOOG", "AMZN", "META", "TSM", "AVGO", "MU",
    "ORCL", "INTC", "QCOM", "ASML", "PLTR", "NFLX", "MSTR", "COIN", "HOOD", "SMCI", "ARM", "SNDK",
    "RKLB", "IONQ", "OKLO", "CRWV", "SOFI", "LLY", "SPY", "QQQ", "SOXX", "SMH", "TQQQ", "SQQQ",
    "SOXL", "SOXS", "NVDL", "IWM", "DIA", "VOO", "ANT", "WDC", "STX", "VST", "CEG", "NBIS",
    "BTC", "ETH", "IBIT", "BITO", "ETHA",
}

# 加密货币组的两个子项；币的 ETF 算在币上（看板「个股」只出 BTC、ETH 两行）。
CRYPTO_TICKERS = {"BTC", "ETH"}
SAME_AS = {"IBIT": "BTC", "BITO": "BTC", "ETHA": "ETH"}

NOT_STOCKS = {"SOL", "XRP", "DOGE", "USDT", "USDC", "BNB", "ADA", "TRX", "SHIB", "PEPE"}

_CASHTAG = re.compile(r"\$([A-Za-z]{1,5})(?![A-Za-z])")
_UPPER = re.compile(r"(?<![A-Za-z$])([A-Z]{2,5})(?![A-Za-z])")
_COIN = re.compile(r"(?<![A-Za-z$])(btc|eth|bitcoin|ethereum)(?![A-Za-z])", re.I)
_COIN_OF = {"btc": "BTC", "bitcoin": "BTC", "eth": "ETH", "ethereum": "ETH"}
_ETH_SCHOOL = re.compile(r"苏黎世|联邦理工|z[uü]rich", re.I)


def canonical(symbol: str) -> str:
    s = (symbol or "").upper()
    return SAME_AS.get(s, s)


def extract_symbols(text: str) -> Set[str]:
    out: Set[str] = set()
    if not text:
        return out
    for m in _CASHTAG.finditer(text):
        t = m.group(1).upper()
        if t not in NOT_STOCKS:
            out.add(canonical(t))
    for m in _UPPER.finditer(text):
        if m.group(1) in KNOWN_TICKERS:
            out.add(canonical(m.group(1)))
    for m in _COIN.finditer(text):
        out.add(_COIN_OF[m.group(1).lower()])
    if _ETH_SCHOOL.search(text):
        out.discard("ETH")
    for name, t in NAME_MAP.items():
        if name in text:
            out.add(t)
    return out
