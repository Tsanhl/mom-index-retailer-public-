#!/usr/bin/env python3
"""每日简讯发到用户选的地方（做法同 dashboard - macro 的 pipeline/alerts.py；用户 2026-12-04：「像 macro 那样，
Claude 直接、webhook 或其他，用户自己设」）。

设定档：~/.config/retail-investor-motive/notify.json（在仓库外，因为可能放链接或地址；Claude 不替用户填链接或密码）。
没有设定档时用默认 [claude, mac]。"methods" 可列多个，每个都发；发完在 method/automation/logs/messages.log 记一行。
方法（例子见 method/automation/notify.example.json）：
  none     只记 messages.log
  claude   只记 messages.log；简讯由 Claude 排程任务在它的对话里贴出（桌面 app 会提示任务完成；开了 Remote Control 也会推到手机）
  mac      Mac 通知（osascript）
  webhook  POST 到任意 webhook：{"url", "format": "discord" | "slack" | "json"}（Discord、Slack、Teams、n8n…）
  email    SMTP 发邮件：{"to", "user", "smtp_host", "smtp_port", 密码放环境变量 "password_env" 或档案 "password_file"，不放设定档}
  command  任意程序（如 signal-cli、Telegram 发送器）：{"argv": [...]}，{title}、{text} 会替换

  python3 method/automation/notify.py status          # 看现在发到哪
  python3 method/automation/notify.py test            # 用现在的方法发一条测试
  python3 method/automation/notify.py send 标题 内容   # run_daily.sh 用
"""
import json
import os
import smtplib
import subprocess
import sys
import urllib.request
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
SETTINGS = Path(os.environ.get("MOTIVE_NOTIFY_SETTINGS") or (Path.home() / ".config" / "retail-investor-motive" / "notify.json"))
LOG = HERE / "logs" / "messages.log"
DEFAULT_METHODS = [{"method": "claude"}, {"method": "mac"}]


def methods(settings_path: Optional[Path] = None) -> List[Dict]:
    try:
        s = json.loads(Path(settings_path or SETTINGS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return list(DEFAULT_METHODS)
    m = s.get("methods") if isinstance(s, dict) else s
    if not m:
        return list(DEFAULT_METHODS)
    return m if isinstance(m, list) else [m]


def _post(url: str, payload: Dict) -> None:
    req = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "retail-investor-motive"})
    urllib.request.urlopen(req, timeout=20).read()


def one(m: Dict, title: str, text: str) -> None:
    kind = m.get("method", "none")
    if kind in ("none", "claude"):
        return
    if kind == "mac":
        subprocess.run(["osascript", "-e", "on run argv", "-e",
                        'display notification (item 1 of argv) with title (item 2 of argv) sound name "Glass"',
                        "-e", "end run", text[:230], title[:60]], check=True, capture_output=True, timeout=20)
    elif kind == "webhook":
        url, fmt = m["url"], m.get("format", "json")
        _post(url, {"content": f"**{title}**\n{text}"[:1990]} if fmt == "discord"
              else {"text": f"*{title}*\n{text}"} if fmt == "slack" else {"title": title, "text": text})
    elif kind == "email":
        pw = os.environ.get(m.get("password_env") or "", "") or (
            Path(m["password_file"]).expanduser().read_text().strip() if m.get("password_file") else "")
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = title, m.get("from") or m.get("user"), m["to"]
        msg.set_content(text)
        with smtplib.SMTP_SSL(m.get("smtp_host", "smtp.gmail.com"), int(m.get("smtp_port", 465)), timeout=30) as s:
            s.login(m.get("user") or m.get("from"), pw)
            s.send_message(msg)
    elif kind == "command":
        subprocess.run([x.replace("{title}", title).replace("{text}", text) for x in m["argv"]],
                       check=True, capture_output=True, timeout=60)
    else:
        raise ValueError(f"不认识的方法 {kind!r}")


def send(title: str, text: str, settings_path: Optional[Path] = None,
         log_path: Optional[Path] = None) -> List[Tuple[str, Optional[str]]]:
    """每个方法都发；某个失败不影响其他。返回 [(方法, 错误或 None)]，并在 messages.log 记一行（不记链接、密码）。"""
    out = []
    for m in methods(settings_path):
        try:
            one(m, title, text)
            out.append((m.get("method", "none"), None))
        except Exception as e:  # noqa: BLE001 — 任何发送错误都只记下，不中断每日运行
            out.append((m.get("method", "none"), f"{type(e).__name__}: {str(e)[:160]}"))
    log = Path(log_path or LOG)
    log.parent.mkdir(parents=True, exist_ok=True)
    tag = ",".join(k + (f" 失败 {e}" if e else "") for k, e in out)
    with log.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now().isoformat(timespec='seconds')} [{tag}] {title} | {text.replace(chr(10), ' / ')}\n")
    return out


def status() -> int:
    ms = methods()
    print(f"设定档：{SETTINGS}（{'有' if SETTINGS.exists() else '没有，用默认'}）")
    for m in ms:
        k = m.get("method", "none")
        extra = {"webhook": f"format={m.get('format', 'json')}（链接已设）" if m.get("url") else "缺 url",
                 "email": f"to={'已设' if m.get('to') else '缺'}", "command": f"argv[0]={(m.get('argv') or ['?'])[0]}"}.get(k, "")
        print(f"- {k} {extra}".rstrip())
    return 0


def main(argv: List[str]) -> int:
    if argv[:1] == ["status"]:
        return status()
    if argv[:1] == ["test"]:
        res = send("散户态度（测试）", "测试简讯：发送方法正常。")
        print(res)
        return 0 if all(e is None for _, e in res) else 1
    if argv[:1] == ["send"] and len(argv) >= 3:
        res = send(argv[1], argv[2])
        for k, e in res:
            if e:
                print(f"简讯 {k} 发送失败：{e}", file=sys.stderr)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
