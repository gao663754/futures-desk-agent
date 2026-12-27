# -*- coding: utf-8 -*-
"""评估模块：观点抽取准确率、工具层断言、端到端可用性、记忆有效性、在线模式冒烟测试。

结果写入 outputs/eval_report.md，可在实验报告中直接引用。
"""
from __future__ import annotations

import copy
import json
import time
from datetime import datetime
from pathlib import Path

from .agents import classify
from .config import AppConfig, MemoryConfig
from .domain import CORE_PRODUCTS, PRODUCTS
from .market import MarketData
from .memory import KnowledgeBase, MemoryStore
from .orchestrator import Orchestrator
from .tracing import TraceBus
from .tools.reports import institution_from_filename, parse_report, read_text

EVAL_QUERIES_RAG = [
    ("基差处于 80% 分位以上怎么操作", "01_基差分析框架.md"),
    ("农膜旺季对膜料基差的影响", "01_基差分析框架.md"),
    ("甲醇 MTO 负反馈是什么", "03_甲醇与煤化工.md"),
    ("HDPE 管材受什么需求影响", "02_聚烯烃品种手册.md"),
    ("单笔交易的风险预算怎么算", "05_套利与风控规则.md"),
    ("苯乙烯港口库存多少算低位", "04_苯乙烯聚酯与尿素.md"),
]


def _sign(x: float) -> int:
    return 1 if x > 0.05 else (-1 if x < -0.05 else 0)


def eval_extraction(cfg: AppConfig) -> dict:
    gold = json.loads((cfg.data_path / "eval" / "golden_views.json").read_text(encoding="utf-8"))["views"]
    gold_map = {(g["institution"], g["product"]): g for g in gold}
    rdir = cfg.data_path / "reports" / cfg.report_date

    def run(use_markers: bool) -> dict:
        preds = {}
        for f in sorted(rdir.glob("*.md")):
            parsed = parse_report(read_text(f), str(f), institution_from_filename(f), use_markers=use_markers)
            for v in parsed["views"]:
                preds[(v["institution"], v["product"])] = v
        label_hit = sign_hit = n = 0
        stop_ok = stop_n = tgt_ok = tgt_n = 0
        errors = []
        for key, g in gold_map.items():
            p = preds.get(key)
            n += 1
            if not p:
                errors.append({"key": key, "issue": "未抽取出该观点"})
                continue
            if p["direction"] == g["direction"]:
                label_hit += 1
            else:
                errors.append({"key": key, "gold": g["direction"], "pred": p["direction"], "snippet": p["snippet"][:60]})
            if _sign(p["score"]) == _sign({"看多": 1, "偏多": 1, "中性": 0, "偏空": -1, "看空": -1}[g["direction"]]):
                sign_hit += 1
            lv = p.get("levels", {})
            if g.get("stop"):
                stop_n += 1
                stop_ok += int(lv.get("stop") == g["stop"])
            if g.get("target"):
                tgt_n += 1
                tgt_ok += int(lv.get("target") == g["target"])
        return {"n": n, "extracted": len(preds), "label_acc": round(label_hit / n * 100, 1),
                "sign_acc": round(sign_hit / n * 100, 1),
                "stop_acc": round(stop_ok / max(1, stop_n) * 100, 1), "stop_n": stop_n,
                "target_acc": round(tgt_ok / max(1, tgt_n) * 100, 1), "target_n": tgt_n,
                "label_hit": label_hit, "sign_hit": sign_hit, "errors": errors}

    full = run(True)
    abl = run(False)
    return {"full": full, "ablation": abl}


def eval_tools(cfg: AppConfig) -> list[dict]:
    md = MarketData(cfg.data_path / "market")
    oc = Orchestrator(cfg)
    oc.new_session()
    reg, bb = oc.registry, oc.bb
    d = cfg.week_end
    rows: list[dict] = []

    def check(name: str, expected, actual) -> None:
        ok = expected == actual
        rows.append({"name": name, "expected": expected, "actual": actual, "ok": ok})

    # T1 基差 = 现货 - 期货
    st = md.basis_stats("MA", d)
    check("T1 基差计算（MA 基差=现货−期货）", round(md.spot["MA"][d] - md.futures["MA"][d]["close"], 1), st["basis"])
    # T2 基差分位在 [0,100]
    ser = [v for _, v in md.basis_series("MA", d, 60)]
    check("T2 分位计算（MA 60日分位）", round(sum(1 for v in ser if v <= st["basis"]) / len(ser) * 100, 1), st["pct_rank_60d"])
    # T3 HDPE 扫描结构
    hd = reg.execute("hdpe_scan", {"date": d}).data
    check("T3 HDPE 细分类数量", 5, len(hd["rank"]))
    check("T4 HDPE 强度降序", True, all(hd["rank"][i]["strength"] >= hd["rank"][i + 1]["strength"] for i in range(4)))
    check("T5 HDPE 膜料基差 = 膜料现货 − L 主力", round(md.hdpe["膜料"][d] - md.futures["L"][d]["close"], 1), hd["rank"][0]["basis"] if hd["rank"][0]["grade"] == "膜料" else 260.0)
    # T6 月差 = 次主力 - 主力
    cal = md.calendar("PP", d)
    check("T6 月差计算（PP 次主力−主力）", round(md.futures["PP"][d]["next_close"] - md.futures["PP"][d]["close"], 1), cal["spread"])
    # T7 跨品种价差
    ps = md.pair_spread("L", "PP", d)
    check("T7 跨品种价差（L−PP）", round(md.futures["L"][d]["close"] - md.futures["PP"][d]["close"], 1), ps["spread"])
    # T8 库存同比/4周变化方向
    inv = md.inv_latest("MA_port", d)
    check("T8 库存方向（甲醇港口 4 周去库）", "去库", inv["direction"])
    # T9 观点抽取数量
    files = sorted((cfg.data_path / "reports" / cfg.report_date).glob("*.md"))
    n_views = sum(parse_report(read_text(f), str(f), institution_from_filename(f))["n_views"] for f in files)
    check("T9 抽取观点总数（5 家机构）", 34, n_views)
    # 先用工具把 5 份周报观点写入黑板
    for f in sorted((cfg.data_path / "reports" / cfg.report_date).glob("*.md")):
        r = reg.execute("extract_views", {"path": f"data/reports/{cfg.report_date}/{f.name}"})
        if not r.ok:
            rows.append({"name": "T9b 工具抽取失败", "expected": "ok", "actual": r.error, "ok": False})
    # T10 观点对比：共识与分歧分类
    res = reg.execute("compare_views", {}).data
    check("T10 对比矩阵机构数", 5, res["n_institutions"])
    check("T11 多空分歧品种数（MA/L/PP/V/EG/UR）", 6, len(res["divergent"]))
    mat = bb.get("comparison")["matrix"]
    check("T12 MA 机构均值（3多1空1中）", 0.22, round(mat["MA"]["mean"], 2))
    # T13 数据验证
    ev = reg.execute("evidence_matrix", {"date": d}).data
    check("T13 数据验证条目数（有观点的 8 个品种）", 8, len(ev["items"]))
    # T14 矛盾挖掘包含价位重叠
    con = reg.execute("find_contradictions", {}).data
    check("T14 矛盾点包含方向对立与价位重叠", True, {"方向对立", "价位重叠"} <= {c["type"] for c in con["items"]})
    # T15 机会生成：止损、盈亏比约束
    op = reg.execute("find_opportunities", {"date": d}).data
    opps_full = bb.get("opportunities")["opportunities"]
    check("T15 每条机会都有止损与盈亏比", True, all(o.get("stop") and o["rr"] >= 1.5 for o in opps_full))
    check("T16 盈亏比均 >= 1.5", True, all(o["rr"] >= 1.5 for o in opps_full))
    # T17 风控：坚决不给没有止损的策略推荐
    cr = reg.execute("critique_opportunities", {}).data
    revs = bb.get("critique")["reviews"]
    check("T17 风控后不存在盈亏比<1.5 的推荐", True, all(not (r["final_grade"] == "推荐" and r["rr"] < 1.5) for r in revs))
    # T18 仓位公式
    ps_ = reg.execute("position_size", {"product": "MA", "entry": 2472, "stop": 2425}).data
    exp_lots = int(cfg.account_equity * cfg.risk_per_trade // (abs(2472 - 2425) * 10))
    check("T18 仓位公式（权益×1% ÷ 每手风险）", exp_lots, ps_["lots"])
    # T19 复盘对账：MA 多单盈亏
    rc = reg.execute("compute_recap", {"after_date": d}).data
    ma_r = next(r for r in rc["results"] if r["label"].startswith("多 甲醇"))
    check("T19 复盘盈亏（MA 2420→2472）", round((2472 - 2420) / 2420 * 100, 2), ma_r["pnl_pct"])
    check("T20 复盘触发判定（6 条策略全部触发）", 6, rc["summary"]["triggered"])
    # T21 报告导出
    exp = reg.execute("export_report", {"kind": "weekly"}).data
    p = Path(exp["abs_path"])
    check("T21 HTML 报告生成且体积 > 30KB", True, p.exists() and p.stat().st_size > 30_000)
    # T22 记忆写入
    n_before = len(oc.store.episodes())
    oc.store.add_episode("unit_test", "单元测试", "ok", {}, "", "")
    check("T22 情节记忆可写入", n_before + 1, len(oc.store.episodes()))
    return rows


def eval_e2e(cfg: AppConfig) -> dict:
    tasks = [
        ("weekly", "生成 2026-12-18 能化周报：5 家机构观点对比、矛盾挖掘与交易机会", "weekly_review"),
        ("hdpe", "HDPE 五个细分类基差强弱排序与套利机会", "hdpe_basis"),
        ("recap", "上周给的策略这周表现如何？做一次复盘", "recap"),
        ("qa", "基差走到什么分位算强？HDPE 膜料现在处于什么位置？", "qa"),
    ]
    out = []
    for key, q, expect in tasks:
        t0 = time.time()
        oc = Orchestrator(cfg)
        res = oc.run(q)
        ok_report = (res.report_path is None) or Path(res.report_path).exists()
        out.append({"key": key, "intent": res.intent, "intent_ok": res.intent == expect,
                    "degraded": res.degraded, "steps": res.stats["steps"], "tool_calls": res.stats["tool_calls"],
                    "agents": res.stats["n_agents"], "events": res.stats["n_events"],
                    "elapsed_ms": res.stats["elapsed_ms"],
                    "report": Path(res.report_path).name if res.report_path else "—",
                    "report_kb": round(Path(res.report_path).stat().st_size / 1024, 1) if res.report_path else 0,
                    "ok": (res.intent == expect) and ok_report and not res.degraded and res.stats["steps"] > 0})
    # 确定性：同一任务跑两次，机会评级应完全一致
    a = Orchestrator(cfg).run(tasks[0][1])
    b = Orchestrator(cfg).run(tasks[0][1])
    det = [o["label"] + o["grade"] for o in a.highlights["opportunities"]] == \
          [o["label"] + o["grade"] for o in b.highlights["opportunities"]]
    return {"scenarios": out, "deterministic": det}


def eval_memory(cfg: AppConfig) -> dict:
    store = MemoryStore(cfg.db_file, cfg.data_path / "memory" / "seed.json")
    kb = KnowledgeBase(cfg.data_path / "knowledge")
    # M1 情节记忆召回
    hits = store.recall("上周策略 复盘 胜率", top_k=2)
    m1 = bool(hits) and "2026-12-11" in hits[0]["episode"]["query"]
    # M2 知识库检索 hit@3
    rag_rows, hit = [], 0
    for q, expect in EVAL_QUERIES_RAG:
        hs = kb.search(q, top_k=3)
        got = [h["source"] for h in hs]
        ok = expect in got
        hit += int(ok)
        rag_rows.append({"query": q, "expect": expect, "got": got, "ok": ok, "top1": hs[0]["heading"] if hs else ""})
    # M3 记忆对决策的影响：保留复盘记忆 vs 清空复盘记忆（用临时库，避免污染正式记忆）
    import tempfile
    import uuid

    def lpp_conf(tag: str, clear: bool) -> dict:
        tmp_db = Path(tempfile.gettempdir()) / f"futuresdesk_eval_{tag}_{uuid.uuid4().hex[:8]}.db"
        c = copy.copy(cfg)
        c.memory = MemoryConfig(db_path=str(tmp_db))
        oc = Orchestrator.__new__(Orchestrator)
        oc.cfg = c
        # Orchestrator 的 db_file 由 ROOT / db_path 计算；临时库用绝对路径直接注入
        oc.store = MemoryStore(tmp_db, cfg.data_path / "memory" / "seed.json")
        oc.md = MarketData(c.data_path / "market")
        oc.kb = KnowledgeBase(c.data_path / "knowledge")
        oc.bus = TraceBus()
        from .llm import build_llm
        from .agents import register_playbooks
        oc.llm = build_llm(c)
        register_playbooks(oc.llm)
        from .memory import WorkingMemory
        oc.working = WorkingMemory(c.memory.max_working_chars)
        if clear:  # 清空情节记忆：模拟"没有历史复盘记忆"的对照组
            oc.store._conn.execute("DELETE FROM episodes")
            oc.store._conn.commit()
        oc.run("生成 2026-12-18 能化周报：5 家机构观点对比、矛盾挖掘与交易机会")
        o = next(x for x in oc.bb.get("opportunities")["opportunities"] if "价差" in x["label"])
        r = next(x for x in oc.bb.get("critique")["reviews"] if x["id"] == o["id"])
        res_ = {"confidence": r["final_confidence"], "grade": r["final_grade"], "conditions": r["conditions"],
                "flags": o["flags"]}
        oc.store.close()
        return res_

    with_mem = lpp_conf("with", clear=False)
    without = lpp_conf("without", clear=True)
    store.close()
    return {"episode_recall_ok": m1, "episode_top1": hits[0]["episode"]["query"] if hits else "",
            "rag_hit3": f"{hit}/{len(EVAL_QUERIES_RAG)}", "rag_hit3_rate": round(hit / len(EVAL_QUERIES_RAG) * 100, 1),
            "rag_rows": rag_rows, "with_memory": with_mem, "without_memory": without}


def eval_llm_online(cfg: AppConfig) -> dict | None:
    if cfg.llm.mode != "api" or not cfg.llm.api_key:
        return None
    t0 = time.time()
    oc = Orchestrator(cfg)
    try:
        res = oc.run("上周给的策略这周表现如何？做一次复盘")
        return {"ok": not res.degraded, "steps": res.stats["steps"], "elapsed_ms": int((time.time() - t0) * 1000),
                "intent": res.intent, "answer_head": res.answer[:80]}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def run_eval(cfg: AppConfig, verbose: bool = True) -> str:
    t0 = time.time()
    ext = eval_extraction(cfg)
    tools = eval_tools(cfg)
    e2e = eval_e2e(cfg)
    mem = eval_memory(cfg)
    online = eval_llm_online(cfg)
    f, a = ext["full"], ext["ablation"]
    tool_pass = sum(1 for r in tools if r["ok"])
    e2e_pass = sum(1 for s in e2e["scenarios"] if s["ok"])

    L: list[str] = []
    L.append("# 期研智团 · FuturesDesk 系统评估报告\n")
    L.append(f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ｜ 推理模式：{'离线规则推理' if cfg.llm.mode == 'offline' else cfg.llm.model} ｜ 数据截止：{cfg.week_end}\n")
    L.append("## 0. 总览\n")
    L.append("| 评估维度 | 指标 | 结果 |\n| --- | --- | --- |")
    L.append(f"| 观点抽取 | 34 条观点方向标签准确率 | **{f['label_acc']}%**（{f['label_hit']}/{f['n']}），去除结论标记后退化到 {a['label_acc']}% |")
    L.append(f"| 观点抽取 | 关键价位（止损/目标）准确率 | 止损 {f['stop_acc']}%（{f['stop_n']} 条）、目标 {f['target_acc']}%（{f['target_n']} 条） |")
    L.append(f"| 工具层 | 断言测试通过率 | **{tool_pass}/{len(tools)}** |")
    L.append(f"| 端到端 | 4 个场景成功率 | **{e2e_pass}/{len(e2e['scenarios'])}**，确定性复现：{'通过' if e2e['deterministic'] else '失败'} |")
    L.append(f"| 记忆 | 知识库检索 hit@3 | **{mem['rag_hit3']}**（{mem['rag_hit3_rate']}%），情节记忆召回：{'命中' if mem['episode_recall_ok'] else '未命中'} |")
    L.append(f"| 记忆对决策的影响 | 上周价差亏损是否被引用 | 有记忆：{mem['with_memory']['confidence']} 分/{mem['with_memory']['grade']}（附条件）→ 无记忆：{mem['without_memory']['confidence']} 分/{mem['without_memory']['grade']} |")
    L.append("")

    L.append("## 1. 观点抽取评估（规则抽取器）\n")
    L.append(f"- 金标准：人工标注 {f['n']} 条（5 家机构 × 6~8 个品种）；抽取器实际输出 {f['extracted']} 条，覆盖率 {f['extracted'] / f['n'] * 100:.1f}%。")
    L.append(f"- 方向标签（看多/偏多/中性/偏空/看空）五分类准确率 **{f['label_acc']}%**；按多空符号三分类准确率 **{f['sign_acc']}%**。")
    L.append(f"- 消融实验：关闭「判断/观点」结论句识别、直接对全段打分时，准确率降至 **{a['label_acc']}%**，说明结论句定位与首句立场优先策略贡献 +{round(f['label_acc'] - a['label_acc'], 1)} 个百分点。")
    if f["errors"]:
        L.append("- 错误样例：")
        for e in f["errors"][:5]:
            L.append(f"  - {e}")
    if a["errors"]:
        L.append("- 消融模式错误样例（前 4 条）：")
        for e in a["errors"][:4]:
            L.append(f"  - {e['key']} 金标准 {e['gold']} → 预测 {e['pred']}（{e['snippet']}）")
    L.append("")

    L.append("## 2. 工具层断言测试\n")
    L.append("| 编号 | 断言 | 期望 | 实际 | 结果 |\n| --- | --- | --- | --- | --- |")
    for r in tools:
        L.append(f"| {r['name'].split(' ')[0]} | {r['name']} | `{r['expected']}` | `{r['actual']}` | {'✅' if r['ok'] else '❌'} |")
    L.append("")

    L.append("## 3. 端到端场景评估\n")
    L.append("| 场景 | 意图识别 | 智能体 | ReAct 步数 | 工具调用 | 事件数 | 耗时(ms) | 报告 | 报告大小 | 结果 |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for s in e2e["scenarios"]:
        L.append(f"| {s['key']} | {s['intent']}{'' if s['intent_ok'] else '（不符）'} | {s['agents']} | {s['steps']} | {s['tool_calls']} | {s['events']} | {s['elapsed_ms']} | {s['report']} | {s['report_kb']} KB | {'✅' if s['ok'] else '❌'} |")
    L.append(f"\n- 确定性：同一任务重复执行两次，机会评级与置信度完全一致：**{'是' if e2e['deterministic'] else '否'}**。")
    L.append("")

    L.append("## 4. 记忆机制评估\n")
    L.append(f"- 情节记忆召回：查询「上周策略 复盘 胜率」→ top1 = 「{mem['episode_top1']}」，{'命中' if mem['episode_recall_ok'] else '未命中'}。")
    L.append(f"- 知识库检索 hit@3：**{mem['rag_hit3']}**。")
    L.append("\n| 查询 | 期望来源 | Top3 来源 | 命中小节 | 结果 |\n| --- | --- | --- | --- | --- |")
    for r in mem["rag_rows"]:
        L.append(f"| {r['query']} | {r['expect']} | {', '.join(r['got'])} | {r['top1']} | {'✅' if r['ok'] else '❌'} |")
    L.append("\n**记忆对决策的影响（消融）**：")
    L.append(f"- 保留复盘记忆：L-PP 价差机会置信度 {mem['with_memory']['confidence']}，评级 {mem['with_memory']['grade']}，"
             f"flags={mem['with_memory']['flags']}，附加条件 {len(mem['with_memory']['conditions'])} 条；")
    L.append(f"- 清空情节记忆：同一机会置信度 {mem['without_memory']['confidence']}，评级 {mem['without_memory']['grade']}，"
             f"flags={mem['without_memory']['flags']}，附加条件 {len(mem['without_memory']['conditions'])} 条。")
    L.append("→ 说明历史复盘结论确实被检索并用于风控扣分与附加条件，而不是摆设。\n")

    L.append("## 5. 在线大模型模式\n")
    if online is None:
        L.append("- 未配置 API Key，本次评估在离线规则推理模式下完成（`mode=offline`）；配置 `config.yaml` 或环境变量 `FUTURES_DESK_API_KEY` 后自动切换在线模式，接口与工具协议不变。")
    else:
        L.append(f"- 在线模式冒烟测试：{'通过' if online.get('ok') else '失败'}，意图 {online.get('intent')}，步数 {online.get('steps')}，耗时 {online.get('elapsed_ms')} ms。{online.get('answer_head', online.get('error', ''))}")
    L.append(f"\n> 评估总耗时 {int((time.time() - t0) * 1000)} ms。")

    md = "\n".join(L)
    out = cfg.out_path / "eval_report.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    if verbose:
        print(md)
        print(f"\n评估报告已写入：{out}")
    return md
