# -*- coding: utf-8 -*-
"""生成系统架构图（SVG），供实验报告第 2 章使用。"""
from pathlib import Path

W, H = 1500, 980
F = "Microsoft YaHei, PingFang SC, SimHei, sans-serif"
INK = "#1f2d3d"
MUTED = "#4a5568"
LINE = "#5a6b80"
ACC = "#2b5c8a"
p = []
add = p.append

add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{F}">')
add('<defs>'
    f'<marker id="ar" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L8,3 L0,6 z" fill="{LINE}"/></marker>'
    f'<marker id="ar2" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L8,3 L0,6 z" fill="{ACC}"/></marker>'
    '</defs>')
add(f'<rect width="{W}" height="{H}" fill="#ffffff"/>')


def band(x, y, w, h, label):
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="#f2f6fc" stroke="#a9bfdb" stroke-width="1.2" stroke-dasharray="6 4"/>')
    add(f'<text x="{x + 12}" y="{y + 20}" font-size="13" font-weight="700" fill="#456a94" letter-spacing="1">{label}</text>')


def box(x, y, w, h, title, lines, fill="#ffffff", stroke="#4a6fa5", tsize=15, lsize=11.5, step=16, small=MUTED):
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
    add(f'<text x="{x + w / 2}" y="{y + 24}" font-size="{tsize}" font-weight="700" fill="{INK}" text-anchor="middle">{title}</text>')
    yy = y + 24 + 17
    for ln in lines:
        add(f'<text x="{x + w / 2}" y="{yy}" font-size="{lsize}" fill="{small}" text-anchor="middle">{ln}</text>')
        yy += step


def arrow(x1, y1, x2, y2, color=LINE, marker="ar", width=1.5, dash=None):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    add(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{width}"{d} marker-end="url(#{marker})"/>')


def label(x, y, text, size=11, color=ACC):
    add(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="600" fill="{color}">{text}</text>')


# ---------------- A 输入层 ----------------
band(14, 14, W - 28, 150, "输入层 INPUT")
box(30, 44, 330, 106, "① 用户自然语言请求",
    ["「生成 2026-12-18 能化周报：", "5 家机构观点对比、矛盾挖掘与交易机会」", "另含场景预设 / 日期 / 任务类型约束"])
box(372, 44, 350, 106, "② 机构周报 5 份（Markdown）",
    ["data/reports/20261218/*.md", "每家 6~8 条品种观点", "（方向 / 逻辑 / 止损 / 目标）共 34 条"])
box(734, 44, 350, 106, "③ 行情与基本面 CSV",
    ["data/market/*.csv（125 交易日 × 9 品种）", "期货 / 现货 / HDPE 五分类基差", "周度库存 · 开工率 · 月差"])
box(1096, 44, 376, 106, "④ 知识库与长期记忆",
    ["data/knowledge/*.md（7 篇方法、规则）", "data/memory/seed.json：上周复盘 6 条策略", "+ 6 条偏好 + 4 条事实"])

# ---------------- B 规划与推理 ----------------
band(14, 186, W - 28, 112, "规划与推理 PLANNING & REASONING")
box(30, 212, 470, 76, "规划智能体 Planner（src/agents/planner.py）",
    ["意图识别（weekly / hdpe / recap / qa）→ 任务分解 5 步 DAG", "每步给出 owner / goal / deps；未知意图回落周报场景"])
box(520, 212, 470, 76, "推理双通道（src/llm.py + src/core/react.py）",
    ["ApiLLM（OpenAI 兼容，deepseek-chat）⇄ OfflineBrain（确定性剧本）",
     "同一 ReAct JSON：{thought, action, action_input} | {final_answer}"],
    fill="#fffaf0", stroke="#d69e2e")
box(1010, 212, 462, 76, "总控编排 Orchestrator（src/orchestrator.py）",
    ["按 DAG 拓扑序派单 → 汇总黑板 → 事件总线 TraceBus（SSE）", "任务结束归档情节记忆；异常降级为可读错误事件"])

arrow(195, 150, 195, 184)
label(203, 176, "请求文本")
arrow(547, 150, 547, 184)
label(555, 176, "Markdown 原文")
arrow(909, 150, 909, 184)
label(917, 176, "CSV（经工具读取）")
arrow(1284, 150, 1284, 184)
label(1292, 176, "BM25 片段 / 历史情节")

arrow(265, 298, 265, 348)
label(273, 322, "Plan(steps[5]：id, owner, goal, deps)")
arrow(755, 298, 755, 348, dash="4 3")
label(763, 322, "thought → action（ReAct JSON）")
arrow(1241, 298, 1241, 348, dash="4 3")
label(1249, 322, "按依赖派单 / 收集 ToolResult")

# ---------------- C 多智能体协作 ----------------
band(14, 336, W - 28, 232, "多智能体协作层 MULTI-AGENT（ReActAgent 统一循环 + 共享黑板 · src/core/react.py · src/core/blackboard.py）")
agents = [
    (30, "研报抽取员 Extractor", ["list_reports → extract_views ×5", "views[34]：方向 / 评分 / 逻辑", "/ 止损 / 目标 / 标签"]),
    (272, "数据研究员 DataAnalyst", ["compute_recap（上周 6 条对账）", "hdpe_scan · basis_query ×4", "recap · hdpe · calendar · pair"]),
    (514, "策略研究员 Strategist", ["compare_views → evidence_matrix", "find_contradictions ×13", "find_opportunities → 8 候选"]),
    (756, "风控官 Critic", ["critique_opportunities", "11 条规则：盈亏比 / 证据背离 /", "拥挤 / 反方 / 分水岭 / 复盘"]),
    (998, "报告撰写员 Writer", ["make_chart ×2（market, heatmap）", "export_report(weekly)", "→ 73 KB HTML 研报"]),
    (1240, "复盘研究员 / 研究助理", ["recap：compute_recap + save_fact", "qa：rag_search + recall_memory", "（问答任务不写情节记忆）"]),
]
for i, (x, t, lines) in enumerate(agents):
    fill = "#fff4e6" if i == 3 else ("#eefaf0" if i == 4 else "#ffffff")
    stroke = "#d97706" if i == 3 else ("#2f855a" if i == 4 else "#4a6fa5")
    box(x, 368, 228, 98, t, lines, fill=fill, stroke=stroke, tsize=13.5, lsize=10.5, step=15)
    add(f'<text x="{x + 12}" y="402" font-size="10" fill="#8896a8">S{i + 1}</text>')
for i in range(4):
    x1 = agents[i][0] + 230
    x2 = agents[i + 1][0]
    arrow(x1, 415, x2, 415, color="#c05621" if i in (2, 3) else LINE)
notes = [
    "说明：水平箭头为黑板键的生产 → 消费关系（src/orchestrator.py::_dispatch）；复盘与问答为独立场景，按意图单独派单。",
    "异常分支：岗位 ok=false 时编排器重试 1 次；仍失败则该步置「降级」并发 replan 事件，继续后续步骤（degraded=true）。",
    "风控官是独立岗位：策略研究员给出候选与置信度，风控官按规则逐条质询并最终裁定评级（8 条候选中 6 条被调整）。",
    "场景规模：周报 5 智能体 / 28 ReAct 步 / 23 次工具调用 / 93 条事件；HDPE 4 个 / 18 步；复盘 2 个 / 7 步；问答 1 个 / 3 步。",
]
yy = 502
for n in notes:
    add(f'<text x="30" y="{yy}" font-size="11" fill="{MUTED}">{n}</text>')
    yy += 18

# ---------------- Row4 左：工具 / 右：状态 ----------------
band(14, 612, 692, 352, "外部工具层 TOOLS（22 个，src/tools/__init__.py · registry.py）")
box(30, 652, 660, 270, "统一协议：tool_call(name, args) → ToolResult(ok, data, error, elapsed_ms)",
    ["周报解析 reports.py：list_reports · extract_views",
     "行情分析 market.py：",
     "　basis_query · calendar_spread · pair_spread",
     "　hdpe_scan · fundamental_snapshot",
     "策略与风控 analysis.py：",
     "　compare_views · evidence_matrix · find_contradictions",
     "　find_opportunities · critique_opportunities · compute_recap",
     "记忆与交付：rag_search · recall_memory · save_fact",
     "　save_preference · position_size · make_chart · export_report"],
    tsize=13.5, lsize=11.5, step=22)

band(718, 612, 768, 352, "状态与存储 STATE & MEMORY")
box(734, 640, 738, 78, "共享黑板 Blackboard（内存字典）",
    ["键：views → comparison → evidence → contradictions → opportunities → critique → recap → hdpe → charts → report",
     "写入即触发事件；读取前校验依赖存在；周报规模：views 34 → 矩阵 5×6 → evidence 7 → 机会 8 → 质询 8"],
    tsize=13.5, lsize=10.5, step=15)
box(734, 730, 738, 118, "四层记忆（长期持久化）",
    ["工作记忆 WorkingMemory：5000 字窗口，超限压缩摘要（src/memory/working.py）",
     "情节记忆 SQLite：episodes #1 种子复盘 / #2 周报 / #3 HDPE / #4 复盘",
     "语义事实 facts · 程序性偏好 preferences（load_preferences 注入系统提示）",
     "知识库 BM25：src/memory/semantic.py，检索 hit@3 6/6"],
    tsize=13.5, lsize=10.5, step=16)
box(734, 860, 738, 84, "交付产物 outputs/（由 export_report 写入）",
    ["weekly_report_20261218.html 73 KB · hdpe 26 KB · recap 10 KB",
     "charts/*.svg（market / heatmap / hdpe_basis / hdpe_bar）· eval_report.md"],
    tsize=13.5, lsize=10.5, step=16)

# C ↔ Row4 连接
arrow(150, 568, 150, 606)
label(158, 590, "tool_call(name, args)：校验 → 执行 → 计时")
arrow(430, 612, 430, 572)
label(440, 590, "ToolResult(ok, data, error) → 写入观察")
arrow(820, 612, 820, 572, color=ACC, marker="ar2", dash="3 3")
label(832, 590, "read：黑板键 / recall_memory / rag_search")
arrow(1120, 568, 1120, 608, color=ACC, marker="ar2", dash="3 3")
label(1130, 590, "write：黑板键 · 归档情节 #2 · 写回事实")

add('</svg>')
out = Path(__file__).resolve().parent.parent / "docs" / "screenshots" / "arch.svg"
out.write_text("\n".join(p), encoding="utf-8")
print("written", out, len("\n".join(p)))
