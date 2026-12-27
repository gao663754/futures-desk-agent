# -*- coding: utf-8 -*-
"""ReAct 智能体基类：思考(Thought) → 行动(Action) → 观察(Observation) 循环。

在线模式与离线模式共用同一个循环体：
  * 在线：由 ApiLLM 读取系统提示词（含工具 Schema）推理出下一步 JSON 动作；
  * 离线：由 OfflineLLM 按注册的推理剧本产出同格式动作。
循环体、工具执行、黑板写入、事件追踪完全一致。
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from ..llm import BaseLLM, LLMError
from ..tracing import TraceBus
from .blackboard import Blackboard
from .registry import ToolRegistry, ToolResult

REACT_SYSTEM = """你现在扮演「{display}」，是「期研智团」期货投研数字团队中的一员。

【岗位职责】
{duty}

【工作方法】
1. 严格采用 ReAct 循环：先想清楚当前缺什么信息，再调用工具获取，最后给出结论。
2. 每一步只调用一个工具；工具返回 ERROR 时，先修正参数重试，不要凭空编造数据。
3. 所有数字、观点、结论必须来自工具返回值或上下文输入，禁止编造。
4. 最终答复使用简体中文，结论先行、直给判断，不要客套话。
"""


@dataclass
class AgentOutput:
    agent: str
    text: str = ""
    data: Any = None
    steps: int = 0
    tool_calls: list[str] = field(default_factory=list)
    elapsed_ms: int = 0
    ok: bool = True


class ReActAgent:
    name: str = "agent"
    display: str = "智能体"
    tag: str = "agent"           # 离线推理剧本的键
    duty: str = ""
    max_steps: int = 6
    tools_used: tuple[str, ...] = ()

    def __init__(self, llm: BaseLLM, registry: ToolRegistry, bus: TraceBus,
                 bb: Blackboard, cfg: Any = None) -> None:
        self.llm = llm
        self.registry = registry
        self.bus = bus
        self.bb = bb
        self.cfg = cfg
        self._observations: list[ToolResult] = []
        self.messages: list[dict] = []

    # ------------------------------------------------------------------
    # 提示词
    # ------------------------------------------------------------------
    def system_prompt(self, task: dict) -> str:
        return REACT_SYSTEM.format(display=self.display, duty=self.duty.strip())

    def user_prompt(self, task: dict) -> str:
        inputs = task.get("inputs") or {}
        extra = task.get("context") or ""
        s = f"【任务】{task.get('goal', '')}\n【输入】{json.dumps(inputs, ensure_ascii=False, default=str)}"
        if extra:
            s += f"\n【参考上下文】{extra}"
        return s

    # ------------------------------------------------------------------
    # 观察结果访问
    # ------------------------------------------------------------------
    def observations(self) -> list[ToolResult]:
        return self._observations

    def last_obs(self, tool_name: str | None = None) -> ToolResult | None:
        for r in reversed(self._observations):
            if r.ok and (tool_name is None or r.name == tool_name):
                return r
        return None

    def all_obs(self, tool_name: str) -> list[ToolResult]:
        return [r for r in self._observations if r.ok and r.name == tool_name]

    # ------------------------------------------------------------------
    # 主循环
    # ------------------------------------------------------------------
    def run(self, task: dict) -> AgentOutput:
        t0 = time.time()
        self._observations = []
        self.messages = [{"role": "system", "content": self.system_prompt(task)},
                         {"role": "user", "content": self.user_prompt(task)}]
        self.bus.emit("agent_start", self.display, f"{self.display} 接单：{task.get('goal', '')[:60]}")
        tool_specs = self.registry.spec(list(self.tools_used)) if self.tools_used else None
        final_text, steps, called = "", 0, []
        ok = True
        try:
            for step in range(self.max_steps + 1):
                steps = step + 1
                resp = self.llm.complete(self.messages, tools=tool_specs, tag=self.tag, step=step,
                                         task=task, observations=self._observations)
                if resp.thought:
                    self.bus.emit("thought", self.display, f"思考（第 {step + 1} 步）", resp.thought)
                if not resp.tool_calls:
                    final_text = (resp.text or "").strip()
                    self.bus.emit("final", self.display, f"{self.display} 结论", final_text)
                    break
                for call in resp.tool_calls:
                    if step >= self.max_steps:
                        final_text = final_text or "达到最大推理步数，提前结束。"
                        break
                    self.bus.emit("tool_call", self.display, f"调用工具 {call.name}",
                                  json.dumps(call.arguments, ensure_ascii=False))
                    result = self.registry.execute(call.name, call.arguments)
                    self._observations.append(result)
                    called.append(call.name)
                    self.bus.emit("tool_result", self.display,
                                  f"{call.name} {'成功' if result.ok else '失败'} · {result.elapsed_ms}ms",
                                  result.brief(260))
                    self.messages.append({"role": "assistant", "content": json.dumps(
                        {"thought": resp.thought, "action": call.name, "action_input": call.arguments},
                        ensure_ascii=False)})
                    self.messages.append({"role": "user", "content": f"观察[{call.name}]：{result.text(2400)}"})
            if not final_text:
                final_text = "推理步数已达上限，未能形成最终结论。"
                ok = False
        except LLMError as e:
            ok = False
            final_text = f"模型调用失败：{e}"
            self.bus.emit("error", self.display, "模型调用失败", str(e))
        except Exception as e:  # 智能体内部异常隔离
            ok = False
            final_text = f"执行异常：{type(e).__name__}: {e}"
            self.bus.emit("error", self.display, "执行异常", final_text)

        elapsed = int((time.time() - t0) * 1000)
        try:
            data = self.on_finish(task) if ok else None
        except Exception as e:
            ok = False
            data = None
            self.bus.emit("error", self.display, "结果整理失败", f"{type(e).__name__}: {e}")
        out = AgentOutput(self.display, final_text, data, steps, called, elapsed, ok)
        self.bus.emit("agent_end", self.display, f"{self.display} 完成 · {steps} 步 · {elapsed}ms")
        return out

    # ------------------------------------------------------------------
    # 子类钩子
    # ------------------------------------------------------------------
    def on_finish(self, task: dict) -> Any:
        r = self.last_obs()
        return r.data if r else None
