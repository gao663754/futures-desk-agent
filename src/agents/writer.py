# -*- coding: utf-8 -*-
"""报告撰写员：把黑板上的团队成果排版成可交付的 HTML 研报。"""
from __future__ import annotations

from ..core.react import ReActAgent
from ..llm import LLMResponse, OfflineLLM, ToolCall
from .helpers import obs_of, trim


class WriterAgent(ReActAgent):
    name = "writer"
    display = "报告撰写员"
    tag = "writer"
    max_steps = 8
    duty = """负责最后的交付：
1) 用 make_chart 生成需要的图表（市场走势、观点热力图、HDPE 基差等）；
2) 用 export_report 组装带核心结论、矩阵、分歧、机会、质询与风险提示的 HTML 报告；
3) 行文遵循研究员偏好：结论先行、表格优先、每个机会必须带止损。
报告中所有数字都必须来自黑板，禁止编造。"""
    tools_used = ("make_chart", "export_report")

    def on_finish(self, task: dict):
        return {"report_path": self.bb.get("report_path"), "summary_points": self.bb.get("summary_points") or []}


def register_offline(llm: OfflineLLM) -> None:
    def playbook(ctx: dict) -> LLMResponse:
        kind = (ctx["task"].get("inputs") or {}).get("report_kind", "weekly")
        step = ctx["step"]
        if kind == "hdpe":
            charts = [("hdpe_basis", "画 HDPE 五个细分类的基差走势图。"), ("hdpe_bar", "画 HDPE 综合强度排序条形图。")]
        elif kind == "recap":
            charts = []
        else:
            charts = [("market", "画主力合约 60 日归一化走势图，用于市场速览。"),
                      ("heatmap", "画机构 × 品种观点热力图。")]
        if step < len(charts):
            ck, th = charts[step]
            return LLMResponse(thought=th, tool_calls=[ToolCall("make_chart", {"kind": ck})])
        if step == len(charts):
            return LLMResponse(thought="图表就绪，组装并导出 HTML 研究报告。",
                               tool_calls=[ToolCall("export_report", {"kind": kind})])
        exp = obs_of(ctx, "export_report") or {}
        pts = exp.get("points") or []
        body = "\n".join(f"{i + 1}. {trim(p, 120)}" for i, p in enumerate(pts))
        text = f"报告已生成：{exp.get('path', '')}（{exp.get('kbytes', 0)} KB）。\n核心结论：\n{body}"
        return LLMResponse(thought="报告已导出，交付给研究员。", text=text)

    llm.register("writer", playbook)
