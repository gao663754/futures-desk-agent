# -*- coding: utf-8 -*-
"""研报交付：把黑板上的团队成果组装成一份可打印的 HTML 研究报告。"""
from __future__ import annotations

from datetime import datetime
from html import escape

from .domain import CORE_PRODUCTS, PRODUCTS

CSS = """
:root{--ink:#111827;--muted:#6b7280;--line:#e5e7eb;--accent:#1f4e79;--accent2:#0e7490;--red:#c0392b;--green:#1e8449;--bg:#eef1f5}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:"Microsoft YaHei","PingFang SC","Hiragino Sans GB",system-ui,sans-serif;font-size:14px;line-height:1.72}
.page{max-width:980px;margin:22px auto;background:#fff;box-shadow:0 2px 18px rgba(15,23,42,.10);border-radius:6px;overflow:hidden}
.masthead{background:linear-gradient(130deg,#0f2a44 0%,#1f4e79 62%,#2b6b9e 100%);color:#fff;padding:26px 40px 20px}
.brand{font-size:12px;letter-spacing:.18em;opacity:.82;text-transform:uppercase}
.masthead h1{margin:10px 0 6px;font-size:25px;line-height:1.35;font-weight:700;letter-spacing:.01em}
.masthead .sub{font-size:13px;opacity:.9}
.meta-row{display:flex;flex-wrap:wrap;gap:8px 22px;margin-top:14px;font-size:12px;opacity:.88}
.wrap{padding:8px 40px 34px}
h2{font-size:17px;margin:30px 0 12px;padding-left:11px;border-left:4px solid var(--accent);line-height:1.3}
h3{font-size:14.5px;margin:18px 0 8px}
p{margin:8px 0}
.summary{background:#f7f9fc;border:1px solid #dbe4ef;border-radius:6px;padding:16px 22px 14px;margin-top:22px}
.summary h2{margin:0 0 8px;border-left-color:var(--red)}
.summary ol{margin:0;padding-left:22px}
.summary li{margin:6px 0}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:14px 0 4px}
.kpi{border:1px solid var(--line);border-radius:6px;padding:11px 13px;background:#fbfcfd}
.kpi .k{font-size:11.5px;color:var(--muted)}
.kpi .v{font-size:20px;font-weight:700;margin-top:2px}
.kpi .s{font-size:11.5px;color:var(--muted)}
table.tbl{width:100%;border-collapse:collapse;margin:10px 0 6px;font-size:13px}
table.tbl th{background:#f1f5f9;color:#334155;font-weight:600;text-align:left;padding:8px 9px;border-bottom:2px solid #cbd5e1;white-space:nowrap}
table.tbl td{padding:7px 9px;border-bottom:1px solid var(--line);vertical-align:top}
table.tbl tr:hover td{background:#fafbfc}
.num{font-variant-numeric:tabular-nums;white-space:nowrap}
.badge{display:inline-block;padding:1px 8px;border-radius:10px;font-size:11.5px;font-weight:600;line-height:1.6}
.bull{background:#fdecec;color:var(--red)}
.bear{background:#e8f6ee;color:var(--green)}
.neut{background:#eef2f7;color:#475569}
.tag{display:inline-block;background:#eef2f7;color:#475569;border-radius:4px;padding:1px 6px;font-size:11.5px;margin:1px 3px 1px 0}
.tag-acc{background:#e0edf8;color:#1f4e79}
.chart{margin:8px 0 4px;border:1px solid var(--line);border-radius:6px;padding:6px 8px;background:#fff}
.caption{font-size:12px;color:var(--muted);margin:0 0 8px 2px}
.card{border:1px solid var(--line);border-radius:6px;padding:12px 15px;margin:10px 0;background:#fff;border-left:4px solid var(--accent)}
.card.crit{border-left-color:var(--red);background:#fffafa}
.card.cont{border-left-color:#b7791f}
.card .hd{display:flex;justify-content:space-between;align-items:baseline;gap:10px;margin-bottom:4px}
.card .t{font-weight:700;font-size:14px}
.card .m{font-size:12px;color:var(--muted)}
.small{font-size:12px;color:var(--muted)}
ul.tight{margin:4px 0 2px;padding-left:20px}
ul.tight li{margin:3px 0}
.risk{background:#fff8f1;border:1px solid #fde3c8;border-radius:6px;padding:12px 18px;margin-top:12px}
.foot{margin:26px 40px 0;padding:14px 0 26px;border-top:1px solid var(--line);font-size:12px;color:var(--muted)}
.two-col{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media print{body{background:#fff}.page{box-shadow:none;margin:0;max-width:none}.wrap{padding:4px 18px 20px}.masthead{padding:20px 18px}}
"""


def esc(s) -> str:
    return escape(str(s))


def _badge(direction: str) -> str:
    if direction in ("看多", "偏多", "long", "多"):
        return f'<span class="badge bull">{esc(direction)}</span>'
    if direction in ("看空", "偏空", "short", "空"):
        return f'<span class="badge bear">{esc(direction)}</span>'
    return f'<span class="badge neut">{esc(direction)}</span>'


def _num(v, digits: int = 0, sign: bool = False) -> str:
    if v is None:
        return "—"
    try:
        f = float(v)
    except Exception:
        return esc(v)
    s = f"{f:+,.{digits}f}" if sign else f"{f:,.{digits}f}"
    return s


# --------------------------------------------------------------------------
# 核心结论（自动提炼）
# --------------------------------------------------------------------------
def summary_points(bb: dict) -> list[str]:
    pts: list[str] = []
    cmp_ = bb.get("comparison") or {}
    matrix = cmp_.get("matrix") or {}
    if matrix:
        cons = [f"{m['name']}{m['consensus_dir']}（{m['mean']:+.2f}）" for m in matrix.values()
                if m.get("n") and m.get("agreement") in ("一致看多", "一致偏空", "偏多为主", "偏空为主")]
        div = [f"{m['name']}" for m in matrix.values() if m.get("agreement") == "多空分歧"]
        pts.append(f"<b>整体格局：</b>本周 {cmp_.get('n_institutions', 0)} 家机构共 {cmp_.get('n_views', 0)} 条品种观点。"
                   f"共识偏强的品种：{esc('、'.join(cons) or '无')}；多空分歧品种：{esc('、'.join(div) or '无')}。")
    critique = bb.get("critique") or {}
    opps = (bb.get("opportunities") or {}).get("opportunities") or []
    if opps:
        reviews = {r["id"]: r for r in critique.get("reviews", [])}
        rec = [f"{reviews.get(o['id'], {}).get('final_grade', '')}「{o['label']}」" for o in opps
               if reviews.get(o["id"], {}).get("final_grade") == "推荐"]
        obs = [f"「{o['label']}」" for o in opps if reviews.get(o["id"], {}).get("final_grade") == "观察"]
        pts.append(f"<b>交易机会：</b>策略研究员生成 {len(opps)} 条候选，经风控质询后保留推荐 {len(rec)} 条：{esc('、'.join(rec) or '无')}；"
                   f"观察级 {len(obs)} 条：{esc('、'.join(obs) or '无')}。")
    conts = bb.get("contradictions") or []
    if conts:
        top = conts[0]
        pts.append(f"<b>核心矛盾：</b>{esc(top['name'])}——{esc(top['summary'])}；{esc(top.get('focus', ''))}。"
                   f"数据端目前{'支持' + top['data_supports'] if top.get('data_supports') not in (None, '中性') else '未给出明确方向'}。")
    hdpe = bb.get("hdpe") or {}
    if hdpe.get("rows"):
        r0, r1 = hdpe["rows"][0], hdpe["rows"][-1]
        pts.append(f"<b>HDPE 结构：</b>{esc(r0['grade'])}基差 {r0['basis']:+.0f} 元/吨（60日分位 {r0['pct_rank_60d']:.0f}%，强度 {r0['strength']:.0f} 分）显著强于"
                   f"{esc(r1['grade'])}（基差 {r1['basis']:+.0f}，分位 {r1['pct_rank_60d']:.0f}%，强度 {r1['strength']:.0f} 分），"
                   f"膜料-注塑价差 {hdpe['structure']['膜料_注塑价差']:+.0f} 元/吨，处于 {hdpe['structure']['pct_rank_60d']:.0f}% 分位。")
    recap = bb.get("recap") or {}
    if recap.get("summary"):
        s = recap["summary"]
        losses = [r for r in recap.get("results", []) if r["verdict"] in ("止损", "浮亏")]
        loss_txt = "、".join(f"{r['label']}（{r['pnl_pct']:+.2f}%）" for r in losses[:2]) or "无"
        pts.append(f"<b>复盘记忆：</b>上周 {s['n']} 条策略（实际触发 {s.get('triggered', s['n'])} 条）胜率 {s['win_rate']:.0f}%，平均盈亏 {s['avg_pnl_pct']:+.2f}%；"
                   f"亏损项：{esc(loss_txt)}。本周同类策略已按规则下调置信度或要求等待确认。")
    if not pts:
        pts.append("本周未生成结构化结论。")
    return pts


# --------------------------------------------------------------------------
# 各章节
# --------------------------------------------------------------------------
def sec_market(bb: dict, no: str = "一") -> str:
    ev = bb.get("evidence") or []
    if not ev:
        return ""
    rows = []
    for e in ev:
        inv = e.get("inventory") or {}
        cal = e["calendar"]
        rows.append(
            f"<tr><td><b>{esc(e['name'])}</b></td><td class='num'>{_num(e['close'])}</td>"
            f"<td class='num' style='color:{'#c0392b' if e['chg_5d_pct'] > 0 else '#1e8449'}'>{e['chg_5d_pct']:+.2f}%</td>"
            f"<td class='num'>{e['basis']['basis']:+.0f}</td><td class='num'>{e['basis']['pct_rank_60d']:.0f}%</td>"
            f"<td class='num'>{e['basis']['chg_5d']:+.0f}</td><td class='num'>{cal['spread']:+.0f}</td>"
            f"<td>{esc(cal['structure'].split('（')[0])}</td>"
            f"<td>{esc(inv.get('direction', '—'))}<span class='small'> {inv.get('chg_4w', 0):+.1f}</span></td>"
            f"<td>{_badge(e['consensus_dir'])}</td>"
            f"<td>{_badge(e['verdict'].replace('数据', ''))}<span class='small'> {e['evidence_score_long']:+.1f}</span></td></tr>"
        )
    chart = bb.get("chart_market") or ""
    return (
        '<h2>' + no + '、本周市场速览与数据验证</h2>'
        '<table class="tbl"><thead><tr><th>品种</th><th>主力收盘</th><th>周涨跌</th><th>基差</th><th>基差分位</th><th>基差5日变化</th>'
        '<th>月差</th><th>结构</th><th>库存（4周变化）</th><th>机构共识</th><th>数据验证</th></tr></thead><tbody>'
        + "".join(rows) + "</tbody></table>"
        + '<p class="caption">数据验证 = 库存 / 基差 / 月差 / 动量 四因子对机构共识的加权打分（正值为验证、负值为背离）。</p>'
        + (f'<div class="chart">{chart}</div><p class="caption">图 1　主力合约 60 日归一化走势（基期=100）</p>' if chart else "")
    )


def sec_matrix(bb: dict, no: str = "二") -> str:
    cmp_ = bb.get("comparison") or {}
    matrix = cmp_.get("matrix") or {}
    if not matrix:
        return ""
    insts = cmp_.get("institutions") or []
    prods = [c for c in CORE_PRODUCTS if (matrix.get(c) or {}).get("n")]
    rows = []
    for c in prods:
        m = matrix[c]
        by = {v["institution"]: v for v in m["views"]}
        cells = []
        for inst in insts:
            v = by.get(inst)
            if v:
                lv = v.get("levels") or {}
                tip = f"{v['direction']}（{v['score']:+.2f}，{v['horizon']}）"
                if v.get("logic"):
                    tip += f"｜{v['logic']}"
                if lv.get("stop"):
                    tip += f"｜止损 {lv['stop']}"
                if lv.get("target"):
                    tip += f"｜目标 {lv['target']}"
                cells.append(f"<td title='{esc(tip)}'>{_badge(v['direction'])}</td>")
            else:
                cells.append("<td class='small'>—</td>")
        rows.append(
            f"<tr><td><b>{esc(m['name'])}</b></td>" + "".join(cells) +
            f"<td class='num'>{m['mean']:+.2f}</td><td>{esc(m['agreement'])}</td>"
            f"<td class='num'>{m['bull']}/{m['neutral']}/{m['bear']}</td></tr>"
        )
    head = "".join(f"<th>{esc(i.replace('研究所', '').replace('能化组', '').replace('商品组', ''))}</th>" for i in insts)
    hm = bb.get("chart_heatmap") or ""
    return (
        '<h2>' + no + '、机构观点对比矩阵</h2>'
        + (f'<div class="chart">{hm}</div><p class="caption">图 2　机构 × 品种观点热力图（颜色深浅表示观点强度）</p>' if hm else "")
        + f'<table class="tbl"><thead><tr><th>品种</th>{head}<th>均值</th><th>一致性</th><th>多/中/空</th></tr></thead><tbody>'
        + "".join(rows) + "</tbody></table>"
        + '<p class="caption">均值按「看多 +1.0 / 偏多 +0.6 / 中性 0 / 偏空 −0.6 / 看空 −1.0」并对把握程度（坚定/轻仓）加权后取平均；鼠标悬停单元格可看核心逻辑与关键价位。</p>'
    )


def sec_contradictions(bb: dict, no: str = "三") -> str:
    conts = bb.get("contradictions") or []
    if not conts:
        return ""
    cards = []
    major = [c for c in conts if c["severity"] >= 2]
    minor = [c for c in conts if c["severity"] < 2]
    for c in major:
        sev = "★" * c["severity"]
        sides = ""
        if c.get("bull"):
            items = "".join(f"<li><b>{esc(x['institution'])}</b>（{esc(x['direction'])}）：{esc(x.get('logic') or '—')}"
                            f" <span class='tag'>{esc('、'.join(x.get('tags', [])[:3]))}</span></li>" for x in c["bull"])
            sides += f"<div><b style='color:#c0392b'>多方</b><ul class='tight'>{items}</ul></div>"
        if c.get("bear"):
            items = "".join(f"<li><b>{esc(x['institution'])}</b>（{esc(x['direction'])}）：{esc(x.get('logic') or '—')}"
                            f" <span class='tag'>{esc('、'.join(x.get('tags', [])[:3]))}</span></li>" for x in c["bear"])
            sides += f"<div><b style='color:#1e8449'>空方</b><ul class='tight'>{items}</ul></div>"
        cards.append(
            f'<div class="card cont"><div class="hd"><span class="t">[{esc(c["type"])}] {esc(c["name"])}　{esc(c["summary"])}</span>'
            f'<span class="m">{sev}　数据端：{esc(c.get("data_supports", "—"))}</span></div>'
            f'<div class="small">矛盾焦点：{esc(c.get("focus", ""))}</div>'
            + (f'<div class="two-col" style="margin-top:6px">{sides}</div>' if sides else "")
            + f'<div class="small" style="margin-top:4px">→ {esc(c.get("implication", ""))}</div></div>'
        )
    if minor:
        items = "".join(f"<li><b>{esc(c['name'])}</b>　{esc(c['summary'])}　→ {esc(c.get('implication', ''))}</li>" for c in minor)
        cards.append('<div class="card"><div class="hd"><span class="t">其他矛盾点：论据与结论自相矛盾</span>'
                     f'<span class="m">{len(minor)} 条</span></div><ul class="tight">{items}</ul></div>')
    return ('<h2>' + no + '、核心分歧与矛盾点</h2>' + "".join(cards))


def sec_opportunities(bb: dict, no: str = "四") -> str:
    res = bb.get("opportunities") or {}
    opps = res.get("opportunities") or []
    skipped = res.get("skipped") or []
    if not opps and not skipped:
        return ""
    review_map = {r["id"]: r for r in (bb.get("critique") or {}).get("reviews", [])}
    rows = []
    for o in opps:
        rv = review_map.get(o["id"], {})
        grade = rv.get("final_grade", o.get("grade") or "")
        conf = rv.get("final_confidence", o["confidence"])
        gcls = "bull" if grade == "推荐" else ("neut" if grade == "观察" else "bear")
        rows.append(
            f"<tr><td class='num'>{esc(o['id'])}</td><td>{esc(o['type'])}</td><td><b>{esc(o['label'])}</b></td>"
            f"<td class='num'>{_num(o['entry'])}</td><td class='num'>{_num(o['stop'])}</td><td class='num'>{_num(o['target'])}</td>"
            f"<td class='num'>{o['rr']:.2f}</td><td class='num'>{o['confidence']} → {conf}</td>"
            f"<td><span class='badge {gcls}'>{esc(grade)}</span></td></tr>"
        )
    cards = []
    for o in opps:
        rv = review_map.get(o["id"], {})
        ev = o.get("evidence") or {}
        legs = "；".join(f"{'多' if l['side'] == 'long' else '空'} {l['contract']}" for l in o.get("legs", []))
        cards.append(
            f'<div class="card"><div class="hd"><span class="t">{esc(o["id"])}　{esc(o["label"])}</span>'
            f'<span class="m">入场 {_num(o["entry"])} ｜ 止损 {_num(o["stop"])} ｜ 目标 {_num(o["target"])} ｜ 盈亏比 {o["rr"]:.2f} ｜ '
            f'建议 {o["lots"]} 手（风险预算 {_num(o["risk_amount"])} 元）</span></div>'
            f'<div>{esc(o["thesis"])}</div>'
            f'<div class="small" style="margin-top:4px">执行：{esc(legs or o["label"])}　｜　验证因子：{esc("、".join(ev.get("agree", [])) or "—")}'
            + (f'　｜　背离因子：{esc("、".join(ev.get("conflict", [])))}' if ev.get("conflict") else "")
            + '</div>'
            + (f'<div class="small">催化剂：{esc("；".join(o.get("catalysts", [])))}</div>' if o.get("catalysts") else "")
            + (f'<div class="small">风险：{esc("；".join(o.get("risks", [])))}</div>' if o.get("risks") else "")
            + (f'<div class="small" style="margin-top:4px;color:#b91c1c">风控结论：{esc(rv.get("verdict", ""))}'
               f'；条件：{esc("；".join(rv.get("conditions", [])))}</div>' if rv.get("conditions") else "")
            + "</div>"
        )
    skip_html = ""
    if skipped:
        skip_html = "<p class='small'>未生成单边策略：" + "；".join(f"{esc(s['name'])}（{esc(s['reason'])}）" for s in skipped) + "</p>"
    return (
        '<h2>' + no + '、交易机会（经风控质询后）</h2>'
        '<table class="tbl"><thead><tr><th>编号</th><th>类型</th><th>标的 / 方向</th><th>入场</th><th>止损</th><th>目标</th>'
        '<th>盈亏比</th><th>置信度</th><th>评级</th></tr></thead><tbody>'
        + "".join(rows) + "</tbody></table>" + skip_html + "".join(cards)
    )


def sec_critique(bb: dict, no: str = "五") -> str:
    cr = bb.get("critique") or {}
    reviews = cr.get("reviews") or []
    if not reviews:
        return ""
    rows = []
    for r in reviews:
        crit = "".join(f"<li><b>{esc(c['rule'])}</b>：{esc(c['issue'])}"
                       f"（{'计入置信度 ' + str(c['impact']) if c['impact'] not in (0, -99) else ('驳回' if c['impact'] == -99 else '仅提示')}）</li>"
                       for c in r["criticisms"])
        ch = "".join(f"<li>{esc(x)}</li>" for x in r.get("challenges", []))
        rows.append(
            f"<tr><td class='num'>{esc(r['id'])}</td><td>{esc(r['label'])}</td>"
            f"<td class='num'>{r['original_confidence']} → <b>{r['final_confidence']}</b></td>"
            f"<td>{esc(r['original_grade'])} → <b>{esc(r['final_grade'])}</b></td>"
            f"<td><ul class='tight'>{crit or '<li>无异议，维持原判</li>'}</ul>"
            + (f"<div class='small'>质询：</div><ul class='tight'>{ch}</ul>" if ch else "")
            + "</td></tr>"
        )
    s = cr.get("summary") or {}
    return (
        '<h2>' + no + '、风控质询与修正</h2>'
        f'<p class="small">风控官共复核 {s.get("n", 0)} 条机会：推荐 {s.get("推荐", 0)} 条、观察 {s.get("观察", 0)} 条、回避 {s.get("回避", 0)} 条、'
        f'驳回 {s.get("驳回", 0)} 条；评级或置信度被调整 {s.get("downgraded", 0)} 条，平均置信度变化 {s.get("avg_drop", 0):+.1f} 分。</p>'
        '<table class="tbl"><thead><tr><th>编号</th><th>标的</th><th>置信度</th><th>评级</th><th>质询要点与裁决依据</th></tr></thead><tbody>'
        + "".join(rows) + "</tbody></table>"
    )


def sec_hdpe(bb: dict, no: str = "六") -> str:
    hd = bb.get("hdpe") or {}
    if not hd.get("rows"):
        return ""
    rows = []
    for r in hd["rows"]:
        rows.append(
            f"<tr><td><b>{r['rank']}</b></td><td><b>{esc(r['grade'])}</b></td><td class='num'>{_num(r['spot'])}</td>"
            f"<td class='num'>{_num(hd['futures']['close'])}</td><td class='num'>{r['basis']:+.0f}</td>"
            f"<td class='num'>{r['basis_rate_pct']:+.2f}%</td><td class='num'>{r['chg_5d']:+.0f}</td>"
            f"<td class='num'>{r['spot_chg_5d_pct']:+.2f}%</td><td class='num'>{r['pct_rank_60d']:.0f}%</td>"
            f"<td class='num'><b>{r['strength']:.1f}</b></td><td>{_badge(r['tag'])} <span class='small'>{esc(r['flag'])}</span></td></tr>"
        )
    c1, c2 = bb.get("chart_hdpe_basis") or "", bb.get("chart_hdpe_bar") or ""
    st = hd["structure"]
    return (
        '<h2>' + no + '、HDPE 细分类基差扫描</h2>'
        + (f'<div class="chart">{c1}</div><p class="caption">图 3　HDPE 五个细分类基差走势（现货 − L 主力，元/吨）</p>' if c1 else "")
        + (f'<div class="chart">{c2}</div><p class="caption">图 4　HDPE 细分类综合强度排序（0—100，40% 基差 5 日变化 + 30% 基差分位 + 30% 现货 5 日涨幅）</p>' if c2 else "")
        + '<table class="tbl"><thead><tr><th>排名</th><th>细分类</th><th>现货</th><th>L 主力</th><th>基差</th><th>基差率</th>'
          '<th>基差5日变化</th><th>现货5日涨幅</th><th>60日分位</th><th>强度分</th><th>标签</th></tr></thead><tbody>'
        + "".join(rows) + "</tbody></table>"
        + f'<p class="caption">结构性价差：膜料 − 注塑 现货价差 {st["膜料_注塑价差"]:+.0f} 元/吨，处于 60 日 {st["pct_rank_60d"]:.0f}% 分位'
          f'（区间 {st["min_60d"]:.0f}—{st["max_60d"]:.0f}）；L 5-9 月差 {hd["calendar_L"]["spread"]:+.0f}（{esc(hd["calendar_L"]["structure"])}）。</p>'
    )


def sec_recap(bb: dict, no: str = "七") -> str:
    rc = bb.get("recap") or {}
    if not rc.get("results"):
        return ""
    rows = []
    for r in rc["results"]:
        vcls = "bull" if r["verdict"] in ("止盈", "兑现中") else ("bear" if r["verdict"] in ("止损", "浮亏") else "neut")
        rows.append(
            f"<tr><td class='num'>{esc(r['id'])}</td><td>{esc(r['label'])}</td><td class='num'>{_num(r['entry'])}</td>"
            f"<td class='num'>{_num(r['stop'])}</td><td class='num'>{_num(r['target'])}</td><td class='num'>{_num(r['exit'])}</td>"
            f"<td class='num' style='color:{'#c0392b' if r['pnl_pct'] > 0 else '#1e8449'}'>{r['pnl_pct']:+.2f}%</td>"
            f"<td class='num'>{r['mfe_pct']:+.2f}% / {r['mae_pct']:+.2f}%</td>"
            f"<td><span class='badge {vcls}'>{esc(r['verdict'])}</span></td></tr>"
        )
    att = "".join(f"<li><b>{esc(a['label'])}</b>（{esc(a['verdict'])}，{a['pnl_pct']:+.2f}%）：{esc(a['note'])}</li>"
                  for a in rc.get("attribution", []))
    s = rc["summary"]
    return (
        f'<h2>{no}、上周策略复盘（{esc(rc["week_end"])} → {esc(rc["after_date"])}）</h2>'
        f'<p class="small">共 {s["n"]} 条策略：实际触发 {s.get("triggered", s["n"])} 条，其中兑现 {s["win"]} 条、亏损/浮亏 {s["loss"]} 条、'
        f'持平 {s["flat"]} 条；触发策略胜率 {s["win_rate"]:.0f}%，平均盈亏 {s["avg_pnl_pct"]:+.2f}%。</p>'
        '<table class="tbl"><thead><tr><th>编号</th><th>策略</th><th>入场</th><th>止损</th><th>目标</th><th>期末/出场</th>'
        '<th>盈亏</th><th>最大有利/不利</th><th>结论</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table>"
        + (f"<h3>归因与经验</h3><ul class='tight'>{att}</ul>" if att else "")
    )


def sec_risk(bb: dict, no: str = "八") -> str:
    risks = bb.get("risk_notes") or []
    base = [
        "成本端：原油价格大幅波动（地缘扰动、OPEC+ 政策变化）会同时改变能化板块成本中枢与盘面情绪。",
        "政策端：出口配额/法检政策、地产政策、环保限产政策存在超预期或落空风险。",
        "装置端：新增装置投产节奏、意外检修与限气停车会改变区域供需平衡。",
        "模型与数据风险：本报告使用的行情、库存、开工与机构研报均为课程演示用合成数据，不代表真实市场。",
    ]
    items = "".join(f"<li>{esc(r)}</li>" for r in list(dict.fromkeys(risks + base)))
    return f'<h2>{no}、风险提示</h2><div class="risk"><ul class="tight">{items}</ul></div>'


def sec_appendix(bb: dict) -> str:
    info = bb.get("run_info") or {}
    agents = info.get("agents") or []
    if not agents:
        return ""
    rows = "".join(
        f"<tr><td>{esc(a.get('name', ''))}</td><td>{esc(a.get('status', ''))}</td><td class='num'>{a.get('steps', 0)}</td>"
        f"<td class='num'>{a.get('tools', 0)}</td><td class='num'>{a.get('elapsed_ms', 0)}</td><td>{esc(a.get('note', ''))}</td></tr>"
        for a in agents
    )
    return (
        '<h2>附录：智能体协作轨迹</h2>'
        '<table class="tbl"><thead><tr><th>智能体</th><th>状态</th><th>ReAct 步数</th><th>工具调用</th><th>耗时(ms)</th><th>产出摘要</th></tr></thead><tbody>'
        + rows + "</tbody></table>"
        + f'<p class="caption">推理模式：{esc(info.get("mode", ""))}　｜　模型：{esc(info.get("model", ""))}　｜　'
          f'总步数：{info.get("steps", 0)}　｜　工具调用：{info.get("tool_calls", 0)} 次　｜　总耗时：{info.get("elapsed_ms", 0)} ms</p>'
    )


# --------------------------------------------------------------------------
# 组装
# --------------------------------------------------------------------------
def build_report(kind: str, bb: dict, meta: dict) -> str:
    title = meta.get("title") or "能化板块机构观点对比与交易机会"
    period = meta.get("period") or ""
    pts = summary_points(bb)
    if kind == "hdpe":
        secs = [sec_hdpe(bb, "一"), sec_opportunities(bb, "二"), sec_critique(bb, "三"),
                sec_recap(bb, "四"), sec_risk(bb, "五")]
    elif kind == "recap":
        secs = [sec_recap(bb, "一"), sec_risk(bb, "二")]
    else:
        secs = [sec_market(bb, "一"), sec_matrix(bb, "二"), sec_contradictions(bb, "三"),
                sec_opportunities(bb, "四"), sec_critique(bb, "五"), sec_hdpe(bb, "六"),
                sec_recap(bb, "七"), sec_risk(bb, "八")]
    body = "".join([
        '<div class="summary"><h2>核心结论</h2><ol>' + "".join(f"<li>{p}</li>" for p in pts) + "</ol></div>",
        *[x for x in secs if x], sec_appendix(bb),
    ])
    kpis = ""
    cmp_ = bb.get("comparison") or {}
    cr = (bb.get("critique") or {}).get("summary") or {}
    if cmp_:
        kpis = (
            '<div class="kpis">'
            f'<div class="kpi"><div class="k">覆盖机构 / 观点</div><div class="v">{cmp_.get("n_institutions", 0)} / {cmp_.get("n_views", 0)}</div><div class="s">去重后的机构与品种观点条数</div></div>'
            f'<div class="kpi"><div class="k">分歧品种</div><div class="v">{len(cmp_.get("divergent", []))}</div><div class="s">{esc("、".join(cmp_.get("divergent", [])) or "无")}</div></div>'
            f'<div class="kpi"><div class="k">候选机会 → 推荐</div><div class="v">{(bb.get("opportunities") or {}).get("summary", {}).get("n", 0)} → {cr.get("推荐", 0)}</div><div class="s">经风控质询后的最终评级</div></div>'
            f'<div class="kpi"><div class="k">矛盾点 / 质询调整</div><div class="v">{len(bb.get("contradictions") or [])} / {cr.get("downgraded", 0)}</div><div class="s">被降级或驳回的机会数</div></div>'
            '</div>'
        )
    head = (
        '<div class="masthead">'
        '<div class="brand">期研智团 · FuturesDesk ｜ 数字投研团队自动生成</div>'
        f'<h1>{esc(title)}</h1>'
        f'<div class="sub">{esc(period)}</div>'
        '<div class="meta-row">'
        f'<span>报告编号 FD-{esc(meta.get("report_date", ""))}</span>'
        f'<span>生成时间 {esc(meta.get("generated_at", ""))}</span>'
        f'<span>推理模式 {esc(meta.get("mode", ""))}</span>'
        f'<span>团队 规划 · 抽取 · 数据 · 策略 · 风控 · 撰写</span>'
        '</div></div>'
    )
    foot = (
        '<div class="foot">本报告由「期研智团」多智能体团队自动生成：规划智能体负责任务分解，抽取智能体读取机构周报，'
        '数据智能体计算基差/月差/库存，策略智能体生成机会，风控智能体提出反方质询，撰写智能体完成成文。<br>'
        '数据说明：行情、库存、开工与机构研报均为课程结课实验用合成数据，仅用于演示智能体能力，不构成任何投资建议。</div>'
    )
    return (f'<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(title)}</title><style>{CSS}</style></head><body><div class="page">{head}'
            f'<div class="wrap">{kpis}{body}</div>{foot}</div></body></html>')


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")
