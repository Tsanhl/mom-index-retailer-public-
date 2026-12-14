# Retail Investor Motive — 散户现在的态度

[打开公开看板](https://tsanhl.github.io/mom-index-retailer-public-/) · [本机安装](SETUP.md) · [设置 Discord Webhook](SETUP.md#discord-webhook)

在自己的电脑上运行日报，即可把精简版简讯发送到自己的 Discord 频道。每个板块一行，代理定稿时附一句解读。Webhook 默认关闭，地址只填在本机。

## 2026-12-14 散户态度速览

**① 关键词更新**　下次采集起，小红书从 49 词扩到 61 词，四个板块轮流搜。新增「纳指被套」「英伟达加仓」「ANT割肉」「比特币被套」等 12 词。NVDA、AMD 股吧也将各读 3 页。

**② 今日结果**　美股买卖表态中，买入方向加权占 70%。14 条明确表达贪婪或恐慌的帖子里，12 条表达恐慌（86%）。看多、看空各 11 条。

- 大盘买入占 70%，但 5 条方向预测中有 4 条看空。
- 半导体买入占 74%，看多占 56%。英伟达（NVDA）买入占 88%。
- Anthropic 卖出占 62%，5 条明确的情绪帖都表达恐慌。加密货币样本不足。

本次受平台验证影响，小红书完成 36/49 词，缺热帖评论和 4 个股吧。数据来自近 7 天的中文帖子，仅反映样本中的表态。[查看分项数据](https://tsanhl.github.io/mom-index-retailer-public-/)

## 项目简介

看中文散户对美股和加密货币**今天最新**的态度：是在**冲进还是逃出**、情绪**贪婪还是恐慌**、看法**看多还是看空**。来源为小红书、东方财富股吧、老虎社区的公开帖，分四组——美股大盘（SPY／QQQ／^NDX）、美股半导体（SOXX／SMH／AMD／NVDA）、Anthropic（ANT）、加密货币（BTC／ETH）——再到个股，每个判断附原文。

**公开看板**：https://tsanhl.github.io/mom-index-retailer-public-/（公开仓库开启 GitHub Pages 后才有；由原作者决定何时发布更新，不是每天自动。只放占比和标签，不放原帖原话、用户名和链接。自己下载跑流程，本机看板是含原话的完整版、每天更新。）

**两个仓库**：原作者的完整项目在私有仓库，每天的运行与所有改动先进私有仓库；公开仓库（github.com/Tsanhl/mom-index-retailer-public-）是它去掉本机资料后的副本，独立历史，只在原作者说「发布公开」时由 `method/automation/release_public.py` 更新。

## 一页看懂

1. **怎么抓**：用 Claude in Chrome 在你自己的 Chrome 读小红书搜索页、东方财富股吧；老虎社区和 Yahoo 收市价走公开接口。无需填写 API 密钥，但小红书要你自己登录、滑块自己解，所以跑的时候 Mac、Chrome、Claude 桌面 app 要开着。
2. **会不会自己改进**：每天运行自动记 logging，程序出错由排程里的 Claude 当场修；每天记搜索词命中率和最常见的词；每周总检复核搜索词命中率、词表和分类的精确率与召回率。改词表、换搜索词、改门槛只提建议，要你同意才改。
3. **怎么算**：每帖按词表分冲进／逃出（已做 2 分、想做 1 分）、贪婪／恐慌、看多／看空；占比 ≥65% 冲进、≥55% 偏冲进、45–55% 拉锯，以此类推，不足 5 帖标样本不足。只算 7 天内、去重后的个人帖，新闻／教程／推广不计（币帖只在加密货币组计）；三项都最强且同向才报「极度看多／看空」。回测仍在积累样本，不构成投资建议。
4. **GitHub 与公开看板**：仓库 github.com/Tsanhl/mom-index-retailer-public-（程序、说明、去掉原话的看板数据）；看板 https://tsanhl.github.io/mom-index-retailer-public-/，由原作者决定何时更新。下载后照 SETUP.md 设置，每天几点跑你自己定，本机看板是含原话、每天更新的完整版。

> Agent 说明、流程与自动化在 `method/`（`AGENTS.md`、`WORKFLOW.md`、`automation.md`）。问题与修复记 `logging/`。

## 结果和下一步

每次运行由代理按 [每日流程](method/automation.md) 采集、读完整摘要，补充解读后发送一次并在任务对话里贴简讯原文。简讯每个板块一行，列买卖态度、情绪和市场看法，另列个股、一句 Agent 解读、警报状态与数据质量。下表中的路径从项目根目录起算，周目录名用 `MM-DD-YYYY - MM-DD-YYYY` 表示起止日。

| 要看什么 | 打开哪里 | 何时更新 |
|---|---|---|
| 代理贴出的简讯 | `method/automation/summaries/<日期>.message.txt` | 每次日报，同时交给本机配置的通知渠道 |
| 完整摘要、原帖、来源缺口、搜索词和第 3 页增量 | `method/automation/summaries/<日期>.md` | 每次日报 |
| 执行结果、待标注事项和修复 | `logging/<日期>/log.md` 和 `method/automation/logs/<日期>.log` | 每次运行 |
| 搜索词命中率、分类词表和加词建议 | `method/automation/keyword_reviews/<日期>.md` | 每周总检 |
| 每周最后一次评分与市场回测概览 | `data/weekly review - database/index.md` | 生成周报或完成评分后 |
| 各周和同周不同规则版本的精确率、估计召回率 | `data/weekly review - database/trend.md` | 评分后，根据 `history.jsonl` 生成 |
| 两份样本及误判、漏判原文 | `data/weekly review - database/<周>/1. precision recall/` | `precision/`、`recall/` 下先抽出 `sample.csv`，评分后写 `report.md` |
| 散户态度与实际涨跌对照 | `data/weekly review - database/<周>/2. vs market/report.md` | 私有项目每周总检 |

**周检分两步。** 距上次搜索词周检满 7 天时，由下一次每日运行抽样。代理按原文填写三列标准答案，再运行 `accuracy.py score --log`，在简讯后单列对比和报告位置。脚本负责抽样，评分需要先完成标注。精确率看判出的帖有多少判对，召回率估计已采集样本中有多少目标帖被识别。缺来源会影响样本，两个指标都不能衡量网站上还有多少帖没抓到。

**复核计划。** 每周检查新词命中、NVDA 和 AMD 第 3 页的实际新增帖数、分类误判和漏判。对比同周改前改后，再看下一周新样本。缺数据写明，改词、门槛或页数前先征得用户同意。排程需另外设置，见 [启用指南](SETUP.md)。

## 看什么

| 看板区块 | 意思 |
|---|---|
| **一句话** | 整体（美股各组合并）＋各组的态度、情绪、看法 |
| **态度：冲进／逃出** | 帖子说已买／加仓／抄底 vs 割肉／清仓／跑了；已做算 2 倍，想做算 1 倍；新闻、教程、只谈 A 股的帖剔除；美股组里的纯币帖剔除（加密货币组照算，但该组小红书帖没提币的剔除） |
| **情绪：贪婪／恐慌** | 个人帖里的贪婪词 vs 恐慌词 |
| **看法：看多／看空** | 帖子说会涨还是会跌（不是买卖；问句不算） |
| 个股 | 帖中提到的代码各自的态度、情绪、看法 |
| 宏观收市价对照 | ^NDX、SOXX、ANT、VIX（Yahoo 公开接口），直接显示 |
| 更多（收起） | 原声、搜索词命中率、运行资料 |

只算 7 天内发的帖；同一帖只算一次（跨板块的帖两边都算，并标明）；不足 5 帖标「帖太少」但照给计数，不足 10 帖原文全列。回测结果仅供研究，不构成投资建议。

## 只有一条路

```
Claude 排程任务（每天定时）
  → Claude in Chrome 抓小红书、股吧（用户自己的 Chrome）→ 本机收档器 → data/capture/<日>/
  → bash method/automation/run_daily.sh --no-open --draft：pipeline（＋老虎社区 HTTP）→ 看板数据 → 摘要＋简讯草稿 → 代理补充解读后定稿发送。脚本在 logging 记「每日运行检查」「每日搜索词与词表」
```

| 来源 | 怎么抓 | 要 AI？ | 要登录？ |
|---|---|---|---|
| 小红书（第一） | Claude in Chrome：搜索页「最新」＋「一周内」，`tools/xhs_extract.js` | 要 | 要（用户自己的浏览器；滑块由用户解） |
| 股吧（第二） | Claude in Chrome：美股吧列表页内的 `article_list`，`tools/guba_extract.js` | 要 | 通常不要（被「身份核实」拦时由用户处理） |
| 老虎社区（第三） | pipeline 用 HTTP 读个股讨论「最新」API，每帖取前 120 字 | 不要 | 不要 |

没抓到的来源记「缺来源」，不补、不回退、不当作零情绪。分析、看板、摘要全是规则，不用 AI。详见 `method/automation.md`。

## 三种「关键词」不要混

1. **搜索词：只有小红书用。** `config.py` 的 `SEARCH_KEYWORDS` 只有 `xiaohongshu` 一组，共 61 词（美股大盘 13、半导体 15、Anthropic 16、加密货币 17）。清单没有数量上限。每轮按顺序从各组取一个词，先搜高命中词，第 4、6、8 轮试用新词。遇滑块就停该来源，记录未完成的词。
2. **股吧的吧、老虎的代码：不是搜索词。** 股吧共 11 个吧，NVDA 和 AMD 各抓 3 页，ANT 抓 6 页，其余各抓 2 页，最多 28 页；老虎按代码抓（14 个代码，每代码最多 10 页）。资料行里的栏位仍叫 `keyword`，股吧装的是吧代码，老虎装的是股票代码。
3. **分类词表：三个来源共用。** `analyzer/flow_keywords.json`（冲进／逃出／在问／看多／看空）和 `analyzer/keywords.json`（贪婪／恐慌）在帖子抓回来以后才判，小红书、股吧、老虎都用同一套；也没有个数上限。

## 项目结构

```text
mom-index-master/
├── AGENTS.md                 # 指向 method/
├── method/                   # agent 说明、流程、每日自动化（正本）
│   └── automation/           # run_daily.sh、summary.py、keyword_review.py、accuracy.py、weekly_db.py（每周总检资料库）
├── config.py                 # 唯一设定：板块、股吧、搜索词、时间窗口、采集上限
├── pipeline.py               # 读抓取档＋老虎 → raw → 7 天窗口 → 去重 → 分析 → 警报 → 宏观 → 看板数据
├── collectors/               # capture_collector（小红书）、guba_collector、tiger_collector、macro_collector、retention、common
├── analyzer/                 # flow（态度／情绪／看法）＋flow_keywords.json、rule_analyzer＋keywords.json（情绪词）、symbols、report（看板数据）
├── alerts.py                 # 警报（只在本机）
├── tools/                    # capture_receiver.py（127.0.0.1:8766）、crawl_plan.py、xhs_extract.js、xhs_comments.js（评论区）、guba_extract.js
├── frontend/                 # dashboard.html、server.py（127.0.0.1:8765）
├── data/                     # 本机运行数据与每周总检资料库（入库范围见下文）
├── logging/                  # 每日问题表
└── tests/
```

## 快速开始（Mac）

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                       # 可选设定
python3 -m unittest discover -s tests      # 测试（不连网）
```

**下载后流程不会自己开始**：要准备什么、怎么手动跑一次、怎么设每天几点自动跑，见 [SETUP.md](SETUP.md)。
每日运行照 `method/automation.md` 第 1 节（要 Claude 桌面 app＋Claude in Chrome）。看板：http://127.0.0.1:8765/dashboard.html。

## 警报

只报两种，**严格**：**极度看多**＝态度「冲进」＋情绪「贪婪」＋看法「看多」；**极度看空**＝「逃出」＋「恐慌」＋「看空」。三项都要是最强一级——有「偏…」、拉锯／分歧或样本不足任一项（三项有冲突或帖太少）就不报。整体、各板块、每只个股都看（用户 2026-12-04）。显示在看板「今日警报」、每日摘要，并放在每日简讯最前。缺来源不算警报，写在「问题」。简讯发到哪由你在 `~/.config/retail-investor-motive/notify.json` 设（默认 Claude＋Mac 通知；可加 webhook／邮件／任意程序，见 `method/automation.md` 第 3 节）。默认开；`.env` 写 `ALERTS_ENABLED=0` 关。

## 数据安全

原帖、评论、标注、错例报告、每日摘要、运行日志和通知设置只留本机。私有仓库保留回测记录及周检资料库的 `index.md`、`trend.md`、`history.jsonl`、市场周报和一句话摘要。公开仓库里唯一的数据是 `docs/data/dashboard_data.json`（公开看板）：由 `method/automation/publish_public.py` 去掉原话、用户名、链接，导出前再查一次，查到就不导出。不要提交 Cookie、浏览器 Profile、`.env`、含个人信息的截图或日志。

## 来源与授权

本项目由 mihang123 的「宝妈指数」（MIT）改起，沿用的只是骨架：资料夹结构、本机看板服务、看板页面的基本版面样式、帖子统一格式、按词表做规则分析的写法。
现在的计算与流程全部是本项目自己的：态度（冲进／逃出）、情绪（贪婪／恐慌）、看法（看多／看空）的分类规则与词表、判断门槛、个股表、
搜索词命中率与周检、Chrome 抓取路线、跨日去重、7 天窗口、宏观收市价对照、极度看多／看空警报、每日简讯。原来的「宝妈指数」（新手讨论热度 0–100）2026-12-04 已整个删掉。

## 免责声明

本项目仅用于行为金融研究、软件工程演示与科普，不构成任何投资建议。分类和回测都有局限，使用者应独立判断并自行承担风险。

## License

[MIT](LICENSE)
