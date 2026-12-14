# Retail Investor Motive（散户动向）— 工作流程（现行）

> 最后更新：2026-12-14（四组轮流搜索，股吧按吧指定页数）。输出路径和复核计划见 README「结果和下一步」。
> 规则与范围见同目录 `AGENTS.md`；自动化见 `automation.md`；问题与修复见 `logging/`。

## 1. 要回答的问题

「散户现在的态度（今天最新）」：中文散户对美股和加密货币是在**冲进还是逃出**、情绪**贪婪还是恐慌**、看法**看多还是看空**——整体、分板块、分个股，附原文。

四组（`config.SECTORS`）：

| 键 | 名称 | 代码 | 股吧 | 老虎社区 |
|---|---|---|---|---|
| `nasdaq` | 美股大盘 | SPY、QQQ、^NDX | usQQQ、usSPY、usTQQQ | SPY、QQQ、TQQQ |
| `us_semis` | 美股半导体 | SOXX、SMH、AMD、NVDA | usNVDA、usAMD、usSOXX、usSMH、usSOXL | 同代码＋SOXL |
| `ant` | Anthropic | ANT | usANT | ANT |
| `crypto` | 加密货币 | BTC、ETH | usIBIT（比特币现货 ETF；帖算 BTC）、usMSTR（微策略；要提到币才算） | BTC、ETH、IBIT、ETHA（ETF 帖算币）、MSTR（要提到币才算） |

命中低的搜索词、冷清的吧**原有的都留，只加新的**。小红书 61 词（见 `config.SEARCH_KEYWORDS`），以 `tools/crawl_plan.py` 输出的交错顺序为准。

加密货币组（`asset: "crypto"`，用户 2026-12-06）：东财没有币本身的吧，以太坊 ETF 吧 7 天几乎没帖，股吧抓 IBIT 和 MSTR，MSTR 只计提到币的帖；币帖只在这一组计（美股组里没提美股代码的币帖仍不计）；这一组的小红书帖要真的提到币（比特币、以太坊、BTC、币圈…），模糊搜索带回来的美股帖、杂谈帖记「没提币」不计（股吧 IBIT 吧和老虎币页免查，老虎 MSTR 仍须提到币）。组下分 BTC、ETH 两个子项（`subsections`）：提到该币、或来自该币的吧／页的帖另算一份，看板与摘要各列占比和原文；组卡只给全组合计（含没点名币种的帖）。宏观对照 BTC-USD（币本身，不是同名的灰度信托 BTC）。

个股表另列「组外热门代码」：帖中提到、不属各组、至少 3 帖的代码（`analyzer/symbols.py` 认代码，`analyzer/flow.ticker_flow` 汇总）。

## 2. 总流程（唯一路线；每日做法与排程见 `automation.md`）

```
1. 收档器   python3 tools/capture_receiver.py            # 127.0.0.1:8766（后台）
2. 清单     python3 tools/crawl_plan.py                  # 今天的小红书词表与股吧 PLAN（来自 config）
3. 小红书   Claude in Chrome 按 tools/xhs_extract.js     → data/capture/<日>/xhs.json
3b. 评论区  同一分页按 tools/xhs_comments.js（每组按赞数开前 3 篇帖） → data/capture/<日>/xhs_comments.json
4. 股吧     Claude in Chrome 按 tools/guba_extract.js    → data/capture/<日>/guba.json
            （收档器默认合并：只替换重送的词／吧；?replace=1 才覆盖整档）
5. 后半段   bash method/automation/run_daily.sh --no-open --draft
            = pipeline.py：读今日 xhs.json、guba.json ＋ 老虎社区（HTTP）→ 存 raw → 只留 7 天内的帖 → 跨日去重
                           → 规则分析（态度／情绪／看法）→ 警报（极度看多／极度看空）
                           → 宏观收市价 → data/dashboard_data.json、data/run_manifest.json → 旧资料移到废纸篓
            ＋ summary.py（摘要＋简讯草稿＋logging「每日运行检查」「每日搜索词与词表」）＋ 看板服务（127.0.0.1:8765）
            ＋ 满 7 天一次每周总检（回测周报〔私有〕＋搜索词与词表周检，含词表全表＋准确率周检〔精确率／召回率〕）
              → data/weekly review - database/<这一周>/1. precision recall、2. vs market（见 automation.md 第 5 节）
6. 汇报     代理读完整摘要，按 automation.md 第 3 节用本次运行编号补充解读、定稿并发送一次，再在任务对话贴简讯。周检日标注样本并评分，单列各标签精确率与估计召回率、与上次的差异及报告路径。
```

顺序固定：**小红书第一、股吧第二、老虎社区第三**（`config.COLLECTION_ORDER`）。没有当日抓取档的来源记缺来源——不用合成样本、不回退、不补。

## 3. 来源

### 小红书（Chrome 抓取）
- 每轮依次搜美股大盘、半导体、Anthropic、加密货币各一词，搜完的组跳过。前 32 词覆盖 12 个试用词，后续继续搜完清单。不要按组重新排序。
- 搜索页 `rednote.com/search_result`，筛选「最新」＋「一周内」，每词约 40–50 张卡片。只读卡片标题、作者、赞数、时间（无标题卡片读不到，记为 `capture_drop_detail.empty`）。
- 点击位置随窗口大小变：每次先用 `getBoundingClientRect` 读位置，真实点击（JS `.click()` 无效）；Filter 要点两次。
- 每词之间等 8 秒；约每 4 词存一次 checkpoint（merge）；遇滑块验证即停、存档、请用户解。**Claude 不代解验证码。**
- 搜索词按「人的动作」挑（还能买吗、抄底、割肉、清仓、梭哈、加仓……），不按公司名泛搜；每词命中率见看板「搜索词命中率」——同一帖被几个词搜到时**每个词都算**（`found_keywords`）。每天摘要只标出偏低的词；每周 `method/automation/keyword_review.py` 合 7 天判断「建议加词／可换回」并记 logging，用户同意才加（原词都留；见 `method/automation.md`）。小红书搜索是模糊匹配：命中率高不等于是股票帖，换词后要看原文（例：「ANT清仓」回来多是购物清仓帖）。这类词放进 `config.XHS_BAD_KEYWORDS`，抓取档里它们的列不计（`capture_drop_detail.bad_keyword`）。

### 小红书评论区（2026-12-13 用户：评论很能反映人的想法，情绪强的要看到）
- 搜索完同一分页：每组按赞数开前 `XHS_COMMENT_NOTES`（3）篇帖（`tools/xhs_comments.js`；帖要带 `xsec_token` 才开得了，`xhs_extract.js` 从卡片链接存 `xt`），往下滚 6 次读一级评论（约 60 条）＋帖子正文；只记评论文字、赞数、时间，**不记评论人名字和属地**。
- 开过的帖用正文补上帖子内容（卡片只有标题），帖子本身判得更准（manifest `comments.bodies_filled`）。

### 老虎社区（第三来源，HTTP，免登录；2026-12-04 用户：免费不用登录就加）
- `collectors/tiger_collector.py`：老虎个股讨论「最新」API `community-service.laohu8.com/v1/feed/stock_latest`（symbol、pageSize 20、pageCount、startFromTime＝上页 nextStartFromTime），回 JSON，无须登录、无须浏览器。各组代码＝`config.TIGER_SECTORS`（各组 `tiger_symbols`，缺省＝symbols 去掉 ^NDX）。
- 只收 cardType TWEET；文字去掉 `$名称(代码)$` 标签，**只取前 120 字**（老虎有不少长文，文中深处的买卖词多在讲别人，整篇算会误判）；7 天内；每代码最多 `TIGER_MAX_PAGES`（10）页，翻到超过 7 天即停。
- 是附加来源：不在 `expected_sources`，缺了不发警报；整个来源出错记 manifest `collection_errors.tiger`（看板、摘要都列出），单个代码失败记 `tiger_stats[组].errors`。
- 富途牛牛社区：跳到注册／登录页 → 不用。长桥：CloudFront 403 → 不用。雪球：阿里云 WAF（要 JS 验证），未接。

### 股吧（Chrome 抓取，唯一路线）
- 东方财富美股吧 `https://guba.eastmoney.com/list,<吧>.html`（第 N 页 `list,<吧>_N.html`），页内 `var article_list={...}` JSON。
- `tools/guba_extract.js`：在股吧页装函数，同源 fetch 各吧各页（页间 4–5.5 秒），遇「身份核实」即停；经 `capture.html` 交给收档器 → `guba.json`。被拦时页面会弹东方财富登录框——**由用户自己登录或等它解除（2026-12-04 约 10 分钟自行解除），Claude 不代登录、不代填验证码**。
- 按 `GUBA_BOARD_PAGES` 读 usNVDA、usAMD 各 3 页、usANT 6 页，其余读 `GUBA_PAGES`（默认 2 页）。整页都超过 7 天就提早停。只读当天正式档，独立试抓档不参与分析。
- 本机运行记录 `guba_page3`、完整摘要和日志按吧列第 3 页窗口内个人帖数及实际新增数。新增只计进入分析且其他页没有的 ID，两个吧第 3 页重合只归给配置靠前的吧。未收齐三页记未知。
- `collectors/guba_collector.from_capture_rows`：只留 `post_type == 0`（散户帖；1 资讯、20 专栏丢弃）、7 天内（发帖时间是北京时间，换成本机时间比较）；`collect_method` 记 `guba_chrome`。数目记 manifest `guba_stats`（seen／dropped_news／dropped_old／kept／deduped）。
- 没抓到的吧记 `guba_missing_boards`（多半遇身份核实中途停），整组没抓到记缺来源——**不是零情绪**。看板运行资料与摘要「问题」段都写出。

## 4. 分析

每帖只做：垃圾帖过滤（签到、领金条、广告）、情绪、态度、看法（`analyzer/rule_analyzer.py`）。

### 情绪（2026-12-04 用户：看态度＋情绪）
`analyzer/flow.py` 的 `aggregate_emotion`：每帖情绪分来自 `rule_analyzer.emotion_score`（`analyzer/keywords.json` 的 EMOTION_GREED／EMOTION_FEAR）。只计**个人帖**（有冲进／逃出／在问动作，或用第一人称写）——分析帖里的「暴跌／暴涨」是在描述行情，不算。判断：贪婪帖占（贪婪＋恐慌）≥65% 贪婪、≥55% 偏贪婪、≥45% 分歧、≥35% 偏恐慌，其余恐慌；有情绪的个人帖不足 5 条为样本不足（门槛同冲进／逃出，规则未经回测）。整体、各板块、个股都有。

### 看多／看空（2026-12-04 用户批准）
`classify_stance`／`aggregate_stance`：词表 `STANCE_BULL`／`STANCE_BEAR`（`analyzer/flow_keywords.json`），看帖子说会涨还是会跌，不是买卖；新闻／加密／教程／只谈 A 股的帖、问句（吗／？）不计；长词先配（「不看好」只算看空）；「全网看空…」这类说别人的（`STANCE_SKIP`）不计。判断同情绪（≥65% 看多…）。

### 样本少（2026-12-04 用户：不必死守固定数字）
不足 5 帖仍标「样本不足」，但照给平均占比（如「样本不足 · 平均冲进 67%」）；不足 10 帖那一项原文全列（每边最多 10 条）。个股：组内点名代码（config 各组 symbols）有 1 帖就列，组外代码仍要 3 帖。

看板（`frontend/dashboard.html`）主题「散户现在的态度」：一句话（整体＋各组的态度、情绪、看法）→ 今日警报 → 态度与情绪（整体＋各板块，附原文）→ 个股 → 宏观收市价对照（直接显示）→ 收起的「更多」（原声、搜索词命中率、运行资料）。

### 冲进／逃出（2026-12-04 新增）
`analyzer/flow.py`，词表 `analyzer/flow_keywords.json`：

| 分类 | 意思 | 例 |
|---|---|---|
| rush（冲进） | 买了／加仓／抄底／想买 | 「纳指第19次加仓」「想抄底英伟达」 |
| flush（逃出） | 割肉／清仓／跑了／扛不住 | 「Anthropic $100跑了」「被套了扛不住」 |
| ask（在问） | 还能买吗／要不要卖 | 「英伟达还能买吗」 |
| mixed | 两边都有 | 「卖了AMD买了英伟达」 |

- 阶段：did（已做，权重 2）＞ ask ＞ want（想做，权重 1）。否定词在前 3 字内即不算（「还好没抄底」）。单独的「抄底」「梭哈」「上车」（`RUSH_WANT_SELF`）只在帖子用第一人称时才算想做——「抄底的思考」「关键抄底信号已触发」「带你上车」是内容帖（用户 2026-12-04／12-06）。
- 加密货币用语（用户 2026-12-06 批准；用一周资料核对后收紧）：囤币、开多、做多了、进场／继续／开始做多、继续定投、定投第 N 周、定投+1、在定投＝已冲进；
  准备／想／要做多＝想冲进；单独的「定投」「做多」只在第一人称时算想冲进（单独出现多是「VOO vs QQQM 定投10年」「三倍做多TQQQ」这类内容帖、产品名）；
  空仓、停止／暂停／停掉定投＝已逃出（停止、暂停、停掉也是否定词，「停止加仓」不算加仓；「做空仓位」不算空仓）；合约算杠杆。
  币名统一由 `analyzer/symbols.py` 认：比特币、以太坊、以太币、大饼（比特币俗称），btc／eth／bitcoin／ethereum 不分大小写；帖里有苏黎世／联邦理工／Zurich 时英文 ETH 是学校，不算以太坊。`CRYPTO` 词表只放泛称（币圈、炒币…）和其他币。
- 剔除（不计入冲进／逃出，也不进原声）：新闻（非股吧、无第一人称、无提问，且命中机构／快讯／名人持仓词）、美股组里的纯币帖（无美股代码；加密货币组照算）、教程／盘点、只谈 A 股／港股（无美股代码）。
- 说别人：「买了X的人…」（动作词后同一分句接「的人／的朋友…」且无第一人称）不算本人动作。
- 标记：杠杆、做空、新手、重仓。
- 做空仓位方向反过来（用户 2026-12-04）：止损／清仓 SQQQ、SOXS、空单，或卖 put＝冲进；买入做空 ETF、买 put＝逃出。
- 判断（加权冲进占比）：≥65% 冲进、≥55% 偏冲进、≥45% 拉锯、≥35% 偏逃出、其余逃出；有信号的帖不足 5 条时显示「样本不足」，但照给平均。补动作词（2026-12-04）：止盈、落袋为安、接飞刀、低吸、什么时候跑…；`SHORT_OPEN`（开空、空一波…）直接算逃出、`SHORT_CLOSE`（空单平了…）直接算冲进，不再反转。
- 每组输出 `flow`：counts、did、excluded、flags、last48h、by_source、rush_quotes／flush_quotes（整体各 8、每组各 6、个股各 3）、ask_quotes（3）、label、rush_share。原文先新后旧（48 小时内 → 7 天内），同时段内动作越强越前；一个来源最多占六成，让小红书与股吧都有代表。
- 否定：前 3 字内有「没／不／别…」即不算；但「忍不住／没忍住／不得不／受不了…」（`NEG_EXCEPTIONS`）不是否定。
- 整体（`flow_all`）把美股各组合并、同帖只计一次；加密货币组不算进整体（用户 2026-12-06），看板「抓取总数」仍是各组合计。另有 `ticker_flow`（个股：组内代码 ≥1 帖、组外 ≥3 帖）、`keyword_yield`（每词命中率）、`overlap`。
- **一帖出现在多个板块时，每个板块都计入**（用户 2026-12-04 决定），看板标明「两边都算」；整体 `flow_all` 只计一次。
- 词表为规则设定，未经回测。改词只改 `flow_keywords.json`，改完跑 `tests/test_flow.py`。

### 评论区（单独算，2026-12-13）
- 评论（`platform: xhs_comment`）用同一套规则判态度／情绪／看法，都算**本人说的话**（第一人称才算的词，如「爆仓」「抄底」，评论里也算）。
- **不并进**帖子的三项占比：一篇热帖几十条评论会压过别的帖，回测与每周准确率也要前后可比。每组另出 `comments`
  （`flow.aggregate_comments`：评论数、帖数、态度／情绪／看法帖数与标签、情绪最强的贪婪／恐慌评论各 3 条，按情绪强度再按赞数排），
  整体（美股）另出 `comments_all`；看板每张卡多一块「💬 评论区」，摘要每组多一行，简讯不带。
- 跨日去重（同一条评论只算一次）；加密货币组：原帖没提币的，它的评论也不算。准确率周检的样本也抽评论。
- 先看几周：评论区和帖子的方向差多少、准不准，再由用户决定要不要并进主标签。

## 5. 输出与纪录

- `data/raw/<时间>.jsonl`：每次运行的全部帖（先存再分析；复核用 raw）。同日重跑会再读同一份今日抓取档，不必重抓。
- **时间窗口**（2026-12-04 用户）：三个来源统一只分析发帖 `POST_MAX_AGE_DAYS`（7）天内的帖——在存 raw 之后、跨日去重之前筛（`collectors/retention.filter_by_age`；时间认不出的保留；manifest `age_window`，看板运行资料与一句话区、摘要都写明）。要改 5 天：`.env` 设 `POST_MAX_AGE_DAYS=5`。
- **旧资料自动清理**：每次运行结束，`data/raw/`、`data/capture/<日>/`、`data/macro/<日>.json` 超过 `DATA_KEEP_DAYS`（7）天的移到废纸篓（可放回；manifest `data_cleanup`）。`dedup_seen.json`（自带 TTL）、`alert_history.jsonl`、`run_manifest*` 不动。
- `data/dedup_seen.json`：跨日去重（TTL `DEDUP_TTL_DAYS`=8 日，比 7 天抓取窗口长，同一帖不会被重算；同日重跑结果不变）。有 id 的帖只按 id 去重；标题只在没有 id 时作后备键（股吧短标题如「又来了」会撞）。
- 条数：`counts.total`／`by_source` 同帖只计一次；`by_sector` 每组各计（跨组的帖两边都算），`sector_sum` 为各组相加。
- `data/dashboard_data.json`：看板唯一数据源。
- `docs/`：公开看板数据（用户 2026-12-05）。**两个仓库**：每日运行只推私有仓库 `origin`；公开仓库 github.com/Tsanhl/mom-index-retailer-public-（Pages：https://tsanhl.github.io/mom-index-retailer-public-/）只在用户说「发布公开」时由 `method/automation/release_public.py --push` 更新（每次临时 clone、推完即丢，Mac 上不留公开仓库资料夹；已提交的档减去 `data/`、logging 内容、摘要、周检报告、`.env`；查过无原话、本机用户名、个人邮箱；独立历史、noreply 作者）。每日运行最后由 `method/automation/publish_public.py --push --daily` 把看板数据去掉原帖原话、用户名、链接后导出到 `docs/`（`docs/index.html` 是 `frontend/dashboard.html` 的复本，读到 `public=true` 时显示公开版说明、不显示原声），只提交 `docs/` 并推送（作者用 noreply，不放邮箱）。推送失败不影响当日结果：发简讯、logging 记「公开看板推送失败」。`.env` 写 `PUBLIC_SITE=0` 可关。别人下载仓库自己跑，本机看板是含原话的完整版；`--daily` 只在 origin 是原仓库（`OWNER_REPO`）时才导出、推送，别人的副本直接跳过（不提交、不发「推送失败」、`git pull` 不冲突），不会改到这个网站。
- `data/run_manifest.json`（最新）＋`data/run_manifest_history.jsonl`（全部）：条数分拆、缺来源、`source_modes`、`guba_missing_boards`、`collection_errors`、`capture_drop_detail`、`guba_stats`、`tiger_stats`、`age_window`、`data_cleanup`、`keyword_yield`、`flow`、`overlap`。
- `data/macro/<日期>.json`：Yahoo 公开接口收市价（^NDX、SOXX、ANT、^VIX），只作对照；看板直接显示（标明交易日）；当天取不到时显示最近一次的并写明日期，不令 pipeline 失败。

## 6. 警报（极度看多／极度看空，严格）

`alerts.py`（用户 2026-12-04：「extreme bull or bear and no conflicts」，选「严格」）：只报两种，**严格**：**极度看多**＝态度「冲进」＋情绪「贪婪」＋看法「看多」；**极度看空**＝「逃出」＋「恐慌」＋「看空」。三项都要是最强一级——有「偏…」、拉锯／分歧或样本不足任一项（三项有冲突或帖太少）就不报。整体、各板块、每只个股都看。用现成的三项判断，不另设门槛（三项门槛见第 4 节，未经回测）。同日同对象同类型只在 `data/alert_history.jsonl` 记一次；本次结果写 `data/alerts_latest.json`，看板「今日警报」、每日摘要显示，并放在每日简讯最前（发到哪见 `automation.md` 第 3 节）。

缺来源（某板块缺小红书或股吧；老虎是附加来源）不算警报：pipeline 记 `missing_sources`，看板运行资料、摘要与简讯「问题」写出。`.env` 的 `ALERTS_ENABLED=1` 开。

## 7. 设定与档案

| 档案 | 作用 |
|---|---|
| `config.py` | 唯一设定：板块、股吧、搜索词、权重、门槛、时间窗口、宏观对照 |
| `pipeline.py` | 总流程（第 2 节） |
| `collectors/capture_collector.py` | 读当日小红书抓取档（同帖被几个词搜到时记 `found_keywords`）与评论区档（`load_comments`） |
| `collectors/guba_collector.py` | 股吧抓取行 → 帖子；缺哪些吧 |
| `collectors/tiger_collector.py` | 老虎社区 HTTP |
| `collectors/macro_collector.py` | 宏观收市价 |
| `collectors/common.py` | 统一帖格式、去重、raw 存档、.env 读取 |
| `collectors/retention.py` | 时间窗口（只留 N 天内的帖）、旧资料移到废纸篓 |
| `analyzer/rule_analyzer.py`＋`keywords.json` | 每帖规则分析：垃圾帖、情绪分（情绪词表）、接上态度与看法 |
| `analyzer/flow.py`＋`flow_keywords.json` | 冲进／逃出、情绪汇总、看多／看空、个股表、搜索词命中率 |
| `analyzer/symbols.py` | 认帖里的美股代码 |
| `analyzer/report.py` | 看板数据的固定部分（板块清单、宏观、说明）与原声 |
| `alerts.py` | 警报（只在本机） |
| `tools/capture_receiver.py`、`tools/crawl_plan.py`、`tools/xhs_extract.js`、`tools/xhs_comments.js`、`tools/guba_extract.js` | Chrome 抓取：收档、清单、步骤 |
| `frontend/dashboard.html`、`frontend/server.py` | 看板与本机服务器（127.0.0.1:8765，只供 `dashboard_data.json`） |
| `method/automation.md`、`method/automation/` | 每日路线、摘要、每日搜索词与词表、每周总检（`weekly_db.py` 管每周资料库路径） |
| `data/weekly review - database/` | 每周总检资料库：一周一个资料夹，`1. precision recall`、`2. vs market`；`index.md` 一周一行 |
| `method/automation/release_public.py` | 发布到公开仓库（只在用户说时；AGENTS.md 规则 12） |
| `logging/` | 每日问题表（格式见 `logging/README.md`） |

新增板块：改 `config.SECTORS`（名称、颜色、代码、股吧、老虎代码、预期来源）、`SEARCH_KEYWORDS`、`MACRO_TICKERS`；看板自动生成。先试抓候选搜索词一次、按命中率选（加密货币组 2026-12-06 就是这样定的）。

## 8. 测试

```bash
python3 -m unittest discover -s tests      # 全部 mock 网络，不真抓
```

改动须测试全过、`pipeline.py` 跑通，才算完成。测试按功能一档（`tests/test_<功能>.py`：如 `test_dedup`、`test_macro`、`test_pipeline_run`），
新测试放进对应功能档，不开以批次或日期命名的新档；功能删了，它的测试同一轮删掉（`AGENTS.md` 规则 13）。
