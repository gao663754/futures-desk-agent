# -*- coding: utf-8 -*-
"""工作记忆：对话/任务上下文窗口，超出预算后把较早内容压缩成摘要。"""
from __future__ import annotations

import time


class WorkingMemory:
    """维护当前会话的短期上下文，并提供 scratch 便签区存放中间状态。"""

    def __init__(self, max_chars: int = 5000, keep_recent: int = 4) -> None:
        self.max_chars = max_chars
        self.keep_recent = keep_recent
        self.turns: list[dict] = []
        self.summary: str = ""
        self.scratch: dict = {}
        self.compressions: int = 0

    @property
    def size(self) -> int:
        return sum(len(t["content"]) for t in self.turns) + len(self.summary)

    def add(self, role: str, content: str) -> None:
        self.turns.append({"role": role, "content": content.strip(), "ts": time.time()})
        if self.size > self.max_chars:
            self.compress()

    def compress(self) -> None:
        """把较早的轮次压缩成一行式摘要（离线可用；在线可换 LLM 摘要）。"""
        if len(self.turns) <= self.keep_recent:
            return
        old, self.turns = self.turns[:-self.keep_recent], self.turns[-self.keep_recent:]
        lines = []
        for t in old:
            first = t["content"].replace("\n", " ").strip()
            lines.append(f"- {t['role']}: {first[:60]}{'…' if len(first) > 60 else ''}")
        merged = (self.summary + "\n" + "\n".join(lines)).strip()
        self.summary = merged[-1200:]
        self.compressions += 1

    def render(self) -> list[dict]:
        """渲染成 LLM messages 片段。"""
        out = []
        if self.summary:
            out.append({"role": "system", "content": f"【历史对话摘要】\n{self.summary}"})
        out.extend({"role": t["role"], "content": t["content"]} for t in self.turns)
        return out

    def stats(self) -> dict:
        return {"turns": len(self.turns), "chars": self.size, "compressions": self.compressions,
                "has_summary": bool(self.summary)}
