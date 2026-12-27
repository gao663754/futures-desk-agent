# -*- coding: utf-8 -*-
"""工具集装配：把行情、研报、分析、记忆、图表、交付能力注册到统一 ToolRegistry。

约定：工具执行后把结构化结果同步写入共享黑板（bb），
这样在线 LLM 只需传少量参数即可驱动整条流水线，离线剧本也复用同一套逻辑。
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from .. import deliver
from ..config import AppConfig
from ..core.blackboard import Blackboard
from ..core.registry import ToolRegistry
from ..domain import CORE_PRODUCTS, HDPE_GRADES, PRODUCTS
from ..market import FUND_MAP, MarketData, fundamental_snapshot
from ..memory import KnowledgeBase, MemoryStore
from ..tracing import TraceBus
from . import analysis as an
from .charts import bars_h, heatmap, line_chart
from .reports import (institution_from_filename, parse_report, read_text)


@dataclass
class ToolEnv:
    cfg: AppConfig
    md: MarketData
    kb: KnowledgeBase
    store: MemoryStore
    bus: TraceBus
    bb: Blackboard


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


S = {"type": "string"}
I = {"type": "integer"}
N = {"type": "number"}


def build_registry(env: ToolEnv) -> ToolRegistry:
    md, kb, store, bb, cfg = env.md, env.kb, env.store, env.bb, env.cfg
    reg = ToolRegistry()
    week_end = cfg.week_end

    # ------------------------------------------------------------------ 行情类
    def t_market_quote(a: dict) -> dict:
        sym = md.norm_symbol(a["symbol"])
        d = md.resolve_date(a.get("date"))
        row = md.row(sym, d)
        w = [c for _, c in md.window(sym, d, 5)]
        return {
            "symbol": sym, "name": row["name"], "contract": row["main_contract"], "date": d,
            "close": row["close"], "chg_1d_pct": round((w[-1] / w[-2] - 1) * 100, 2) if len(w) >= 2 else 0.0,
            "chg_5d_pct": md.chg_pct(sym, d, 5), "week_high": max(w), "week_low": min(w),
            "volume": row["volume"], "open_interest": row["oi"], "ma20": md.ma(sym, d, 20),
        }

    reg.register("market_quote", "获取单个品种主力合约的最新收盘价、周涨跌、周内高低点、成交量与持仓量。",
                 _obj({"symbol": {**S, "description": "品种代码或名称：MA/L/PP/V/EB/TA/EG/UR/SC 或 甲醇/聚乙烯…"},
                       "date": {**S, "description": "日期 YYYY-MM-DD，缺省为最新交易日"}}, ["symbol"]),
                 t_market_quote, "行情")

    def t_basis_query(a: dict) -> dict:
        st = md.basis_stats(a["product"], a.get("date"))
        bb.put("basis", {**(bb.get("basis") or {}), st["symbol"]: st}, "basis_query")
        return st

    reg.register("basis_query", "计算品种基差（现货−期货）、基差率、近 60 日分位、5 日/20 日变化，并给出强弱信号。",
                 _obj({"product": {**S, "description": "品种代码"}, "date": {**S, "description": "日期，缺省最新"}}, ["product"]),
                 t_basis_query, "行情")

    def t_hdpe_scan(a: dict) -> dict:
        hd = md.hdpe_scan(a.get("date"))
        bb.put("hdpe", hd, "hdpe_scan")
        return {"date": hd["date"], "futures": hd["futures"],
                "rank": [{"rank": r["rank"], "grade": r["grade"], "spot": r["spot"], "basis": r["basis"],
                          "chg_5d": r["chg_5d"], "pct_60d": r["pct_rank_60d"], "strength": r["strength"], "tag": r["tag"],
                          "flag": r["flag"]} for r in hd["rows"]],
                "structure": hd["structure"], "calendar_L": hd["calendar_L"]}

    reg.register("hdpe_scan", "HDPE 五个细分类（膜料/中空/注塑/拉丝/管材）基差全景扫描：基差、5日变化、60日分位、"
                              "综合强度分与强弱排序，并给出膜料-注塑结构性价差。",
                 _obj({"date": {**S, "description": "日期，缺省最新"}}), t_hdpe_scan, "行情")

    def t_calendar(a: dict) -> dict:
        c = md.calendar(a["product"], a.get("date"))
        bb.put("calendar", {**(bb.get("calendar") or {}), c["symbol"]: c}, "calendar_spread")
        return c

    reg.register("calendar_spread", "查询品种主力-次主力月差（跨期价差）、60 日分位、back/contango 结构及正套/反套建议。",
                 _obj({"product": {**S}, "date": {**S}}, ["product"]), t_calendar, "行情")

    def t_pair(a: dict) -> dict:
        r = md.pair_spread(a["a"], a["b"], a.get("date"))
        bb.put("pair_spread", {**(bb.get("pair_spread") or {}), r["pair"]: r}, "pair_spread")
        return r

    reg.register("pair_spread", "查询两个品种主力合约价差（a−b）：当前值、5日变化、60日分位、区间与 ATR。",
                 _obj({"a": {**S, "description": "品种 A"}, "b": {**S, "description": "品种 B"}, "date": {**S}}, ["a", "b"]),
                 t_pair, "行情")

    def t_snapshot(a: dict) -> dict:
        s = fundamental_snapshot(md, a["product"], a.get("date"))
        bb.put("snapshots", {**(bb.get("snapshots") or {}), s["symbol"]: s}, "fundamental_snapshot")
        return s

    reg.register("fundamental_snapshot", "查询品种基本面：周度库存与开工/日产的最新值、周环比、4 周变化及多空倾向。",
                 _obj({"product": {**S}, "date": {**S}}, ["product"]), t_snapshot, "行情")

    # ------------------------------------------------------------------ 研报感知类
    def t_list_reports(a: dict) -> dict:
        root = cfg.data_path / "reports"
        sub = root / str(a.get("date") or cfg.report_date)
        d = sub if sub.exists() else root
        files = sorted([p for p in d.iterdir() if p.suffix.lower() in (".md", ".txt", ".pdf")])
        rel = []
        for p in files:
            try:
                rp = str(p.relative_to(cfg.data_path.parent))
            except Exception:
                rp = str(p)
            rel.append({"path": rp, "name": p.name, "type": p.suffix.lstrip("."), "kb": round(p.stat().st_size / 1024, 1)})
        return {"dir": str(d), "n": len(rel), "files": rel}

    reg.register("list_reports", "列出指定日期目录下的机构周报文件（md/txt/pdf）。",
                 _obj({"date": {**S, "description": "报告期标识，如 20261218"}}), t_list_reports, "感知")

    def _resolve(path: str) -> Path:
        p = Path(path)
        cands = [p, cfg.data_path.parent / path, cfg.data_path / "reports" / cfg.report_date / path]
        for c in cands:
            if c.exists():
                return c
        raise FileNotFoundError(f"找不到研报文件：{path}")

    def t_read_report(a: dict) -> dict:
        p = _resolve(a["path"])
        text = read_text(p)
        return {"path": str(p.name), "title": next((ln.lstrip("# ").strip() for ln in text.splitlines() if ln.startswith("# ")), p.stem),
                "chars": len(text), "text": text}

    reg.register("read_report", "读取一篇机构周报的全文（支持 md/txt/pdf）。",
                 _obj({"path": {**S, "description": "文件相对路径或文件名"}}, ["path"]), t_read_report, "感知")

    def t_extract(a: dict) -> dict:
        p = _resolve(a["path"])
        text = read_text(p)
        parsed = parse_report(text, str(p.name), institution_from_filename(p))
        views = [v for v in (bb.get("views") or []) if v["institution"] != parsed["institution"]]
        views.extend(parsed["views"])
        bb.put("views", views, "extract_views")
        metas = [m for m in (bb.get("reports") or []) if m["institution"] != parsed["institution"]]
        metas.append({"institution": parsed["institution"], "title": parsed["title"],
                      "report_date": parsed["report_date"], "file": p.name, "n_views": parsed["n_views"]})
        bb.put("reports", metas, "extract_views")
        return {"institution": parsed["institution"], "report_date": parsed["report_date"], "n_views": parsed["n_views"],
                "views": [{"product": v["product"], "direction": v["direction"], "score": v["score"],
                           "horizon": v["horizon"], "tags": v["tags"][:4], "levels": v["levels"],
                           "logic": v["logic"][:60]} for v in parsed["views"]]}

    reg.register("extract_views", "从一篇机构周报中抽取结构化观点（机构/品种/方向/强度/期限/逻辑标签/关键价位），"
                                  "并自动累加到共享黑板。",
                 _obj({"path": {**S, "description": "研报文件路径"}}, ["path"]), t_extract, "感知")

    # ------------------------------------------------------------------ 分析类
    def t_compare(a: dict) -> dict:
        views = bb.get("views") or []
        if not views:
            raise ValueError("黑板上没有观点数据，请先调用 extract_views")
        res = an.compare_views(views)
        bb.put("comparison", res, "compare_views")
        return {"n_institutions": res["n_institutions"], "n_views": res["n_views"],
                "institutions": res["institutions"], "divergent": res["divergent"], "consensus": res["consensus"],
                "ranking": res["ranking"],
                "matrix_brief": {k: {"mean": m["mean"], "agreement": m["agreement"], "bull": m.get("bull"),
                                     "neutral": m.get("neutral"), "bear": m.get("bear"), "std": m.get("std")}
                                 for k, m in res["matrix"].items() if m.get("n")}}

    reg.register("compare_views", "对黑板上已抽取的全部机构观点做跨机构对比：一致性分类、均值、分歧度、多空家数。",
                 _obj({}), t_compare, "分析")

    def t_evidence(a: dict) -> dict:
        res = bb.get("comparison")
        if not res:
            raise ValueError("请先调用 compare_views")
        ev = an.build_evidence(md, a.get("date") or week_end, res["matrix"])
        bb.put("evidence", ev, "evidence_matrix")
        return {"items": [{"product": e["product"], "consensus": e["consensus_dir"], "agreement": e["agreement"],
                           "factors": {k: {"support": v["support"], "text": v["text"]} for k, v in e["factors"].items()},
                           "score_long": e["evidence_score_long"], "verdict": e["verdict"]} for e in ev]}

    reg.register("evidence_matrix", "用库存/基差/月差/动量四因子对机构共识做数据验证，输出验证/中性/背离判断。",
                 _obj({"date": {**S}}), t_evidence, "分析")

    def t_contra(a: dict) -> dict:
        views = bb.get("views") or []
        matrix = (bb.get("comparison") or {}).get("matrix")
        if not views or not matrix:
            raise ValueError("请先完成 compare_views")
        res = an.find_contradictions(views, matrix, bb.get("evidence"))
        bb.put("contradictions", res, "find_contradictions")
        return {"n": len(res), "items": [{"id": c["id"], "type": c["type"], "product": c["product"], "severity": c["severity"],
                                          "summary": c["summary"], "focus": c["focus"], "data_supports": c["data_supports"]}
                                         for c in res]}

    reg.register("find_contradictions", "挖掘跨机构矛盾：方向对立、论据与结论冲突、关键价位重叠（多空分水岭）。",
                 _obj({}), t_contra, "分析")

    def t_opps(a: dict) -> dict:
        if bb.get("evidence") is None and bb.get("comparison") is None and bb.get("hdpe") is None:
            raise ValueError("请先完成 compare_views / evidence_matrix / hdpe_scan 之一")
        matrix = ((bb.get("comparison") or {}).get("matrix")) or {}
        res = an.compute_opportunities(bb.get("views") or [], matrix, bb.get("evidence") or [],
                                       bb.get("contradictions") or [], bb.get("recap"), md, bb.get("hdpe"),
                                       a.get("date") or week_end, cfg.account_equity, cfg.risk_per_trade)
        bb.put("opportunities", res, "find_opportunities")
        return {"n": res["summary"]["n"], "by_type": res["summary"]["by_type"],
                "opportunities": [{k: o[k] for k in ("id", "type", "label", "entry", "stop", "target", "rr", "confidence", "flags")} for o in res["opportunities"]],
                "skipped": res["skipped"]}

    reg.register("find_opportunities", "综合机构共识、数据验证与矛盾点，生成单边/跨品种/跨期/结构四类交易机会，"
                                       "含入场、止损、目标、盈亏比、置信度与仓位建议。",
                 _obj({"date": {**S}}), t_opps, "分析")

    def t_critique(a: dict) -> dict:
        opps = bb.get("opportunities")
        if not opps:
            raise ValueError("请先调用 find_opportunities（缺少机会列表）")
        res = an.critique(opps, ((bb.get("comparison") or {}).get("matrix")) or {}, bb.get("evidence") or [],
                          bb.get("contradictions") or [], bb.get("recap"), bb.get("views") or [])
        bb.put("critique", res, "critique_opportunities")
        return {"summary": res["summary"], "reviews": [{k: r[k] for k in ("id", "label", "original_confidence", "final_confidence",
                                                                         "original_grade", "final_grade", "verdict")} for r in res["reviews"]]}

    reg.register("critique_opportunities", "风控官逐条质询机会：强制止损、盈亏比门槛、证据背离、上周复盘惩罚、拥挤度、"
                                          "反方证据、可执行性，并给出最终评级与附加条件。",
                 _obj({}), t_critique, "分析")

    def t_recap(a: dict) -> dict:
        after = md.resolve_date(a.get("after_date") or week_end)
        eps = [e for e in store.episodes("weekly_review", limit=30) if (e.get("payload") or {}).get("strategies")]
        ep = next((e for e in eps if str((e["payload"] or {}).get("week_end", "")) < after), None)
        if not ep:
            raise ValueError("记忆库中没有可复盘的历史策略")
        res = an.compute_recap(md, ep, after)
        bb.put("recap", res, "compute_recap")
        return {"source_episode": ep["id"], "week_end": res["week_end"], "after_date": res["after_date"],
                "summary": res["summary"], "loss_map": res.get("loss_map", {}),
                "results": [{k: r[k] for k in ("id", "label", "kind", "entry", "exit", "pnl_pct", "mfe_pct", "mae_pct",
                                               "verdict", "triggered", "stop_hit", "target_hit")}
                            for r in res["results"]]}

    reg.register("compute_recap", "从情节记忆中取出上一期策略，用本周行情逐条对账：是否触发、止盈/止损、盈亏、最大有利/不利变动。",
                 _obj({"after_date": {**S, "description": "复盘截止日，缺省最新交易日"}}), t_recap, "分析")

    # ------------------------------------------------------------------ 记忆类
    def t_rag(a: dict) -> dict:
        hits = kb.search(a["query"], int(a.get("top_k", 3)))
        bb.put("rag_hits", hits, "rag_search")
        return {"query": a["query"], "hits": [{"source": h["source"], "doc_title": h["doc_title"], "heading": h["heading"], "score": h["score"],
                                               "text": h["text"][:420]} for h in hits]}

    reg.register("rag_search", "检索研究所知识库（基差框架/品种手册/风控规则/写作规范/历史复盘），返回最相关的知识片段。",
                 _obj({"query": {**S, "description": "检索问题"}, "top_k": {**I, "description": "返回条数，默认 3"}}, ["query"]),
                 t_rag, "记忆")

    def t_recall(a: dict) -> dict:
        hits = store.recall(a["query"], int(a.get("top_k", 2)))
        bb.put("recalled", hits, "recall_memory")
        return {"query": a["query"], "hits": [{"episode_id": h["episode"]["id"], "ts": h["episode"]["ts"],
                                               "query": h["episode"]["query"], "summary": h["episode"]["summary"][:500],
                                               "outcome": h["episode"]["outcome"], "score": h["score"]} for h in hits]}

    reg.register("recall_memory", "检索情节记忆：过去的任务结论、给出的策略与复盘结果（用于追问、复盘与避免重复犯错）。",
                 _obj({"query": {**S}, "top_k": {**I}}, ["query"]), t_recall, "记忆")

    def t_prefs(a: dict) -> dict:
        prefs = store.preferences()
        bb.put("preferences", prefs, "get_preferences")
        return {"preferences": prefs}

    reg.register("get_preferences", "读取程序性记忆：研究员的关注品种、写作风格、风险偏好、账户权益等长期偏好。",
                 _obj({}), t_prefs, "记忆")

    def t_save_fact(a: dict) -> dict:
        fid = store.add_fact(a["key"], a["value"], a.get("source", "智能体总结"), float(a.get("confidence", 0.8)))
        return {"ok": True, "fact_id": fid, "key": a["key"]}

    reg.register("save_fact", "把一条跨任务稳定成立的结论写入语义事实记忆（供后续任务复用）。",
                 _obj({"key": {**S}, "value": {**S}, "source": {**S}, "confidence": {**N}}, ["key", "value"]),
                 t_save_fact, "记忆")

    def t_pos(a: dict) -> dict:
        product = a["product"] if "product" in a else a.get("symbol", "L")
        code = md.norm_symbol(product)
        entry, stop = float(a["entry"]), float(a["stop"])
        mult = an.MULT.get(code, 5)
        risk_per_lot = abs(entry - stop) * mult
        budget = float(a.get("equity", cfg.account_equity)) * float(a.get("risk_pct", cfg.risk_per_trade))
        return {"product": code, "multiplier": mult, "risk_per_lot": round(risk_per_lot, 1),
                "risk_budget": round(budget, 1), "lots": int(budget // risk_per_lot) if risk_per_lot else 0}

    reg.register("position_size", "按单笔风险预算计算手数：手数 = 权益 × 风险比例 ÷（|入场−止损| × 合约乘数）。",
                 _obj({"product": {**S}, "entry": {**N}, "stop": {**N}, "equity": {**N}, "risk_pct": {**N}},
                      ["product", "entry", "stop"]), t_pos, "风控")

    # ------------------------------------------------------------------ 可视化类
    def _save_svg(kind: str, svg: str, caption: str) -> dict:
        out = cfg.out_path / "charts"
        out.mkdir(parents=True, exist_ok=True)
        p = out / f"{kind}_{cfg.report_date}.svg"
        p.write_text(svg, encoding="utf-8")
        return {"kind": kind, "path": str(p.relative_to(cfg.out_path.parent)), "caption": caption, "chars": len(svg)}

    def t_chart(a: dict) -> dict:
        kind = a["kind"]
        d = md.resolve_date(a.get("date") or week_end)
        if kind == "market":
            ds = [x for x in md.dates if x <= d][-60:]
            series = []
            for c in CORE_PRODUCTS:
                base = md.futures[c][ds[0]]["close"]
                series.append((PRODUCTS[c]["name"], [round(md.futures[c][x]["close"] / base * 100, 2) for x in ds]))
            svg = line_chart(series, ds, title="主力合约 60 日归一化走势（基期 = 100）")
            bb.put("chart_market", svg, "make_chart")
            return _save_svg("market", svg, "主力合约 60 日归一化走势")
        if kind == "heatmap":
            cmp_ = bb.get("comparison")
            if not cmp_:
                raise ValueError("缺少 comparison，无法绘制热力图")
            insts, prods = cmp_["institutions"], [c for c in CORE_PRODUCTS if cmp_["matrix"][c].get("n")]
            rows, cells = [], []
            for inst in insts:
                row = []
                for p in prods:
                    v = next((x for x in cmp_["matrix"][p]["views"] if x["institution"] == inst), None)
                    row.append({"text": v["direction"] if v else "", "score": v["score"] if v else 0} if v else None)
                rows.append(inst); cells.append(row)
            svg = heatmap(rows, [PRODUCTS[p]["name"] for p in prods], cells, title="机构 × 品种观点热力图")
            bb.put("chart_heatmap", svg, "make_chart")
            return _save_svg("heatmap", svg, "机构观点热力图")
        if kind == "hdpe_basis":
            ds = [x for x in md.dates if x <= d][-60:]
            series = [(g, [v for _, v in md.grade_basis_series(g, d, 60)]) for g, _ in HDPE_GRADES]
            svg = line_chart(series, ds, title="HDPE 细分类基差走势（现货 − L 主力，元/吨）")
            bb.put("chart_hdpe_basis", svg, "make_chart")
            return _save_svg("hdpe_basis", svg, "HDPE 细分类基差走势")
        if kind == "hdpe_bar":
            hd = bb.get("hdpe")
            if not hd:
                raise ValueError("缺少 hdpe 扫描结果")
            items = [(r["grade"], r["strength"], f"基差 {r['basis']:+.0f} / 分位 {r['pct_rank_60d']:.0f}%") for r in hd["rows"]]
            svg = bars_h(items, title="HDPE 细分类综合强度排序（分）")
            bb.put("chart_hdpe_bar", svg, "make_chart")
            return _save_svg("hdpe_bar", svg, "HDPE 强度排序")
        raise ValueError(f"不支持的图表类型：{kind}（可选 market/heatmap/hdpe_basis/hdpe_bar）")

    reg.register("make_chart", "生成 SVG 图表并保存：market（品种归一化走势）、heatmap（机构观点热力图）、"
                               "hdpe_basis（HDPE 基差走势）、hdpe_bar（HDPE 强度排序）。",
                 _obj({"kind": {**S, "description": "图表类型"}, "date": {**S}}, ["kind"]), t_chart, "可视化")

    # ------------------------------------------------------------------ 交付类
    def t_export(a: dict) -> dict:
        kind = a.get("kind", "weekly")
        titles = {"weekly": "能化板块机构观点对比与交易机会周报",
                  "hdpe": "HDPE 细分类基差强弱扫描与结构套利专题",
                  "recap": "上周策略复盘与归因简报"}
        title = titles.get(kind, titles["weekly"])
        info = bb.get("run_info") or {}
        meta = {"title": title, "period": f"报告期 {md.meta.get('week_start', '')} 至 {md.meta.get('data_end', '')}",
                "generated_at": deliver.now_str(), "mode": info.get("mode", ""), "report_date": cfg.report_date}
        html = deliver.build_report(kind, bb, meta)
        out = cfg.out_path
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{kind}_report_{cfg.report_date}.html"
        path.write_text(html, encoding="utf-8")
        pts = deliver.summary_points(bb)
        bb.put("report_path", str(path), "export_report")
        bb.put("summary_points", pts, "export_report")
        bb.put("report_kind", kind, "export_report")
        return {"path": str(path.relative_to(Path.cwd())) if str(path).startswith(str(Path.cwd())) else str(path),
                "abs_path": str(path), "kbytes": round(len(html.encode("utf-8")) / 1024, 1),
                "sections": 8, "points": [p.replace("<b>", "").replace("</b>", "") for p in pts]}

    reg.register("export_report", "把黑板上的全部成果组装成可打印 HTML 研究报告（含核心结论、图表、矩阵、矛盾点、机会、质询、复盘）。",
                 _obj({"kind": {**S, "description": "weekly / hdpe / recap，默认 weekly"}}), t_export, "交付")

    return reg
