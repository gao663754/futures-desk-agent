# -*- coding: utf-8 -*-
"""SVG 图表（纯字符串拼装，不依赖 matplotlib，浏览器/报告直接内联渲染）。"""
from __future__ import annotations

import math
from datetime import datetime
from html import escape

FONT = "'Microsoft YaHei','PingFang SC','Hiragino Sans GB',system-ui,sans-serif"
PALETTE = ["#1f4e79", "#c0392b", "#1e8449", "#b7791f", "#6b46c1", "#0e7490", "#9a3412"]
C_BULL = "#c0392b"   # A 股/国内习惯：红涨
C_BEAR = "#1e8449"   # 绿跌
C_NEUT = "#9ca3af"
C_GRID = "#e5e7eb"
C_TEXT = "#1f2937"
C_MUTED = "#6b7280"


def _nice_step(span: float, n: int = 5) -> float:
    raw = span / max(1, n)
    mag = 10 ** math.floor(math.log10(max(raw, 1e-9)))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def _ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    step = _nice_step(hi - lo, n)
    start = math.ceil(lo / step) * step
    out, v = [], start
    while v <= hi + 1e-9:
        out.append(round(v, 6))
        v += step
    return out


def _fmt(v: float) -> str:
    if abs(v) >= 1000:
        return f"{v:,.0f}"
    if abs(v) >= 100:
        return f"{v:.0f}"
    return f"{v:.1f}".rstrip("0").rstrip(".")


def line_chart(series: list[tuple[str, list[float]]], dates: list[str], title: str = "",
               y_unit: str = "", height: int = 300, width: int = 720, end_labels: bool = True) -> str:
    """多序列折线图。series = [(名称, 与 dates 等长的数值列表)]。"""
    W, H = width, height
    ml, mr, mt, mb = 56, 70, 40, 48
    pw, ph = W - ml - mr, H - mt - mb
    vals = [v for _, vs in series for v in vs if v is not None]
    if not vals:
        return f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg"></svg>'
    ymin, ymax = min(vals), max(vals)
    pad = (ymax - ymin) * 0.12 or 1.0
    ymin, ymax = ymin - pad, ymax + pad
    n = max(1, len(dates))

    def X(i: int) -> float:
        return ml + pw * i / max(1, n - 1)

    def Y(v: float) -> float:
        return mt + ph * (1 - (v - ymin) / (ymax - ymin))

    parts = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" '
             f'style="width:100%;height:auto;font-family:{FONT}">',
             f'<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>']
    if title:
        parts.append(f'<text x="{ml}" y="22" font-size="13" font-weight="600" fill="{C_TEXT}">{escape(title)}</text>')
    # 网格与 y 轴刻度
    for t in _ticks(ymin, ymax, 5):
        if t < ymin or t > ymax:
            continue
        yy = Y(t)
        parts.append(f'<line x1="{ml}" y1="{yy:.1f}" x2="{ml + pw}" y2="{yy:.1f}" stroke="{C_GRID}" stroke-width="1"/>')
        parts.append(f'<text x="{ml - 8}" y="{yy + 4:.1f}" font-size="10.5" text-anchor="end" fill="{C_MUTED}">{_fmt(t)}</text>')
    if ymin < 0 < ymax:
        parts.append(f'<line x1="{ml}" y1="{Y(0):.1f}" x2="{ml + pw}" y2="{Y(0):.1f}" stroke="#9ca3af" stroke-width="1" stroke-dasharray="4 3"/>')
    # x 轴标签
    step = max(1, n // 6)
    for i in range(0, n, step):
        lab = dates[i][5:10] if len(dates[i]) >= 10 else dates[i]
        parts.append(f'<text x="{X(i):.1f}" y="{H - 30}" font-size="10.5" text-anchor="middle" fill="{C_MUTED}">{lab}</text>')
    if (n - 1) % step != 0:
        parts.append(f'<text x="{X(n - 1):.1f}" y="{H - 30}" font-size="10.5" text-anchor="middle" fill="{C_MUTED}">{dates[-1][5:10]}</text>')
    # 折线
    ends = []
    for k, (name, vs) in enumerate(series):
        color = PALETTE[k % len(PALETTE)]
        pts = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(vs) if v is not None)
        parts.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>')
        if vs and vs[-1] is not None:
            parts.append(f'<circle cx="{X(len(vs) - 1):.1f}" cy="{Y(vs[-1]):.1f}" r="3" fill="{color}"/>')
            ends.append([Y(vs[-1]), name, vs[-1], color])
    # 末端标签避让
    if end_labels:
        ends.sort(key=lambda e: e[0])
        for i in range(1, len(ends)):
            if ends[i][0] - ends[i - 1][0] < 13:
                ends[i][0] = ends[i - 1][0] + 13
        for ey, name, v, color in ends:
            parts.append(f'<text x="{ml + pw + 8}" y="{ey + 4:.1f}" font-size="10.5" fill="{color}" font-weight="600">'
                         f'{escape(name)} {_fmt(v)}</text>')
    # 图例
    lx = ml
    for k, (name, _) in enumerate(series):
        color = PALETTE[k % len(PALETTE)]
        parts.append(f'<rect x="{lx}" y="{H - 14}" width="10" height="4" rx="2" fill="{color}"/>'
                     f'<text x="{lx + 14}" y="{H - 8}" font-size="10.5" fill="{C_MUTED}">{escape(name)}</text>')
        lx += 22 + 11 * len(name)
    if y_unit:
        parts.append(f'<text x="{ml}" y="{H - 14}" font-size="0" fill="none">{escape(y_unit)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def heatmap(rows: list[str], cols: list[str], cells: list[list[dict]], title: str = "",
            width: int = 720) -> str:
    """机构 × 品种 观点热力图。cells[i][j] = {"text": "偏多", "score": 0.6}。"""
    ml, mr, mt, mb = 96, 16, 58, 30
    cw = (width - ml - mr) / max(1, len(cols))
    ch = 34
    H = mt + ch * len(rows) + mb
    parts = [f'<svg viewBox="0 0 {width} {H}" xmlns="http://www.w3.org/2000/svg" '
             f'style="width:100%;height:auto;font-family:{FONT}">',
             f'<rect x="0" y="0" width="{width}" height="{H}" fill="#ffffff"/>']
    if title:
        parts.append(f'<text x="12" y="20" font-size="13" font-weight="600" fill="{C_TEXT}">{escape(title)}</text>')
    for j, c in enumerate(cols):
        parts.append(f'<text x="{ml + cw * j + cw / 2:.1f}" y="{mt - 10}" font-size="11" text-anchor="middle" fill="{C_TEXT}" font-weight="600">{escape(c)}</text>')
    for i, r in enumerate(rows):
        y = mt + i * ch
        parts.append(f'<text x="{ml - 8}" y="{y + ch / 2 + 4:.1f}" font-size="10.5" text-anchor="end" fill="{C_TEXT}">{escape(r)}</text>')
        for j in range(len(cols)):
            cell = cells[i][j] if i < len(cells) and j < len(cells[i]) else None
            x = ml + j * cw
            if not cell:
                parts.append(f'<rect x="{x + 1}" y="{y + 1}" width="{cw - 2}" height="{ch - 2}" rx="4" fill="#f9fafb" stroke="#eef0f3"/>')
                parts.append(f'<text x="{x + cw / 2:.1f}" y="{y + ch / 2 + 4:.1f}" font-size="10" text-anchor="middle" fill="#c0c4cc">—</text>')
                continue
            s = float(cell.get("score", 0))
            if s > 0:
                alpha = min(0.95, 0.18 + 0.72 * abs(s))
                fill = f"rgba(192,57,43,{alpha:.2f})"
                tc = "#ffffff" if alpha > 0.55 else "#7f1d1d"
            elif s < 0:
                alpha = min(0.95, 0.18 + 0.72 * abs(s))
                fill = f"rgba(30,132,73,{alpha:.2f})"
                tc = "#ffffff" if alpha > 0.55 else "#14532d"
            else:
                fill, tc = "#eef2f7", "#4b5563"
            parts.append(f'<rect x="{x + 1}" y="{y + 1}" width="{cw - 2}" height="{ch - 2}" rx="4" fill="{fill}"/>')
            parts.append(f'<text x="{x + cw / 2:.1f}" y="{y + ch / 2 + 4:.1f}" font-size="11" text-anchor="middle" fill="{tc}" font-weight="600">{escape(cell.get("text", ""))}</text>')
    # 图例
    ly = H - 12
    parts.append(f'<rect x="{ml}" y="{ly - 8}" width="10" height="10" rx="2" fill="rgba(192,57,43,0.75)"/>'
                 f'<text x="{ml + 14}" y="{ly + 1}" font-size="10" fill="{C_MUTED}">偏多/看多</text>')
    parts.append(f'<rect x="{ml + 88}" y="{ly - 8}" width="10" height="10" rx="2" fill="#eef2f7"/>'
                 f'<text x="{ml + 102}" y="{ly + 1}" font-size="10" fill="{C_MUTED}">中性</text>')
    parts.append(f'<rect x="{ml + 146}" y="{ly - 8}" width="10" height="10" rx="2" fill="rgba(30,132,73,0.75)"/>'
                 f'<text x="{ml + 160}" y="{ly + 1}" font-size="10" fill="{C_MUTED}">偏空/看空</text>')
    parts.append("</svg>")
    return "".join(parts)


def bars_h(items: list[tuple[str, float, str]], title: str = "", unit: str = "分", width: int = 720) -> str:
    """横向条形图。items = [(标签, 数值, 尾注)]，数值 0~100。"""
    ml, mr, mt, mb = 70, 70, 40, 22
    bh, gap = 26, 10
    H = mt + len(items) * (bh + gap) + mb
    parts = [f'<svg viewBox="0 0 {width} {H}" xmlns="http://www.w3.org/2000/svg" '
             f'style="width:100%;height:auto;font-family:{FONT}">',
             f'<rect x="0" y="0" width="{width}" height="{H}" fill="#ffffff"/>']
    if title:
        parts.append(f'<text x="12" y="20" font-size="13" font-weight="600" fill="{C_TEXT}">{escape(title)}</text>')
    for k in range(0, 101, 25):
        x = ml + (width - ml - mr) * k / 100
        parts.append(f'<line x1="{x:.1f}" y1="{mt - 6}" x2="{x:.1f}" y2="{H - mb + 4}" stroke="{C_GRID}" stroke-width="1"/>')
        parts.append(f'<text x="{x:.1f}" y="{H - 6}" font-size="10" text-anchor="middle" fill="{C_MUTED}">{k}</text>')
    for i, (label, val, note) in enumerate(items):
        y = mt + i * (bh + gap)
        w = (width - ml - mr) * max(0.0, min(100.0, val)) / 100
        color = C_BULL if val >= 62 else (C_BEAR if val <= 38 else C_NEUT)
        parts.append(f'<text x="{ml - 8}" y="{y + bh / 2 + 4:.1f}" font-size="11" text-anchor="end" fill="{C_TEXT}">{escape(label)}</text>')
        parts.append(f'<rect x="{ml}" y="{y}" width="{width - ml - mr}" height="{bh}" rx="5" fill="#f3f4f6"/>')
        parts.append(f'<rect x="{ml}" y="{y}" width="{w:.1f}" height="{bh}" rx="5" fill="{color}" opacity="0.88"/>')
        parts.append(f'<text x="{ml + w + 6:.1f}" y="{y + bh / 2 + 4:.1f}" font-size="11" fill="{C_TEXT}" font-weight="600">{val:.1f}{unit}</text>')
        parts.append(f'<text x="{width - mr + 40}" y="{y + bh / 2 + 4:.1f}" font-size="10.5" text-anchor="end" fill="{C_MUTED}">{escape(note)}</text>')
    parts.append("</svg>")
    return "".join(parts)
