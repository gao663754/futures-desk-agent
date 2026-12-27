# -*- coding: utf-8 -*-
"""研究助理（知识问答）：检索知识库 + 历史记忆，给出带出处的回答。"""
from __future__ import annotations

from ..core.react import ReActAgent
from ..llm import LLMResponse, OfflineLLM, ToolCall
from .helpers import obs_of, trim


class QaAgent(ReActAgent):
    name = "qa"
    display = "研究助理"
    tag = "qa"
    max_steps = 5
    duty = """回答研究员关于研究框架、品种规则、历史结论的问题：
1) 先用 rag_search 检索研究所知识库；
2) 再用 recall_memory 检索历史任务结论；
3) 回答必须标注出处（文档标题 / 小节 / 历史日期），知识库没有的内容要如实说明。"""
    tools_used = ("rag_search", "recall_memory")

    def on_finish(self, task: dict):
        hits = self.bb.get("rag_hits") or []
        mem = self.bb.get("recalled") or []
        return {"citations": [f"{h['doc_title']}·{h['heading']}" for h in hits],
                "memory": [{"ts": m["episode"]["ts"], "query": m["episode"]["query"]} for m in mem]}


def register_offline(llm: OfflineLLM) -> None:
    def playbook(ctx: dict) -> LLMResponse:
        step = ctx["step"]
        q = (ctx["task"].get("inputs") or {}).get("query", "")
        if step == 0:
            return LLMResponse(thought="先在研究所知识库里检索与问题最相关的片段。",
                               tool_calls=[ToolCall("rag_search", {"query": q, "top_k": 3})])
        if step == 1:
            return LLMResponse(thought="再查一下历史任务记忆里有没有相关结论。",
                               tool_calls=[ToolCall("recall_memory", {"query": q, "top_k": 2})])
        rag = obs_of(ctx, "rag_search") or {}
        mem = obs_of(ctx, "recall_memory") or {}
        hits, ms = rag.get("hits", []), mem.get("hits", [])
        if hits:
            h = hits[0]
            ans = f"根据研究所知识库《{h['doc_title']}》·「{h['heading']}」：\n{trim(h['text'], 320)}"
            if len(hits) > 1:
                h2 = hits[1]
                ans += f"\n\n补充参考《{h2['doc_title']}》·「{h2['heading']}」：{trim(h2['text'], 150)}"
        else:
            ans = "研究所知识库中没有检索到直接相关的内容，建议补充资料后再提问。"
        if ms:
            m = ms[0]
            ans += f"\n\n历史记忆（{m['ts'][:10]}）：{trim(m['summary'], 150)}"
        return LLMResponse(thought="综合知识库片段与历史记忆作答，并标注出处。", text=ans)

    llm.register("qa", playbook)
