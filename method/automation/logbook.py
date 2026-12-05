"""在 logging/<日期>/log.md 加一行或更新一行（同一个记号同日只一行）——每日运行检查、搜索词周检共用。

格式见 logging/README.md：| 日期 | 问题 | 修复 / 未修 | 档案 |，问题以「N.」编号。
同日重跑：找含 mark 的那一行就地更新（编号不变），不重复加。
"""
import os
import re
from typing import Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROW = re.compile(r"^\| \d{2}-\d{2} \|")
NUM = re.compile(r"^\| \d{2}-\d{2} \| (\d+)\.")


def upsert_row(day: str, mark: str, problem: str, status: str, files: str,
               log_root: Optional[str] = None) -> str:
    """problem 不含编号与 mark 以外的格式；返回 log.md 路径。"""
    log_dir = os.path.join(log_root or os.path.join(ROOT, "logging"), day)
    os.makedirs(log_dir, exist_ok=True)
    path = os.path.join(log_dir, "log.md")
    s = open(path, encoding="utf-8").read() if os.path.exists(path) else \
        f"# {day}\n\n| 日期 | 问题 | 修复 / 未修 | 档案 |\n|---|---|---|---|\n"
    lines = s.split("\n")
    table = [i for i, ln in enumerate(lines) if ROW.match(ln)]
    nums = [int(m.group(1)) for m in (NUM.match(lines[i]) for i in table) if m]
    n = (max(nums) if nums else 0) + 1
    old = [i for i in table if mark in lines[i]]
    if old:
        m = NUM.match(lines[old[0]])
        n = int(m.group(1)) if m else n
    clean = lambda x: x.replace("|", "／").replace("\n", " ")
    row = f"| {day[5:]} | {n}. {mark}{clean(problem)} | {clean(status)} | {clean(files)} |"
    if old:
        lines[old[0]] = row
    elif table:
        lines.insert(table[-1] + 1, row)
    else:
        hdr = [i for i, ln in enumerate(lines) if ln.startswith("|---")]
        lines.insert((hdr[-1] + 1) if hdr else len(lines), row)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return path


if __name__ == "__main__":
    import sys
    # python3 method/automation/logbook.py 日期 记号 问题 状态 档案   （run_daily.sh 失败时用）
    if len(sys.argv) != 6:
        sys.exit("用法：logbook.py 日期 记号 问题 状态 档案")
    print(upsert_row(*sys.argv[1:]))
