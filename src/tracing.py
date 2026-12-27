# -*- coding: utf-8 -*-
"""事件追踪：AI 的每一步思考/行动都写入事件总线，供 CLI 打印与 Web 实时推送。"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

ICONS = {
    "task": "◆", "plan": "▣", "agent_start": "▶", "thought": "…", "tool_call": "→",
    "tool_result": "←", "final": "✔", "agent_end": "■", "critique": "⚖", "memory": "▤",
    "artifact": "▩", "error": "✖", "info": "·", "routing": "◇",
}


@dataclass
class Event:
    ts: float
    kind: str
    agent: str
    title: str
    content: str = ""
    data: dict = field(default_factory=dict)
    duration_ms: int = 0

    def to_dict(self) -> dict:
        return {
            "seq": getattr(self, "seq", 0),
            "ts": round(self.ts, 3),
            "kind": self.kind,
            "agent": self.agent,
            "title": self.title,
            "content": self.content,
            "data": self.data,
            "duration_ms": self.duration_ms,
        }


class TraceBus:
    """线程安全的事件总线。"""

    def __init__(self) -> None:
        self.events: list[Event] = []
        self._seq = 0
        self._lock = threading.Lock()
        self._subs: list[Callable[[Event], None]] = []

    def subscribe(self, fn: Callable[[Event], None]) -> None:
        self._subs.append(fn)

    def emit(self, kind: str, agent: str, title: str, content: str = "",
             data: dict | None = None, duration_ms: int = 0) -> Event:
        with self._lock:
            self._seq += 1
            ev = Event(time.time(), kind, agent, title, content, data or {}, duration_ms)
            ev.seq = self._seq  # type: ignore[attr-defined]
            self.events.append(ev)
            subs = list(self._subs)
        for fn in subs:
            try:
                fn(ev)
            except Exception:
                pass
        return ev

    def reset(self) -> None:
        with self._lock:
            self.events.clear()
            self._seq = 0

    def to_list(self) -> list[dict]:
        return [e.to_dict() for e in self.events]

    # ---- CLI 打印 ----
    def printer(self, verbose: bool = True) -> Callable[[Event], None]:
        def _print(ev: Event) -> None:
            icon = ICONS.get(ev.kind, "·")
            head = f"{icon} [{ev.agent}] {ev.title}"
            if ev.kind in ("tool_result", "info") and not verbose:
                return
            print(head)
            if ev.content:
                limit = 24 if ev.kind == "final" else 14
                for line in ev.content.splitlines()[:limit]:
                    print(f"    {line}")
        return _print
