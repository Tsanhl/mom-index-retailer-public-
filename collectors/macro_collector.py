"""
宏觀收市價對照（第 13 號，2026-12-02；2026-12-03 起三組）

來源：Yahoo Finance 公開 chart 接口，無須金鑰。
  https://query1.finance.yahoo.com/v8/finance/chart/<symbol>?range=5d&interval=1d
  附 User-Agent；query1 失敗（連線錯誤／429／非 200）時改試 query2
  同一路徑。選源：首選 Stooq 每日 CSV 於 2026-12-02 自 VM
  驗證失敗（CSV 端點 30 秒空回應、首頁連線逾時），故按任務後備
  規則改用 Yahoo；對照標的唯一來源為 config.MACRO_TICKERS。

行為：
- 只取最近一個已收市交易日的收市價，連同前一日收市計漲跌幅；
  交易時段內 Yahoo 日線末條為未收市即時價，一律剔除（2026-12-02 修正）。
- 每標的請求逾時 10 秒（config.MACRO_TIMEOUT）；任何單一標的
  失敗不影響其他標的，失敗者記入結果的 "errors"，其餘照常出數。
- 全部標的失敗時不拋錯：update_macro() 回傳 (None, "missing", 原因)，
  pipeline 只記缺失（manifest macro_status="missing"），絕不令
  pipeline 失敗。
- 原始數據先存檔（raw first）：每日結果寫 data/macro/<YYYY-MM-DD>.json，
  同一日重跑更新同一檔、不新增多檔。
- 對照標的（三組，見 config.MACRO_TICKERS）：nasdaq → 納斯達克 100 指數
  （^NDX）；us_semis → 美股半導體 ETF（SOXX）；ant → Anthropic 本身
  收市價（ANT，Anthropic 已於 2026-11-19 在 Nasdaq 上市；此前以 ^NDX
  替代對照）。另加 VIX（^VIX）作市場壓力對照。利率暫不做。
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
# 2026-12-02 修正：Yahoo 對舊 UA「Mozilla/5.0 (X11; Linux x86_64) …
# Chrome/120 Safari/537.36」一律回 HTTP 429（Mac 實測：curl 與 requests
# 皆 429），對簡單的 "Mozilla/5.0" 回 200；舊 UA 令第 6 步在 Mac 每次
# 全部標的缺失。VM 早前驗證 200 屬當時情況，Mac 以本次實測為準。
USER_AGENT = "Mozilla/5.0"
SOURCE = "yahoo"


def _session_open_bar(meta: Dict, last_ts: int, now_ts: float) -> bool:
    """最後一條日線是否屬尚未收市的當前交易時段（2026-12-02 修正）。

    Yahoo 日線在交易時段內會帶當日未完成的一條，其 close 為即時價，
    不是收市價（實測 2026-12-02 14:11 UTC：GC=F 最後一條為 12-02，
    時段至 12-03 04:59 UTC 才結束）。meta.currentTradingPeriod.regular
    有 start／end 時，若最後一條的時間戳 >= start 且現在 < end，
    即屬未收市，須剔除；meta 無此欄位時不剔除（行為與舊版一致）。
    """
    regular = ((meta or {}).get("currentTradingPeriod") or {}).get("regular") or {}
    start, end = regular.get("start"), regular.get("end")
    if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
        return False
    return last_ts >= start and now_ts < end


def parse_yahoo_chart(payload: Dict, now_ts: Optional[float] = None) -> Dict:
    """解析 Yahoo chart JSON，取最近兩個已收市交易日的收市價。

    回傳 {"date", "close", "prev_close", "currency"}，date 為最近
    交易日（UTC 日期，取自 timestamp）。close 為 None 的交易日
    （如停牌日）跳過；交易時段內未收市的最後一條（即時價）剔除
    （見 _session_open_bar；now_ts 可注入供測試）；少於兩個有效
    收市價時拋 ValueError。
    """
    chart = payload.get("chart") or {}
    error = chart.get("error")
    if error:
        raise ValueError(f"Yahoo 回傳錯誤: {error}")
    results = chart.get("result") or []
    if not results:
        raise ValueError("Yahoo 回傳無 result")
    result = results[0]
    meta = result.get("meta") or {}
    timestamps = result.get("timestamp") or []
    quotes = (result.get("indicators") or {}).get("quote") or []
    closes = (quotes[0].get("close") if quotes else None) or []
    # 配對時間戳與收市價，跳過收市為空的交易日。
    days = [
        (ts, c) for ts, c in zip(timestamps, closes)
        if c is not None
    ]
    if days and _session_open_bar(
            meta, days[-1][0],
            time.time() if now_ts is None else now_ts):
        days = days[:-1]
    if len(days) < 2:
        raise ValueError(f"有效收市價不足兩日（僅 {len(days)} 日）")
    (prev_ts, prev_close), (last_ts, close) = days[-2], days[-1]
    date = datetime.fromtimestamp(last_ts, tz=timezone.utc).strftime("%Y-%m-%d")
    return {
        "date": date,
        "close": round(float(close), 4),
        "prev_close": round(float(prev_close), 4),
        "currency": meta.get("currency") or "USD",
    }


def fetch_symbol_close(symbol: str) -> Dict:
    """取一個 Yahoo 符號的最近收市價。query1 失敗改試 query2；
    兩者皆失敗時拋錯（由 fetch_daily_closes 逐標的接住）。"""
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
        except Exception as e:  # 連線逾時／DNS 等：改試另一 host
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
    raise ValueError(f"{symbol} 取價失敗: {last_error}")


def _change_pct(close: float, prev_close: float) -> float:
    if not prev_close:
        return 0.0
    return round((close - prev_close) / prev_close * 100, 2)


def _entry(cfg: Dict, fetched: Dict) -> Dict:
    """把 config 的標的設定＋取回的收市價合成一條對照記錄。"""
    entry = {
        "symbol": cfg["symbol"],
        "name": cfg["name"],
        "close": fetched["close"],
        "prev_close": fetched["prev_close"],
        "change_pct": _change_pct(fetched["close"], fetched["prev_close"]),
        "currency": fetched.get("currency") or "USD",
    }
    if cfg.get("proxy"):
        entry["proxy"] = True
    if cfg.get("substitute"):
        entry["substitute"] = True
    if cfg.get("note"):
        entry["note"] = cfg["note"]
    return entry


def fetch_daily_closes(tickers: Optional[Dict] = None) -> Dict:
    """取全部板塊對照標的＋VIX 的最新收市價。

    回傳 {date, fetched_at, source, symbols, vix, errors}：
    symbols 以板塊代碼為 key；同一 Yahoo 符號只請求一次
    （現行三組符號各不同，無共用；若日後兩組共用同一符號，
    結果共用、註明各自帶）。單一標的失敗只記 errors，不影響其他。
    全部失敗時 symbols／vix 為空、date 為 None。
    """
    tickers = tickers if tickers is not None else MACRO_TICKERS
    fetched_at = datetime.now(timezone.utc).isoformat()
    # 先按 Yahoo 符號去重取價。
    by_symbol: Dict[str, Dict] = {}
    errors: Dict[str, str] = {}
    symbols_needed = sorted({cfg["symbol"] for cfg in tickers.values()})
    for symbol in symbols_needed:
        try:
            by_symbol[symbol] = fetch_symbol_close(symbol)
        except Exception as e:
            errors[symbol] = str(e)
        time.sleep(MACRO_FETCH_DELAY)
    # VIX 單獨取（不屬任何板塊）。
    vix_entry: Optional[Dict] = None
    vix_date: Optional[str] = None
    try:
        vix_fetched = fetch_symbol_close(MACRO_VIX["symbol"])
        vix_date = vix_fetched["date"]
        vix_entry = _entry(
            {**MACRO_VIX, "proxy": False, "substitute": False, "note": ""},
            vix_fetched,
        )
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
    """把一日宏觀結果寫入 data/macro/<YYYY-MM-DD>.json；
    同一日重跑覆寫同一檔。無 date（全部失敗）時不寫檔、回傳 None。"""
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
    """讀 data/macro/ 內最新一檔（按檔名日期排序）；缺檔或
    讀取／解析失敗時回傳 None，絕不拋錯。"""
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
    """pipeline 第 6 步的入口：取價 → 存檔。

    回傳 (data 或 None, status, reason)：status 為 "ok"（至少一標的
    取回並已存檔）或 "missing"（全部失敗／無檔可寫）；本函數本身
    絕不拋錯，pipeline 據此填 manifest，不令整體失敗。
    """
    try:
        data = fetch_daily_closes()
    except Exception as e:  # 防守：fetch 內部已逐標的接住，此處只防萬一
        return None, "missing", f"取價異常: {e}"
    if not data.get("symbols") and data.get("vix") is None:
        reason = "; ".join(
            f"{sym}: {msg}" for sym, msg in (data.get("errors") or {}).items()
        ) or "無可用標的"
        return None, "missing", reason
    path = save_macro(data, data_dir)
    if path is None:
        return None, "missing", "無交易日、無法存檔"
    missing = sorted(data.get("errors") or {})
    reason = (
        f"已存 {os.path.basename(path)}；缺失標的: {', '.join(missing)}"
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
