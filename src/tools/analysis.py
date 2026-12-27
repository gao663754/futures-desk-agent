# -*- coding: utf-8 -*-
"""分析工具（纯函数层）：观点对比 → 数据验证 → 矛盾挖掘 → 机会生成 → 风控质询 → 复盘。

设计原则：每个函数只做一件事、输入输出都是可 JSON 序列化的结构，
既方便 Orchestrator 串起来，也方便单元测试与评估。
"""
from __future__ import annotations

import math
import statistics
from datetime import datetime

from ..domain import CORE_PRODUCTS, HDPE_GRADES, PRODUCTS, score_to_label
from ..market import FUND_MAP, MarketData, fundamental_snapshot

DIR_CN = {1: "看多", -1: "看空", 0: "中性"}
MULT = {"L": 5, "PP": 5, "V": 5, "EB": 5, "MA": 10, "TA": 5, "EG": 10, "UR": 20, "SC": 1000}
EVID_WEIGHTS = {"库存": 1.0, "基差": 1.0, "月差": 0.6, "动量": 0.6}
AGREE_CAP, CONFLICT_PENALTY = 5, 10


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


# ==========================================================================
# 1. 跨机构观点对比
# ==========================================================================
def agreement_of(scores: list[float]) -> tuple[str, int, int, int]:
    bull = sum(1 for s in scores if s > 0)
    bear = sum(1 for s in scores if s < 0)
    neut = len(scores) - bull - bear
    if bull and bear:
        return "多空分歧", bull, bear, neut
    if bull and not neut:
        return "一致看多", bull, bear, neut
    if bull:
        return "偏多为主", bull, bear, neut
    if bear and not neut:
        return "一致偏空", bull, bear, neut
    if bear:
        return "偏空为主", bull, bear, neut
    return "普遍观望", bull, bear, neut


def compare_views(views: list[dict]) -> dict:
    institutions = sorted({v["institution"] for v in views})
    matrix: dict[str, dict] = {}
    for code in CORE_PRODUCTS:
        vs = [v for v in views if v["product"] == code]
        if not vs:
            matrix[code] = {"product": code, "name": PRODUCTS[code]["name"], "n": 0, "views": []}
            continue
        scores = [float(v["score"]) for v in vs]
        mean = round(statistics.mean(scores), 2)
        std = round(statistics.pstdev(scores), 2) if len(scores) > 1 else 0.0
        agree, bull, bear, neut = agreement_of(scores)
        matrix[code] = {
            "product": code, "name": PRODUCTS[code]["name"], "n": len(vs),
            "views": [{"institution": v["institution"], "direction": v["direction"], "score": v["score"],
                       "horizon": v.get("horizon", "短期"), "confidence": v.get("confidence", 0.6),
                       "logic": v.get("logic", ""), "tags": v.get("tags", []), "levels": v.get("levels", {})}
                      for v in sorted(vs, key=lambda x: -float(x["score"]))],
            "mean": mean, "std": std, "bull": bull, "bear": bear, "neutral": neut,
            "agreement": agree, "consensus_dir": score_to_label(mean),
            "bull_ratio": round(bull / len(vs), 2), "bear_ratio": round(bear / len(vs), 2),
            "crowded": (bull / len(vs) >= 0.8) or (bear / len(vs) >= 0.8),
        }
    # 按共识强度排序（|均值| 越大越一致）
    ranking = sorted([m for m in matrix.values() if m["n"] > 0], key=lambda m: (-abs(m["mean"]), m["std"]))
    # 机构覆盖度
    coverage = {inst: sorted({v["product"] for v in views if v["institution"] == inst}) for inst in institutions}
    return {
        "n_institutions": len(institutions), "n_views": len(views), "institutions": institutions,
        "matrix": matrix, "ranking": [{"product": m["product"], "name": m["name"], "mean": m["mean"],
                                       "agreement": m["agreement"], "std": m["std"]} for m in ranking],
        "coverage": coverage,
        "divergent": [m["product"] for m in matrix.values() if m.get("agreement") == "多空分歧"],
        "consensus": [m["product"] for m in matrix.values() if m.get("agreement") in ("一致看多", "一致偏空", "偏多为主", "偏空为主")],
    }


# ==========================================================================
# 2. 数据验证（库存 / 基差 / 月差 / 动量 四因子）
# ==========================================================================
def build_evidence(md: MarketData, date: str | None, matrix: dict) -> list[dict]:
    d = md.resolve_date(date)
    out = []
    for code in CORE_PRODUCTS:
        m = matrix.get(code) or {}
        if not m.get("n"):
            continue
        basis = md.basis_stats(code, d)
        cal = md.calendar(code, d)
        snap = fundamental_snapshot(md, code, d)
        inv = snap["inventory"][0] if snap["inventory"] else None
        inv_support = 0
        inv_txt = "无数据"
        if inv:
            inv_support = 1 if inv["direction"] == "去库" else (-1 if inv["direction"] == "累库" else 0)
            inv_txt = f"{inv['name']} {inv['value']}{inv['unit']}，4周 {inv['chg_4w']:+.1f}（{inv['direction']}）"
        basis_support = {"偏强": 1, "偏弱": -1}.get(basis["signal"], 0)
        basis_txt = f"基差 {basis['basis']:+.0f}（分位 {basis['pct_rank_60d']:.0f}%，5日 {basis['chg_5d']:+.0f}，{basis['signal']}）"
        cal_support = 1 if cal["pct_rank_60d"] <= 30 else (-1 if cal["pct_rank_60d"] >= 70 else 0)
        cal_txt = f"月差 {cal['spread']:+.0f}（分位 {cal['pct_rank_60d']:.0f}%，{cal['structure']}）"
        chg5 = md.chg_pct(code, d, 5)
        chg20 = md.chg_pct(code, d, 20)
        mom_support = 1 if chg5 >= 1.0 else (-1 if chg5 <= -1.0 else 0)
        mom_txt = f"5日 {chg5:+.2f}%，20日 {chg20:+.2f}%"
        factors = {
            "库存": {"support": inv_support, "text": inv_txt},
            "基差": {"support": basis_support, "text": basis_txt},
            "月差": {"support": cal_support, "text": cal_txt},
            "动量": {"support": mom_support, "text": mom_txt},
        }
        score_long = round(sum(EVID_WEIGHTS[k] * v["support"] for k, v in factors.items()), 2)
        mean = float(m.get("mean", 0.0))
        direction = 1 if mean > 0.01 else (-1 if mean < -0.01 else 0)
        for_consensus = round(score_long * direction, 2)
        if abs(for_consensus) < 0.6:
            verdict = "数据中性"
        elif for_consensus > 0:
            verdict = "数据验证"
        else:
            verdict = "数据背离"
        out.append({
            "product": code, "name": PRODUCTS[code]["name"], "date": d,
            "consensus_mean": mean, "consensus_dir": m.get("consensus_dir", "中性"),
            "agreement": m.get("agreement", ""), "fundamental_bias": snap["bias"],
            "factors": factors, "evidence_score_long": score_long,
            "evidence_for_consensus": for_consensus, "verdict": verdict,
            "close": md.close(code, d), "chg_5d_pct": chg5, "chg_20d_pct": chg20,
            "basis": basis, "calendar": cal, "inventory": inv,
        })
    return out


# ==========================================================================
# 3. 矛盾挖掘
# ==========================================================================
def find_contradictions(views: list[dict], matrix: dict, evidence: list[dict] | None = None) -> list[dict]:
    ev_map = {e["product"]: e for e in (evidence or [])}
    out: list[dict] = []
    seq = 0

    def nid() -> str:
        nonlocal seq
        seq += 1
        return f"C{seq}"

    for code in CORE_PRODUCTS:
        m = matrix.get(code) or {}
        if not m.get("n"):
            continue
        vs = m["views"]
        bull = [v for v in vs if v["score"] > 0]
        bear = [v for v in vs if v["score"] < 0]
        ev = ev_map.get(code, {})

        # ---- A. 方向对立 ----
        if bull and bear:
            sev = 3 if (abs(m["mean"]) <= 0.25 and m["n"] >= 4) else 2
            bull_tags = sorted({t for v in bull for t in v.get("tags", [])})
            bear_tags = sorted({t for v in bear for t in v.get("tags", [])})
            focus = f"多方依据：{'、'.join(bull_tags[:4]) or '未标注'} ｜ 空方依据：{'、'.join(bear_tags[:4]) or '未标注'}"
            data_supports = "中性"
            if ev:
                s = ev["evidence_score_long"]
                data_supports = "多方" if s >= 0.6 else ("空方" if s <= -0.6 else "中性")
            out.append({
                "id": nid(), "type": "方向对立", "product": code, "name": PRODUCTS[code]["name"],
                "severity": sev,
                "summary": f"{len(bull)} 家看多 vs {len(bear)} 家看空（均值 {m['mean']:+.2f}，分歧度 {m['std']:.2f}）",
                "n_institutions": m["n"],
                "n_institutions": m["n"],
                "bull": [{"institution": v["institution"], "direction": v["direction"], "logic": v["logic"],
                          "tags": v["tags"], "levels": v["levels"]} for v in bull],
                "bear": [{"institution": v["institution"], "direction": v["direction"], "logic": v["logic"],
                          "tags": v["tags"], "levels": v["levels"]} for v in bear],
                "focus": focus, "mean": m["mean"], "evidence": ev.get("factors", {}),
                "data_supports": data_supports,
                "implication": f"若数据端（库存/基差/月差）持续{('支持' + data_supports) if data_supports != '中性' else '中性'}，"
                               f"则{('空方' if data_supports == '多方' else '多方' if data_supports == '空方' else '双方')}存在被证伪风险。",
            })

        # ---- B. 论据与结论自相矛盾 ----
        for v in vs:
            tags = set(v.get("tags", []))
            if v["score"] > 0:
                bearish = tags & {"高库存", "新产能投放", "需求走弱", "基差走弱"}
                bullish = tags & {"低库存", "供给收缩", "需求改善", "成本支撑", "估值修复", "政策预期", "基差走强"}
                if bearish and not bullish:
                    out.append({
                        "id": nid(), "type": "论据冲突", "product": code, "name": PRODUCTS[code]["name"], "severity": 1,
                        "summary": f"{v['institution']} 结论为{v['direction']}，但全文论据均为偏空标签（{'、'.join(sorted(bearish))}）",
                        "bull": [], "bear": [{"institution": v["institution"], "direction": v["direction"], "logic": v["logic"], "tags": v["tags"], "levels": v["levels"]}],
                        "focus": "结论与论据方向不一致，引用时需谨慎", "data_supports": "中性", "implication": "该观点权重应下调。",
                    })
            if v["score"] < 0:
                bullish = tags & {"低库存", "供给收缩", "需求改善", "成本支撑", "估值修复", "政策预期", "基差走强"}
                bearish = tags & {"高库存", "新产能投放", "需求走弱", "基差走弱"}
                if bullish and not bearish:
                    out.append({
                        "id": nid(), "type": "论据冲突", "product": code, "name": PRODUCTS[code]["name"], "severity": 1,
                        "summary": f"{v['institution']} 结论为{v['direction']}，但论据以偏多标签为主（{'、'.join(sorted(bullish))}）",
                        "bull": [{"institution": v["institution"], "direction": v["direction"], "logic": v["logic"], "tags": v["tags"], "levels": v["levels"]}],
                        "bear": [], "focus": "结论与论据方向不一致", "data_supports": "中性", "implication": "该观点权重应下调。",
                    })

        # ---- C. 关键价位重叠（多空分水岭） ----
        if bull and bear:
            bull_stops = [v["levels"]["stop"] for v in bull if "stop" in v.get("levels", {})]
            bear_stops = [v["levels"]["stop"] for v in bear if "stop" in v.get("levels", {})]
            bull_targets = [v["levels"].get("target") or v["levels"].get("resistance") for v in bull]
            bull_targets = [x for x in bull_targets if x]
            bear_targets = [v["levels"].get("target") or v["levels"].get("support") for v in bear]
            bear_targets = [x for x in bear_targets if x]
            zones = []
            if bull_stops and bear_targets and max(bull_stops) >= min(bear_targets):
                zones.append((min(bear_targets), max(bull_stops), "空方目标位", "多方止损位"))
            if bear_stops and bull_targets and min(bear_stops) <= max(bull_targets):
                zones.append((min(bear_stops), max(bull_targets), "空方止损位", "多方目标位"))
            if zones:
                lo, hi, a, b = zones[0]
                out.append({
                    "id": nid(), "type": "价位重叠", "product": code, "name": PRODUCTS[code]["name"], "severity": 2,
                    "summary": f"{lo:.0f}—{hi:.0f} 区间内 {a} 与 {b} 重叠，构成多空决战/分水岭区间",
                    "bull": [], "bear": [], "focus": f"{lo:.0f}—{hi:.0f} 关键区间", "data_supports": "中性",
                    "zone": [lo, hi], "implication": f"价格进入 {lo:.0f}—{hi:.0f} 时波动放大，追单需减半仓位并等待收盘确认。",
                })
    order = {"方向对立": 0, "价位重叠": 1, "论据冲突": 2}
    out.sort(key=lambda c: (-c["severity"], order.get(c["type"], 9), -c.get("n_institutions", 0),
                            -abs(c.get("mean", 0.0))))
    return out


# ==========================================================================
# 4. 交易机会生成（策略研究员）
# ==========================================================================
def _levels_long_short(md: MarketData, code: str, date: str, direction: int) -> dict:
    """以 ATR 定止损、以前高/前低与 ATR 目标定止盈，保证盈亏比 >= 1.6 左右。"""
    close = md.close(code, date)
    atr = max(md.atr(code, date, 10) or 0.0, close * 0.012)
    w60 = [c for _, c in md.window(code, date, 60)]
    if direction > 0:
        entry, stop = round(close), round(close - 1.6 * atr)
        target = round(max(close + 2.6 * atr, max(w60)))
    else:
        entry, stop = round(close), round(close + 1.6 * atr)
        target = round(min(close - 2.6 * atr, min(w60)))
    risk = abs(entry - stop)
    rr = round(abs(target - entry) / risk, 2) if risk else 0.0
    return {"entry": int(entry), "stop": int(stop), "target": int(target), "rr": rr, "atr": round(atr, 1)}


def compute_opportunities(views: list[dict], matrix: dict, evidence: list[dict], contradictions: list[dict],
                          recap: dict | None, md: MarketData, hdpe: dict | None, date: str,
                          equity: float = 5_000_000.0, risk_pct: float = 0.01) -> dict:
    d = md.resolve_date(date)
    ev_map = {e["product"]: e for e in evidence}
    view_map: dict[str, list[dict]] = {}
    for v in views:
        view_map.setdefault(v["product"], []).append(v)
    prior_loss = _prior_loss_map(recap)

    opps: list[dict] = []
    skipped: list[dict] = []

    def add(**kw) -> None:
        kw["id"] = f"O{len(opps) + 1}"
        kw.setdefault("flags", [])
        kw.setdefault("catalysts", [])
        kw.setdefault("risks", [])
        kw.setdefault("evidence", {"agree": [], "conflict": []})
        opps.append(kw)

    # ---------------- 4.1 单边机会 ----------------
    for code in CORE_PRODUCTS:
        m = matrix.get(code) or {}
        ev = ev_map.get(code)
        if not m.get("n") or not ev:
            continue
        mean = float(m["mean"])
        if abs(mean) < 0.15:
            skipped.append({"product": code, "name": PRODUCTS[code]["name"],
                            "reason": f"机构多空分歧过大（均值 {mean:+.2f}，{m['bull']} 多 {m['bear']} 空），不生成单边策略，列为观察"})
            continue
        direction = 1 if mean > 0 else -1
        agree = [k for k, v in ev["factors"].items() if v["support"] == direction]
        conflict = [k for k, v in ev["factors"].items() if v["support"] == -direction]
        conf = 60.0
        if abs(mean) >= 0.5:
            conf += 10
        if m["agreement"] == "多空分歧":
            conf -= 10
        conf += AGREE_CAP * min(len(agree), 3) - CONFLICT_PENALTY * len(conflict)
        flags = []
        n_backers = m["bull"] if direction > 0 else m["bear"]
        if m["crowded"]:
            flags.append("拥挤交易")
        if n_backers <= 1:
            flags.append("单一机构观点")
        if prior_loss.get(code):
            flags.append("上周同策略亏损")
        lv = _levels_long_short(md, code, d, direction)
        contract = PRODUCTS[code]["main"] if direction > 0 else PRODUCTS[code]["main"]
        vs = [v for v in view_map.get(code, []) if v["score"] * direction > 0]
        vs.sort(key=lambda x: -abs(x["score"]))
        thesis = _thesis(code, direction, m, ev, vs[:2])
        risks = []
        for v in view_map.get(code, []):
            if v["score"] * direction < 0 and v.get("risk"):
                risks.append(f"{v['institution']}：{v['risk']}")
        risks = list(dict.fromkeys(risks))[:2]
        add(type="单边", product=code, name=PRODUCTS[code]["name"], label=f"{'多' if direction > 0 else '空'} {PRODUCTS[code]['name']} {contract}",
            legs=[{"symbol": code, "side": "long" if direction > 0 else "short", "contract": contract}],
            direction="long" if direction > 0 else "short", entry=lv["entry"], stop=lv["stop"], target=lv["target"],
            rr=lv["rr"], confidence=round(conf), grade="", thesis=thesis, risks=risks,
            evidence={"agree": agree, "conflict": conflict, "score_long": ev["evidence_score_long"]},
            flags=flags, crowding_ratio=max(m["bull_ratio"], m["bear_ratio"]) if m["crowded"] else 0.0,
            consensus={"mean": mean, "agreement": m["agreement"], "n": m["n"]},
            context={"basis": ev["basis"]["basis"], "basis_pct": ev["basis"]["pct_rank_60d"],
                     "inv_chg_4w": (ev["inventory"] or {}).get("chg_4w"), "calendar": ev["calendar"]["spread"],
                     "calendar_pct": ev["calendar"]["pct_rank_60d"]},
            catalysts=_catalysts(code, direction, ev))

    # ---------------- 4.2 跨品种价差 ----------------
    pairs = [("L", "PP"), ("MA", "UR"), ("EB", "TA"), ("EG", "TA"), ("L", "V"), ("PP", "V")]
    for a, b in pairs:
        ma, mb = matrix.get(a) or {}, matrix.get(b) or {}
        if not ma.get("n") or not mb.get("n"):
            continue
        diff = round(float(ma["mean"]) - float(mb["mean"]), 2)
        if abs(diff) < 0.4:
            continue
        long_a = diff > 0
        ps = md.pair_spread(a, b, d)
        atr = max(ps["atr_10d"], 5.0)
        entry = ps["spread"]
        if long_a:
            stop, target = round(entry - 1.4 * atr), round(entry + 2.2 * atr)
        else:
            stop, target = round(entry + 1.4 * atr), round(entry - 2.2 * atr)
        risk = abs(entry - stop)
        rr = round(abs(target - entry) / risk, 2) if risk else 0.0
        conf = 60.0 + 10 + (5 if ((ps["pct_rank_60d"] <= 25 and long_a) or (ps["pct_rank_60d"] >= 75 and not long_a)) else 0)
        flags = []
        key = f"{a}-{b}"
        if prior_loss.get(key):
            flags.append("上周同策略亏损")
        if ma.get("crowded") and mb.get("crowded") and (ma["bull_ratio"] > 0.8 if long_a else ma["bear_ratio"] > 0.8):
            flags.append("两腿均拥挤")
        lname, sname = (a, b) if long_a else (b, a)
        add(type="跨品种套利", product=f"{lname}-{sname}", name=f"{PRODUCTS[lname]['name']}-{PRODUCTS[sname]['name']}价差",
            label=f"多 {PRODUCTS[lname]['name']}{PRODUCTS[lname]['main']} / 空 {PRODUCTS[sname]['name']}{PRODUCTS[sname]['main']}（价差）",
            legs=[{"symbol": lname, "side": "long", "contract": PRODUCTS[lname]["main"]},
                  {"symbol": sname, "side": "short", "contract": PRODUCTS[sname]["main"]}],
            direction="long_spread", entry=int(entry), stop=int(stop), target=int(target), rr=rr,
            confidence=round(conf), grade="",
            thesis=f"{PRODUCTS[lname]['name']}机构均值 {ma['mean'] if long_a else mb['mean']:+.2f} 强于 "
                   f"{PRODUCTS[sname]['name']} {mb['mean'] if long_a else ma['mean']:+.2f}，强弱差 {abs(diff):.2f}；"
                   f"价差 {entry:.0f} 处于近 60 日 {ps['pct_rank_60d']:.0f}% 分位（区间 {ps['min_60d']:.0f}—{ps['max_60d']:.0f}）。",
            risks=[f"两腿相关性走弱或单边趋势加速时价差可能继续不利变动（ATR {atr:.0f} 点）"],
            evidence={"agree": ["机构强弱差", "价差分位"], "conflict": [], "pct_rank_60d": ps["pct_rank_60d"]},
            flags=flags, spread_stats=ps, consensus={"mean": diff, "agreement": f"{lname}强于{sname}", "n": ma["n"] + mb["n"]},
            context={"pct_rank_60d": ps["pct_rank_60d"], "atr": atr}, catalysts=["农膜旺季/投产节奏差异", "库存分化"])
        # 支持反向价差的机构观点作为风险
        if abs(diff) >= 0.4:
            opps[-1]["risks"].append(_pair_risk(views, lname, sname))

    # ---------------- 4.3 月差（跨期）机会 ----------------
    for code in CORE_PRODUCTS:
        m = matrix.get(code) or {}
        ev = ev_map.get(code)
        if not m.get("n") or not ev:
            continue
        cal = ev["calendar"]
        inv = ev["inventory"] or {}
        pct = cal["pct_rank_60d"]
        mean = float(m["mean"])
        if pct <= 25 and inv.get("direction") == "去库" and mean > 0:
            kind = "正套"
        elif pct >= 75 and inv.get("direction") == "累库" and mean < 0:
            kind = "反套"
        else:
            continue
        long_side = "near" if kind == "正套" else "far"
        atr = max(cal.get("atr_10d", 3.0), 2.5)
        entry = cal["spread"]
        # 正套：做多价差（近月-远月）；反套：做空价差
        if kind == "正套":
            stop, target = round(entry - 1.3 * atr), round(entry + 2.1 * atr)
        else:
            stop, target = round(entry + 1.3 * atr), round(entry - 2.1 * atr)
        risk = abs(entry - stop)
        rr = round(abs(target - entry) / risk, 2) if risk else 0.0
        conf = 60.0 + 10 + (5 if abs(mean) >= 0.3 else 0)
        flags = ["拥挤交易"] if m["crowded"] else []
        crowding_ratio = max(m["bull_ratio"], m["bear_ratio"]) if m["crowded"] else 0.0
        if prior_loss.get(code + "-cal"):
            flags.append("上周同策略亏损")
        single_same = any(o["type"] == "单边" and o["product"] == code
                          and ((o["direction"] == "long") == (mean > 0)) for o in opps)
        if single_same:
            flags.append("与单边同逻辑")
        single_same = any(o["type"] == "单边" and o["product"] == code
                          and ((o["direction"] == "long") == (mean > 0)) for o in opps)
        if single_same:
            flags.append("与单边同逻辑")
        c1, c2 = PRODUCTS[code]["main"], PRODUCTS[code]["next"]
        leg_txt = f"多 {c1} / 空 {c2}" if kind == "正套" else f"空 {c1} / 多 {c2}"
        add(type="跨期套利", product=code, name=PRODUCTS[code]["name"], label=f"{PRODUCTS[code]['name']} {kind}（{leg_txt}）",
            legs=[{"symbol": code, "side": "long" if kind == "正套" else "short", "contract": c1},
                  {"symbol": code, "side": "short" if kind == "正套" else "long", "contract": c2}],
            direction="long_spread" if kind == "正套" else "short_spread",
            entry=int(entry), stop=int(stop), target=int(target), rr=rr, confidence=round(conf), grade="",
            thesis=f"月差 {entry:+.0f} 处于 60 日 {pct:.0f}% 分位（{cal['structure']}），库存{inv.get('direction', '')}"
                   f"（4周 {inv.get('chg_4w', 0):+.1f} 万吨），机构共识{('偏多' if mean > 0 else '偏空')}（{mean:+.2f}），{kind}条件成立。"
                   + ("（与同品种单边机会同逻辑，二者选其一，避免重复仓位）" if single_same else ""),
            risks=[f"月差 ATR 约 {atr:.0f} 点，单边行情中近远月联动可能使月差止损滞后触发"],
            evidence={"agree": ["月差分位", "库存方向", "机构共识"], "conflict": [], "pct_rank_60d": pct},
            flags=flags, crowding_ratio=crowding_ratio, consensus={"mean": mean, "agreement": m["agreement"], "n": m["n"]},
            context={"pct_rank_60d": pct, "inv_chg_4w": inv.get("chg_4w")}, catalysts=["仓单与交割逻辑", "库存拐点"])

    # ---------------- 4.4 HDPE 结构性机会 ----------------
    if hdpe and hdpe.get("rows"):
        rows = hdpe["rows"]
        strong, weak = rows[0], rows[-1]
        if strong["pct_rank_60d"] >= 85 and weak["pct_rank_60d"] <= 25 and strong["strength"] - weak["strength"] >= 30:
            ds = [x for x in md.dates if x <= d][-60:]
            ser = [md.hdpe[strong["grade"]][x] - md.hdpe[weak["grade"]][x] for x in ds]
            atr = max(sum(abs(ser[i] - ser[i - 1]) for i in range(1, len(ser))) / (len(ser) - 1), 10.0)
            entry = round(ser[-1])
            stop, target = round(entry - 1.4 * atr), round(entry + 2.2 * atr)
            conf = 60.0 + 10 + 5
            add(type="结构套利", product="HDPE", name="HDPE 细分类价差",
                label=f"多 {strong['grade']} / 空 {weak['grade']}（HDPE 现货结构）",
                legs=[{"symbol": f"HDPE-{strong['grade']}", "side": "long", "contract": "现货"},
                      {"symbol": f"HDPE-{weak['grade']}", "side": "short", "contract": "现货"}],
                direction="long_spread", entry=int(entry), stop=int(stop), target=int(target),
                rr=round(abs(target - entry) / max(1, abs(entry - stop)), 2),
                confidence=round(conf), grade="",
                thesis=f"HDPE 内部极致分化：{strong['grade']}基差 {strong['basis']:+.0f}（分位 {strong['pct_rank_60d']:.0f}%，"
                       f"5日 {strong['chg_5d']:+.0f}），{weak['grade']}基差 {weak['basis']:+.0f}（分位 {weak['pct_rank_60d']:.0f}%），"
                       f"强弱差 {strong['strength'] - weak['strength']:.0f} 分；{strong['grade']}-{weak['grade']} 价差 {entry}。",
                risks=["细分类现货价差无法直接用期货成交，需通过现货贸易/基差契约定制，存在流动性与授信约束",
                       "农膜旺季结束后膜料溢价可能快速收敛"],
                evidence={"agree": ["基差极端分位", "强弱差", "5日基差变动"], "conflict": [], "strength_gap": round(strong["strength"] - weak["strength"], 1)},
                flags=["不可直接盘面执行"], consensus={"mean": 0.0, "agreement": "结构性", "n": 1},
                context={"strong": strong, "weak": weak}, costs_extra=True,
                catalysts=["农膜订单收尾前膜料现货挺价", "管材/拉丝需求淡季"])
    # 机会排序：置信度优先，其次盈亏比
    opps.sort(key=lambda o: (-o["confidence"], -o["rr"]))

    def _margin_per_lot(o: dict) -> float:
        """预估每手保证金（交易所保证金按 12% 估算，套利双腿合并）。"""
        m = 0.12
        if o["type"] == "单边":
            return m * o["entry"] * MULT.get(o["product"], 5)
        if o["type"] == "跨品种套利":
            return m * sum(md.close(l["symbol"], d) * MULT.get(l["symbol"], 5) for l in o["legs"])
        if o["type"] == "跨期套利":
            return m * md.close(o["product"], d) * MULT.get(o["product"], 5) * 2
        if o["type"] == "结构套利":
            ctx = o.get("context") or {}
            return m * (ctx["strong"]["spot"] + ctx["weak"]["spot"]) * 5
        return m * o["entry"] * 5
    for i, o in enumerate(opps):
        o["id"] = f"O{i + 1}"
        # 仓位建议：按单笔风险预算
        risk_per_lot = abs(o["entry"] - o["stop"]) * MULT.get(str(o["product"]).split("-")[-1], 5)
        if o["type"] == "跨品种套利":
            risk_per_lot = max(1, abs(o["entry"] - o["stop"])) * 5
        elif o["type"] == "跨期套利":
            risk_per_lot = max(1, abs(o["entry"] - o["stop"])) * MULT.get(o["product"], 5)
        elif o["type"] == "结构套利":
            risk_per_lot = max(1, abs(o["entry"] - o["stop"])) * 5
        risk_amount = equity * risk_pct * (1.5 if "套利" in o["type"] else 1.0)
        risk_lots = int(risk_amount // max(1, risk_per_lot))
        margin_per_lot = _margin_per_lot(o)
        # 保证金上限约束：单一机会占用保证金不超过权益的 15%
        o["lots"] = max(1, min(risk_lots, int(0.15 * equity // max(1.0, margin_per_lot))))
        o["lots_by_risk"] = risk_lots
        o["risk_amount"] = round(risk_amount)
    return {"date": d, "opportunities": opps, "skipped": skipped,
            "summary": {"n": len(opps), "by_type": _count_by(opps, "type")}}


def _count_by(items: list[dict], key: str) -> dict:
    out: dict[str, int] = {}
    for it in items:
        out[it[key]] = out.get(it[key], 0) + 1
    return out


def _thesis(code: str, direction: int, m: dict, ev: dict, supporters: list[dict]) -> str:
    agree = [k for k, v in ev["factors"].items() if v["support"] == direction]
    conflict = [k for k, v in ev["factors"].items() if v["support"] == -direction]
    nums = f"{m['bull'] if direction > 0 else m['bear']}/{m['n']} 家机构{'看多' if direction > 0 else '看空'}"
    logic = supporters[0]["logic"] if supporters and supporters[0].get("logic") else (
        supporters[0].get("snippet", "") if supporters else "")
    s = f"{nums}（均值 {m['mean']:+.2f}，{m['agreement']}）。"
    if logic:
        s += f"代表性观点：{logic}"
    s += f" 数据端 {len(agree)} 项验证（{'、'.join(agree) or '无'}）"
    if conflict:
        s += f"，{len(conflict)} 项背离（{'、'.join(conflict)}）"
    return s + "。"


def _catalysts(code: str, direction: int, ev: dict) -> list[str]:
    c = []
    if ev["inventory"] and ev["inventory"].get("direction") == ("去库" if direction > 0 else "累库"):
        c.append(f"周度库存继续{ev['inventory']['direction']}")
    cal = ev["calendar"]
    if direction > 0 and cal["pct_rank_60d"] <= 40:
        c.append("月差维持 back 结构，近月偏紧")
    if direction < 0 and cal["pct_rank_60d"] >= 60:
        c.append("月差 contango，远月升水压制反弹")
    c.append("原油与煤价成本端波动")
    return c[:2]


def _clip_txt(t: str, n: int) -> str:
    t = (t or "").strip()
    return t if len(t) <= n else t[:n] + "…"


def _pair_risk(views: list[dict], lname: str, sname: str) -> str:
    """找与"多 lname 空 sname"相反的观点作为风险提示。"""
    bad = []
    for v in views:
        if v["product"] == lname and v["score"] < -0.3:
            bad.append(f"{v['institution']} 看空{PRODUCTS[lname]['name']}（{_clip_txt(v['logic'], 44) or v['direction']}）")
        if v["product"] == sname and v["score"] > 0.3:
            bad.append(f"{v['institution']} 看多{PRODUCTS[sname]['name']}（{_clip_txt(v['logic'], 44) or v['direction']}）")
    return "反向观点：" + "；".join(bad[:2]) if bad else "机构分歧有限"


# ==========================================================================
# 5. 风控质询（Critic）
# ==========================================================================
GRADE_RANK = {"观察": 0, "回避": -1, "推荐": 1, "驳回": -2}


def critique(opps_result: dict, matrix: dict, evidence: list[dict], contradictions: list[dict],
             recap: dict | None, views: list[dict]) -> dict:
    ev_map = {e["product"]: e for e in evidence}
    cont_by_product: dict[str, list[dict]] = {}
    for c in contradictions:
        cont_by_product.setdefault(c["product"], []).append(c)

    reviews = []
    for o in opps_result.get("opportunities", []):
        criticisms = []
        conf = float(o["confidence"])
        conditions = []
        challenges = []
        rejected = False

        # R1 止损缺失
        if not o.get("stop"):
            rejected = True
            criticisms.append({"rule": "R1 强制止损", "issue": "策略未给出止损价", "impact": -99})
            challenges.append("没有止损的策略不能进报告，直接驳回。")
        # R2 盈亏比
        if o["rr"] < 1.5:
            criticisms.append({"rule": "R2 盈亏比门槛", "issue": f"盈亏比 {o['rr']:.2f} 低于内部标准 1.5", "impact": -10})
            challenges.append(f"盈亏比只有 {o['rr']:.2f}，不到 1.5 的门槛，不配叫推荐级别。")
            conditions.append("等待价格回落至更优入场位，把盈亏比抬到 1.5 以上")
        # R3 证据背离
        if len(o.get("evidence", {}).get("conflict", [])) >= 2:
            criticisms.append({"rule": "R3 证据背离", "issue": f"数据端 {len(o['evidence']['conflict'])} 项与方向相反："
                                                          f"{'、'.join(o['evidence']['conflict'])}", "impact": -10})
        # R4 上周同策略亏损
        if "上周同策略亏损" in o.get("flags", []):
            loss_txt = (recap or {}).get("loss_map", {}).get(_loss_key(o), "")
            criticisms.append({"rule": "R4 复盘惩罚", "issue": f"上周同一策略出现不利波动{('（' + loss_txt + '）') if loss_txt else ''}，需等待确认",
                               "impact": -10})
            challenges.append("这个策略上周刚亏过钱，趋势没确认反转之前不能加码，最多轻仓试单。")
            conditions.append("等待确认信号：收盘价/价差重新站稳关键位（突破前高或前低）后再介入")
        # R5 拥挤
        if "拥挤交易" in o.get("flags", []):
            ratio = int(round(o.get("crowding_ratio", 0) * 100))
            criticisms.append({"rule": "R5 拥挤度", "issue": f"{ratio}% 机构同向，交易拥挤，反向踩踏风险上升", "impact": -10})
            challenges.append(f"已有 {ratio}% 的机构站在同一边，预期差被消耗得差不多了，追单容易接最后一棒。")
            conditions.append("若出现放量反向K线或基差快速走弱，立即离场")
        # R6 单一机构
        if "单一机构观点" in o.get("flags", []):
            criticisms.append({"rule": "R6 单一来源", "issue": "仅 1 家机构支持，缺少交叉验证", "impact": -5})
        # R7 重大方向对立
        for c in cont_by_product.get(o["product"], []):
            if c["type"] == "方向对立" and c["severity"] >= 2:
                opp_side = "bull" if o["direction"] in ("long", "long_spread") else "bear"
                other = c["bear"] if opp_side == "bull" else c["bull"]
                if other:
                    inst = other[0]["institution"]
                    lvls = other[0].get("levels", {})
                    tgt = lvls.get("target") or lvls.get("support") or lvls.get("resistance")
                    criticisms.append({"rule": "R7 反方证据", "issue": f"{inst} 持相反观点（{'、'.join(other[0].get('tags', [])[:3])}）"
                                                              + (f"，目标位 {tgt}" if tgt else ""), "impact": -5})
                    challenges.append(f"{inst} 认为「{(other[0].get('logic') or other[0].get('snippet') or '')[:46]}」，"
                                      f"若这一逻辑兑现，{o['stop']} 的止损可能被跳空击穿。")
        # R8 关键价位重叠
        for c in cont_by_product.get(o["product"], []):
            if o["type"] != "单边":
                continue  # 价差/套利机会的定价锚是价差，商品价格分水岭不直接适用
            if c["type"] == "价位重叠" and c.get("zone"):
                lo, hi = c["zone"]
                criticisms.append({"rule": "R8 分水岭区间", "issue": f"{lo:.0f}—{hi:.0f} 为多空止损/目标重叠区", "impact": 0})
                conditions.append(f"价格进入 {lo:.0f}—{hi:.0f} 区间时仓位减半，以收盘价确认方向")
                challenges.append(f"{lo:.0f}—{hi:.0f} 既是空方目标也是多方止损密集区，价格到这里波动会放大。")
        # R9 不可盘面执行
        if "不可直接盘面执行" in o.get("flags", []):
            criticisms.append({"rule": "R9 可执行性", "issue": "HDPE 细分类价差为现货价差，无法直接用期货成交", "impact": -10})
            challenges.append("这个价差只能靠现货贸易或基差合约实现，盘面无法直接成交，得按现货渠道的实际情况打折扣。")
            conditions.append("需现货采购/销售配合，或以 L 期货 + 现货基差贸易替代执行")
        # R10 两腿均拥挤
        if "两腿均拥挤" in o.get("flags", []):
            criticisms.append({"rule": "R10 两腿拥挤", "issue": "多空两腿均处于拥挤方向，价差波动可能放大", "impact": -5})
        if "与单边同逻辑" in o.get("flags", []):
            criticisms.append({"rule": "R11 相关性风险", "issue": "与同品种单边机会同逻辑，同时持有会放大风险", "impact": -5})

        for c in criticisms:
            if c["impact"] > -99:
                conf += c["impact"]
        conf = _clip(conf, 25, 90)
        if rejected:
            grade = "驳回"
        elif conf >= 65 and o["rr"] >= 1.5:
            grade = "推荐"
        elif conf >= 55:
            grade = "观察"
        else:
            grade = "回避"
        if "不可直接盘面执行" in o.get("flags", []) and grade == "推荐":
            grade = "观察"  # 现货结构无法用期货直接成交，最高只能给到观察级
        # 针对"推荐"但被降级的给出降级原因
        orig_grade = "推荐" if (o["confidence"] >= 65 and o["rr"] >= 1.5) else ("观察" if o["confidence"] >= 55 else "回避")
        if rejected:
            verdict = "驳回"
        elif grade == orig_grade:
            verdict = "维持" + grade
        elif GRADE_RANK.get(grade, 0) < GRADE_RANK.get(orig_grade, 0):
            verdict = f"由「{orig_grade}」降级为「{grade}」"
        else:
            verdict = f"由「{orig_grade}」上调为「{grade}」"
        reviews.append({
            "id": o["id"], "label": o["label"], "type": o["type"], "product": o["product"],
            "original_confidence": int(o["confidence"]), "final_confidence": int(conf),
            "original_grade": orig_grade, "final_grade": grade, "verdict": verdict,
            "criticisms": criticisms, "challenges": challenges, "conditions": conditions,
            "stop": o["stop"], "rr": o["rr"],
        })
    # 汇总
    n = len(reviews)
    out = {
        "reviews": reviews,
        "summary": {
            "n": n,
            "推荐": sum(1 for r in reviews if r["final_grade"] == "推荐"),
            "观察": sum(1 for r in reviews if r["final_grade"] == "观察"),
            "回避": sum(1 for r in reviews if r["final_grade"] == "回避"),
            "驳回": sum(1 for r in reviews if r["final_grade"] == "驳回"),
            "downgraded": sum(1 for r in reviews if r["final_grade"] != r["original_grade"]),
            "avg_drop": round(sum(r["final_confidence"] - r["original_confidence"] for r in reviews) / n, 1) if n else 0.0,
        },
    }
    return out


# ==========================================================================
# 6. 复盘（Reviewer）
# ==========================================================================
def _prior_loss_map(recap: dict | None) -> dict:
    return dict((recap or {}).get("loss_map", {}))


def _loss_key(o: dict) -> str:
    """机会 -> 复盘损失表中的键（与 _strat_key 对齐）。"""
    if o["type"] == "跨品种套利":
        return str(o["product"])
    if o["type"] == "跨期套利":
        return f"{o['product']}-cal"
    if o["type"] == "结构套利":
        return "HDPE"
    return str(o["product"])


def _strat_key(s: dict) -> str:
    kind = s.get("kind", "future")
    if kind == "spread":
        return f"{s['long']}-{s['short']}"
    if kind == "calendar":
        return f"{s['symbol']}-cal"
    if kind == "grade":
        return "HDPE"
    return str(s.get("symbol", ""))


def compute_recap(md: MarketData, episode: dict, after_date: str) -> dict:
    """把上一期策略拿到本周行情里逐条对账。"""
    payload = episode.get("payload") or {}
    week_end = payload.get("week_end") or episode.get("week_end") or "2026-12-11"
    after = md.resolve_date(after_date)
    ds = [x for x in md.dates if week_end < x <= after]
    results = []
    for s in payload.get("strategies", []):
        kind = s.get("kind", "future")
        side = 1 if s.get("side", "long") == "long" else -1
        entry, stop, target = float(s["entry"]), float(s["stop"]), float(s["target"])

        def series(x: str) -> float:
            if kind == "spread":
                return md.futures[s["long"]][x]["close"] - md.futures[s["short"]][x]["close"]
            if kind == "calendar":
                return md.futures[s["symbol"]][x]["next_close"] - md.futures[s["symbol"]][x]["close"]
            if kind == "grade":
                return md.hdpe[s["long_grade"]][x] - md.hdpe[s["short_grade"]][x]
            return md.futures[s["symbol"]][x]["close"]

        seq = [series(week_end)] + [series(x) for x in ds]
        if len(seq) < 2:
            continue
        start, last = seq[0], seq[-1]
        triggered = (min(seq) <= entry) if side > 0 else (max(seq) >= entry)
        # 复盘区间内对策略有利/不利的最大偏移
        if kind == "spread":
            path = [(v - entry) * side / abs(entry) * 100 for v in seq]
        else:
            path = [(v - entry) * side / entry * 100 for v in seq]
        mfe, mae = max(path), min(path)
        stop_hit = (min(seq) <= stop) if side > 0 else (max(seq) >= stop)
        target_hit = (max(seq) >= target) if side > 0 else (min(seq) <= target)
        if target_hit:
            exit_v, verdict = target, "止盈"
        elif stop_hit:
            exit_v, verdict = stop, "止损"
        elif not triggered:
            exit_v, verdict = last, "未触发"
        else:
            pnl_now = (last - entry) * side
            verdict = "兑现中" if pnl_now > 0 else ("持平" if abs(pnl_now) < 0.3 * abs(entry - stop) else "浮亏")
            exit_v = last
        if kind == "spread":
            pnl_points = (exit_v - entry) * side
            pnl_pct = round(pnl_points / abs(entry) * 100, 2)
        else:
            pnl_points = (exit_v - entry) * side
            pnl_pct = round(pnl_points / entry * 100, 2)
        results.append({
            "id": s.get("id", ""), "label": s.get("label", ""), "kind": kind, "key": _strat_key(s),
            "entry": entry, "stop": stop, "target": target, "last": round(last, 1), "exit": round(exit_v, 1),
            "triggered": bool(triggered), "stop_hit": bool(stop_hit), "target_hit": bool(target_hit),
            "pnl_points": round(pnl_points, 1), "pnl_pct": pnl_pct, "mfe_pct": round(mfe, 2), "mae_pct": round(mae, 2),
            "verdict": verdict, "days": len(ds),
        })
    wins = [r for r in results if r["verdict"] in ("止盈", "兑现中")]
    losses = [r for r in results if r["verdict"] in ("止损", "浮亏")]
    flats = [r for r in results if r["verdict"] in ("持平", "未触发")]
    trig = [r for r in results if r["triggered"]]
    avg_pnl = round(sum(r["pnl_pct"] for r in trig) / max(1, len(trig)), 2)
    # 归因：把每条结果的行情证据找出来
    attribution = []
    for r in results:
        key = r["label"]
        code = None
        for c in CORE_PRODUCTS:
            if PRODUCTS[c]["name"] in key or c in key:
                code = c
                break
        if r["kind"] == "spread" and "L" in key and "PP" in key:
            code = "L"
        ev_txt = ""
        if code:
            b = md.basis_stats(code, after)
            snap = fundamental_snapshot(md, code, after)
            inv = snap["inventory"][0] if snap["inventory"] else None
            ev_txt = (f" 本周基差 {b['basis']:+.0f}（5日 {b['chg_5d']:+.0f}，{b['signal']}）"
                      + (f"，{inv['name']}{inv['direction']}（4周 {inv['chg_4w']:+.1f}）" if inv else ""))
        if r["verdict"] in ("止盈", "兑现中"):
            why = "方向兑现，机构逻辑与数据端共振"
        elif r["verdict"] in ("止损", "浮亏"):
            why = "方向被证伪，需降低同类逻辑的置信度"
        elif r["verdict"] == "未触发":
            why = "入场条件未触发，策略未执行"
        else:
            why = "多空拉锯，未形成趋势"
        attribution.append({"id": r["id"], "label": r["label"], "verdict": r["verdict"],
                            "pnl_pct": r["pnl_pct"], "note": f"{why}。{ev_txt}".strip()})
    loss_map = {}
    for r in results:
        if r["verdict"] in ("止损", "浮亏") and r.get("key"):
            loss_map[r["key"]] = f"亏损 {r['pnl_pct']:+.2f}%"
    return {
        "week_end": week_end, "after_date": after, "days": len(ds),
        "results": results, "attribution": attribution, "loss_map": loss_map,
        "summary": {"n": len(results), "win": len(wins), "loss": len(losses), "flat": len(flats),
                    "win_rate": round(len(wins) / max(1, len(trig)) * 100, 1), "avg_pnl_pct": avg_pnl,
                    "triggered": len(trig), "untouched": len(results) - len(trig)},
        "report_date": after,
    }
