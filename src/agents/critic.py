# -*- coding: utf-8 -*-
"""风控官：团队里的「反方」，专门挑刺。"""
from __future__ import annotations

from ..core.react import ReActAgent
from ..llm import LLMResponse, OfflineLLM, ToolCall
from .helpers import obs_of


class CriticAgent(ReActAgent):
    name = "critic"
    display = "风控官"
    tag = "critic"
    max_steps = 5
    duty = """你是独立的买方风控官，只做一件事：给策略研究员泼冷水。
调用 critique_opportunities 逐条复核机会，重点质疑：
1) 有没有明确止损、盈亏比是否 >= 1.5；
2) 数据端是否背离；
3) 是否拥挤、是否只是单一机构观点；
4) 上周同策略是否刚亏过钱；
5) 现货结构能否用期货执行。
你的结论是"维持/降级/驳回"，必须给出可执行的附加条件。"""
    tools_used = ("critique_opportunities",)

    def on_finish(self, task: dict):
        return {"critique": self.bb.get("critique")}


def register_offline(llm: OfflineLLM) -> None:
    def playbook(ctx: dict) -> LLMResponse:
        step = ctx["step"]
        if step == 0:
            return LLMResponse(thought="逐条复核策略研究员给出的机会：止损、盈亏比、证据、拥挤度和可执行性。",
                               tool_calls=[ToolCall("critique_opportunities", {})])
        res = obs_of(ctx, "critique_opportunities") or {}
        s = res.get("summary", {})
        detail = "；".join(f"{r['label']} {r['original_grade']}→{r['final_grade']}（{r['original_confidence']}→{r['final_confidence']}）"
                          for r in res.get("reviews", []))
        text = (f"复核 {s.get('n', 0)} 条机会：推荐 {s.get('推荐', 0)}、观察 {s.get('观察', 0)}、"
                f"回避 {s.get('回避', 0)}、驳回 {s.get('驳回', 0)}；调整 {s.get('downgraded', 0)} 条，"
                f"平均置信度变化 {s.get('avg_drop', 0):+.1f} 分。{detail}")
        return LLMResponse(thought="质询完成：被降级的机会必须附带等待确认的条件，避免追高接盘。", text=text)

    llm.register("critic", playbook)
