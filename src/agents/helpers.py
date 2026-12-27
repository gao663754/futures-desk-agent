# -*- coding: utf-8 -*-
"""智能体公共小工具：从 ReAct 观察里取数据。"""
from __future__ import annotations


def obs_of(ctx: dict, tool: str, index: int = 0, default=None):
    """取指定工具的第 index 个成功观察结果。"""
    hits = [o for o in ctx.get("observations", []) if getattr(o, "name", "") == tool and getattr(o, "ok", False)]
    if len(hits) > index:
        return hits[index].data
    return default


def obs_all(ctx: dict, tool: str) -> list:
    return [o.data for o in ctx.get("observations", []) if getattr(o, "name", "") == tool and getattr(o, "ok", False)]


def has_obs(ctx: dict, tool: str) -> bool:
    return any(getattr(o, "name", "") == tool and getattr(o, "ok", False) for o in ctx.get("observations", []))


def trim(text: str, n: int = 160) -> str:
    t = (text or "").replace("\n", " ").strip()
    return t if len(t) <= n else t[:n] + "…"
