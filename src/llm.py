# -*- coding: utf-8 -*-
"""LLM 适配层。

两种大脑，同一套 ReAct 协议：
  * ApiLLM     —— 任意 OpenAI 兼容接口（DeepSeek / Qwen / 智谱 / OpenAI），真实大模型推理；
  * OfflineLLM —— 离线"确定性推理桩"：按剧本产出与在线模式完全一致的 JSON 动作，
                  用于无 API Key 时的演示、单元测试与回归评估。

工具的 JSON Schema、ReAct 输出格式在两种模式下完全一致，因此切换只需改配置。
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable


class LLMError(RuntimeError):
    pass


@dataclass
class ToolCall:
    name: str
    arguments: dict = field(default_factory=dict)
    call_id: str = "call_1"


@dataclass
class LLMResponse:
    thought: str = ""
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict = field(default_factory=dict)


def parse_react_output(text: str) -> LLMResponse:
    """宽容解析 ReAct JSON 输出：容忍 ```json 包裹、前后说明文字、字段别名。"""
    raw = (text or "").strip()
    if not raw:
        return LLMResponse(text="")
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.S).strip()
    obj = None
    try:
        obj = json.loads(cleaned)
    except Exception:
        m = re.search(r"\{", cleaned)
        if m:
            try:
                obj, _ = json.JSONDecoder().raw_decode(cleaned[m.start():])
            except Exception:
                obj = None
    if not isinstance(obj, dict):
        return LLMResponse(text=raw)

    thought = str(obj.get("thought") or obj.get("思考") or "").strip()
    action = obj.get("action") or obj.get("tool") or obj.get("action_name") or obj.get("工具")
    if isinstance(action, str) and action.strip():
        args = None
        for k in ("action_input", "args", "input", "arguments", "参数"):
            if k in obj:
                args = obj[k]
                break
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except Exception:
                args = {"query": args}
        if not isinstance(args, dict):
            args = {}
        return LLMResponse(thought=thought, tool_calls=[ToolCall(action.strip(), args)])
    final = None
    for k in ("final_answer", "final", "answer", "response", "最终答复"):
        if k in obj and obj[k] is not None:
            final = obj[k]
            break
    if final is not None:
        return LLMResponse(thought=thought, text=final if isinstance(final, str) else json.dumps(final, ensure_ascii=False))
    return LLMResponse(thought=thought, text=cleaned)


class BaseLLM:
    is_offline: bool = False
    label: str = "base"

    def complete(self, messages: list[dict], tools: list[dict] | None = None, **meta: Any) -> LLMResponse:
        raise NotImplementedError


class OfflineLLM(BaseLLM):
    """离线确定性推理桩。每个智能体把自己的"推理剧本"注册到 tag 上。"""

    is_offline = True
    label = "offline"

    def __init__(self) -> None:
        self._books: dict[str, Callable[[dict], LLMResponse]] = {}
        self.calls = 0

    def register(self, tag: str, fn: Callable[[dict], LLMResponse]) -> None:
        self._books[tag] = fn

    def has(self, tag: str) -> bool:
        return tag in self._books

    def complete(self, messages: list[dict], tools: list[dict] | None = None, **meta: Any) -> LLMResponse:
        self.calls += 1
        tag = meta.get("tag", "")
        fn = self._books.get(tag)
        if fn is None:
            return LLMResponse(text=f"（离线模式：未注册 {tag} 的推理剧本）")
        ctx = dict(meta)
        ctx["messages"] = messages
        return fn(ctx)


def scripted(steps: list[dict]) -> Callable[[dict], LLMResponse]:
    """把剧本步骤列表包装成 OfflineLLM 可用的推理函数。

    每个 step 形如：
        {"thought": "...", "tool": "tool_name", "args": lambda ctx: {...}}
        {"thought": "...", "final": lambda ctx: "最终答复文本"}
    ctx["observations"] 为已执行工具的观察结果列表（含 tool / args / ok / data）。
    """
    def _fn(ctx: dict) -> LLMResponse:
        i = int(ctx.get("step", 0))
        if i >= len(steps):
            return LLMResponse(thought="步骤已用尽", text="（推理剧本结束）")
        s = steps[i]
        thought = s.get("thought", "")
        if isinstance(thought, str) and "{" in thought:
            try:
                thought = thought.format(**ctx)
            except Exception:
                pass
        if s.get("tool"):
            args = s["args"](ctx) if callable(s.get("args")) else (s.get("args") or {})
            return LLMResponse(thought=thought, tool_calls=[ToolCall(s["tool"], args or {})])
        final = s["final"](ctx) if callable(s.get("final")) else str(s.get("final", ""))
        return LLMResponse(thought=thought, text=final)
    return _fn


class ApiLLM(BaseLLM):
    """OpenAI 兼容 Chat Completions 接口（仅用标准库 urllib，无第三方依赖）。"""

    is_offline = False
    label = "api"

    def __init__(self, base_url: str, api_key: str, model: str,
                 temperature: float = 0.2, max_tokens: int = 1200, timeout: int = 90) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.calls = 0
        self.total_tokens = 0

    @property
    def endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        if re.search(r"/v\d+$", self.base_url) or self.base_url.endswith("/compatible-mode/v1"):
            return self.base_url + "/chat/completions"
        return self.base_url + "/v1/chat/completions"

    def complete(self, messages: list[dict], tools: list[dict] | None = None, **meta: Any) -> LLMResponse:
        system_note = ""
        if tools:
            system_note = (
                "\n\n【可用工具】\n" + json.dumps(tools, ensure_ascii=False)
                + "\n\n每一步只输出**一个** JSON 对象（不要输出其他文字）：\n"
                '调用工具：{"thought": "简短思考", "action": "工具名", "action_input": {...}}\n'
                '给出结论：{"thought": "简短思考", "final_answer": "最终答复"}'
            )
        msgs = []
        for m in messages:
            content = m.get("content", "")
            if m.get("role") == "system":
                content += system_note
            msgs.append({"role": m.get("role", "user"), "content": content})
        payload = {
            "model": self.model,
            "messages": msgs,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": False,
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self.endpoint, data=body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
        )
        last_err: Exception | None = None
        for attempt in range(2):
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                self.calls += 1
                usage = data.get("usage") or {}
                self.total_tokens += int(usage.get("total_tokens", 0))
                text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                out = parse_react_output(text)
                out.usage = usage
                return out
            except urllib.error.HTTPError as e:  # 4xx 不重试
                detail = ""
                try:
                    detail = e.read().decode("utf-8", "ignore")[:300]
                except Exception:
                    pass
                last_err = LLMError(f"HTTP {e.code}: {detail}")
                if 400 <= e.code < 500:
                    break
            except Exception as e:  # 网络抖动重试一次
                last_err = e
            time.sleep(1.0 + attempt)
        raise LLMError(f"LLM 调用失败：{last_err}")


def build_llm(cfg) -> BaseLLM:
    if cfg.llm.mode == "api" and cfg.llm.api_key:
        return ApiLLM(cfg.llm.base_url, cfg.llm.api_key, cfg.llm.model,
                      cfg.llm.temperature, cfg.llm.max_tokens, cfg.llm.timeout)
    return OfflineLLM()
