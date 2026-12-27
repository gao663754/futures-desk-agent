# -*- coding: utf-8 -*-
"""工具注册表：统一的 JSON Schema 描述、参数校验、异常隔离与耗时统计。"""
from __future__ import annotations

import json
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ToolResult:
    name: str
    args: dict
    ok: bool
    data: Any = None
    error: str = ""
    elapsed_ms: int = 0

    def text(self, limit: int = 3000) -> str:
        """给 LLM 看的观察结果（截断，避免撑爆上下文）。"""
        if not self.ok:
            return f"ERROR: {self.error}"
        s = self.data if isinstance(self.data, str) else json.dumps(self.data, ensure_ascii=False, default=str)
        return s if len(s) <= limit else s[:limit] + f"…（已截断，共 {len(s)} 字符）"

    def brief(self, limit: int = 400) -> str:
        if not self.ok:
            return f"失败：{self.error}"
        s = self.data if isinstance(self.data, str) else json.dumps(self.data, ensure_ascii=False, default=str)
        return s if len(s) <= limit else s[:limit] + "…"


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict = field(default_factory=lambda: {"type": "object", "properties": {}, "required": []})
    handler: Callable[[dict], Any] = lambda a: None
    category: str = "general"


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, name: str, description: str, parameters: dict, handler: Callable[[dict], Any],
                 category: str = "general") -> None:
        self._tools[name] = Tool(name, description, parameters, handler, category)

    def has(self, name: str) -> bool:
        return name in self._tools

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools)

    def spec(self, names: list[str] | None = None) -> list[dict]:
        items = [self._tools[n] for n in (names or self._tools) if n in self._tools]
        return [{"name": t.name, "description": t.description, "parameters": t.parameters} for t in items]

    def describe(self) -> str:
        lines = []
        for t in self._tools.values():
            params = ", ".join((t.parameters.get("properties") or {}).keys())
            lines.append(f"[{t.category}] {t.name}({params}) — {t.description}")
        return "\n".join(lines)

    @staticmethod
    def _coerce(value: Any, schema: dict) -> Any:
        t = schema.get("type")
        try:
            if t == "integer" and not isinstance(value, bool):
                return int(value)
            if t == "number" and not isinstance(value, bool):
                return float(value)
            if t == "string":
                return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
            if t == "array" and isinstance(value, str):
                return json.loads(value)
            if t == "object" and isinstance(value, str):
                return json.loads(value)
        except Exception:
            return value
        return value

    def execute(self, name: str, args: dict | None = None) -> ToolResult:
        t0 = time.time()
        args = dict(args or {})
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(name, args, False, None, f"工具不存在：{name}。可用工具：{', '.join(self._tools)}",
                              int((time.time() - t0) * 1000))
        props = tool.parameters.get("properties") or {}
        required = tool.parameters.get("required") or []
        missing = [r for r in required if r not in args or args[r] in (None, "")]
        if missing:
            return ToolResult(name, args, False, None,
                              f"缺少必填参数：{', '.join(missing)}。参数说明：{json.dumps(props, ensure_ascii=False)}",
                              int((time.time() - t0) * 1000))
        clean = {}
        for k, v in args.items():
            clean[k] = self._coerce(v, props.get(k, {})) if k in props else v
        try:
            data = tool.handler(clean)
            return ToolResult(name, clean, True, data, "", int((time.time() - t0) * 1000))
        except Exception as e:  # 异常隔离：工具失败不应终止智能体
            tb = traceback.format_exc(limit=2)
            return ToolResult(name, clean, False, None, f"{type(e).__name__}: {e} | {tb.strip().splitlines()[-1]}",
                              int((time.time() - t0) * 1000))
