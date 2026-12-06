"""
警报 — 极度看多／极度看空（严格），2026-12-04 用户：「extreme bull or bear and no conflicts」，选「严格」。

规则（整体、各板块、每只个股都看；不需新门槛，用现成的三项判断）：
  EXTREME_BULL 极度看多：态度「冲进」＋情绪「贪婪」＋看法「看多」——三项都是最强一级。
  EXTREME_BEAR 极度看空：态度「逃出」＋情绪「恐慌」＋看法「看空」。
  「偏…」「拉锯／分歧」「样本不足」任一项出现就不算（三项有冲突或帖太少）。
三项各自的门槛见 analyzer/flow.py（≥65% 冲进／贪婪／看多，<35% 逃出／恐慌／看空；不足 5 帖样本不足），规则未经回测。

缺来源不再是警报（同日改警报定义）：照样记 manifest missing_sources，写在看板运行资料、摘要与简讯的「问题」。
写 data/alerts_latest.json（本次）与 data/alert_history.jsonl（同日同对象同类型只记一次）。
看板「今日警报」、每日摘要与简讯显示。默认开；.env ALERTS_ENABLED=0 关。
"""
import json
import os
from datetime import datetime
from typing import Dict, List, Optional

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")

# 总开关（用户 2026-12-04 开启；2026-12-05 审查：默认改为开，下载者不设 .env 也与文件一致；.env 写 ALERTS_ENABLED=0 可关）。
ALERTS_ENABLED = os.environ.get("ALERTS_ENABLED", "1").strip() == "1"

RULES = {
    "EXTREME_BULL": {"name": "极度看多", "labels": ("冲进", "贪婪", "看多")},
    "EXTREME_BEAR": {"name": "极度看空", "labels": ("逃出", "恐慌", "看空")},
}


def _labels(flow: Optional[Dict]):
    if not flow:
        return None
    return (flow.get("label"), (flow.get("emotion") or {}).get("label"), (flow.get("stance") or {}).get("label"))


def _counts(flow: Dict) -> str:
    c = flow.get("counts") or {"rush": flow.get("rush"), "flush": flow.get("flush")}
    e, s = flow.get("emotion") or {}, flow.get("stance") or {}
    return (f"冲 {c.get('rush', 0)} : 逃 {c.get('flush', 0)}；贪婪 {e.get('greed', 0)} : 恐慌 {e.get('fear', 0)}；"
            f"看多 {s.get('bull', 0)} : 看空 {s.get('bear', 0)}")


def evaluate(targets: List[Dict], date: str) -> List[Dict]:
    """targets: [{"scope": "overall"|"sector"|"ticker", "key", "name", "flow"}]，flow 含 label／emotion／stance。"""
    out = []
    for t in targets:
        labels = _labels(t.get("flow"))
        for typ, rule in RULES.items():
            if labels == rule["labels"]:
                out.append({
                    "date": date, "type": typ, "scope": t["scope"], "key": t["key"], "name": t["name"],
                    "severity": "high",
                    "message": f"{t['name']}{rule['name']}：态度{labels[0]}、情绪{labels[1]}、看法{labels[2]}（{_counts(t['flow'])}）",
                })
    return out


def targets_from(flow_all: Optional[Dict], sector_flows: Dict[str, Dict], sector_names: Dict[str, str],
                 tickers: List[Dict]) -> List[Dict]:
    """把 pipeline 的整体、各板块、个股结果排成 evaluate 要的清单。个股的 rush／flush 在最外层。"""
    out = [{"scope": "overall", "key": "_all", "name": "整体（美股）", "flow": flow_all}] if flow_all else []
    out += [{"scope": "sector", "key": k, "name": sector_names.get(k, k), "flow": f} for k, f in sector_flows.items()]
    out += [{"scope": "ticker", "key": t["symbol"], "name": t["symbol"], "flow": t} for t in tickers or []]
    return out


def run_alerts(targets: List[Dict], data_dir: str = DATA_DIR, enabled: bool = ALERTS_ENABLED) -> List[Dict]:
    """评估 → 写 alerts_latest.json（本次）→ 当日未记过的（对象＋类型）追加到 alert_history.jsonl。"""
    if not enabled:
        print("  警报未启用（ALERTS_ENABLED=0），跳过")
        return []
    date = datetime.now().strftime("%Y-%m-%d")
    alerts = evaluate(targets, date)
    os.makedirs(data_dir, exist_ok=True)
    with open(os.path.join(data_dir, "alerts_latest.json"), "w", encoding="utf-8") as f:
        json.dump({"date": date, "alerts": alerts}, f, ensure_ascii=False, indent=2)
    hist = os.path.join(data_dir, "alert_history.jsonl")
    seen = set()
    if os.path.exists(hist):
        with open(hist, encoding="utf-8") as f:
            for ln in f:
                try:
                    a = json.loads(ln)
                except json.JSONDecodeError:
                    continue
                if a.get("date") == date:
                    seen.add((a.get("scope"), a.get("key"), a.get("type")))
    new = [a for a in alerts if (a["scope"], a["key"], a["type"]) not in seen]
    if new:
        with open(hist, "a", encoding="utf-8") as f:
            for a in new:
                f.write(json.dumps(a, ensure_ascii=False) + "\n")
    return alerts
