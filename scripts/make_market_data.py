# -*- coding: utf-8 -*-
"""
生成模拟市场数据（合成数据，仅用于课程演示，不代表真实行情）。

输出：
  data/market/futures_daily.csv  期货主力/次主力日线（9 个能化品种）
  data/market/spot_daily.csv     现货价（用于计算基差）
  data/market/hdpe_daily.csv     HDPE 五个细分类（中空/膜料/注塑/拉丝/管材）现货价
  data/market/inventory.csv      周度库存
  data/market/operating.csv      周度开工率 / 日产量
  data/market/meta.json          数据窗口元信息
"""
from __future__ import annotations

import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "market"
OUT.mkdir(parents=True, exist_ok=True)

START = date(2026, 6, 29)
END = date(2026, 12, 18)


def trading_days(start: date, end: date) -> list[date]:
    out, d = [], start
    while d <= end:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


DAYS = trading_days(START, END)
N = len(DAYS)


def h(s: str) -> int:
    """确定性字符串哈希（避免内置 hash 受 PYTHONHASHSEED 影响）。"""
    return sum((i + 1) * ord(c) for i, c in enumerate(s)) % 9973
    return sum((i + 1) * ord(c) for i, c in enumerate(s)) % 9973


def interp(anchors: list[tuple[float, float]], t: float) -> float:
    for (t0, v0), (t1, v1) in zip(anchors, anchors[1:]):
        if t0 <= t <= t1:
            w = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            return v0 + (v1 - v0) * w
    return anchors[-1][1]


def spread_path(anchors, sigma: float = 2.2, seed: int = 0) -> list[float]:
    """月差路径：锚点 + 加法 AR(1) 噪声（月差波动是绝对点数，不用百分比噪声）。"""
    rng, out, prev_dev = random.Random(seed), [], 0.0
    for i in range(N):
        base = interp(anchors, i / (N - 1))
        dev = 0.55 * prev_dev + rng.gauss(0, sigma)
        out.append(base + dev)
        prev_dev = dev
    out[0], out[-1] = anchors[0][1], anchors[-1][1]
    return [round(x) for x in out]


def gen_path(anchors, noise=0.004, seed=0, nd: int = 1) -> list[float]:
    """锚点分段线性插值 + 自相关噪声；首尾强制等于锚点。"""
    rng = random.Random(seed)
    out, prev = [], None
    for i in range(N):
        base = interp(anchors, i / (N - 1))
        v = base * (1 + rng.gauss(0, noise))
        if prev is not None:
            v = prev + (v - prev) * 0.55
        out.append(v)
        prev = v
    out[0], out[-1] = anchors[0][1], anchors[-1][1]
    return [round(x, nd) if nd else x for x in out]


# ----------------------------------------------------------------------------
# 1. 期货：主力合约与次主力合约
# ----------------------------------------------------------------------------
FUTURES = {
    # symbol: (名称, 主力合约, 次主力, 收盘锚点, 次主力-主力价差锚点, 成交量基数(手), 持仓基数(手))
    "SC": ("原油", "SC2702", "SC2704",
           [(0, 505), (.30, 528), (.48, 514), (.68, 537), (.88, 546), (1, 552)],
           [(0, 3), (.3, 11), (.5, 4), (.75, 12), (1, 9)], 118000, 46000),
    "L":  ("聚乙烯LLDPE", "L2705", "L2709",
           [(0, 8180), (.22, 8324), (.42, 8146), (.60, 8226), (.80, 8062), (.93, 7996), (1, 7952)],
           [(0, 30), (.25, 58), (.5, 32), (.75, 60), (1, 47)], 262000, 388000),
    "PP": ("聚丙烯", "PP2705", "PP2709",
           [(0, 7624), (.20, 7566), (.42, 7472), (.62, 7406), (.80, 7302), (.93, 7258), (1, 7226)],
           [(0, 44), (.3, 72), (.5, 46), (.75, 74), (1, 64)], 288000, 415000),
    "V":  ("聚氯乙烯PVC", "V2705", "V2709",
           [(0, 5322), (.30, 5178), (.50, 5264), (.68, 5152), (.84, 5232), (.95, 5198), (1, 5186)],
           [(0, 22), (.35, 46), (.55, 24), (.8, 44), (1, 36)], 196000, 302000),
    "MA": ("甲醇", "MA2705", "MA2709",
           [(0, 2282), (.20, 2352), (.36, 2292), (.50, 2346), (.64, 2304), (.80, 2390), (.90, 2426), (.955, 2408), (1, 2472)],
           [(0, -6), (.25, -22), (.42, -8), (.6, -26), (.8, -12), (1, -24)], 245000, 356000),
    "EB": ("苯乙烯", "EB2705", "EB2709",
           [(0, 7052), (.25, 7226), (.46, 7086), (.62, 7204), (.76, 7130), (.90, 7268), (.955, 7280), (1, 7382)],
           [(0, -4), (.3, -24), (.5, -6), (.72, -22), (.9, -10), (1, -22)], 164000, 218000),
    "TA": ("PTA", "TA2705", "TA2709",
           [(0, 4782), (.30, 4904), (.50, 4822), (.70, 4886), (.88, 4922), (1, 4948)],
           [(0, 6), (.3, 24), (.5, 8), (.75, 22), (1, 16)], 302000, 512000),
    "EG": ("乙二醇", "EG2705", "EG2709",
           [(0, 4248), (.30, 4118), (.50, 4222), (.70, 4152), (.86, 4232), (1, 4262)],
           [(0, 8), (.3, 28), (.5, 10), (.8, 28), (1, 24)], 128000, 174000),
    "UR": ("尿素", "UR2705", "UR2709",
           [(0, 1722), (.30, 1812), (.50, 1752), (.70, 1818), (.90, 1806), (.955, 1820), (1, 1868)],
           [(0, 12), (.3, 32), (.5, 12), (.8, 32), (1, 30)], 142000, 196000),
}

# ----------------------------------------------------------------------------
# 2. 现货：用于基差（基差 = 现货 - 主力期货）
# ----------------------------------------------------------------------------
SPOT = {
    # symbol: (现货锚点, 噪声, 是否含税/口径说明)
    "L":  ([(0, 8300), (.22, 8420), (.42, 8280), (.60, 8330), (.80, 8148), (.93, 8064), (1, 8020)], "华北石化7042出厂价"),
    "PP": ([(0, 7706), (.20, 7650), (.42, 7554), (.62, 7466), (.80, 7378), (.93, 7310), (1, 7280)], "华东拉丝主流价"),
    "V":  ([(0, 5240), (.30, 5090), (.50, 5180), (.68, 5052), (.84, 5142), (.95, 5076), (1, 5050)], "华东电石法5型料"),
    "MA": ([(0, 2242), (.20, 2332), (.36, 2286), (.50, 2362), (.64, 2328), (.80, 2448), (.90, 2460), (.955, 2468), (1, 2530)], "太仓现货出罐价"),
    "EB": ([(0, 6990), (.25, 7186), (.46, 7046), (.62, 7214), (.76, 7150), (.90, 7300), (.955, 7320), (1, 7450)], "华东现货主流价"),
    "TA": ([(0, 4716), (.30, 4830), (.50, 4756), (.70, 4820), (.88, 4858), (1, 4880)], "华东现货成交价"),
    "EG": ([(0, 4312), (.30, 4152), (.50, 4258), (.70, 4190), (.86, 4286), (1, 4320)], "华东现货主流价"),
    "UR": ([(0, 1706), (.30, 1798), (.50, 1738), (.70, 1800), (.90, 1800), (.955, 1812), (1, 1840)], "山东小颗粒出厂价"),
    "SC": ([(0, 511), (.30, 532), (.48, 520), (.68, 542), (.88, 549), (1, 555)], "阿曼原油折算价"),
}

# ----------------------------------------------------------------------------
# 3. HDPE 细分类现货（基差对标 L 主力合约）
# ----------------------------------------------------------------------------
HDPE_GRADES = {
    # grade: (现货锚点, 说明)
    "膜料": ([(0, 8326), (.22, 8478), (.42, 8332), (.60, 8382), (.80, 8238), (.93, 8186), (1, 8212)], "HDPE 薄膜级（农膜/包装膜）"),
    "中空": ([(0, 8262), (.22, 8390), (.42, 8270), (.60, 8312), (.80, 8166), (.93, 8106), (1, 8000)], "HDPE 中空级（吹塑桶/瓶）"),
    "注塑": ([(0, 8196), (.22, 8302), (.42, 8186), (.60, 8216), (.80, 8062), (.93, 7976), (1, 7858)], "HDPE 注塑级（周转箱/托盘）"),
    "拉丝": ([(0, 8106), (.22, 8232), (.42, 8120), (.60, 8140), (.80, 7980), (.93, 7900), (1, 7786)], "HDPE 拉丝级（单丝/渔网）"),
    "管材": ([(0, 8046), (.22, 8178), (.42, 8068), (.60, 8082), (.80, 7910), (.93, 7834), (1, 7724)], "HDPE 管材料（燃气管/给排水）"),
}

# ----------------------------------------------------------------------------
# 4. 周度库存 / 开工
# ----------------------------------------------------------------------------
WEEK_DAYS = [d for i, d in enumerate(DAYS) if d.weekday() == 4]  # 每周五

INVENTORY = {
    # key: (中文名, 单位, 起值, 终值, 备注)
    "MA_port":   ("甲醇港口库存", "万吨", 82.4, 63.8, "华东+华南港口合计"),
    "PE_PP_two": ("聚烯烃两油库存", "万吨", 61.5, 71.2, "两油石化库存"),
    "PVC_social": ("PVC社会库存", "万吨", 52.6, 48.9, "华东+华南样本仓库"),
    "EB_port":   ("苯乙烯华东港口库存", "万吨", 12.6, 7.2, "华东主港"),
    "EG_port":   ("乙二醇港口库存", "万吨", 72.5, 57.6, "华东主港"),
    "PTA_social": ("PTA社会库存", "万吨", 322.0, 304.0, "社会库存估算"),
    "UR_factory": ("尿素企业库存", "万吨", 98.5, 85.4, "隆众样本企业"),
}

OPERATING = {
    "MA_rate":   ("甲醇开工率", "%", 79.2, 73.6, "煤制+天然气制"),
    "PE_PP_rate": ("聚烯烃开工率", "%", 82.1, 83.4, "PE+PP 加权"),
    "PVC_rate":  ("PVC开工率", "%", 76.4, 78.2, "电石法+乙烯法"),
    "EB_rate":   ("苯乙烯开工率", "%", 70.8, 67.6, "全国样本"),
    "PTA_rate":  ("PTA开工率", "%", 80.2, 82.4, "全国样本"),
    "UR_daily":  ("尿素日产量", "万吨", 18.5, 19.3, "全国日产量"),
}

META = {
    "generated_for": "课程结课实验演示（合成数据）",
    "data_end": DAYS[-1].isoformat(),
    "week_start": DAYS[-5].isoformat(),
    "prev_week_end": DAYS[-6].isoformat(),
    "bars": len(DAYS),
}


def write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def main() -> None:
    # --- 期货 ---
    rows = []
    for sym, (name, m_contract, n_contract, anchors, sp_anchors, vol_base, oi_base) in FUTURES.items():
        close = gen_path(anchors, noise=0.0045, seed=h(sym) % 9973, nd=0)
        spx = spread_path(sp_anchors, sigma=2.2, seed=(h(sym) + 7) % 9973)
        rng = random.Random((h(sym) + 11) % 9973)
        for i, d in enumerate(DAYS):
            c = round(close[i] / 1 * 1) / 1
            c = round(c)
            nxt = c + round(spx[i])
            vol = int(vol_base * (0.72 + 0.55 * rng.random()))
            oi = int(oi_base * (0.86 + 0.28 * (i / N) + 0.06 * rng.random()))
            rows.append([d.isoformat(), sym, name, m_contract, c, nxt, vol, oi])
    write_csv(OUT / "futures_daily.csv",
              ["date", "symbol", "name", "main_contract", "main_close", "next_close", "volume", "open_interest"],
              rows)

    # --- 现货 ---
    rows = []
    for sym, (anchors, note) in SPOT.items():
        px = gen_path(anchors, noise=0.0022, seed=(h(sym) + 3) % 9973, nd=0)
        for i, d in enumerate(DAYS):
            rows.append([d.isoformat(), sym, round(px[i]), note])
    write_csv(OUT / "spot_daily.csv", ["date", "symbol", "spot_price", "spot_note"], rows)

    # --- HDPE 细分类 ---
    rows = []
    for grade, (anchors, note) in HDPE_GRADES.items():
        px = gen_path(anchors, noise=0.0016, seed=(h(grade) + 5) % 9973, nd=0)
        for i, d in enumerate(DAYS):
            rows.append([d.isoformat(), grade, round(px[i]), note])
    write_csv(OUT / "hdpe_daily.csv", ["date", "grade", "spot_price", "note"], rows)

    # --- 库存 ---
    rows, k = [], 0
    for key, (name, unit, v0, v1, note) in INVENTORY.items():
        k += 1
        rng = random.Random(k * 17)
        m = len(WEEK_DAYS)
        prev = v0
        for j, d in enumerate(WEEK_DAYS):
            base = v0 + (v1 - v0) * (j / (m - 1))
            v = base + rng.gauss(0, abs(v1 - v0) * 0.035 + 0.15)
            v = prev + (v - prev) * 0.6
            rows.append([d.isoformat(), key, name, round(v, 1), unit, note])
            prev = v
        rows[-1][3] = v1
    write_csv(OUT / "inventory.csv", ["date", "key", "name", "value", "unit", "note"], rows)

    # --- 开工 ---
    rows, k = [], 0
    for key, (name, unit, v0, v1, note) in OPERATING.items():
        k += 1
        rng = random.Random(k * 23)
        m = len(WEEK_DAYS)
        prev = v0
        for j, d in enumerate(WEEK_DAYS):
            base = v0 + (v1 - v0) * (j / (m - 1))
            v = base + rng.gauss(0, abs(v1 - v0) * 0.05 + 0.15)
            v = prev + (v - prev) * 0.6
            rows.append([d.isoformat(), key, name, round(v, 1), unit, note])
            prev = v
        rows[-1][3] = v1
    write_csv(OUT / "operating.csv", ["date", "key", "name", "value", "unit", "note"], rows)

    (OUT / "meta.json").write_text(json.dumps(META, ensure_ascii=False, indent=2), encoding="utf-8")

    # --- 控制台摘要 ---
    print(f"交易日 {len(DAYS)} 天：{DAYS[0]} ~ {DAYS[-1]}")
    print(f"{'品种':<6}{'主力':>8}{'周前':>8}{'周涨跌%':>8}{'次主力':>8}{'月差':>7}")
    # 直接从 CSV 读取摘要，避免重复计算
    fut = {}
    with (OUT / "futures_daily.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            fut.setdefault(r["symbol"], []).append(r)
    for sym, rs in fut.items():
        last, prev = rs[-1], rs[-6]
        chg = (int(last["main_close"]) / int(prev["main_close"]) - 1) * 100
        print(f"{sym:<7}{int(last['main_close']):>9}{int(prev['main_close']):>9}{chg:>8.2f}%"
              f"{int(last['next_close']):>9}{int(last['next_close']) - int(last['main_close']):>8}")

    # 基差摘要
    spot = {}
    with (OUT / "spot_daily.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            spot.setdefault(r["symbol"], []).append(r)
    print("\n基差（现货-主力）：")
    for sym, rs in spot.items():
        fut_last = int(fut[sym][-1]["main_close"])
        b_now = int(rs[-1]["spot_price"]) - fut_last
        b_prev = int(rs[-6]["spot_price"]) - int(fut[sym][-6]["main_close"])
        print(f"{sym:<7} 现货 {int(rs[-1]['spot_price']):>6}  基差 {b_now:>6}  5日变化 {b_now - b_prev:>+5}")

    hd = {}
    with (OUT / "hdpe_daily.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            hd.setdefault(r["grade"], []).append(r)
    print("\nHDPE 细分类基差（对标 L 主力）：")
    for g, rs in hd.items():
        l_now, l_prev = int(fut["L"][-1]["main_close"]), int(fut["L"][-6]["main_close"])
        b_now = int(rs[-1]["spot_price"]) - l_now
        b_prev = int(rs[-6]["spot_price"]) - l_prev
        print(f"{g:<5} 现货 {int(rs[-1]['spot_price']):>6}  基差 {b_now:>6}  5日变化 {b_now - b_prev:>+5}")


if __name__ == "__main__":
    main()
