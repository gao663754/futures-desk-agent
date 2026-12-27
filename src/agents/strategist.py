# -*- coding: utf-8 -*-
"""策略研究员：把观点、数据、矛盾揉成可执行的交易机会。"""
from __future__ import annotations

from ..core.react import ReActAgent
from ..llm import LLMResponse, OfflineLLM, ToolCall
from .helpers import obs_of


class StrategistAgent(ReActAgent):
    name = "strategist"
    display = "策略研究员"
    tag = "strategist"
    max_steps = 8
    duty = """负责把"机构怎么说"翻译成"我们怎么做"：
1) compare_views 得到跨机构共识与分歧；
2) evidence_matrix 用库存/基差/月差/动量验证共识；
3) find_contradictions 找方向对立、论据冲突与关键价位重叠；
4) find_opportunities 生成含入场/止损/目标/盈亏比/置信度的机会。
机会必须有数据依据，不能只凭机构观点。"""
    tools_used = ("compare_views", "evidence_matrix", "find_contradictions", "find_opportunities")

    def on_finish(self, task: dict):
        return {"comparison": self.bb.get("comparison"), "evidence": self.bb.get("evidence"),
                "contradictions": self.bb.get("contradictions"), "opportunities": self.bb.get("opportunities")}


def register_offline(llm: OfflineLLM) -> None:
    def playbook(ctx: dict) -> LLMResponse:
        step = ctx["step"]
        d = (ctx["task"].get("inputs") or {}).get("date", "2026-12-18")
        skip_compare = bool((ctx["task"].get("inputs") or {}).get("skip_compare"))
        seq = [
            ("先做跨机构观点对比，看清哪些品种有共识、哪些在打架。", "compare_views", {}),
            ("再用库存/基差/月差/动量四因子验证共识是否被数据支持。", "evidence_matrix", {"date": d}),
            ("挖掘矛盾点：方向对立、论据冲突、多空分水岭价位。", "find_contradictions", {}),
            ("综合共识、验证与矛盾，生成带止损和盈亏比的交易机会。", "find_opportunities", {"date": d}),
        ]
        if skip_compare:
            seq = [("本期任务聚焦 HDPE 基差与结构，直接基于基差数据生成套利机会。", "find_opportunities", {"date": d})]
        if step < len(seq):
            th, tool, args = seq[step]
            return LLMResponse(thought=th, tool_calls=[ToolCall(tool, args)])

        cmp_ = obs_of(ctx, "compare_views") or {}
        ev = obs_of(ctx, "evidence_matrix") or {}
        con = obs_of(ctx, "find_contradictions") or {}
        opp = obs_of(ctx, "find_opportunities") or {}
        lines = []
        if cmp_:
            lines.append(f"{cmp_.get('n_institutions', 0)} 家机构 {cmp_.get('n_views', 0)} 条观点；"
                         f"分歧品种：{'、'.join(cmp_.get('divergent', [])) or '无'}。")
        if ev:
            validated = [i["product"] for i in ev.get("items", []) if i["verdict"] == "数据验证"]
            diverged = [i["product"] for i in ev.get("items", []) if i["verdict"] == "数据背离"]
            lines.append(f"数据验证：{('、'.join(validated) or '无')} 获库存/基差/月差/动量支持；"
                         f"{('、'.join(diverged) or '无')} 出现背离。")
        if con:
            lines.append(f"发现 {con.get('n', 0)} 个矛盾点，最高级别：{con['items'][0]['type'] + '·' + con['items'][0]['product'] if con.get('items') else '无'}。")
        if opp:
            brief = "、".join(f"{o['label']}（{o['confidence']}分）" for o in opp.get("opportunities", []))
            lines.append(f"生成 {opp.get('n', 0)} 条候选机会：{brief}。"
                         + (f" 未生成单边：{'、'.join(s['name'] for s in opp.get('skipped', []))}（多空分歧过大）。" if opp.get("skipped") else ""))
        return LLMResponse(thought="策略层面的结论已经形成，接下来交给风控官挑刺。", text="\n".join(lines) or "未生成有效机会。")

    llm.register("strategist", playbook)
