# 每日自动化 — 散户态度（唯一路线）

> 手动和定时运行共用下列流程。每日时刻由桌面任务设定，仓库本身不会启动排程。周检依附每日运行，抽样后须由代理标注、评分和汇报。

## 1. 唯一路线

```
[每天定时] Claude 桌面排程任务（Mac 开着、Claude 桌面 app 开着、Chrome 开着且已登录小红书）
  ① 启动收档器            python3 tools/capture_receiver.py（后台；已在跑就跳过：
                          lsof -nP -iTCP:8766 -sTCP:LISTEN 有输出＝已在跑）
  ② 看今天抓什么          python3 tools/crawl_plan.py   → 按 xhs 原顺序轮流搜四组（共 61 词），股吧按 guba 页数
  ③ 抓小红书（Chrome）    每天开新分页；先确认已登录（看到登录框＝缺来源，不代登录）；
                          tools/xhs_extract.js 的步骤，每词一次 → data/capture/<日>/xhs.json
  ③b 小红书评论区（同一分页，2026-12-13）  tools/xhs_comments.js：每组按赞数开前 3 篇帖（config XHS_COMMENT_NOTES），
                          读一级评论约 60 条＋帖子正文 → data/capture/<日>/xhs_comments.json（不记评论人名字和属地）
  ④ 抓股吧（Chrome）      新分页；按 tools/guba_extract.js 分批跑 PLAN，每批最多 8 页 → data/capture/<日>/guba.json
                          usNVDA、usAMD 各 3 页，usANT 6 页，其余默认各 2 页。遇身份核实立即停该来源。
                          （两个抓取函数换日会自动清空分页里昨天的行）
  ⑤ 生成草稿              bash method/automation/run_daily.sh --no-open --draft
        pipeline.py：读 ③④ 的抓取档 ＋ 老虎社区 HTTP → 7 天窗口 → 跨日去重 → 规则分析（态度／情绪／看法）
                     → 警报（极度看多／极度看空）→ 宏观收市价 → 看板数据 → 超过 7 天的资料移到废纸篓
        回测记录（私有本机才有）→ backtest.py record
        每周总检：距上次搜索词周检满 7 天（同日重跑刷新）→ backtest.py weekly（私有本机才有）→ keyword_review.py --log
                     （回测周报＋搜索词与词表周检，各在 logging 记一行；周检失败也记「搜索词周检失败」，不影响当日）
                     → accuracy.py sample --log：抽准确率周检样本（precision／recall），logging 记「准确率周检…待标」
                     （样本与回测在 data/weekly review - database/<周>/，搜索词报告在 method/automation/keyword_reviews/）
        publish_public.py --push --daily：公开看板（去掉原话）导出到 docs/，只提交 docs/ 并推送到私有仓库 origin
                     （失败：写进今天简讯「问题」、logging 记一行，今日结果照出；.env PUBLIC_SITE=0 关；
                      origin 不是原仓库〔别人下载的副本〕就整步跳过）
                     公开仓库不在每日路线里：用户说「发布公开」才跑 release_public.py --push（AGENTS.md 规则 12）
        summary.py ：写 summaries/<日>.md（完整）与 <日>.message.txt（简讯）；周检、推送等非致命失败写进「问题」
                     → 成功时先不发送。抓取受阻时用 --problem 补一句验证原因和影响，勿重复列吧名和词表。
                     → logging/<日>/log.md 记一行「每日运行检查」（有问题列问题；没问题写「无问题」）
                       和一行「每日搜索词与词表」（各组搜索词命中率平均／最高／最低、今天最常见的态度／看法／情绪词）
        看板服务没在跑就后台启动（http://127.0.0.1:8765/dashboard.html）
        任一步失败：简讯发「…失败」、logging 记「每日运行失败」，退出
        最后一行印到屏幕：「run_daily 完成：非致命问题 N 项…」或「run_daily 失败…」——排程任务看这一行
  ⑥ 汇报＋修                看 ⑤ 最后一行和 logging/<日>/log.md 里今天「未修」的行；
                          代理读完整摘要、核对样本和缺来源，按第 3 节补充解读并定稿发送一次，再贴出 summaries/<日>.message.txt 原文。
                          「问题」里是代码／流程问题的（失败、抓取出错）当场修、跑测试、重跑 ⑤，logging 另记一行「已修」；
                          抓取来源问题（滑块、身份核实）照写、不代解；有搜索词周检「建议加词」就列出问用户；
                          今天抽样成功就按第 5 节补齐 gold 并评分，即使待标为 0 也要评分。对比结果在简讯后单列。
```

某一步失败不会换路：没有抓取档的来源记**缺来源**（看板、摘要、简讯「问题」都写明），不补假数据、不当作零情绪。

## 2. 哪一步用 AI、哪一步要上网

| 步骤 | 谁做 | 用 AI？ | 要上网？ | 要登录？ |
|---|---|---|---|---|
| ① 收档器 | Python（本机 127.0.0.1:8766） | 否 | 否 | 否 |
| ② 抓取清单 | Python（读 config） | 否 | 否 | 否 |
| ③ 小红书 | Claude in Chrome（真实点击「最新」「一周内」、滚动、读卡片） | **要** | 要 | 要（用户自己的 Chrome；滑块验证由用户解） |
| ④ 股吧 | Claude in Chrome（在股吧页跑一段 JS） | **要**（开页、遇身份核实即停） | 要 | 通常不要；被拦时由用户自己登录／等解除 |
| ⑤ 老虎社区 | pipeline 里 HTTP | 否 | 要 | 否 |
| ⑤ 分类、看板、摘要、简讯、清理 | Python（规则与词表，同样输入同样结果） | 否 | 否 | 否 |
| ⑤ 宏观收市价 | pipeline 里 HTTP（Yahoo 公开接口） | 否 | 要（取不到只记缺失） | 否 |
| ⑤ 搜索词周检的数字 | Python | 否 | 否 | 否 |
| ⑥ 汇报、想新词、试抓新词、核对误判 | Claude | **要** | 视情况 | — |

离线时：①②⑤ 的分析部分照跑，③④ 与老虎、宏观抓不到 → 全记缺来源，摘要会写明。

## 3. 每天怎么收到结果（简讯；发到哪由用户设）

简讯在 `summaries/<日>.message.txt`。各板块一行，不留空行。极端警报紧跟标题，无警报或未启用时在标题标明。个股、解读、数据和缺来源提醒各占一行。以下为节选。

```
**散户态度 2026-12-14｜无极端警报**
**大盘** 冲进70%（29帖）｜贪婪1、恐慌2（样本少）｜看空80%（4/5）
**个股** NVDA 冲进88%（13帖）｜AMD 1买1卖（样本少）｜ANT 2买0卖（样本少）
**Agent 解读** 大盘买入表态居多，但谈及后市的5帖中有4帖看空。
**数据** 采集1,407，去重新增665｜态度72、情绪14、看法22
```

**代理定稿**　先读当天完整摘要，确认运行编号、样本数和来源。按当天数据只写一句解读，尽量在 35 字内，优先说明买卖与看法或情绪的差异，个股可对照同板块。不同指标可能来自不同帖子，不推断同一人抄底、实际成交或未来涨跌。样本不足时说明限制。不要带原帖、账号、链接。用一个 `--insight`，替换下面的运行编号和解读。

```bash
python3 method/automation/summary.py --finalize RUN_ID --insight '一句解读'
```

定稿只替换本轮草稿标记，保留周检和缺来源提醒，按本机通知配置发送。查看退出码和 `logs/messages.log`，部分渠道失败时说明失败渠道，避免重复发送。定稿后不能对同一份文件再次定稿。只预览时用 `--quiet` 配合 `--out-dir` 指向临时目录。单独运行脚本未传 `--draft` 时直接发送统计版，不会自动生成代理意见。

**发到哪**（同 dashboard - macro 的做法）：设定档 `~/.config/retail-investor-motive/notify.json`（在仓库外，可放链接；没有就用默认）。
`methods` 可列多个，每个都发，某个失败不影响其他；每次发送在 `method/automation/logs/messages.log` 记一行（不记链接）。

| 方法 | 结果 | 要填 |
|---|---|---|
| `claude`（默认） | 排程任务跑完，Claude 在该任务的对话里贴出简讯；桌面 app 提示完成（开 Remote Control 也推到手机） | 无 |
| `mac`（默认） | Mac 通知 | 无 |
| `webhook` | POST 到 Discord／Slack／Teams／n8n…（`format`: discord／slack／json） | `url`（用户自己填） |
| `email` | SMTP 邮件 | `to`、`user`、`smtp_host`；密码放环境变量 `password_env` |
| `command` | 跑任意程序（signal-cli、Telegram 发送器…），`{title}`、`{text}` 会替换 | `argv` |
| `none` | 只记 messages.log | 无 |

参见 [Discord Webhook 设置与测试](../SETUP.md#discord-webhook)。[通知示例](automation/notify.example.json) 中只有 `methods` 数组内的渠道会启用，真实地址只填入仓库外的本机配置。

另外还有：看板 http://127.0.0.1:8765/dashboard.html（`run_daily.sh` 会确保服务在跑）；完整摘要 `summaries/<日>.md`（含原文，只在本机）。

## 4. 排程（用户给时间后建）

用 **Claude 桌面排程任务**（抓取要 Claude in Chrome，只有它能每天自动做 ③④）。用户说「每天 HH:MM」，Claude 用排程工具建：
cron `MM HH * * *`（本机时间），taskId `retail-investor-motive-daily`，指令如下（建任务时把 <本项目资料夹的绝对路径> 换成本机路径）。改时间只改排程；改流程只改本档，不改指令。

```
在 <本项目资料夹的绝对路径> 做每日「散户态度」更新。
先读 method/AGENTS.md，再严格照 method/automation.md 第 1 节 ①–⑥ 做。
遇小红书滑块或股吧身份核实：存档、停止该来源、照跑后面的步骤，简讯「问题」会写明（不代解验证码、不代登录）。
第 ⑤ 步之后看它最后一行和 logging/<今天>/log.md 里今天「未修」的行：代码／流程问题当场修、跑测试、重跑第 ⑤ 步，
并在 logging/<今天>/log.md 记一行。按第 3 节读摘要并定稿发送一次，然后在本对话贴出 method/automation/summaries/<今天>.message.txt 的原文并给出完整摘要路径。
周检日完成第 5 节的标注和评分，单列对比、问题、报告位置及下次复核计划。
不改门槛、词表、搜索词（要改先问用户）。
```

**第一次排程前（一次）**：排程任务没人在旁边按「允许」，权限要先给好，否则第一次就会停在权限提示：
1. 先手动跑一次完整流程（SETUP.md 第 3 节），过程中出现的权限都按「允许」并选「总是允许」：
   Bash（python3、bash run_daily.sh、lsof）、Claude in Chrome 的网站（rednote.com、guba.eastmoney.com、127.0.0.1:8766）。
2. 确认 Chrome 的小红书保持登录（登录过期＝当天小红书缺来源，不代登录）。
3. 再说「每天 HH:MM 跑」建排程；建好后可在排程里点「立即运行」试一次。

- 建议时间：北京时间早上 6 点以后（美股收市后，宏观对照才是当日收市价）。
- 桌面 app 没开或 Mac 睡眠时不会跑（补不补跑看桌面 app 的排程设定，未实测）；漏掉的那天不会补抓——7 天窗口与跨日去重会接上，看板与摘要照常。
- 抓取跨过午夜时，收档器按存档时间分日（同一天的抓取请在午夜前完成）。

## 5. 搜索词与词表：每天记录、每周总检、改了就记

先分清三种「关键词」（2026-12-14 说明）：搜索词只有小红书用（`config.SEARCH_KEYWORDS` 只有 `xiaohongshu` 一组，代码没有个数上限）；股吧按吧、老虎按代码抓，不是搜索词，资料行里的 `keyword` 栏位装的是吧代码／股票代码；分类词表（`analyzer/flow_keywords.json`、`analyzer/keywords.json`）三个来源共用。本节的「搜索词周检」只判小红书搜索词，股吧／老虎只列吧／代码的帖数与命中。

- **试用和复核**：每轮按美股大盘、半导体、Anthropic、加密货币各取一词，组内按配置排序。第 4、6、8 轮共 12 个试用词，按现有命中率规则参加周检。周检时一并查看最近 7 天完整摘要中 usNVDA、usAMD 第 3 页的新增帖数，未收齐的天数单列，不自动改页数。
- **每天**（用户 2026-12-06：每天记搜索词，持续改进）：logging 记一行「每日搜索词与词表」，摘要第 5 段同一份——
  各组小红书搜索词「含看法」命中率（今天 ≥5 帖的词：平均、最高、最低），和今天最常见的态度／看法／情绪词（`dashboard_data.json` 的 `word_hits`，公开版不带）。
  另外摘要「问题」段列出今天「含看法」<10% 的词（≥10 帖才列）——只标出，不换。一天一个词只有几十帖，起伏大。
- **每周总检**（用户 2026-12-04 选每周；2026-12-06：回测＋搜索词＋词表全表同一天）：`run_daily.sh` 距上次满 7 天先跑回测周报（私有本机才有），再跑 `keyword_review.py --log`：
  合 7 天小红书抓取档，每个词搜回的帖都算在该词下，用现行词表重算；
  在用的词 ≥20 帖且「含看法」<10% →「建议加词」；停用的词 ≥20 帖且 ≥15% →「可换回」；在用但一周没帖 →「一周没帖」。
  报告还列**词表全表**：态度、看法、情绪每个词表的每个词一周命中几帖，0 次的词列在一起（只列出，删不删、加不加由用户决定）；开头带本周回测一句话。
  报告写 `method/automation/keyword_reviews/<日期>.md`，并在 `logging/<日期>/log.md` 记一行「搜索词周检…未修（等用户决定）」（同日重跑只更新那一行）；当天简讯带一句「搜索词周检：建议加词 N 个」。
- **加词**（用户 2026-12-13：「意思一样的两个都留，换上新词、原词也留，能多抓到东西」）：命中低的词**不删**，Claude 汇报「建议加词」的词，
  并提同组同意思、按高命中写法（动作／问句：被套、止盈、亏了、还能买吗）的新词（或「可换回」的旧词）；**用户同意才加**到 `config.SEARCH_KEYWORDS`，
  改完在 logging 另记一行（加了什么、根据哪份周检）。股吧冷清的吧、老虎冷清的代码也一样：原有的留，只加活跃的（先看第一页 7 天几帖）。
- **每周总检资料库**（用户 2026-12-13）：`data/weekly review - database/`，一周一个资料夹（`MM-DD-YYYY - MM-DD-YYYY`），里面两份：
  - `1. precision recall/`：准确率周检（下面），`precision/`、`recall/` 各一份 `sample.csv`、`report.md`；
  - `2. vs market/`：回测周报 `report.md`（散户情绪 vs 实际涨跌：先列「这一周」，再列累积的全部记录）＋一句话 `note.txt`（当天摘要带上）。
  - 根目录：`index.md`（一周一行：准确率最后一次计分＋回测一句话）、`trend.md`、`history.jsonl`、`gold.csv`。路径都由 `weekly_db.py` 管。
  - git：只有数字的 `index.md`、`trend.md`、`history.jsonl`、各周 `2. vs market/` 入私有仓库；含帖子原话的 `1. precision recall/`、`gold.csv` 只在本机；公开仓库都不带。
- **准确率周检**（用户 2026-12-13：精确率、召回率；与每周总检同一天）：看词表判得准不准、漏了多少。
  - `accuracy.py sample` 从这一周的帖（范围同搜索词周检，用现行词表重算；小红书评论区也抽）抽两份样本：
    precision＝规则判成冲进／逃出／在问／贪婪／恐慌／看多／看空的帖各随机 ≤25 帖；recall＝全部帖随机 150 帖。
  - Claude 照 `method/AGENTS.md`「什么算、什么不算」在 `sample.csv` 填 `gold_flow`／`gold_emotion`／`gold_stance`
    （取值见 `accuracy.py` 开头；以前各周标过的同一帖自动带入），再跑 `accuracy.py score --log`。
  - 报告（`<这一周>/1. precision recall/`）：`precision/report.md`（每个标签判对几成，**全部误判原文**）、
    `recall/report.md`（估计召回率＝判对的 ÷（判对的＋估计漏掉的），**全部漏判原文**）。
  - **一周一周对照**：`trend.md`（每次 score 一行：周、规则版本、各标签 P／R、改了什么；数字来自 `history.jsonl`）。
  - **代理交付**：对两个样本按原文独立标注，同一帖保持一致。运行 `python3 method/automation/accuracy.py score --end YYYY-MM-DD --log`（日期填本次周检结束日）。检查退出码、当周两份报告、`index.md` 和 `trend.md`。无样本、标注不齐或评分失败时写明原因，不用历史结果代替本周。
  - **对比与计划**：在任务对话的简讯原文后单列周起止日、规则版本、两个样本量、七个标签的 P 和估计 R。与上一周末次评分比较，列出百分点变化和版本差异。若同周改过规则，另与同周改前分开比。没有上一周数据写「无上周基线」，无分母写「—」。说明缺来源和小样本，给出两份报告与趋势文件路径、主要误判和漏判、下一周要验证的事项。不得把分类召回率当作采集覆盖率。
  - **改进的方法**（用户 2026-12-13：以后就照这个改）：score 记「改前」→ 看误判、漏判原文，Claude 提改词表建议，**用户同意才改**
    （规则 7），改了记 logging → 再跑 `sample`（precision 按新规则重抽，recall 不变，标过的自动带入，只标新抽到的）→ 标 →
    `score --note "改了什么"` 记「改后」。同一份样本改完再测会偏高（照着错例改的）；真正的效果看下一周新样本那一行。
- 门槛 20 帖／10%／15% 是建议值（`keyword_review.py` 顶部），用户可改；准确率样本数 25／150 在 `accuracy.py` 顶部。

## 6. 摘要内容（`method/automation/summaries/<日期>.md`）

- 开头：运行资讯、**抓取总数**（抓回 → 有效 → 今天新帖 → 有表态）。
0. **一句话**：有警报先列（极度看多／极度看空）；整体＋各组的「态度，情绪，看法」；三项方向不一致时加一句说明。
1. **整体**（美股各组合并，加密货币不算）：态度（冲进／逃出）、情绪（贪婪／恐慌）、看法（看多／看空）＋原文。
2. **各板块**：美股大盘、美股半导体、Anthropic、加密货币（下列 BTC、ETH 两个子项，各带占比与原文）。
3. **个股**：NVDA、AMD、ANT、BTC、ETH 等组内代码排前，再列组外热门代码。
4. **问题**：缺来源、股吧没抓到的吧、小红书没帖的搜索词（中途停）、抓取出错（含老虎社区连不上）、周检／推送等非致命失败、
   今天命中率偏低的搜索词；跨板块重复帖数另作说明。
5. **搜索词与词表**：同 logging「每日搜索词与词表」那一行（不进简讯）。
6. **每周检查**（有才列）：回测一句话、搜索词周检一句话。完整摘要和简讯在评分前生成，评分结果另见第 5 节的周检资料库、日志和任务对话。

**评论区**（2026-12-13）：整体与各组在「看法」之后多一行「评论区（N 篇热帖、M 条评论，单独算）」：评论的冲进／逃出、情绪、看法帖数，
再列情绪最强的评论（贪婪、恐慌各 2 条）。评论**不并进**上面三项的占比（一篇热帖几十条评论会压过别的帖），只在完整摘要与看板，不进简讯。

**简讯**按第 3 节排版。买卖列加权占比与有方向的帖数，情绪和市场看法列占比与条数。样本不足只给条数。加密货币同一行列 BTC、ETH，合计与唯一有数据的币种相同时不重复。暂无的指标省略，整组都没有时写「暂无」。数据质量列采集量、过滤去重后新增量、三项帖数和缺来源等提醒。具体搜索词、原帖和回测留在完整摘要。

## 7. 档案

| 档案 | 作用 |
|---|---|
| `tools/capture_receiver.py` | 收档器（127.0.0.1:8766），Chrome 抓到的行经 `capture.html` 交给它写 `data/capture/<日>/` |
| `tools/crawl_plan.py` | 印出今天的小红书词表与股吧 PLAN（来自 config） |
| `tools/xhs_extract.js`、`tools/xhs_comments.js`、`tools/guba_extract.js` | Chrome 抓取的步骤与页内函数（小红书搜索、小红书评论区、股吧） |
| `method/automation/run_daily.sh` | 后半段：pipeline → 周检（满 7 天）→ 摘要＋简讯＋logging → 看板服务；失败也发简讯、记 logging；输出写 `logs/<日期>.log` |
| `method/automation/summary.py` | 读 `data/dashboard_data.json` 写摘要与简讯档、发简讯、记「每日运行检查」（`--no-open` 不打开档，`--quiet` 只写档） |
| `method/automation/notify.py`、`notify.example.json` | 简讯发送（设定档 `~/.config/retail-investor-motive/notify.json`）；`status`／`test`／`send` |
| `method/automation/logbook.py` | 在 `logging/<日>/log.md` 加或更新一行（同记号同日一行）；每日运行检查、周检、失败共用 |
| `method/automation/keyword_review.py` | 搜索词与词表周检（每周总检的后半；词表全表） |
| `method/automation/accuracy.py` | 准确率周检：抽 precision／recall 样本、gold 标完后算精确率与召回率 |
| `method/automation/weekly_db.py` | 每周总检资料库的路径（周资料夹、`1. precision recall`、`2. vs market`）与 `index.md` |
| `data/weekly review - database/` | 每周总检资料库（第 5 节）：每周的准确率样本与报告、回测周报；`index.md`、`trend.md` 一周一周对照 |
| `method/automation/publish_public.py` | 每日：看板去掉原话导出到 `docs/`，只推私有仓库 origin |
| `method/automation/release_public.py` | 用户说「发布公开」才用：已提交的档去掉本机资料，同步到公开仓库（先预览，`--push` 才推） |
| `method/automation/summaries/`、`logs/` | 每日摘要与简讯、运行输出与 messages.log（`.gitignore` 排除） |
| `method/automation/keyword_reviews/` | 每周周检报告 |

## 8. 限制

- Mac 睡眠、Chrome 或 Claude 桌面 app 没开时，排程不会跑。
- 小红书滑块、股吧身份核实要用户本人处理；当天该来源只有部分或没有数据（摘要写明）。
- 美股收市在北京时间早上 5 点（夏令时 4 点）；排在之后，宏观对照才是当日收市价。
