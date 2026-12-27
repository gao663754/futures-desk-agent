# -*- coding: utf-8 -*-
"""行情数据访问层：期货日线、现货、HDPE 细分类、周度库存与开工。"""
from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path

from .domain import CORE_PRODUCTS, PRODUCTS, match_product


class DataError(ValueError):
    pass


class MarketData:
    def __init__(self, market_dir: str | Path) -> None:
        self.dir = Path(market_dir)
        self.futures: dict[str, dict[str, dict]] = {}
        self.spot: dict[str, dict[str, int]] = {}
        self.hdpe: dict[str, dict[str, int]] = {}
        self.inv: dict[str, dict[str, float]] = {}
        self.op: dict[str, dict[str, float]] = {}
        self.inv_meta: dict[str, dict] = {}
        self.op_meta: dict[str, dict] = {}
        self.meta: dict = {}
        self._load()

    # ------------------------------------------------------------------ 加载
    def _load(self) -> None:
        fp = self.dir / "futures_daily.csv"
        if not fp.exists():
            raise DataError(f"缺少行情数据：{fp}，请先运行 python scripts/make_market_data.py")
        with fp.open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                self.futures.setdefault(r["symbol"], {})[r["date"]] = {
                    "date": r["date"], "name": r["name"], "main_contract": r["main_contract"],
                    "close": float(r["main_close"]), "next_close": float(r["next_close"]),
                    "volume": float(r["volume"]), "oi": float(r["open_interest"]),
                }
        with (self.dir / "spot_daily.csv").open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                self.spot.setdefault(r["symbol"], {})[r["date"]] = float(r["spot_price"])
        with (self.dir / "hdpe_daily.csv").open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                self.hdpe.setdefault(r["grade"], {})[r["date"]] = float(r["spot_price"])
        with (self.dir / "inventory.csv").open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                self.inv.setdefault(r["key"], {})[r["date"]] = float(r["value"])
                self.inv_meta[r["key"]] = {"name": r["name"], "unit": r["unit"], "note": r["note"]}
        with (self.dir / "operating.csv").open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                self.op.setdefault(r["key"], {})[r["date"]] = float(r["value"])
                self.op_meta[r["key"]] = {"name": r["name"], "unit": r["unit"], "note": r["note"]}
        mp = self.dir / "meta.json"
        if mp.exists():
            self.meta = json.loads(mp.read_text(encoding="utf-8"))
        self.dates: list[str] = sorted({d for s in self.futures.values() for d in s})
        self.last_date: str = self.dates[-1]

    # ------------------------------------------------------------------ 日期与基础序列
    def norm_symbol(self, s: str) -> str:
        s = str(s or "").strip()
        if s in self.futures:
            return s
        code = match_product(s)
        if code:
            return code
        raise DataError(f"未识别的品种：{s}（可用：{', '.join(self.futures)}）")

    def resolve_date(self, date: str | None) -> str:
        if not date:
            return self.last_date
        date = str(date)[:10]
        if date >= self.last_date:
            return self.last_date
        cands = [d for d in self.dates if d <= date]
        if not cands:
            raise DataError(f"日期 {date} 早于数据起点 {self.dates[0]}")
        return cands[-1]

    def close(self, sym: str, date: str | None = None) -> float:
        sym = self.norm_symbol(sym)
        d = self.resolve_date(date)
        return self.futures[sym][d]["close"]

    def row(self, sym: str, date: str | None = None) -> dict:
        sym = self.norm_symbol(sym)
        return self.futures[sym][self.resolve_date(date)]

    def window(self, sym: str, date: str | None = None, n: int = 20) -> list[tuple[str, float]]:
        """以 date 结尾的最近 n 个交易日 (date, close)。"""
        sym = self.norm_symbol(sym)
        d = self.resolve_date(date)
        ds = [x for x in self.dates if x <= d][-n:]
        return [(x, self.futures[sym][x]["close"]) for x in ds]

    def chg_pct(self, sym: str, date: str | None = None, n: int = 5) -> float:
        w = self.window(sym, date, n + 1)
        if len(w) < 2:
            return 0.0
        return round((w[-1][1] / w[0][1] - 1) * 100, 2)

    def atr(self, sym: str, date: str | None = None, n: int = 10) -> float:
        w = [c for _, c in self.window(sym, date, n + 1)]
        if len(w) < 2:
            return 0.0
        return sum(abs(w[i] - w[i - 1]) for i in range(1, len(w))) / (len(w) - 1)

    def ma(self, sym: str, date: str | None = None, n: int = 20) -> float:
        w = [c for _, c in self.window(sym, date, n)]
        return round(sum(w) / len(w), 1) if w else 0.0

    # ------------------------------------------------------------------ 统计工具
    @staticmethod
    def pct_rank(values: list[float], x: float) -> float:
        if not values:
            return 50.0
        return round(sum(1 for v in values if v <= x) / len(values) * 100, 1)

    @staticmethod
    def zscore(values: list[float], x: float) -> float:
        if len(values) < 2:
            return 0.0
        mu = statistics.mean(values)
        sd = statistics.pstdev(values) or 1e-9
        return round((x - mu) / sd, 2)

    # ------------------------------------------------------------------ 基差
    def basis_series(self, sym: str, date: str | None = None, n: int = 60) -> list[tuple[str, float]]:
        sym = self.norm_symbol(sym)
        if sym not in self.spot:
            raise DataError(f"{sym} 缺少现货数据，无法计算基差")
        d = self.resolve_date(date)
        ds = [x for x in self.dates if x <= d][-n:]
        return [(x, self.spot[sym][x] - self.futures[sym][x]["close"]) for x in ds]

    def grade_basis_series(self, grade: str, date: str | None = None, n: int = 60) -> list[tuple[str, float]]:
        d = self.resolve_date(date)
        ds = [x for x in self.dates if x <= d][-n:]
        return [(x, self.hdpe[grade][x] - self.futures["L"][x]["close"]) for x in ds]

    def basis_stats(self, sym: str, date: str | None = None) -> dict:
        sym = self.norm_symbol(sym)
        d = self.resolve_date(date)
        ser = self.basis_series(sym, d, 60)
        vals = [v for _, v in ser]
        cur = vals[-1]
        chg5 = round(cur - vals[-6], 1) if len(vals) >= 6 else 0.0
        chg20 = round(cur - vals[-21], 1) if len(vals) >= 21 else 0.0
        pct = self.pct_rank(vals, cur)
        fut = self.futures[sym][d]["close"]
        if (pct >= 70 and chg5 >= -5) or (pct >= 50 and chg5 > 10):
            signal = "偏强"
        elif (pct <= 30 and chg5 <= 5) or (pct <= 50 and chg5 < -10):
            signal = "偏弱"
        else:
            signal = "中性"
        return {
            "symbol": sym, "name": PRODUCTS[sym]["name"], "date": d,
            "futures_close": fut, "spot": self.spot[sym][d],
            "basis": round(cur, 1), "basis_rate_pct": round(cur / fut * 100, 2),
            "pct_rank_60d": pct, "chg_5d": chg5, "chg_20d": chg20,
            "min_60d": min(vals), "max_60d": max(vals), "signal": signal,
        }

    # ------------------------------------------------------------------ 月差 / 价差
    def calendar(self, sym: str, date: str | None = None) -> dict:
        sym = self.norm_symbol(sym)
        d = self.resolve_date(date)
        ds = [x for x in self.dates if x <= d]
        sp = [self.futures[sym][x]["next_close"] - self.futures[sym][x]["close"] for x in ds[-60:]]
        cur = sp[-1]
        chg5 = round(cur - sp[-6], 1) if len(sp) >= 6 else 0.0
        pct = self.pct_rank(sp, cur)
        atr = sum(abs(sp[i] - sp[i - 1]) for i in range(1, len(sp[-11:]))) / max(1, len(sp[-11:]) - 1)
        structure = "back（近强远弱）" if cur < -5 else ("contango（近弱远强）" if cur > 5 else "平水")
        strategy = "正套（多近月空远月）" if pct <= 25 else ("反套（空近月多远月）" if pct >= 75 else "观望")
        return {"symbol": sym, "name": PRODUCTS[sym]["name"], "date": d,
                "main_contract": self.futures[sym][d]["main_contract"],
                "spread": round(cur, 1), "chg_5d": chg5, "pct_rank_60d": pct, "atr_10d": round(max(atr, 1.0), 1),
                "structure": structure, "suggest": strategy,
                "min_60d": min(sp), "max_60d": max(sp)}

    def pair_spread(self, a: str, b: str, date: str | None = None) -> dict:
        a, b = self.norm_symbol(a), self.norm_symbol(b)
        d = self.resolve_date(date)
        ds = [x for x in self.dates if x <= d]
        sp = [self.futures[a][x]["close"] - self.futures[b][x]["close"] for x in ds[-60:]]
        cur = sp[-1]
        chg5 = round(cur - sp[-6], 1) if len(sp) >= 6 else 0.0
        atr = sum(abs(sp[i] - sp[i - 1]) for i in range(1, len(sp[-11:]))) / 10 if len(sp) >= 11 else 20.0
        return {"pair": f"{a}-{b}", "date": d, "spread": round(cur, 1),
                "chg_5d": chg5, "pct_rank_60d": self.pct_rank(sp, cur),
                "min_60d": min(sp), "max_60d": max(sp), "atr_10d": round(atr, 1),
                "zscore": self.zscore(sp, cur)}

    # ------------------------------------------------------------------ 库存 / 开工
    def _weekly_latest(self, store: dict, key: str, date: str | None) -> dict:
        d = self.resolve_date(date)
        ds = [x for x in sorted(store[key]) if x <= d]
        if not ds:
            raise DataError(f"{key} 无周度数据")
        vals = [store[key][x] for x in ds]
        cur = vals[-1]
        prev = vals[-2] if len(vals) >= 2 else cur
        prev4 = vals[-5] if len(vals) >= 5 else vals[0]
        return {"date": ds[-1], "value": cur, "prev": prev, "chg_wow": round(cur - prev, 1),
                "chg_4w": round(cur - prev4, 1), "wow_pct": round((cur / prev - 1) * 100, 1) if prev else 0.0,
                "w4_pct": round((cur / prev4 - 1) * 100, 1) if prev4 else 0.0}

    def inv_latest(self, key: str, date: str | None = None) -> dict:
        out = self._weekly_latest(self.inv, key, date)
        out.update(self.inv_meta[key])
        out["direction"] = "去库" if out["chg_4w"] < -0.5 else ("累库" if out["chg_4w"] > 0.5 else "持平")
        return out

    def op_latest(self, key: str, date: str | None = None) -> dict:
        out = self._weekly_latest(self.op, key, date)
        out.update(self.op_meta[key])
        out["direction"] = "回升" if out["chg_4w"] > 0.3 else ("回落" if out["chg_4w"] < -0.3 else "持平")
        return out

    # ------------------------------------------------------------------ HDPE 细分类扫描
    def hdpe_scan(self, date: str | None = None) -> dict:
        d = self.resolve_date(date)
        ds = [x for x in self.dates if x <= d]
        l_close = self.futures["L"][d]["close"]
        rows = []
        for grade in self.hdpe:
            ser = [(x, self.hdpe[grade][x] - self.futures["L"][x]["close"]) for x in ds[-60:]]
            vals = [v for _, v in ser]
            cur = vals[-1]
            chg5 = round(cur - vals[-6], 1) if len(vals) >= 6 else 0.0
            spot_now = self.hdpe[grade][d]
            spot_5d_ago = self.hdpe[grade][ds[-6]] if len(ds) >= 6 else spot_now
            rows.append({
                "grade": grade, "spot": spot_now, "basis": round(cur, 1),
                "basis_rate_pct": round(cur / l_close * 100, 2),
                "chg_5d": chg5, "spot_chg_5d_pct": round((spot_now / spot_5d_ago - 1) * 100, 2),
                "pct_rank_60d": self.pct_rank(vals, cur), "min_60d": min(vals), "max_60d": max(vals),
            })
        z1 = [self.zscore([r["chg_5d"] for r in rows], r["chg_5d"]) for r in rows]
        z2 = [self.zscore([r["pct_rank_60d"] for r in rows], r["pct_rank_60d"]) for r in rows]
        z3 = [self.zscore([r["spot_chg_5d_pct"] for r in rows], r["spot_chg_5d_pct"]) for r in rows]
        for i, r in enumerate(rows):
            raw = 0.4 * z1[i] + 0.3 * z2[i] + 0.3 * z3[i]
            r["strength"] = round(max(0.0, min(100.0, 50 + 16 * raw)), 1)
        rows.sort(key=lambda r: -r["strength"])
        for i, r in enumerate(rows):
            r["rank"] = i + 1
            r["tag"] = "偏强" if r["strength"] >= 62 else ("偏弱" if r["strength"] <= 38 else "中性")
            r["flag"] = "极强(历史高分位)" if r["pct_rank_60d"] >= 90 else (
                "极弱(历史低分位)" if r["pct_rank_60d"] <= 10 else "")
        spread_mi = round(self.hdpe["膜料"][d] - self.hdpe["注塑"][d], 1)
        ds_all = [x for x in ds[-60:]]
        mi_ser = [self.hdpe["膜料"][x] - self.hdpe["注塑"][x] for x in ds_all]
        return {
            "date": d, "futures": {"symbol": "L", "contract": self.futures["L"][d]["main_contract"], "close": l_close},
            "rows": rows,
            "structure": {"膜料_注塑价差": spread_mi, "pct_rank_60d": self.pct_rank(mi_ser, spread_mi),
                          "min_60d": min(mi_ser), "max_60d": max(mi_ser)},
            "calendar_L": self.calendar("L", d),
        }


# 品种 -> 库存/开工指标映射（尿素用日产量，其他用开工率）
FUND_MAP: dict[str, dict] = {
    "MA": {"inv": ["MA_port"], "op": ["MA_rate"]},
    "L":  {"inv": ["PE_PP_two"], "op": ["PE_PP_rate"]},
    "PP": {"inv": ["PE_PP_two"], "op": ["PE_PP_rate"]},
    "V":  {"inv": ["PVC_social"], "op": ["PVC_rate"]},
    "EB": {"inv": ["EB_port"], "op": ["EB_rate"]},
    "TA": {"inv": ["PTA_social"], "op": ["PTA_rate"]},
    "EG": {"inv": ["EG_port"], "op": []},
    "UR": {"inv": ["UR_factory"], "op": ["UR_daily"]},
}


def fundamental_snapshot(md: MarketData, sym: str, date: str | None = None) -> dict:
    sym = md.norm_symbol(sym)
    m = FUND_MAP.get(sym, {})
    invs = [md.inv_latest(k, date) for k in m.get("inv", [])]
    ops = [md.op_latest(k, date) for k in m.get("op", [])]
    score, notes = 0.0, []
    if invs:
        iv = invs[0]
        s = -1 if iv["chg_4w"] > 0.5 else (1 if iv["chg_4w"] < -0.5 else 0)
        score += 0.65 * s
        notes.append(f"库存{iv['direction']}（4周 {iv['chg_4w']:+.1f}{iv['unit']}）")
    if ops:
        op = ops[0]
        s = -1 if op["chg_4w"] > 0.3 else (1 if op["chg_4w"] < -0.3 else 0)
        score += 0.35 * s
        notes.append(f"供应{op['direction']}（4周 {op['chg_4w']:+.1f}{op['unit']}）")
    bias = "偏多" if score >= 0.25 else ("偏空" if score <= -0.25 else "中性")
    return {"symbol": sym, "name": PRODUCTS[sym]["name"], "date": md.resolve_date(date),
            "inventory": invs, "operating": ops, "bias": bias, "bias_score": round(score, 2), "notes": notes}


def all_snapshots(md: MarketData, date: str | None = None) -> list[dict]:
    return [fundamental_snapshot(md, s, date) for s in CORE_PRODUCTS]
