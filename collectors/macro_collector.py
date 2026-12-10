"""
宏观收市价对照（三组各一个对照标的＋VIX）

来源：Yahoo Finance 公开 chart 接口，无须金钥。
  https://query1.finance.yahoo.com/v8/finance/chart/<symbol>?range=5d&interval=1d
  附 User-Agent；query1 失败（连线错误／429／非 200）时改试 query2
  同一路径。对照标的唯一来源为 config.MACRO_TICKERS。

行为：
- 只取最近一个已收市交易日的收市价，连同前一日收市计涨跌幅；
  交易时段内 Yahoo 日线末条为未收市即时价，一律剔除（2026-12-02 修正）。
- 每标的请求逾时 10 秒（config.MACRO_TIMEOUT）；任何单一标的
  失败不影响其他标的，失败者记入结果的 "errors"，其余照常出数。
- 全部标的失败时不抛错：update_macro() 回传 (None, "missing", 原因)，
  pipeline 只记缺失（manifest macro_status="missing"），绝不令
  pipeline 失败。
- 原始数据先存档（raw first）：每日结果写 data/macro/<YYYY-MM-DD>.json，
  同一日重跑更新同一档、不新增多档。
- 对照标的（三组，见 config.MACRO_TICKERS）：nasdaq → 纳斯达克 100 指数
  （^NDX）；us_semis → 美股半导体 ETF（SOXX）；ant → Anthropic 本身
  收市价（ANT，Anthropic 已于 2026-11-19 在 Nasdaq 上市；此前以 ^NDX
  替代对照）。另加 VIX（^VIX）作市场压力对照。利率暂不做。
"""
import json
import os
import sys
import time
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import (
    ANT_MACRO_NOTE,
    MACRO_FETCH_DELAY,
    MACRO_RANGE,
    MACRO_TICKERS,
    MACRO_TIMEOUT,
    MACRO_VIX,
)

YAHOO_HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]
# 2026-12-02 修正：Yahoo 对旧 UA「Mozilla/5.0 (X11; Linux x86_64) …
# Chrome/120 Safari/537.36」一律回 HTTP 429（Mac 实测：curl 与 requests
# 皆 429），对简单的 "Mozilla/5.0" 回 200；旧 UA 令第 6 步在 Mac 每次
# 全部标的缺失。VM 早前验证 200 属当时情况，Mac 以本次实测为准。
USER_AGENT = "Mozilla/5.0"
SOURCE = "yahoo"


def _session_open_bar(meta: Dict, last_ts: int, now_ts: float) -> bool:
    """最后一条日线是否属尚未收市的当前交易时段（2026-12-02 修正）。

    Yahoo 日线在交易时段内会带当日未完成的一条，其 close 为即时价，
    不是收市价（实测 2026-12-02 14:11 UTC：GC=F 最后一条为 12-02，
    时段至 12-03 04:59 UTC 才结束）。meta.currentTradingPeriod.regular
    有 start／end 时，若最后一条的时间戳 >= start 且现在 < end，
    即属未收市，须剔除；meta 无此栏位时不剔除。
    """
    regular = ((meta or {}).get("currentTradingPeriod") or {}).get("regular") or {}
    start, end = regular.get("start"), regular.get("end")
    if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
        return False
    return last_ts >= start and now_ts < end


def parse_yahoo_chart(payload: Dict, now_ts: Optional[float] = None) -> Dict:
    """解析 Yahoo chart JSON，取最近两个已收市交易日的收市价。

    回传 {"date", "close", "prev_close", "currency"}，date 为最近
    交易日（UTC 日期，取自 timestamp）。close 为 None 的交易日
    （如停牌日）跳过；交易时段内未收市的最后一条（即时价）剔除
    （见 _session_open_bar；now_ts 可注入供测试）；少于两个有效
    收市价时抛 ValueError。
    """
    chart = payload.get("chart") or {}
    error = chart.get("error")
    if error:
        raise ValueError(f"Yahoo 回传错误: {error}")
    results = chart.get("result") or []
    if not results:
        raise ValueError("Yahoo 回传无 result")
    result = results[0]
    meta = result.get("meta") or {}
    timestamps = result.get("timestamp") or []
    quotes = (result.get("indicators") or {}).get("quote") or []
    closes = (quotes[0].get("close") if quotes else None) or []
    # 配对时间戳与收市价，跳过收市为空的交易日。
    days = [
        (ts, c) for ts, c in zip(timestamps, closes)
        if c is not None
    ]
    if days and _session_open_bar(
            meta, days[-1][0],
            time.time() if now_ts is None else now_ts):
        days = days[:-1]
    if len(days) < 2:
        raise ValueError(f"有效收市价不足两日（仅 {len(days)} 日）")
    (prev_ts, prev_close), (last_ts, close) = days[-2], days[-1]
    date = datetime.fromtimestamp(last_ts, tz=timezone.utc).strftime("%Y-%m-%d")
    return {
        "date": date,
        "close": round(float(close), 4),
        "prev_close": round(float(prev_close), 4),
        "currency": meta.get("currency") or "USD",
    }


def fetch_symbol_close(symbol: str) -> Dict:
    """取一个 Yahoo 符号的最近收市价。query1 失败改试 query2；
    两者皆失败时抛错（由 fetch_daily_closes 逐标的接住）。"""
    url_symbol = requests.utils.quote(symbol, safe="")
    last_error: Optional[Exception] = None
    for host in YAHOO_HOSTS:
        url = (
            f"https://{host}/v8/finance/chart/{url_symbol}"
            f"?range={MACRO_RANGE}&interval=1d"
        )
        try:
            resp = requests.get(
                url, headers={"User-Agent": USER_AGENT}, timeout=MACRO_TIMEOUT
            )
        except Exception as e:  # 连线逾时／DNS 等：改试另一 host
            last_error = e
            continue
        if resp.status_code != 200:
            last_error = ValueError(f"HTTP {resp.status_code}")
            continue
        try:
            parsed = parse_yahoo_chart(resp.json())
        except Exception as e:
            last_error = e
            continue
        parsed["symbol"] = symbol
        return parsed
    raise ValueError(f"{symbol} 取价失败: {last_error}")


def _change_pct(close: float, prev_close: float) -> float:
    if not prev_close:
        return 0.0
    return round((close - prev_close) / prev_close * 100, 2)


def _entry(cfg: Dict, fetched: Dict) -> Dict:
    """把 config 的标的设定＋取回的收市价合成一条对照记录。"""
    entry = {
        "symbol": cfg["symbol"],
        "name": cfg["name"],
        "close": fetched["close"],
        "prev_close": fetched["prev_close"],
        "change_pct": _change_pct(fetched["close"], fetched["prev_close"]),
        "currency": fetched.get("currency") or "USD",
    }
    if cfg.get("note"):
        entry["note"] = cfg["note"]
    return entry


def fetch_daily_closes(tickers: Optional[Dict] = None) -> Dict:
    """取全部板块对照标的＋VIX 的最新收市价。

    回传 {date, fetched_at, source, symbols, vix, errors}：
    symbols 以板块代码为 key；同一 Yahoo 符号只请求一次
    （现行三组符号各不同，无共用；若日后两组共用同一符号，
    结果共用、注明各自带）。单一标的失败只记 errors，不影响其他。
    全部失败时 symbols／vix 为空、date 为 None。
    """
    tickers = tickers if tickers is not None else MACRO_TICKERS
    fetched_at = datetime.now(timezone.utc).isoformat()
    # 先按 Yahoo 符号去重取价。
    by_symbol: Dict[str, Dict] = {}
    errors: Dict[str, str] = {}
    symbols_needed = sorted({cfg["symbol"] for cfg in tickers.values()})
    for symbol in symbols_needed:
        try:
            by_symbol[symbol] = fetch_symbol_close(symbol)
        except Exception as e:
            errors[symbol] = str(e)
        time.sleep(MACRO_FETCH_DELAY)
    # VIX 单独取（不属任何板块）。
    vix_entry: Optional[Dict] = None
    vix_date: Optional[str] = None
    try:
        vix_fetched = fetch_symbol_close(MACRO_VIX["symbol"])
        vix_date = vix_fetched["date"]
        vix_entry = _entry(MACRO_VIX, vix_fetched)
    except Exception as e:
        errors[MACRO_VIX["symbol"]] = str(e)

    symbols: Dict[str, Dict] = {}
    dates = []
    for key, cfg in tickers.items():
        fetched = by_symbol.get(cfg["symbol"])
        if fetched is None:
            continue
        symbols[key] = _entry(cfg, fetched)
        dates.append(fetched["date"])
    if vix_entry is not None and vix_date is not None:
        dates.append(vix_date)

    date = max(dates) if dates else None
    return {
        "date": date,
        "fetched_at": fetched_at,
        "source": SOURCE,
        "symbols": symbols,
        "vix": vix_entry,
        "errors": errors,
        "ant_note": ANT_MACRO_NOTE,
    }


def macro_dir(data_dir: str) -> str:
    return os.path.join(data_dir, "macro")


def save_macro(data: Dict, data_dir: str) -> Optional[str]:
    """把一日宏观结果写入 data/macro/<YYYY-MM-DD>.json；
    同一日重跑覆写同一档。无 date（全部失败）时不写档、回传 None。"""
    date = data.get("date")
    if not date:
        return None
    directory = macro_dir(data_dir)
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, f"{date}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


def load_latest_macro(data_dir: str) -> Optional[Dict]:
    """读 data/macro/ 内最新一档（按档名日期排序）；缺档或
    读取／解析失败时回传 None，绝不抛错。"""
    try:
        directory = macro_dir(data_dir)
        if not os.path.isdir(directory):
            return None
        names = sorted(
            n for n in os.listdir(directory)
            if n.endswith(".json") and len(n) == len("YYYY-MM-DD.json")
        )
        if not names:
            return None
        with open(os.path.join(directory, names[-1]), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def update_macro(data_dir: str) -> Tuple[Optional[Dict], str, str]:
    """pipeline 第 6 步的入口：取价 → 存档。

    回传 (data 或 None, status, reason)：status 为 "ok"（至少一标的
    取回并已存档）或 "missing"（全部失败／无档可写）；本函数本身
    绝不抛错，pipeline 据此填 manifest，不令整体失败。
    """
    try:
        data = fetch_daily_closes()
    except Exception as e:  # 防守：fetch 内部已逐标的接住，此处只防万一
        return None, "missing", f"取价异常: {e}"
    if not data.get("symbols") and data.get("vix") is None:
        reason = "; ".join(
            f"{sym}: {msg}" for sym, msg in (data.get("errors") or {}).items()
        ) or "无可用标的"
        return None, "missing", reason
    path = save_macro(data, data_dir)
    if path is None:
        return None, "missing", "无交易日、无法存档"
    missing = sorted(data.get("errors") or {})
    reason = (
        f"已存 {os.path.basename(path)}；缺失标的: {', '.join(missing)}"
        if missing else f"已存 {os.path.basename(path)}"
    )
    return data, "ok", reason


if __name__ == "__main__":
    data, status, reason = update_macro(
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
    )
    print(f"status={status} reason={reason}")
    if data:
        print(json.dumps(data, ensure_ascii=False, indent=2))
