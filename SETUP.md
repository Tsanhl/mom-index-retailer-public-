# 启用指南：下载后怎么让流程跑起来

下载（clone）本仓库只拿到**程序、设定、词表和说明**（这是原作者私有仓库去掉本机资料后的副本，由原作者决定何时更新）。流程不会自己开始：抓取要用你自己的 Chrome 和 Claude，
每天几点跑也由你自己定。照下面做一次就好。

## 1. 要准备的东西

| 东西 | 为什么 |
|---|---|
| Mac | `run_daily.sh` 用 macOS 的 `date`、清理旧资料移到 `~/.Trash` |
| Python 3（3.9 以上） | 跑 pipeline；只依赖 `requests` |
| Claude 桌面 app（Code） | 每天由 Claude 照 `method/` 的说明跑整条流程、建排程 |
| Chrome ＋ Claude in Chrome 扩展 | 抓小红书、股吧（扩展要跟桌面 app 用同一个账号登录） |
| 你自己的小红书账号（在 Chrome 登录） | 小红书搜索要登录；遇到滑块验证由你自己解，Claude 不代解 |

股吧通常不用登录；老虎社区、Yahoo 收市价由程序直接读，不用登录、不用密钥。

## 2. 下载与安装（一次）

```bash
git clone https://github.com/Tsanhl/mom-index-retailer-public-.git
cd mom-index-retailer-public-
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python3 -m unittest discover -s tests      # 全部应通过（不连网）
```

可选：
- `cp .env.example .env`：改时间窗口、页数、警报开关（不填就用 `config.py` 的默认值）。
- 默认在 Claude 对话和 Mac 通知里查看简讯。可选 [Discord Webhook](#discord-webhook)，Slack 和邮件设置见 [每日自动化第 3 节](method/automation.md)。

运行 `python3 tools/crawl_plan.py` 检查采集清单。默认小红书 61 词，四组轮流搜索，评论区每组前 3 篇。股吧 NVDA、AMD 各 3 页，ANT 6 页，其他吧使用 `GUBA_PAGES`（默认 2 页）。

### Discord Webhook

公开看板只展示结果。要把精简日报发到自己的频道，请在本机安装项目后设置。每天自动运行还要完成第 4 节的排程。

1. 准备目标频道的 Discord Webhook 地址。在项目根目录运行以下命令。已有配置会保留。

   ```bash
   mkdir -p ~/.config/retail-investor-motive
   cp -n method/automation/notify.example.json ~/.config/retail-investor-motive/notify.json
   chmod 600 ~/.config/retail-investor-motive/notify.json
   nano ~/.config/retail-investor-motive/notify.json
   ```

2. 只发 Discord 时，可将本机文件内容替换为下方配置，换掉 `url` 的占位文字。若保留其他通知，只把 webhook 对象加入原有的 `methods` 数组。`_other_examples` 仅供参考，里面的渠道不会启用。用 Ctrl+O、回车保存，再按 Ctrl+X 退出。请勿将真实地址写入仓库、截图或聊天。

   ```json
   {
     "methods": [
       {"method": "webhook", "format": "discord", "url": "在本机填入自己的完整 Webhook 地址"}
     ]
   }
   ```

3. 检查启用的渠道。输出应包含 `webhook format=discord`。确认后运行测试命令，每个已配置渠道都会收到测试消息。

   ```bash
   python3 method/automation/notify.py status
   python3 method/automation/notify.py test
   ```

测试只发送测试文字。正式日报按板块各列一行，代理定稿时附一句解读，末尾列数据量和缺来源提醒。完整摘要及原帖留在本机。要停用 Discord，从 `methods` 删除 webhook 对象。要关闭全部推送，可设置 `"methods": [{"method": "none"}]`。

## 3. 先手动跑一次

在 Claude 桌面 app 打开这个资料夹，对 Claude 说：

> 照 method/AGENTS.md 和 method/automation.md 第 1 节，跑一次今天的每日更新。

Claude 会：启动收档器 → 在你的 Chrome 抓小红书、股吧 → `bash method/automation/run_daily.sh --no-open --draft`
（分析、看板、摘要、简讯草稿、logging）→ 读摘要，补充解读后按每日流程第 3 节定稿发送一次，在对话里贴出今天的简讯。看板：http://127.0.0.1:8765/dashboard.html

## 4. 每天自动跑（时间你自己定）

先照 `method/automation.md` 第 4 节「第一次排程前」把权限给好（排程时没人按「允许」）：手动跑第 3 节时，Bash 与
Chrome 网站（rednote.com、guba.eastmoney.com、127.0.0.1:8766）的权限都选「总是允许」，并确认小红书保持登录。
然后对 Claude 说「**每天 HH:MM 跑**」（例如 06:30），它会照第 4 节建一个 Claude 桌面排程任务：到点自动抓取 → 分析、更新看板
→ 生成完整摘要、简讯草稿并记日志，代理补充解读后定稿发送。满 7 天的运行还会抽样，代理标注并评分后在对话补充周检对比。输出位置和复核计划见 [README](README.md#结果和下一步)。
- 建议北京时间早上 6 点以后（美股收市后，收市价对照才是当天的）。
- 到时间 Mac 要开着、Claude 桌面 app 和 Chrome 要开着且已登录小红书；睡眠时不会跑，app 下次打开会补跑。
- 改时间只改排程，不改程序。

## 5. 下载后和原作者的本机有什么不同

| 项目 | 你的副本 |
|---|---|
| 分类规则、门槛、词表、搜索词 | 一样（同样的帖得到同样的结果） |
| `data/`（抓取档、raw、去重记录、警报历史） | 从空的开始；头几天 7 天窗口和每周搜索词周检资料较少 |
| `logging/` 每日问题表、摘要、周检报告 | 只在你本机，不上传（`.gitignore` 排除；资料夹会自动建） |
| 公开看板（GitHub Pages） | 不会推送：`publish_public.py` 只在 origin 是原仓库时才推，你的副本整步跳过 |
| 排程 | 没有，要你自己建（第 4 节） |

想要你自己的公开看板：把 `method/automation/publish_public.py` 的 `OWNER_REPO`、`AUTHOR` 改成你的仓库和 noreply 邮箱，
在 GitHub 打开 Pages（来源 `docs/`）。公开版只放占比和标签，不放原帖原话、用户名、链接。

## 6. 规则（请照做）

- 不代解验证码、不代登录：遇小红书滑块、股吧身份核实，该来源当天记「缺来源」，不补假数据。
- 密钥只放本机 `.env`；不要提交 `data/`、`.env`、Cookie、含个人信息的截图或日志。
- 改门槛、词表、搜索词前先看 `method/AGENTS.md` 的规则；每个问题、每次改动记 `logging/<日期>/log.md`。

本项目只作研究与学习，回测仍在积累样本，不构成投资建议。
