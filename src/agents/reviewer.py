# -*- coding: utf-8 -*-
"""复盘研究员：把上期策略的胜负归因，提炼成可复用的经验写回长期记忆。"""
from __future__ import annotations

from ..core.react import ReActAgent
from ..llm import LLMResponse, OfflineLLM, ToolCall
from .helpers import obs_of, obs_all


class ReviewerAgent(ReActAgent):
    name = "reviewer"
    display = "复盘研究员"
    tag = "reviewer"
    max_steps = 8
    duty = """负责"吃一堑长一智"：
1) compute_recap 把上期策略与本期行情逐条对账；
2) recall_memory / rag_search 调取历史复盘与复盘纪律；
3) save_fact 把本次复盘结论写入长期记忆，下一次策略生成时必须引用。
复盘要回答三个问题：哪条对了、哪条错了、下次怎么改。"""
    tools_used = ("compute_recap", "recall_memory", "rag_search", "save_fact")

    def on_finish(self, task: dict):
        return {"recap": self.bb.get("recap"), "recalled": self.bb.get("recalled")}


def _review_value(rc: dict) -> str:
    s = rc["summary"]
    losses = [r for r in rc["results"] if r["verdict"] in ("止损", "浮亏")]
    wins = [r for r in rc["results"] if r["verdict"] in ("止盈", "兑现中")]
    parts = [f"{rc['week_end']} 策略复盘：{s['n']} 条策略（触发 {s.get('triggered', s['n'])} 条）胜率 {s['win_rate']:.0f}%、平均盈亏 {s['avg_pnl_pct']:+.2f}%"]
    if wins:
        parts.append("兑现：" + "、".join(f"{r['label']} {r['pnl_pct']:+.2f}%" for r in wins))
    if losses:
        parts.append("亏损：" + "、".join(f"{r['label']} {r['pnl_pct']:+.2f}%" for r in losses))
    lessons = []
    if any(r["kind"] == "spread" for r in losses):
        lessons.append("价差策略在单边趋势中容易被压缩，再次介入需等待确认信号并设置价差止损")
    if any("UR" in r["label"] for r in losses):
        lessons.append("逆出口政策预期做空胜率低，应下调置信度或回避")
    if wins:
        lessons.append("低库存 + 供给收缩的品种做多胜率最高")
    if losses:
        parts.append("教训：" + "；".join(lessons or ["严格执行止损，亏损后先复盘再出手"]))
    return "；".join(parts) + "。"


def register_offline(llm: OfflineLLM) -> None:
    def playbook(ctx: dict) -> LLMResponse:
        step = ctx["step"]
        d = (ctx["task"].get("inputs") or {}).get("date", "2026-12-18")
        if step == 0:
            return LLMResponse(thought="先从情节记忆取出上期策略，用本周行情逐条对账。",
                               tool_calls=[ToolCall("compute_recap", {"after_date": d})])
        if step == 1:
            return LLMResponse(thought="调取历史上类似复盘的记忆，看看有没有可复用的教训。",
                               tool_calls=[ToolCall("recall_memory", {"query": "上周策略复盘 教训 胜率"})])
        if step == 2:
            return LLMResponse(thought="检索研究所的复盘纪律与风控规则。",
                               tool_calls=[ToolCall("rag_search", {"query": "复盘纪律 止损 等待确认 仓位"})])
        if step == 3:
            rc = obs_of(ctx, "compute_recap") or {}
            val = _review_value(rc) if rc else "本期无历史策略可复盘"
            key = f"复盘结论-{rc.get('after_date', d)}"
            return LLMResponse(thought="把本次复盘结论写入语义事实记忆，下一次策略生成时会检索到它。",
                               tool_calls=[ToolCall("save_fact", {"key": key, "value": val, "source": "复盘智能体", "confidence": 0.85})])
        rc = obs_of(ctx, "compute_recap") or {}
        rows = "\n".join(f"- {r['label']}：{r['verdict']}（{r['pnl_pct']:+.2f}%，最大有利 {r['mfe_pct']:+.2f}% / 最大不利 {r['mae_pct']:+.2f}%）"
                         for r in rc.get("results", []))
        s = rc.get("summary", {})
        text = (f"复盘结论（{rc.get('week_end', '')} → {rc.get('after_date', '')}）：{s.get('n', 0)} 条策略（触发 {s.get('triggered', 0)} 条），"
                f"胜率 {s.get('win_rate', 0):.0f}%，平均盈亏 {s.get('avg_pnl_pct', 0):+.2f}%。\n{rows}\n\n"
                f"经验已写入长期记忆：{_review_value(rc) if rc else '无'}")
        return LLMResponse(thought="复盘完成，经验已沉淀到记忆库。", text=text)

    llm.register("reviewer", playbook)
