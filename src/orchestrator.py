# -*- coding: utf-8 -*-
"""总控编排：意图识别 → 任务分解 → 按 DAG 调度智能体 → 记忆归档 → 交付。"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from .agents import AGENT_CLASSES, classify, make_plan, plan_lines, register_playbooks
from .config import AppConfig
from .core.blackboard import Blackboard
from .llm import OfflineLLM, build_llm
from .market import MarketData
from .memory import KnowledgeBase, MemoryStore, WorkingMemory
from .tools import ToolEnv, build_registry
from .tracing import TraceBus


@dataclass
class RunResult:
    query: str
    intent: str
    intent_label: str
    title: str
    answer: str = ""
    report_path: str | None = None
    plan: list[dict] = field(default_factory=list)
    agents: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    episode_id: int | None = None
    degraded: bool = False
    highlights: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "query": self.query, "intent": self.intent, "intent_label": self.intent_label,
            "title": self.title, "answer": self.answer, "report_path": self.report_path,
            "plan": self.plan, "agents": self.agents, "stats": self.stats,
            "episode_id": self.episode_id, "degraded": self.degraded,
            "highlights": self.highlights, "events": self.events,
        }


class Orchestrator:
    def __init__(self, cfg: AppConfig, llm=None, bus: TraceBus | None = None) -> None:
        self.cfg = cfg
        self.bus = bus or TraceBus()
        self.md = MarketData(cfg.data_path / "market")
        self.kb = KnowledgeBase(cfg.data_path / "knowledge")
        self.store = MemoryStore(cfg.db_file, cfg.data_path / "memory" / "seed.json")
        self.llm = llm or build_llm(cfg)
        register_playbooks(self.llm)
        self.working = WorkingMemory(cfg.memory.max_working_chars)
        self.last_result: RunResult | None = None

    # ------------------------------------------------------------------ 会话
    def new_session(self) -> None:
        self.bb = Blackboard()
        self.env = ToolEnv(self.cfg, self.md, self.kb, self.store, self.bus, self.bb)
        self.registry = build_registry(self.env)
        self.agents = {k: cls(self.llm, self.registry, self.bus, self.bb, self.cfg) for k, cls in AGENT_CLASSES.items()}

    # ------------------------------------------------------------------ 主流程
    def run(self, query: str, task_type: str | None = None) -> RunResult:
        t0 = time.time()
        self.bus.reset()
        self.new_session()
        intent = classify(query)
        if task_type:
            from .agents.planner import Intent
            labels = {"weekly_review": "能化周度观点对比", "hdpe_basis": "HDPE 基差扫描", "recap": "策略复盘", "qa": "知识问答"}
            if task_type in labels:
                intent = Intent(task_type, labels[task_type], "命令行 --task 强制指定")
        plan = make_plan(intent)
        run_info: dict = {"mode": "离线规则推理（OfflineBrain）" if isinstance(self.llm, OfflineLLM) else f"在线大模型（{self.cfg.llm.model}）",
                          "model": "offline-deterministic" if isinstance(self.llm, OfflineLLM) else self.cfg.llm.model,
                          "agents": [], "steps": 0, "tool_calls": 0, "elapsed_ms": 0}
        self.bb.put("run_info", run_info, "orchestrator")

        self.bus.emit("task", "研究员", query, f"意图识别：{intent.label}（{intent.reason}）")
        self.bus.emit("plan", "规划智能体", f"任务分解为 {len(plan.steps)} 步（DAG）", "\n".join(plan_lines(plan)))
        self.working.add("user", query)

        shared_inputs = {
            "weekly_review": {"date": self.cfg.week_end, "report_date": self.cfg.report_date, "report_kind": "weekly"},
            "hdpe_basis": {"date": self.cfg.week_end, "report_kind": "hdpe", "skip_compare": True},
            "recap": {"date": self.cfg.week_end, "report_kind": "recap"},
            "qa": {"query": query},
        }[intent.key]

        agent_rows: list[dict] = []
        outputs: list[dict] = []
        degraded = False
        for step in plan.steps:
            agent = self.agents[step.agent_key]
            task = {"goal": step.goal, "inputs": dict(shared_inputs)}
            out = agent.run(task)
            if not out.ok:  # 失败重试一次，仍失败则降级继续（动态重规划）
                self.bus.emit("info", "规划智能体", f"{step.id} 执行失败，触发重试", out.text[:120])
                out = agent.run(task)
            if not out.ok:
                degraded = True
                self.bus.emit("replan", "规划智能体", f"{step.id} 重试失败，降级继续后续步骤",
                              "报告将缺少该环节的产出，已在附录标注。")
            called = {}
            for r in agent.observations():
                called[r.name] = called.get(r.name, 0) + 1
            row = {"id": step.id, "key": step.agent_key, "name": out.agent, "status": "完成" if out.ok else "降级",
                   "steps": out.steps, "tools": len(out.tool_calls), "elapsed_ms": out.elapsed_ms,
                   "note": (out.text or "").replace("\n", " ")[:70], "tool_detail": called,
                   "goal": step.goal, "text": out.text}
            agent_rows.append(row)
            outputs.append({"step": step, "output": out})
            run_info["agents"].append({k: row[k] for k in ("name", "status", "steps", "tools", "elapsed_ms", "note")})
            run_info["steps"] += out.steps
            run_info["tool_calls"] += len(out.tool_calls)
            self.working.add("assistant", f"[{out.agent}] {out.text[:200]}")

        run_info["elapsed_ms"] = int((time.time() - t0) * 1000)
        report_path = self.bb.get("report_path")
        if intent.key == "qa":
            answer = outputs[0]["output"].text if outputs else ""
        elif intent.key == "recap":
            answer = (outputs[0]["output"].text if outputs else "") + (f"\n\n复盘简报：{report_path}" if report_path else "")
        else:
            pts = self.bb.get("summary_points") or []
            crit = (self.bb.get("critique") or {}).get("summary") or {}
            head = f"任务完成：{plan.title}。"
            if crit:
                head += f" 风控复核 {crit.get('n', 0)} 条机会：推荐 {crit.get('推荐', 0)} 条、观察 {crit.get('观察', 0)} 条、回避 {crit.get('回避', 0)} 条。"
            pts_plain = [p.replace("<b>", "").replace("</b>", "") for p in pts]
            answer = head + "\n核心结论：\n" + "\n".join(f"{i + 1}. {p}" for i, p in enumerate(pts_plain))
            if report_path:
                answer += f"\n\n研究报告：{report_path}"

        episode_id = None
        if intent.key != "qa":
            episode_id = self._archive(intent.key, query, plan.title)

        stats = {"steps": run_info["steps"], "tool_calls": run_info["tool_calls"],
                 "elapsed_ms": run_info["elapsed_ms"], "n_events": len(self.bus.events),
                 "n_agents": len(agent_rows), "degraded": degraded,
                 "mode": run_info["mode"]}
        res = RunResult(query=query, intent=intent.key, intent_label=intent.label, title=plan.title,
                        answer=answer, report_path=report_path,
                        plan=[{"id": s.id, "agent": s.agent, "goal": s.goal, "deps": s.deps} for s in plan.steps],
                        agents=agent_rows, events=self.bus.to_list(), stats=stats, episode_id=episode_id,
                        degraded=degraded, highlights=self._highlights())
        self.last_result = res
        self.bus.emit("final", "总控", "任务完成", answer)
        res.events = self.bus.to_list()
        res.stats["n_events"] = len(res.events)
        return res

    # ------------------------------------------------------------------ 高亮信息（给 UI / 命令行）
    def _highlights(self) -> dict:
        bb = self.bb
        crit = (bb.get("critique") or {})
        rev = {r["id"]: r for r in crit.get("reviews", [])}
        opps = []
        for o in ((bb.get("opportunities") or {}).get("opportunities") or []):
            r = rev.get(o["id"], {})
            opps.append({"id": o["id"], "label": o["label"], "type": o["type"], "grade": r.get("final_grade", ""),
                         "confidence": r.get("final_confidence", o["confidence"]), "verdict": r.get("verdict", "")})
        return {
            "opportunities": opps,
            "critique_summary": crit.get("summary", {}),
            "n_contradictions": len(bb.get("contradictions") or []),
            "divergent": ((bb.get("comparison") or {}).get("divergent") or []),
            "hdpe_top": ((bb.get("hdpe") or {}).get("rows") or [{}])[0].get("grade", ""),
        }

    # ------------------------------------------------------------------ 记忆归档
    def _archive(self, intent_key: str, query: str, title: str) -> int | None:
        bb = self.bb
        opps = ((bb.get("opportunities") or {}).get("opportunities") or [])
        if intent_key == "recap" or not opps:
            if intent_key == "recap":
                rc = bb.get("recap") or {}
                s = rc.get("summary", {})
                ep_id = self.store.add_episode(
                    "recap", query,
                    f"{rc.get('week_end', '')} 复盘：{s.get('n', 0)} 条策略胜率 {s.get('win_rate', 0):.0f}%，平均盈亏 {s.get('avg_pnl_pct', 0):+.2f}%；"
                    + "；".join(f"{r['label']}={r['verdict']}" for r in rc.get("results", [])),
                    {"week_end": rc.get("after_date", ""), "recap_of": rc.get("week_end", ""),
                     "report_path": bb.get("report_path"), "strategies": [], "summary": rc.get("summary", {})},
                    "复盘," + ",".join(r["label"] for r in rc.get("results", [])[:4]), "recap")
                self.bus.emit("memory", "记忆归档", f"写入情节记忆 #{ep_id}", f"任务类型：recap；{title}")
                return ep_id
            return None

        crit = {r["id"]: r for r in ((bb.get("critique") or {}).get("reviews") or [])}
        strategies = []
        for o in opps:
            rv = crit.get(o["id"], {})
            grade = rv.get("final_grade", "")
            if grade not in ("推荐", "观察"):
                continue
            strategies.append(self._to_strategy(o, grade))
        divergent = (bb.get("comparison") or {}).get("divergent") or []
        hdpe = (bb.get("hdpe") or {}).get("rows") or []
        summary = (f"{self.cfg.week_end} 周度研究：{len(bb.get('views') or [])} 条机构观点；生成 {len(opps)} 条机会，"
                   f"风控后保留 {sum(1 for s in strategies if s.get('grade') == '推荐')} 条推荐、"
                   f"{sum(1 for s in strategies if s.get('grade') == '观察')} 条观察（"
                   + "、".join(s["label"] + '|' + s["grade"] for s in strategies) + "）。"
                   + (f"分歧品种：{'、'.join(divergent)}。" if divergent else "")
                   + (f"HDPE 最强 {hdpe[0]['grade']}（基差 {hdpe[0]['basis']:+.0f}），最弱 {hdpe[-1]['grade']}（基差 {hdpe[-1]['basis']:+.0f}）。" if hdpe else ""))
        payload = {"week_end": self.cfg.week_end, "report_path": bb.get("report_path"), "strategies": strategies,
                   "divergent": divergent, "skipped": (bb.get("opportunities") or {}).get("skipped", []),
                   "lessons": [c.get("focus", "") for c in (bb.get("contradictions") or [])[:3]]}
        tags = "周报,能化," + ",".join(s["label"] for s in strategies[:4])
        ep_id = self.store.add_episode(intent_key, query, summary, payload, tags, "generated")
        self.bus.emit("memory", "记忆归档", f"写入情节记忆 #{ep_id}", summary[:260])
        return ep_id

    @staticmethod
    def _to_strategy(o: dict, grade: str) -> dict:
        base = {"id": o["id"], "label": o["label"], "grade": grade, "entry": o["entry"], "stop": o["stop"],
                "target": o["target"], "type": o["type"], "confidence": o["confidence"]}
        if o["type"] == "单边":
            base.update({"kind": "future", "symbol": o["product"], "side": o["direction"]})
        elif o["type"] == "跨品种套利":
            lg = [l for l in o["legs"] if l["side"] == "long"][0]
            sh = [l for l in o["legs"] if l["side"] == "short"][0]
            base.update({"kind": "spread", "long": lg["symbol"], "short": sh["symbol"], "side": "long"})
        elif o["type"] == "跨期套利":
            base.update({"kind": "calendar", "symbol": o["product"],
                         "side": "long" if o["direction"] == "long_spread" else "short"})
        elif o["type"] == "结构套利":
            ctx = o.get("context") or {}
            base.update({"kind": "grade", "long_grade": ctx["strong"]["grade"], "short_grade": ctx["weak"]["grade"],
                         "side": "long"})
        return base

    def close(self) -> None:
        self.store.close()
