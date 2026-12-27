# -*- coding: utf-8 -*-
"""共享黑板：多智能体之间传递中间结论的"工作台面"。"""
from __future__ import annotations

import json
import threading
from typing import Any


class Blackboard:
    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._lock = threading.Lock()
        self.history: list[tuple[str, str]] = []   # (key, agent)

    def put(self, key: str, value: Any, agent: str = "") -> None:
        with self._lock:
            self._data[key] = value
            self.history.append((key, agent))

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(key, default)

    def require(self, key: str) -> Any:
        v = self.get(key)
        if v is None:
            raise KeyError(f"黑板缺少关键数据：{key}")
        return v

    def keys(self) -> list[str]:
        return list(self._data)

    def snapshot(self) -> dict:
        out = {}
        for k, v in self._data.items():
            s = json.dumps(v, ensure_ascii=False, default=str)
            out[k] = v if len(s) <= 4000 else f"<{type(v).__name__}, {len(s)} chars>"
        return out

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
            self.history.clear()
