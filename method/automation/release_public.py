#!/usr/bin/env python3
"""发布到公开仓库（用户 2026-12-05：两个仓库分开；以后的更新全部先进私有仓库，公开仓库要用户说才更新）。

  私有仓库 origin ＝ github.com/Tsanhl/mom-private-（完整项目；每日运行、所有提交都推这里）
  公开仓库        ＝ github.com/Tsanhl/mom-index-retailer-public-（独立历史、noreply 作者；只在用户说「发布公开」时推）

做法：取私有仓库 HEAD 已提交的档案（不含未提交的改动），去掉 EXCLUDE（本机资料、logging 内容等），
复制到公开仓库的临时 clone（2026-12-05 用户：公开版不用放在 Mac 上——每次从 GitHub 临时 clone，推完即丢），
检查没有原帖原话、用户名、链接、本机用户名、个人邮箱，再用 noreply 作者提交；加 --push 才推送。

  python3 method/automation/release_public.py           # 预览：列出新增／更新／删除，不提交
  python3 method/automation/release_public.py --push    # 用户说「发布公开」后才用：提交并推送
  （--dir <资料夹> 可改用固定的本机资料夹，一般不用）

每日运行（run_daily.sh）不会调用本档：公开仓库只在用户说时更新。
"""
import argparse
import getpass
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from typing import Dict, Iterable, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PUBLIC_URL = "https://github.com/Tsanhl/mom-index-retailer-public-.git"
AUTHOR_NAME, AUTHOR_EMAIL = "Tsanhl", "Tsanhl@users.noreply.github.com"

# 不进公开仓库：本机运行资料、logging 内容（只留写法指南）、摘要、周检报告、运行输出、密钥档。
EXCLUDE_PREFIX = ("data/", "logging/", "method/automation/summaries/", "method/automation/logs/",
                  "method/automation/keyword_reviews/",
                  "method/backtest recording/")   # 2026-12-05 用户：回测记录只给私有（每周资料库在 data/ 下，已排除）
EXCLUDE_EXACT = {".env", "tests/test_backtest_recording.py"}
KEEP_EXACT = {"logging/README.md"}
# 公开看板数据里不能出现的东西（与 publish_public.LEAK_MARKS 同义）。
DATA_LEAK_MARKS = ("xiaohongshu.com/explore", "guba.eastmoney.com/news", "laohu8.com/post", "\"author\"",
                   "_quotes\"", "\"voices\"")


def excluded(path: str) -> bool:
    if path in KEEP_EXACT:
        return False
    return path in EXCLUDE_EXACT or path.startswith(EXCLUDE_PREFIX)


def personal_marks() -> List[str]:
    """本机用户名与 git 全域邮箱：运行时读取，不写进程序（程序本身会公开）。"""
    marks = []
    user = getpass.getuser()
    if user and len(user) >= 4:
        marks.append(user)
    r = subprocess.run(["git", "config", "--global", "user.email"], capture_output=True, text=True)
    email = (r.stdout or "").strip()
    if email and not email.endswith("users.noreply.github.com"):
        marks.append(email)
    return marks


def find_leaks(files: Dict[str, bytes], marks: Iterable[str]) -> List[str]:
    """返回「档案：问题」清单；空＝可以发布。"""
    out = []
    marks = [m for m in marks if m]
    for path, data in files.items():
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        low = text.lower()
        for m in marks:
            if m.lower() in low:
                out.append(f"{path}：含本机个人资料（用户名或邮箱）")
        if path == "docs/data/dashboard_data.json":
            for m in DATA_LEAK_MARKS:
                if m in text:
                    out.append(f"{path}：含 {m}（公开看板数据不能有原话、作者、链接）")
            if '"public": true' not in text:
                out.append(f"{path}：不是 publish_public.py 导出的公开版")
    return out


def _git(args: List[str], cwd: str, check: bool = True, text: bool = True) -> subprocess.CompletedProcess:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=text, env=env, timeout=180)
    if check and r.returncode:
        err = r.stderr if text else r.stderr.decode("utf-8", "replace")
        raise RuntimeError(f"git {' '.join(args[:2])} 失败：{err.strip()[:300]}")
    return r


def committed_files(repo: str = ROOT) -> Dict[str, Dict]:
    """私有仓库 HEAD 已提交的档案 → {path: {"data": bytes, "exec": bool}}（去掉 EXCLUDE）。"""
    out = {}
    tree = _git(["ls-tree", "-r", "-z", "HEAD"], repo).stdout
    for entry in filter(None, tree.split("\0")):
        meta, path = entry.split("\t", 1)
        mode, kind, sha = meta.split()
        if kind != "blob" or excluded(path):
            continue
        out[path] = {"data": _git(["cat-file", "blob", sha], repo, text=False).stdout, "exec": mode == "100755"}
    return out


def prepare_dir(public_dir: str) -> None:
    if not os.path.isdir(os.path.join(public_dir, ".git")):
        if os.path.exists(public_dir) and os.listdir(public_dir):
            raise RuntimeError(f"{public_dir} 已存在但不是 git 仓库，请先看一下再处理")
        _git(["clone", "-q", PUBLIC_URL, public_dir], os.path.dirname(public_dir))
    url = _git(["remote", "get-url", "origin"], public_dir).stdout.strip()
    if url.rstrip("/").removesuffix(".git").lower() != PUBLIC_URL.removesuffix(".git").lower():
        raise RuntimeError(f"{public_dir} 的 origin 是 {url}，不是公开仓库，停止")


def sync(files: Dict[str, Dict], public_dir: str) -> Dict[str, List[str]]:
    """把 files 写进公开仓库资料夹；删掉公开仓库里已不存在的档。返回 {added, changed, removed}。"""
    tracked = set(filter(None, _git(["ls-files", "-z"], public_dir).stdout.split("\0")))
    res = {"added": [], "changed": [], "removed": []}
    for path, f in sorted(files.items()):
        dest = os.path.join(public_dir, path)
        old = open(dest, "rb").read() if os.path.exists(dest) else None
        if old != f["data"]:
            os.makedirs(os.path.dirname(dest) or public_dir, exist_ok=True)
            with open(dest, "wb") as fh:
                fh.write(f["data"])
            res["changed" if old is not None else "added"].append(path)
        os.chmod(dest, 0o755 if f["exec"] else 0o644)
    for path in sorted(tracked - set(files)):
        _git(["rm", "-q", "-f", "--", path], public_dir)
        res["removed"].append(path)
    return res


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--push", action="store_true", help="提交并推送到公开仓库（用户说「发布公开」后才用）")
    ap.add_argument("--dir", default=None, help="公开仓库的本机资料夹（不填＝临时 clone，用完即丢）")
    a = ap.parse_args(argv)
    if a.dir:
        return release(a.dir, a.push)
    with tempfile.TemporaryDirectory(prefix="public-release-") as tmp:   # 临时 clone：GitHub 上都有，丢掉不损失
        return release(os.path.join(tmp, "repo"), a.push)


def release(public_dir: str, push: bool) -> int:
    if _git(["status", "--porcelain", "--untracked-files=no"], ROOT).stdout.strip():
        print("提醒：私有仓库有未提交的改动，这些不会发布（只发布已提交的 HEAD）")
    files = committed_files()
    leaks = find_leaks({p: f["data"] for p, f in files.items()}, personal_marks())
    if leaks:
        print("不发布：\n  " + "\n  ".join(leaks), file=sys.stderr)
        return 1
    prepare_dir(public_dir)
    res = sync(files, public_dir)
    head = _git(["rev-parse", "--short", "HEAD"], ROOT).stdout.strip()
    print(f"公开仓库：新增 {len(res['added'])}、更新 {len(res['changed'])}、删除 {len(res['removed'])}"
          f"（来源：私有仓库 {head}，{len(files)} 个档）")
    for k in ("added", "changed", "removed"):
        for p in res[k][:40]:
            print(f"  {k[0].upper()} {p}")
    if not push:
        print("预览完成，未提交、未推送（用户说「发布公开」后再加 --push）")
        return 0
    _git(["add", "-A"], public_dir)
    if _git(["diff", "--cached", "--quiet"], public_dir, check=False).returncode == 0:
        print("公开仓库没有变化，不提交")
        return 0
    day = datetime.now().strftime("%Y-%m-%d")
    _git(["-c", f"user.name={AUTHOR_NAME}", "-c", f"user.email={AUTHOR_EMAIL}",
          "commit", "-q", "-m", f"发布 {day}（私有仓库 {head}）"], public_dir)
    _git(["push", "-q", "origin", "HEAD:main"], public_dir)
    print("已推送到公开仓库 " + PUBLIC_URL)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
