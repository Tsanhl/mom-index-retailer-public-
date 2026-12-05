"""帖子里提到哪些美股代码（个股表 analyzer.flow.ticker_flow 用）。

怎么认（不靠猜裸词）：
  - $NVDA、$pltr 这类 cashtag（1–5 个字母；加密货币代码丢弃）；
  - NAME_MAP 里的中文名（英伟达 → NVDA …）；
  - 不带 $ 的大写代码只认 KNOWN_TICKERS 里的（所以 AI、I、CEO 不算）。
（2026-12-04 由 analyzer/spotter.py 改名；「其他高进场意欲标的」spotted／symbol_stats 已删，看板不再显示。）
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
}

KNOWN_TICKERS = {
    "NVDA", "AMD", "TSLA", "AAPL", "MSFT", "GOOGL", "GOOG", "AMZN", "META", "TSM", "AVGO", "MU",
    "ORCL", "INTC", "QCOM", "ASML", "PLTR", "NFLX", "MSTR", "COIN", "HOOD", "SMCI", "ARM", "SNDK",
    "RKLB", "IONQ", "OKLO", "CRWV", "SOFI", "LLY", "SPY", "QQQ", "SOXX", "SMH", "TQQQ", "SQQQ",
    "SOXL", "SOXS", "NVDL", "IWM", "DIA", "VOO", "ANT", "WDC", "STX", "VST", "CEG", "NBIS",
}

NOT_STOCKS = {"BTC", "ETH", "SOL", "XRP", "DOGE", "USDT", "USDC", "BNB", "ADA", "TRX", "SHIB", "PEPE"}

_CASHTAG = re.compile(r"\$([A-Za-z]{1,5})(?![A-Za-z])")
_UPPER = re.compile(r"(?<![A-Za-z$])([A-Z]{2,5})(?![A-Za-z])")


def extract_symbols(text: str) -> Set[str]:
    out: Set[str] = set()
    if not text:
        return out
    for m in _CASHTAG.finditer(text):
        t = m.group(1).upper()
        if t not in NOT_STOCKS:
            out.add(t)
    for m in _UPPER.finditer(text):
        if m.group(1) in KNOWN_TICKERS:
            out.add(m.group(1))
    for name, t in NAME_MAP.items():
        if name in text:
            out.add(t)
    return out
