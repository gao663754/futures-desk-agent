# -*- coding: utf-8 -*-
"""数据研究员：团队的「计算器」，负责复盘对账与行情/基差/库存取数。"""
from __future__ import annotations

from ..core.react import ReActAgent
from ..llm import LLMResponse, OfflineLLM, ToolCall
from .helpers import obs_of


class DataAnalystAgent(ReActAgent):
    name = "data_analyst"
    display = "数据研究员"
    tag = "data_analyst"
    max_steps = 14
    duty = """负责一切需要精确计算的数据工作：
1) 用 compute_recap 把上一期策略拿到本周行情里对账；
2) 用 hdpe_scan 扫描 HDPE 五个细分类的基差强弱；
3) 用 basis_query / calendar_spread / pair_spread / fundamental_snapshot 核对关键品种；
4) 所有结论必须带数字，不要估算。"""
    tools_used = ("compute_recap", "hdpe_scan", "basis_query", "calendar_spread", "pair_spread",
                  "fundamental_snapshot", "market_quote")

    def on_finish(self, task: dict):
        return {"recap": self.bb.get("recap"), "hdpe": self.bb.get("hdpe"),
                "basis": self.bb.get("basis"), "calendar": self.bb.get("calendar")}


def register_offline(llm: OfflineLLM) -> None:
    def playbook(ctx: dict) -> LLMResponse:
        step = ctx["step"]
        d = (ctx["task"].get("inputs") or {}).get("date", "2026-12-18")
        seq = [
            ("先把记忆里上周给出的策略拿到本周行情里逐条对账。", "compute_recap", {"after_date": d}),
            ("扫描 HDPE 五个细分类的基差、分位与综合强度。", "hdpe_scan", {"date": d}),
            ("核对甲醇基差位置。", "basis_query", {"product": "MA", "date": d}),
            ("核对聚乙烯基差位置。", "basis_query", {"product": "L", "date": d}),
            ("核对苯乙烯基差位置。", "basis_query", {"product": "EB", "date": d}),
            ("核对尿素基差位置。", "basis_query", {"product": "UR", "date": d}),
            ("查看甲醇月差结构（back/contango）。", "calendar_spread", {"product": "MA", "date": d}),
            ("查看 L-PP 价差所处历史分位。", "pair_spread", {"a": "L", "b": "PP", "date": d}),
            ("查看甲醇库存与开工的四周变化。", "fundamental_snapshot", {"product": "MA", "date": d}),
        ]
        if step < len(seq):
            th, tool, args = seq[step]
            return LLMResponse(thought=th, tool_calls=[ToolCall(tool, args)])

        # ---- 汇总数据要点 ----
        parts = []
        rc = obs_of(ctx, "compute_recap")
        if rc:
            s = rc["summary"]
            parts.append(f"上周 {s['n']} 条策略胜率 {s['win_rate']:.0f}%、平均盈亏 {s['avg_pnl_pct']:+.2f}%")
        hd = obs_of(ctx, "hdpe_scan")
        if hd:
            r = hd["rank"]
            parts.append(f"HDPE 最强 {r[0]['grade']}（基差 {r[0]['basis']:+.0f}、分位 {r[0]['pct_60d']:.0f}%、强度 {r[0]['strength']:.1f}），"
                         f"最弱 {r[-1]['grade']}（基差 {r[-1]['basis']:+.0f}、强度 {r[-1]['strength']:.1f}）")
        for b in obs_all_basis(ctx):
            parts.append(f"{b['name']}基差 {b['basis']:+.0f}（分位 {b['pct_rank_60d']:.0f}%，{b['signal']}）")
        cal = obs_of(ctx, "calendar_spread")
        if cal:
            parts.append(f"甲醇月差 {cal['spread']:+.0f}（{cal['structure']}，建议{cal['suggest']}）")
        ps = obs_of(ctx, "pair_spread")
        if ps:
            parts.append(f"L-PP 价差 {ps['spread']:.0f}（60日分位 {ps['pct_rank_60d']:.0f}%）")
        fs = obs_of(ctx, "fundamental_snapshot")
        if fs:
            parts.append("；".join(fs.get("notes", [])) + f"，基本面倾向{fs['bias']}")
        text = "数据核对完成：" + "；".join(parts) + "。"
        return LLMResponse(thought="数据核对完毕，已全部写入共享黑板，供策略研究员使用。", text=text)

    llm.register("data_analyst", playbook)


def obs_all_basis(ctx: dict) -> list:
    return [o.data for o in ctx.get("observations", []) if o.name == "basis_query" and o.ok]
