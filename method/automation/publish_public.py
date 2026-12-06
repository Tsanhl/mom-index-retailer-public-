#!/usr/bin/env python3
"""公开看板数据——用户 2026-12-05：「照这个方案做」；同日改为两个仓库：
每日只推私有仓库 origin（OWNER_REPO）；公开仓库只在用户说「发布公开」时由 release_public.py 更新。

本机看板是完整版（原帖原话、用户名、链接）；公开版只放占比和标签，不放任何帖子原文、作者、链接。
  docs/index.html                ← 复制 frontend/dashboard.html（同一份看板，读到 public=true 时显示公开版说明、隐藏原声）
  docs/data/dashboard_data.json  ← data/dashboard_data.json 去掉原话后的版本

  python3 method/automation/publish_public.py          # 只导出到 docs/
  python3 method/automation/publish_public.py --push   # 导出，只提交 docs/ 并推送
  （run_daily.sh 加 --daily：先读 .env，PUBLIC_SITE=0 就不导出不推送）

推送用 noreply 作者（不在公开提交里放邮箱）。别人下载仓库自己跑时，本机看板仍是完整版；
--daily 只在 origin 是原仓库（OWNER_REPO）时才导出、推送——别人的副本直接跳过（2026-12-05：
原本会每天在他们本机用原作者名义提交 docs/、推送失败、发「公开看板推送失败」简讯、git pull 时 docs/ 冲突）。
"""
import copy
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from typing import Dict, List

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "data", "dashboard_data.json")
OUT = os.path.join(ROOT, "docs")
PAGE = os.path.join(ROOT, "frontend", "dashboard.html")

DROP_KEYS = {"voices", "author", "url", "text", "title", "content", "word_hits"}   # 加上所有 *_quotes
RUN_KEEP = {"run_id", "started_at", "status", "total_posts", "sector_sum", "by_source", "missing_sources",
            "guba_missing_boards", "source_modes", "age_window", "dedup_cross_day", "macro_status",
            "alerts_fired", "alerts_enabled", "crawl_funnel", "xhs_missing_keywords"}
LEAK_MARKS = ("xiaohongshu.com/explore", "guba.eastmoney.com/news", "laohu8.com/post", "\"author\"", "/Users/")
PUBLIC_NOTICE = ("公开版：只放占比和标签，不放原帖原话、用户名和链接。"
                 "下载仓库、用自己的 Chrome 登录状态跑流程，本机看板就是含原话的完整版。")
PUBLIC_GUIDE = [   # 公开看板顶部「怎么用」（与 README「一页看懂」同一份文字，改时两处一起改）
    ('怎么抓', '用 Claude in Chrome 在你自己的 Chrome 读小红书搜索页、东方财富股吧；老虎社区和 Yahoo 收市价走公开接口。不用任何 API 或密钥，但小红书要你自己登录、滑块自己解，所以跑的时候 Mac、Chrome、Claude 桌面 app 要开着。'),
    ('会不会自己改进', '每天运行自动记 logging，程序出错由排程里的 Claude 当场修；每天记搜索词命中率和最常见的词；每周一次总检（搜索词周检＋词表全表）找出命中率低的搜索词、一周没命中的词。改词表、换搜索词、改门槛只提建议，要你同意才改。'),
    ('怎么算', '每帖按词表分冲进／逃出（已做 2 分、想做 1 分）、贪婪／恐慌、看多／看空；占比 ≥65% 冲进、≥55% 偏冲进、45–55% 拉锯，以此类推，不足 5 帖标样本不足。只算 7 天内、去重后的个人帖，新闻／教程／推广不计（币帖只在加密货币组计）；三项都最强且同向才报「极度看多／看空」。规则未经回测，不构成投资建议。'),
    ('GitHub 与公开看板', '仓库 github.com/Tsanhl/mom-index-retailer-public-（程序、说明、去掉原话的看板数据）；看板 https://tsanhl.github.io/mom-index-retailer-public-/，由原作者决定何时更新。下载后照 SETUP.md 设置，每天几点跑你自己定，本机看板是含原话、每天更新的完整版。'),
]
AUTHOR = "Retail Investor Motive <Tsanhl@users.noreply.github.com>"
OWNER_REPO = "tsanhl/mom-private-"   # 只有这个仓库（2026-12-05 起的私有仓库）的本机副本才推送公开看板
_OWNER_RE = re.compile(r"/" + re.escape(OWNER_REPO) + r"(\.git)?/?$")


def _strip(o):
    if isinstance(o, dict):
        return {k: _strip(v) for k, v in o.items() if k not in DROP_KEYS and not k.endswith("_quotes")}
    if isinstance(o, list):
        return [_strip(x) for x in o]
    return o


def public_view(d: Dict) -> Dict:
    out = _strip(copy.deepcopy(d))
    m = out.get("run_manifest")
    if isinstance(m, dict):
        out["run_manifest"] = {k: v for k, v in m.items() if k in RUN_KEEP}
        if m.get("collection_errors"):   # 错误讯息可能带路径：只说哪个来源出错
            out["run_manifest"]["collection_errors"] = {k: "出错" for k in m["collection_errors"]}
    out["public"] = True
    out["public_notice"] = PUBLIC_NOTICE
    out["public_guide"] = [{"title": h, "text": t} for h, t in PUBLIC_GUIDE]
    out["published_at"] = datetime.now().isoformat(timespec="seconds")
    leaks = [s for s in LEAK_MARKS if s in json.dumps(out, ensure_ascii=False)]
    if leaks:
        raise ValueError(f"公开数据仍含 {leaks}，不导出")
    return out


def export(src: str = SRC, out_dir: str = OUT, page: str = PAGE) -> str:
    with open(src, encoding="utf-8") as f:
        pub = public_view(json.load(f))
    os.makedirs(os.path.join(out_dir, "data"), exist_ok=True)
    path = os.path.join(out_dir, "data", "dashboard_data.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(pub, f, ensure_ascii=False, indent=1)
    shutil.copyfile(page, os.path.join(out_dir, "index.html"))
    open(os.path.join(out_dir, ".nojekyll"), "w").close()
    return path


def _git(args: List[str]) -> subprocess.CompletedProcess:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")   # 排程里没人能输入密码：要密码就直接失败，不卡住
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=120, env=env)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(["git", *args], 124, "", "git 超时（120 秒）")


def is_owner_repo(url: str = None) -> bool:
    """origin 是不是原仓库（https 或 ssh 写法都认）。别人下载的副本返回 False。"""
    if url is None:
        r = _git(["remote", "get-url", "origin"])
        url = r.stdout if r.returncode == 0 else ""
    return bool(_OWNER_RE.search((url or "").strip().lower().replace(":", "/")))


def push(day: str) -> str:
    """只提交 docs/（不碰其他档案），没变化就不提交。返回结果说明；失败抛 RuntimeError。"""
    _git(["add", "docs"])
    if _git(["diff", "--cached", "--quiet", "--", "docs"]).returncode == 0:
        return "公开看板没变化，不推送"
    name, email = AUTHOR.split(" <")
    r = _git(["-c", f"user.name={name}", "-c", f"user.email={email.rstrip('>')}",
              "commit", "-q", "-m", f"公开看板 {day}", "--", "docs"])
    if r.returncode:
        raise RuntimeError("提交失败：" + (r.stderr or r.stdout)[:200])
    r = _git(["push", "-q", "origin", "HEAD"])
    if r.returncode:
        raise RuntimeError("推送失败：" + (r.stderr or r.stdout)[:200])
    return "公开看板已推送"


def main(argv: List[str]) -> int:
    if "--daily" in argv:   # run_daily.sh 用：先读 .env，PUBLIC_SITE=0 就跳过
        sys.path.insert(0, ROOT)
        from collectors.common import load_dotenv
        load_dotenv()
        if os.environ.get("PUBLIC_SITE", "1").strip() == "0":
            print("公开看板已关（PUBLIC_SITE=0），跳过")
            return 0
        if not is_owner_repo():
            print("不是原仓库的副本（origin 不是 " + OWNER_REPO + "），不导出、不推送公开看板；本机看板照常")
            return 0
    path = export()
    print("公开数据已导出：" + os.path.relpath(path, ROOT))
    if "--push" in argv:
        try:
            print(push(datetime.now().strftime("%Y-%m-%d")))
        except RuntimeError as e:
            print(str(e), file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
