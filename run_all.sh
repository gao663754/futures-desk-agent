#!/usr/bin/env bash
# ============================================================================
#  期研智团 · FuturesDesk —— 终端全流程运行脚本
#
#  用法：
#     bash run_all.sh              # 全流程（约 10 秒，离线模式，不需要 API Key）
#     bash run_all.sh --shots      # 额外重新生成 docs/screenshots/ 截图（需要本机 Edge/Chrome）
#     PYTHON=/path/to/python bash run_all.sh   # 指定解释器（默认用 PATH 里的 python）
#
#  步骤：重置记忆 → 生成数据 → 单元测试 → 周报主场景（完整 ReAct 轨迹）
#        → HDPE/复盘/问答 → 工具与记忆 → 评估 →（可选）截图
# ============================================================================
set -u
cd "$(dirname "$0")" || exit 1
PY="${PYTHON:-python}"
SHOTS=0
for arg in "$@"; do
  case "$arg" in
    --shots) SHOTS=1 ;;
    *) echo "未知参数：$arg（可用：--shots）"; exit 2 ;;
  esac
done

sep() { printf '\n──────────────────────────────────────────────────────────────────────────────\n'; }
step() { printf '\n══════════════════════════════════════════════════════════════════════════════\n▶ %s\n══════════════════════════════════════════════════════════════════════════════\n' "$1"; }

printf '══════════════════════════════════════════════════════════════════════════════\n'
printf ' 期研智团 · FuturesDesk ｜ 期货投研多智能体数字团队 —— 终端全流程运行\n'
printf ' Python : %s\n' "$($PY --version 2>&1)"
printf ' 时间   : %s\n' "$(date '+%Y-%m-%d %H:%M:%S')"
printf ' 目录   : %s\n' "$(pwd)"
printf '══════════════════════════════════════════════════════════════════════════════\n'

step "[1/8] 重置记忆库（清空 episodes/facts/preferences/feedback，下次运行自动从 seed.json 重新播种）"
$PY main.py reset-memory

step "[2/8] 重新生成合成行情数据（固定种子）与观点抽取金标准"
$PY scripts/make_market_data.py
$PY scripts/make_golden.py

step "[3/8] 运行单元测试（16 个：领域词典 / 抽取 / 行情 / 记忆 / ReAct 解析 / 在线通道 Mock / 端到端）"
$PY -m unittest discover -s tests -v 2>&1

step "[4/8] 主场景：能化周报 —— 完整 ReAct 轨迹（5 个智能体、28 步、23 次工具调用、93 条事件）"
$PY main.py run "生成 2026-12-18 能化周报：5 家机构观点对比、矛盾挖掘与交易机会"

step "[5/8] 场景二：HDPE 细分类基差强弱扫描与结构套利"
$PY main.py run "HDPE 五个细分类基差强弱排序与套利机会" --brief

sep
step "[5/8] 场景三：上周策略复盘（读取长期记忆中的上期策略，逐条对账并写回经验）"
$PY main.py run "上周给的策略这周表现如何？做一次复盘" --brief

sep
step "[5/8] 场景四：知识问答（知识库检索 + 历史记忆，带出处回答）"
$PY main.py run "基差走到什么分位算强？HDPE 膜料现在处于什么位置？" --brief

step "[6/8] 工具清单（22 个）与记忆库状态（四层记忆）"
$PY main.py tools
sep
$PY main.py memory

step "[7/8] 评估套件：观点抽取准确率 / 22 条工具断言 / 4 个端到端场景 / 记忆消融"
$PY main.py eval

step "[8/8] 重新生成运行截图（可选）"
if [ "$SHOTS" = "1" ]; then
  $PY scripts/take_screenshots.py
else
  echo "（已跳过：加 --shots 参数可重新生成 docs/screenshots/ 下的 5 张截图）"
fi

printf '\n══════════════════════════════════════════════════════════════════════════════\n'
printf '✔ 全流程结束。产物清单：\n'
printf '   outputs/weekly_report_20261218.html   能化周报（约 73 KB，含图表/矩阵/机会/质询/复盘）\n'
printf '   outputs/hdpe_report_20261218.html     HDPE 基差专题报告\n'
printf '   outputs/recap_report_20261218.html    上周策略复盘简报\n'
printf '   outputs/eval_report.md                评估报告\n'
printf '   outputs/charts/*.svg                  SVG 图表\n'
printf '   data/memory/memory.db                 长期记忆（本次运行后：seed 1 条 + 本次任务 3 条）\n'
printf '══════════════════════════════════════════════════════════════════════════════\n'
