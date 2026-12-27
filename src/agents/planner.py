# -*- coding: utf-8 -*-
"""规划层：意图识别 + 任务分解（DAG）。

两种模式共用这里的计划结构：离线由规则完成，在线也先由规则给出骨架，
避免大模型"想太多"导致漏步或死循环（工程上更可控）。
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Intent:
    key: str
    label: str
    reason: str


@dataclass
class PlanStep:
    id: str
    agent_key: str
    agent: str
    goal: str
    deps: list[str] = field(default_factory=list)
    optional: bool = False


@dataclass
class Plan:
    intent: Intent
    title: str
    steps: list[PlanStep]
    report_kind: str = "weekly"


WEEKLY_KEYWORDS = ["周报", "观点对比", "机构", "对比", "策略", "观点", "能化"]
RECAP_KEYWORDS = ["复盘", "上周", "回顾", "表现如何", "上周策略", "胜率", "打脸"]
HDPE_KEYWORDS = ["hdpe", "基差", "膜料", "注塑", "拉丝", "中空", "管材", "细分类", "强弱", "结构"]


QA_WORDS = ["什么是", "什么", "为什么", "怎么", "如何", "区别", "框架", "规则", "纪律", "哪些", "吗", "？", "?"]
TASK_WORDS = ["生成", "做一次", "写", "扫描", "排序", "对比", "复盘", "挖掘", "帮我", "整理", "出一份", "给我"]


QA_WORDS = ["什么是", "什么", "为什么", "怎么", "如何", "区别", "框架", "规则", "纪律", "哪些", "吗", "？", "?"]
TASK_WORDS = ["生成", "做一次", "写", "扫描", "排序", "对比", "复盘", "挖掘", "帮我", "整理", "出一份", "给我"]


def classify(query: str) -> Intent:
    q = (query or "").strip().lower()
    if any(k in q for k in RECAP_KEYWORDS):
        return Intent("recap", "策略复盘", f"命中复盘类关键词：{[k for k in RECAP_KEYWORDS if k in q][0]}")
    ask_like = any(k in q for k in QA_WORDS)
    task_like = any(k in q for k in TASK_WORDS)
    if ask_like and not task_like:
        return Intent("qa", "知识问答", "问句且未包含任务型动词，走知识库问答")
    if any(k in q for k in HDPE_KEYWORDS) and not any(k in q for k in ("周报", "机构", "观点对比")):
        return Intent("hdpe_basis", "HDPE 基差扫描", f"命中基差/HDPE 关键词：{[k for k in HDPE_KEYWORDS if k in q][0]}")
    if any(k in q for k in WEEKLY_KEYWORDS):
        return Intent("weekly_review", "能化周度观点对比", f"命中周度研究关键词：{[k for k in WEEKLY_KEYWORDS if k in q][:2]}")
    if ask_like:
        return Intent("qa", "知识问答", "问句且无更明确的任务关键词")
    return Intent("weekly_review", "能化周度观点对比", "未命中其他场景，按默认周度研究任务处理")


def make_plan(intent: Intent) -> Plan:
    if intent.key == "weekly_review":
        steps = [
            PlanStep("S1", "extractor", "研报抽取员", "读取本期全部机构周报，抽取结构化观点写入黑板"),
            PlanStep("S2", "data_analyst", "数据研究员", "复盘上周策略，扫描 HDPE 基差与关键品种行情数据", deps=["S1"], optional=True),
            PlanStep("S3", "strategist", "策略研究员", "跨机构对比 → 数据验证 → 矛盾挖掘 → 生成交易机会", deps=["S1", "S2"]),
            PlanStep("S4", "critic", "风控官", "逐条质询机会的盈亏比、证据、拥挤度与可执行性，给出最终评级", deps=["S3"]),
            PlanStep("S5", "writer", "报告撰写员", "生成图表并导出 HTML 研究报告", deps=["S4"]),
        ]
        return Plan(intent, "能化板块机构观点对比与交易机会周报", steps, "weekly")
    if intent.key == "hdpe_basis":
        steps = [
            PlanStep("S1", "data_analyst", "数据研究员", "HDPE 五个细分类基差扫描 + L 月差/价差 + 上周策略复盘"),
            PlanStep("S2", "strategist", "策略研究员", "基于基差与库存数据生成结构性套利机会"),
            PlanStep("S3", "critic", "风控官", "质询结构套利的可执行性、盈亏比与拥挤度"),
            PlanStep("S4", "writer", "报告撰写员", "生成 HDPE 基差图表并导出专题报告"),
        ]
        return Plan(intent, "HDPE 细分类基差强弱扫描与结构套利专题", steps, "hdpe")
    if intent.key == "recap":
        steps = [
            PlanStep("S1", "reviewer", "复盘研究员", "从记忆取出上期策略，用本周行情逐条对账并提炼经验，写回长期记忆"),
            PlanStep("S2", "writer", "报告撰写员", "导出复盘简报"),
        ]
        return Plan(intent, "上周策略复盘与归因简报", steps, "recap")
    steps = [PlanStep("S1", "qa", "研究助理", "检索知识库与历史记忆，给出带出处的回答")]
    return Plan(intent, "研究知识问答", steps, "qa")


def plan_lines(plan: Plan) -> list[str]:
    return [f"{s.id} [{s.agent}] {s.goal}" + (f"（依赖 {','.join(s.deps)}）" if s.deps else "") for s in plan.steps]
