#!/bin/bash
# 每日唯一路线的后半段（前半段＝Claude 排程任务在 Chrome 抓小红书、股吧，见 method/automation.md）：
#   pipeline（读今日抓取档＋老虎 HTTP）→（本机有回测资料夹时）回测记录 → 满 7 天一次每周总检（回测周报＋搜索词与词表周检）
#   → 公开看板导出（只在原仓库）→ 摘要＋简讯（--draft 等代理定稿后再发）＋logging 记「每日运行检查」「每日搜索词与词表」→ 确保看板服务在跑。
# 非致命失败写进简讯「问题」；最后一行印到 stdout 给排程任务看。
# 没有今日抓取档的来源会记缺来源（不补、不回退）。失败也发简讯、记 logging。
# 用法：bash method/automation/run_daily.sh [--no-open] [--draft]
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
LOG_DIR="$ROOT/method/automation/logs"
mkdir -p "$LOG_DIR"
DAY="$(date +%F)"
LOG="$LOG_DIR/$DAY.log"
cd "$ROOT" || exit 1
PY="python3"
[ -x "$ROOT/.venv/bin/python3" ] && PY="$ROOT/.venv/bin/python3"

fail() {  # $1 哪一步  $2 退出码
  "$PY" method/automation/notify.py send "散户态度 ${DAY}：$1失败" "退出码 $2，看 method/automation/logs/$DAY.log" >> "$LOG" 2>&1
  "$PY" method/automation/logbook.py "$DAY" "每日运行失败" "：$1退出码 $2" "**未修**：看 method/automation/logs/$DAY.log，排程任务当场修" "method/automation/run_daily.sh" >> "$LOG" 2>&1
  echo "===== $(date '+%F %T') run_daily $1失败（$2） =====" >> "$LOG"
  echo "run_daily 失败 ${DAY}：$1退出码 $2；看 method/automation/logs/$DAY.log，已记 logging/$DAY/log.md"
  exit "$2"
}

{
  echo "===== $(date '+%F %T') run_daily 开始 ====="
  for SRC in xhs guba; do
    if [ -f "data/capture/$DAY/$SRC.json" ]; then echo "$SRC 抓取档：有"; else echo "$SRC 抓取档：没有——摘要会标缺来源"; fi
  done
  "$PY" pipeline.py
  PIPE=$?
  echo "pipeline 退出码 $PIPE"
} >> "$LOG" 2>&1
[ "$PIPE" -ne 0 ] && fail "pipeline " "$PIPE"

# 非致命的失败（周检、回测、公开推送）收进 PROBLEMS，交给摘要写进「问题」和 logging，排程任务才看得到（2026-12-05 审查）。
PROBLEMS=()
SUM_ARGS=()

# 每周总检（用户 2026-12-06：回测＋搜索词＋词表全表同一天出）：距上次搜索词周检满 7 天跑一次，
# 同日重跑会刷新。先跑回测（私有），搜索词周检报告开头才带得到回测那一句。只出报告、记 logging；换词、改规则要用户同意。
LAST_REVIEW="$(ls method/automation/keyword_reviews/*.md 2>/dev/null | sort | tail -1 | xargs -n1 basename 2>/dev/null | cut -c1-10)"
WEEKLY=1
if [ -n "$LAST_REVIEW" ] && [ "$LAST_REVIEW" != "$DAY" ]; then
  AGE=$(( ( $(date +%s) - $(date -j -f %F "$LAST_REVIEW" +%s 2>/dev/null || echo 0) ) / 86400 ))
  [ "$AGE" -lt 7 ] && WEEKLY=0
fi

# 回测记录（私有，只在本机；公开版没有这个资料夹）：每天记下态度／情绪／看法＋收市，每周比对实际涨跌。
BT="method/backtest recording/backtest.py"
if [ -f "$BT" ]; then
  if ! "$PY" "$BT" record >> "$LOG" 2>&1; then
    PROBLEMS+=("回测记录失败（看 method/automation/logs/$DAY.log）")
  fi
  if [ "$WEEKLY" -eq 1 ]; then
    if ! "$PY" "$BT" weekly >> "$LOG" 2>&1; then
      PROBLEMS+=("回测周报失败（看 method/automation/logs/$DAY.log）")
    fi
    NOTE="$("$PY" method/automation/weekly_db.py note "$DAY")"   # data/weekly review - database/<周>/2. vs market/note.txt
    [ -f "$NOTE" ] && SUM_ARGS+=(--note "$NOTE")
  fi
fi

if [ "$WEEKLY" -eq 1 ]; then
  if "$PY" method/automation/keyword_review.py --log >> "$LOG" 2>&1; then SUM_ARGS+=(--weekly)
  else
    echo "搜索词周检失败（不影响今日结果）" >> "$LOG"
    PROBLEMS+=("搜索词周检失败（keyword_review.py，看 method/automation/logs/$DAY.log）")
    "$PY" method/automation/logbook.py "$DAY" "搜索词周检失败" "：keyword_review.py 出错（今日结果照出）" "**未修**：看 method/automation/logs/$DAY.log，排程任务当场修" "method/automation/keyword_review.py" >> "$LOG" 2>&1
  fi
  # 准确率周检（用户 2026-12-13）：抽 precision／recall 样本；gold 由排程任务里的 Claude 在第 ⑥ 步标，再跑 accuracy.py score。
  if ! "$PY" method/automation/accuracy.py sample --log >> "$LOG" 2>&1; then
    PROBLEMS+=("准确率周检抽样失败（accuracy.py，看 method/automation/logs/$DAY.log）")
    "$PY" method/automation/logbook.py "$DAY" "准确率周检失败" "：accuracy.py sample 出错（今日结果照出）" "**未修**：看 method/automation/logs/$DAY.log，排程任务当场修" "method/automation/accuracy.py" >> "$LOG" 2>&1
  fi
fi

# 公开看板（GitHub Pages，用户 2026-12-05）：导出去掉原话的数据到 docs/，只提交 docs/ 并推送（只在原仓库）。
# 失败不影响今日结果：写进今天简讯的「问题」、logging 记一行。.env 写 PUBLIC_SITE=0 可关（publish_public.py 读）。
if ! "$PY" method/automation/publish_public.py --push --daily >> "$LOG" 2>&1; then
  PROBLEMS+=("公开看板推送失败（今日结果照出，看 method/automation/logs/$DAY.log）")
  "$PY" method/automation/logbook.py "$DAY" "公开看板推送失败" "：publish_public.py --push 出错（今日结果照出）" "**未修**：看 method/automation/logs/$DAY.log，排程任务当场修" "method/automation/publish_public.py" >> "$LOG" 2>&1
fi

# 摘要＋简讯＋logging「每日运行检查」（今天有周检报告／回测周报时简讯会带一句）
for P in ${PROBLEMS[@]+"${PROBLEMS[@]}"}; do SUM_ARGS+=(--problem "$P"); done
"$PY" method/automation/summary.py "$@" ${SUM_ARGS[@]+"${SUM_ARGS[@]}"} >> "$LOG" 2>&1
SUM=$?
[ "$SUM" -ne 0 ] && fail "摘要 " "$SUM"

# 看板服务（127.0.0.1:8765）：没在跑就在后台启动，供本机查看。
if ! lsof -nP -iTCP:8765 -sTCP:LISTEN >/dev/null 2>&1; then
  nohup "$PY" frontend/server.py 8765 >> "$LOG_DIR/server.log" 2>&1 &
  echo "看板服务已在后台启动：http://127.0.0.1:8765/dashboard.html" >> "$LOG"
fi
echo "===== $(date '+%F %T') run_daily 完成 =====" >> "$LOG"
# 给排程任务看的结果（其余输出都在 log 档）：非致命问题几项、简讯在哪、logging 在哪。
echo "run_daily 完成 ${DAY}：非致命问题 ${#PROBLEMS[@]} 项；简讯 method/automation/summaries/$DAY.message.txt；问题与修复记 logging/$DAY/log.md"
for P in ${PROBLEMS[@]+"${PROBLEMS[@]}"}; do echo "  - $P"; done
