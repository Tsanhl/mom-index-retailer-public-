# 每日自动化 — 散户态度（唯一路线）

> 状态（2026-12-04）：路线、简讯、自动记 logging 都已做好、可手动跑；**排程时间未定**——用户给时间（如每天 06:30），
> Claude 照第 4 节建 Claude 桌面排程任务，就全自动。
> 2026-12-04 用户：「只要一条路」——抓取要 AI（Claude in Chrome），所以整条路就交给 Claude 排程任务；
> 股吧 HTTP 后备、「用今日较早 raw 补」、不经 agent 单独排程 `run_daily.sh` 都已拿掉。

## 1. 唯一路线

```
[每天定时] Claude 桌面排程任务（Mac 开着、Claude 桌面 app 开着、Chrome 开着且已登录小红书）
  ① 启动收档器            python3 tools/capture_receiver.py（后台；已在跑就跳过：
                          lsof -nP -iTCP:8766 -sTCP:LISTEN 有输出＝已在跑）
  ② 看今天抓什么          python3 tools/crawl_plan.py   → 小红书词表 xhs、股吧 PLAN guba（都来自 config.py）
  ③ 抓小红书（Chrome）    每天开新分页；先确认已登录（看到登录框＝缺来源，不代登录）；
                          tools/xhs_extract.js 的步骤，每词一次 → data/capture/<日>/xhs.json
  ④ 抓股吧（Chrome）      新分页；tools/guba_extract.js 的步骤，PLAN 一次跑完 → data/capture/<日>/guba.json
                          （两个抓取函数换日会自动清空分页里昨天的行）
  ⑤ 后半段（一条命令）    bash method/automation/run_daily.sh --no-open
        pipeline.py：读 ③④ 的抓取档 ＋ 老虎社区 HTTP → 7 天窗口 → 跨日去重 → 规则分析（态度／情绪／看法）
                     → 警报（极度看多／极度看空）→ 宏观收市价 → 看板数据 → 超过 7 天的资料移到废纸篓
        回测记录（私有本机才有）→ backtest.py record
        每周总检：距上次搜索词周检满 7 天（同日重跑刷新）→ backtest.py weekly（私有本机才有）→ keyword_review.py --log
                     （回测周报＋搜索词与词表周检，各在 logging 记一行；周检失败也记「搜索词周检失败」，不影响当日）
        publish_public.py --push --daily：公开看板（去掉原话）导出到 docs/，只提交 docs/ 并推送到私有仓库 origin
                     （失败：写进今天简讯「问题」、logging 记一行，今日结果照出；.env PUBLIC_SITE=0 关；
                      origin 不是原仓库〔别人下载的副本〕就整步跳过）
                     公开仓库不在每日路线里：用户说「发布公开」才跑 release_public.py --push（AGENTS.md 规则 12）
        summary.py ：写 summaries/<日>.md（完整）与 <日>.message.txt（简讯）；周检、推送等非致命失败写进「问题」
                     → notify.py 把简讯发到用户选的地方（第 3 节）
                     → logging/<日>/log.md 记一行「每日运行检查」（有问题列问题；没问题写「无问题」）
                       和一行「每日搜索词与词表」（各组搜索词命中率平均／最高／最低、今天最常见的态度／看法／情绪词）
        看板服务没在跑就后台启动（http://127.0.0.1:8765/dashboard.html）
        任一步失败：简讯发「…失败」、logging 记「每日运行失败」，退出
        最后一行印到屏幕：「run_daily 完成：非致命问题 N 项…」或「run_daily 失败…」——排程任务看这一行
  ⑥ 汇报＋修                看 ⑤ 最后一行和 logging/<日>/log.md 里今天「未修」的行；
                          Claude 在排程任务的对话里贴出今天的简讯（summaries/<日>.message.txt 原文）；
                          「问题」里是代码／流程问题的（失败、抓取出错）当场修、跑测试、重跑 ⑤，logging 另记一行「已修」；
                          抓取来源问题（滑块、身份核实）照写、不代解；有搜索词周检「建议换」就列出问用户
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

简讯（`summaries/<日>.message.txt`，几行）：

```
散户态度 2026-12-06（% ＝该方向占比）
🔔 警报：…                      ← 只在有极度看多／极度看空时（三项都是最强一级）
整体（美股）：拉锯（冲进 48%），情绪分歧（贪婪 52%），看法看多 67%
美股大盘：拉锯（冲进 52%），情绪分歧（贪婪 46%），看法看多 67%
美股半导体：冲进 68%，情绪偏贪婪 57%，看法看多 70%
Anthropic：逃出 69%，情绪分歧（贪婪 50%），看法看多 66%
加密货币：逃出 80%，情绪恐慌 80%，看法看空 73%
  · BTC：逃出 90%，…
  · ETH：帖太少（…）
个股：NVDA 冲进 65%；AMD …；ANT 逃出 67%
⚠️ 提醒：…                      ← 只在要处理时：缺来源、抓取出错、周检建议换词、推送失败
```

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

```bash
mkdir -p ~/.config/retail-investor-motive && cp method/automation/notify.example.json ~/.config/retail-investor-motive/notify.json   # 再改 methods
python3 method/automation/notify.py status    # 看现在发到哪
python3 method/automation/notify.py test      # 发一条测试
```

另外还有：看板 http://127.0.0.1:8765/dashboard.html（`run_daily.sh` 会确保服务在跑）；完整摘要 `summaries/<日>.md`（含原文，只在本机）。

## 4. 排程（用户给时间后建；之后全自动）

用 **Claude 桌面排程任务**（抓取要 Claude in Chrome，只有它能每天自动做 ③④）。用户说「每天 HH:MM」，Claude 用排程工具建：
cron `MM HH * * *`（本机时间），taskId `retail-investor-motive-daily`，指令如下（建任务时把 <本项目资料夹的绝对路径> 换成本机路径）。改时间只改排程；改流程只改本档，不改指令。

```
在 <本项目资料夹的绝对路径> 做每日「散户态度」更新。
先读 method/AGENTS.md，再严格照 method/automation.md 第 1 节 ①–⑥ 做。
遇小红书滑块或股吧身份核实：存档、停止该来源、照跑后面的步骤，简讯「问题」会写明（不代解验证码、不代登录）。
第 ⑤ 步之后看它最后一行和 logging/<今天>/log.md 里今天「未修」的行：代码／流程问题当场修、跑测试、重跑第 ⑤ 步，
并在 logging/<今天>/log.md 记一行。最后在本对话贴出 method/automation/summaries/<今天>.message.txt 的原文。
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

- **每天**（用户 2026-12-06：每天记搜索词，持续改进）：logging 记一行「每日搜索词与词表」，摘要第 5 段同一份——
  各组小红书搜索词「含看法」命中率（今天 ≥5 帖的词：平均、最高、最低），和今天最常见的态度／看法／情绪词（`dashboard_data.json` 的 `word_hits`，公开版不带）。
  另外摘要「问题」段列出今天「含看法」<10% 的词（≥10 帖才列）——只标出，不换。一天一个词只有几十帖，起伏大。
- **每周总检**（用户 2026-12-04 选每周；2026-12-06：回测＋搜索词＋词表全表同一天）：`run_daily.sh` 距上次满 7 天先跑回测周报（私有本机才有），再跑 `keyword_review.py --log`：
  合 7 天小红书抓取档，每个词搜回的帖都算在该词下，用现行词表重算；
  在用的词 ≥20 帖且「含看法」<10% →「建议换」；停用的词 ≥20 帖且 ≥15% →「可换回」；在用但一周没帖 →「一周没帖」。
  报告还列**词表全表**：态度、看法、情绪每个词表的每个词一周命中几帖，0 次的词列在一起（只列出，删不删、加不加由用户决定）；开头带本周回测一句话。
  报告写 `method/automation/keyword_reviews/<日期>.md`，并在 `logging/<日期>/log.md` 记一行「搜索词周检…未修（等用户决定）」（同日重跑只更新那一行）；当天简讯带一句「搜索词周检：建议换 N 个」。
- **换词**：Claude 汇报「建议换」的词与替补（「可换回」的旧词，或用 Chrome 试抓的新词与其命中率）；**用户同意才改** `config.SEARCH_KEYWORDS`，改完在 logging 另记一行（换了什么、根据哪份周检）。
- 门槛 20 帖／10%／15% 是建议值（`keyword_review.py` 顶部），用户可改。

## 6. 摘要内容（`method/automation/summaries/<日期>.md`）

- 开头：运行资讯、**抓取总数**（抓回 → 有效 → 今天新帖 → 有表态）。
0. **一句话**：有警报先列（极度看多／极度看空）；整体＋各组的「态度，情绪，看法」；三项方向不一致时加一句说明。
1. **整体**（美股各组合并，加密货币不算）：态度（冲进／逃出）、情绪（贪婪／恐慌）、看法（看多／看空）＋原文。
2. **各板块**：美股大盘、美股半导体、Anthropic、加密货币（下列 BTC、ETH 两个子项，各带占比与原文）。
3. **个股**：NVDA、AMD、ANT、BTC、ETH 等组内代码排前，再列组外热门代码。
4. **问题**：缺来源、股吧没抓到的吧、小红书没帖的搜索词（中途停）、抓取出错（含老虎社区连不上）、周检／推送等非致命失败、
   今天命中率偏低的搜索词；跨板块重复帖数另作说明。
5. **搜索词与词表**：同 logging「每日搜索词与词表」那一行（不进简讯）。
6. **每周检查**（有才列）：回测一句话、搜索词周检一句话。

**简讯**（`<日期>.message.txt`，排程任务贴出这份；用户 2026-12-05：只要态度、情绪、看法〔整体＋各板块〕、个股、警报，不要链接）：
题目 → 🔔 警报（有才列）→ 整体（美股）→ 各组各一行（加密货币下加 BTC、ETH 两行） → 个股（标签后加该方向占比，如「偏逃出 61%」；拉锯／分歧写冲进、贪婪、看多那边；帖太少写帖数不给 %）→「⚠️ 提醒」（只在有要处理的事时：缺来源、抓取出错、周检／推送失败、
周检建议换词）。抓取总数、方向不一致说明、每天命中率偏低的词、每周一句都只在完整摘要与看板。

## 7. 档案

| 档案 | 作用 |
|---|---|
| `tools/capture_receiver.py` | 收档器（127.0.0.1:8766），Chrome 抓到的行经 `capture.html` 交给它写 `data/capture/<日>/` |
| `tools/crawl_plan.py` | 印出今天的小红书词表与股吧 PLAN（来自 config） |
| `tools/xhs_extract.js`、`tools/guba_extract.js` | Chrome 抓取的步骤与页内函数 |
| `method/automation/run_daily.sh` | 后半段：pipeline → 周检（满 7 天）→ 摘要＋简讯＋logging → 看板服务；失败也发简讯、记 logging；输出写 `logs/<日期>.log` |
| `method/automation/summary.py` | 读 `data/dashboard_data.json` 写摘要与简讯档、发简讯、记「每日运行检查」（`--no-open` 不打开档，`--quiet` 只写档） |
| `method/automation/notify.py`、`notify.example.json` | 简讯发送（设定档 `~/.config/retail-investor-motive/notify.json`）；`status`／`test`／`send` |
| `method/automation/logbook.py` | 在 `logging/<日>/log.md` 加或更新一行（同记号同日一行）；每日运行检查、周检、失败共用 |
| `method/automation/keyword_review.py` | 搜索词与词表周检（每周总检的后半；词表全表） |
| `method/automation/publish_public.py` | 每日：看板去掉原话导出到 `docs/`，只推私有仓库 origin |
| `method/automation/release_public.py` | 用户说「发布公开」才用：已提交的档去掉本机资料，同步到公开仓库（先预览，`--push` 才推） |
| `method/automation/summaries/`、`logs/` | 每日摘要与简讯、运行输出与 messages.log（`.gitignore` 排除） |
| `method/automation/keyword_reviews/` | 每周周检报告 |

## 8. 限制

- Mac 睡眠、Chrome 或 Claude 桌面 app 没开时，排程不会跑。
- 小红书滑块、股吧身份核实要用户本人处理；当天该来源只有部分或没有数据（摘要写明）。
- 美股收市在北京时间早上 5 点（夏令时 4 点）；排在之后，宏观对照才是当日收市价。
