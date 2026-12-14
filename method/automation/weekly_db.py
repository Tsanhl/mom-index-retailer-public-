"""每周总检的资料库（用户 2026-12-13）：data/weekly review - database/

  <MM-DD-YYYY - MM-DD-YYYY>/            一周一个资料夹（周＝总检那天往前 7 天）
      1. precision recall/precision/     准确率周检：精确率样本与报告（accuracy.py）
      1. precision recall/recall/        准确率周检：召回率样本与报告
      2. vs market/report.md, note.txt   散户情绪 vs 实际涨跌（method/backtest recording/backtest.py weekly）
  index.md        一周一行：两份报告的一句话（build_index 每次重写）
  trend.md        每周每个规则版本一行的精确率／召回率；history.jsonl 是它的数字
  gold.csv        标过的帖（下周再抽到自动带入）

样本、标注和错例原文只在本机。私有仓库保留 index.md、trend.md、history.jsonl 和市场周报。
每周资料库不在 retention 的 raw／capture／macro 清理范围内。
"""
import json
import os
import sys
from datetime import date, datetime, timedelta
from typing import Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DB = os.path.join(ROOT, "data", "weekly review - database")
PR = "1. precision recall"
MARKET = "2. vs market"


LABELS = [("flow:rush", "冲进"), ("flow:flush", "逃出"), ("flow:ask", "在问"), ("emotion:greed", "贪婪"),
          ("emotion:fear", "恐慌"), ("stance:bull", "看多"), ("stance:bear", "看空")]


def _pct(x) -> str:
    return "—" if x is None else f"{x * 100:.0f}%"


def week_range(end: date, days: int = 7) -> Tuple[date, date]:
    return end - timedelta(days=days - 1), end


def week_folder(start: date, end: date) -> str:
    """用户 2026-12-13：资料夹名按周的起讫日（x/x/2026 - x/x/2026；档名不能有「/」，用「-」）。"""
    return f"{start.strftime('%m-%d-%Y')} - {end.strftime('%m-%d-%Y')}"


def part(end: date, name: str, days: int = 7, root: str = DB) -> str:
    """这一周某一份（PR／MARKET）的资料夹。"""
    return os.path.join(root, week_folder(*week_range(end, days)), name)


def _day(s) -> date:
    return s if isinstance(s, date) else datetime.strptime(str(s)[:10], "%Y-%m-%d").date()


def market_note(end, root: str = DB) -> str:
    return os.path.join(part(_day(end), MARKET, root=root), "note.txt")


def build_index(root: str = DB) -> str:
    """index.md：每周一行——准确率（这一周最后一次 score）＋回测一句话。"""
    hist = {}
    hp = os.path.join(root, "history.jsonl")
    if os.path.exists(hp):
        with open(hp, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    # 重算同一版本会原位更新 history.jsonl，文件行序不一定是评分顺序。
                    week = r["week"]
                    if r.get("scored_at", "") >= hist.get(week, {}).get("scored_at", ""):
                        hist[week] = r
    weeks = sorted((d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))) if os.path.isdir(root) else [],
                   key=lambda w: datetime.strptime(w[-10:], "%m-%d-%Y"), reverse=True)
    L = ["# 每周总检资料库", "", "一周一个资料夹：`1. precision recall`（规则判得准不准、漏多少）、`2. vs market`（散户情绪 vs 实际涨跌）。"
         "精确率／召回率逐次对照见 `trend.md`。", "",
         "准确率一栏是 精确率／召回率。", "",
         "| 周 | 准确率（这一周最后一次计分） | vs 实际涨跌 |", "|---|---|---|"]
    for w in weeks:
        h = hist.get(w)
        acc = (f"规则 {h.get('rules')}：" + "、".join(
                   f"{name} {_pct((h['m'].get(k) or {}).get('precision'))}／{_pct((h['m'].get(k) or {}).get('recall'))}"
                   for k, name in LABELS) if h and h.get("m")
               else ("有样本，待标" if os.path.isdir(os.path.join(root, w, PR)) else "—"))
        np_ = os.path.join(root, w, MARKET, "note.txt")
        mk = open(np_, encoding="utf-8").read().strip() if os.path.exists(np_) else "—"
        L.append(f"| {w} | {acc} | {mk} |")
    os.makedirs(root, exist_ok=True)
    path = os.path.join(root, "index.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return path


if __name__ == "__main__":
    # python3 method/automation/weekly_db.py note [YYYY-MM-DD]  → 这一周 vs market 一句话的路径（run_daily.sh 用）
    # python3 method/automation/weekly_db.py index               → 重写 index.md
    cmd = sys.argv[1] if len(sys.argv) > 1 else "index"
    if cmd == "note":
        print(market_note(sys.argv[2] if len(sys.argv) > 2 else date.today()))
    else:
        print(build_index())
