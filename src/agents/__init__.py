# -*- coding: utf-8 -*-
"""多智能体团队：规划 + 6 个执行智能体（抽取/数据/策略/风控/撰写/复盘）+ 研究助理。"""
from __future__ import annotations

from ..llm import OfflineLLM
from .critic import CriticAgent, register_offline as _reg_critic
from .data_analyst import DataAnalystAgent, register_offline as _reg_data
from .extractor import ExtractorAgent, register_offline as _reg_extractor
from .planner import Intent, Plan, PlanStep, classify, make_plan, plan_lines
from .qa import QaAgent, register_offline as _reg_qa
from .reviewer import ReviewerAgent, register_offline as _reg_reviewer
from .strategist import StrategistAgent, register_offline as _reg_strategist
from .writer import WriterAgent, register_offline as _reg_writer

AGENT_CLASSES = {
    "extractor": ExtractorAgent,
    "data_analyst": DataAnalystAgent,
    "strategist": StrategistAgent,
    "critic": CriticAgent,
    "writer": WriterAgent,
    "reviewer": ReviewerAgent,
    "qa": QaAgent,
}


def register_playbooks(llm) -> None:
    """为离线推理桩注册全部智能体的推理剧本；在线 LLM 模式无需注册。"""
    if not isinstance(llm, OfflineLLM):
        return
    for fn in (_reg_extractor, _reg_data, _reg_strategist, _reg_critic, _reg_writer, _reg_reviewer, _reg_qa):
        fn(llm)


__all__ = ["AGENT_CLASSES", "register_playbooks", "classify", "make_plan", "plan_lines", "Intent", "Plan", "PlanStep"]
