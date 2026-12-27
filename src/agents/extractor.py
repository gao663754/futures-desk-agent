# -*- coding: utf-8 -*-
"""研报抽取员：团队的「眼睛」，把机构周报读成结构化观点。"""
from __future__ import annotations

from pathlib import Path

from ..core.react import ReActAgent
from ..llm import LLMResponse, OfflineLLM, ToolCall
from .helpers import obs_of


class ExtractorAgent(ReActAgent):
    name = "extractor"
    display = "研报抽取员"
    tag = "extractor"
    max_steps = 10
    duty = """负责把机构周报读成结构化观点，是团队感知外部信息的入口。
1) 先用 list_reports 查看本期有哪些周报；
2) 逐份调用 extract_views 抽取观点（机构、品种、方向、强度、逻辑标签、关键价位）；
3) 一份都不能漏，也不要根据记忆编造观点。"""
    tools_used = ("list_reports", "read_report", "extract_views")

    def on_finish(self, task: dict):
        views = self.bb.get("views") or []
        return {"n_reports": len(self.bb.get("reports") or []), "n_views": len(views),
                "institutions": sorted({v["institution"] for v in views}), "views": views}


def register_offline(llm: OfflineLLM) -> None:
    def playbook(ctx: dict) -> LLMResponse:
        step = ctx["step"]
        report_date = (ctx["task"].get("inputs") or {}).get("report_date", "")
        if step == 0:
            return LLMResponse(thought="先查看本期有哪些机构的周报文件。",
                               tool_calls=[ToolCall("list_reports", {"date": report_date})])
        listing = obs_of(ctx, "list_reports") or {}
        files = [f["path"] for f in listing.get("files", [])][:6]
        if 1 <= step <= len(files):
            name = Path(files[step - 1]).name
            return LLMResponse(thought=f"第 {step} 份：读取并抽取《{name}》中每个品种的观点与关键价位。",
                               tool_calls=[ToolCall("extract_views", {"path": files[step - 1]})])
        done = [o for o in ctx.get("observations", []) if o.name == "extract_views" and o.ok]
        detail = "，".join(f"{o.data['institution']} {o.data['n_views']} 条" for o in done)
        text = f"共抽取 {len(done)} 份周报、{sum(o.data['n_views'] for o in done)} 条品种观点（{detail}）。"
        return LLMResponse(thought="全部周报已抽取完成，观点已写入共享黑板。", text=text)

    llm.register("extractor", playbook)
