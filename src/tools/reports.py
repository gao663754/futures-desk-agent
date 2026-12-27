# -*- coding: utf-8 -*-
"""研报感知工具：列目录、读全文（md/txt/pdf）、结构化观点抽取（规则抽取器）。"""
from __future__ import annotations

import re
from pathlib import Path

from ..domain import (CORE_PRODUCTS, PRODUCTS, STANCE_MARKERS, conviction, extract_levels,
                      extract_tags, match_product, score_direction, score_to_label)
from ..llm import BaseLLM, LLMError  # noqa: F401  (供在线抽取通道引用)


# --------------------------------------------------------------------------
# 文件读取
# --------------------------------------------------------------------------
def read_text(path: str | Path) -> str:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"文件不存在：{p}")
    if p.suffix.lower() == ".pdf":
        return _read_pdf(p)
    return p.read_text(encoding="utf-8", errors="ignore")


def _read_pdf(p: Path) -> str:
    try:
        import pdfplumber  # type: ignore
        with pdfplumber.open(str(p)) as pdf:
            return "\n".join((pg.extract_text() or "") for pg in pdf.pages)
    except ImportError:
        pass
    try:
        from pypdf import PdfReader  # type: ignore
        return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(p)).pages)
    except ImportError as e:
        raise RuntimeError("读取 PDF 需要 pdfplumber 或 pypdf：pip install pdfplumber") from e


# --------------------------------------------------------------------------
# 规则抽取器
# --------------------------------------------------------------------------
META_RE = {
    "institution": re.compile(r"机构[:：]\s*([^\n|]+)"),
    "report_date": re.compile(r"发布日期[:：]\s*(\d{4}-\d{2}-\d{2})"),
    "title": re.compile(r"^#\s+(.+)$", re.M),
}


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[。！？])", text) if s.strip()]


STRONG_MARKERS = ["判断：", "判断:", "观点：", "观点:", "结论：", "结论:"]
WEAK_MARKERS = ["操作上", "我们认为", "建议", "策略上", "维持"]


def _stance_text(body: str) -> tuple[str, str]:
    """返回 (立场句, 抽取通道)。强标记句（判断/观点/结论）优先于弱标记句（我们认为/建议）。"""
    sents = _sentences(body)
    for markers, channel in ((STRONG_MARKERS, "marked"), (WEAK_MARKERS, "soft")):
        hits = [s for s in sents if any(m in s for m in markers)]
        if hits:
            return hits[0], channel
    return body, "body"


def _leading_clause(text: str) -> str:
    t = re.sub(r"[*#`]", "", text).strip()
    m = re.split(r"[，,。；;]", t)
    return m[0] if m else t


def score_stance(text: str) -> tuple[float, str, str]:
    """方向打分：先看首个小句（中文立场通常前置），否则退化为整句加权平均。"""
    lead = _leading_clause(text)
    s_lead, phrases_lead = score_direction(lead)
    if phrases_lead:
        return s_lead, (phrases_lead[0] if phrases_lead else ""), "lead"
    s_all, phrases = score_direction(text)
    return s_all, (phrases[0] if phrases else ""), "full"


def parse_report(text: str, path: str = "", institution_fallback: str = "", use_markers: bool = True) -> dict:
    """把一篇周报解析成 {meta, views[]}。"""
    title_m = META_RE["title"].search(text)
    inst_m = META_RE["institution"].search(text)
    date_m = META_RE["report_date"].search(text)
    institution = inst_m.group(1).strip() if inst_m else (institution_fallback or "未知机构")
    report_date = date_m.group(1).strip() if date_m else ""

    # 按 "### 标题" 切成品种段落
    parts = re.split(r"^###\s+(.+)$", text, flags=re.M)
    views: list[dict] = []
    for i in range(1, len(parts) - 1, 2):
        heading, body = parts[i].strip(), parts[i + 1]
        code = match_product(heading)
        if not code or code not in CORE_PRODUCTS:
            continue
        if len(body.strip()) < 20:
            continue
        stance, channel = _stance_text(body) if use_markers else (body, "body")
        raw, phrase, how = score_stance(stance)
        label = score_to_label(raw)
        levels = extract_levels(body)
        tags = extract_tags(body)
        conv = conviction(stance)
        # 规范分：标签基准分 × 把握系数（中性恒为 0）
        base = {"看多": 1.0, "偏多": 0.6, "中性": 0.0, "偏空": -0.6, "看空": -1.0}[label]
        norm = round(base * conv, 2) if base != 0 else 0.0
        sents = _sentences(body)
        logic = next((s for s in sents if "逻辑" in s), "")
        logic = re.split(r"[，,；;]\s*风险", logic)[0]
        if not logic:  # 没有显式"逻辑"句时，退化为立场句的前一句（研究员的论证句）
            idx = next((k for k, x in enumerate(sents) if stance and x == stance), -1)
            if idx > 0:
                logic = sents[idx - 1]
            elif idx >= 0:
                logic = stance
        risk = next((s for s in sents if "风险" in s), "")
        confidence = round(min(0.95, 0.55 + 0.2 * abs(norm) + 0.1 * (1 if ("stop" in levels or "target" in levels) else 0)), 2)
        logic = re.sub(r"^(我们认为|主要逻辑是|核心逻辑是|逻辑是|核心逻辑|逻辑)[:：，]\s*", "", logic.strip()).rstrip("。；; ")
        risk = risk.strip().rstrip("。；; ")
        views.append({
            "institution": institution, "product": code, "product_name": PRODUCTS[code]["name"],
            "direction": label, "score": norm, "raw_score": round(raw, 3), "matched_phrase": phrase,
            "horizon": "中期" if ("中期" in stance or "一季度" in stance) else "短期",
            "confidence": confidence, "levels": levels, "tags": tags,
            "logic": re.sub(r"[*#]", "", logic).strip()[:110], "risk": re.sub(r"[*#]", "", risk).strip()[:110],
            "snippet": re.sub(r"[*#]", "", stance)[:150], "channel": channel, "match_mode": how,
            "source": str(path),
        })
    return {
        "path": str(path), "institution": institution,
        "title": title_m.group(1).strip() if title_m else "",
        "report_date": report_date, "chars": len(text),
        "n_views": len(views), "views": views,
    }


def extract_views_from_text(text: str, path: str = "", institution: str = "") -> dict:
    return parse_report(text, path, institution)


def institution_from_filename(path: str | Path) -> str:
    name = Path(path).stem
    for sep in ("_", "-", " "):
        if sep in name:
            return name.split(sep)[0]
    return name


# --------------------------------------------------------------------------
# 在线 LLM 抽取通道（可选，用于与规则抽取器做双通道一致性校验）
# --------------------------------------------------------------------------
EXTRACT_PROMPT = """你是期货研究所的研报观点抽取员。请从下面的周报文本中抽取每个品种的观点，输出 JSON：
{"views":[{"product":"品种代码(MA/L/PP/V/EB/TA/EG/UR)","direction":"看多|偏多|中性|偏空|看空","logic":"一句话核心逻辑","tags":["低库存","供给收缩"],"support":数字或null,"resistance":数字或null,"stop":数字或null,"target":数字或null}]}
要求：只依据原文，不要补充；支撑/压力/止损/目标没有提到就填 null；只输出 JSON。

【研报文本】
{text}
"""


def llm_extract_views(llm, text: str, institution: str) -> list[dict]:
    """用真实 LLM 抽取观点，失败时抛出 LLMError 由调用方降级到规则抽取器。"""
    import json
    from ..domain import score_to_label  # noqa: F401
    snippet = text[:6000]
    resp = llm.complete([
        {"role": "system", "content": "你是严谨的期货研报观点抽取员，只输出 JSON。"},
        {"role": "user", "content": EXTRACT_PROMPT.format(text=snippet)},
    ])
    raw = resp.text.strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.S)
    m = re.search(r"\{.*\}", raw, flags=re.S)
    if not m:
        raise LLMError("LLM 抽取结果不是 JSON")
    obj = json.loads(m.group(0))
    base_map = {"看多": 1.0, "偏多": 0.6, "中性": 0.0, "偏空": -0.6, "看空": -1.0}
    out = []
    for i, v in enumerate(obj.get("views") or []):
        code = match_product(str(v.get("product", "")))
        if not code or code not in CORE_PRODUCTS:
            continue
        label = v.get("direction") if v.get("direction") in base_map else "中性"
        levels = {k: int(v[k]) for k in ("support", "resistance", "stop", "target") if v.get(k)}
        out.append({
            "institution": institution, "product": code, "product_name": PRODUCTS[code]["name"],
            "direction": label, "score": base_map[label], "raw_score": base_map[label],
            "matched_phrase": "llm", "horizon": "短期", "confidence": 0.75, "levels": levels,
            "tags": [t for t in (v.get("tags") or []) if isinstance(t, str)][:6],
            "logic": str(v.get("logic", ""))[:110], "risk": "", "snippet": str(v.get("logic", ""))[:150],
            "channel": "marked", "match_mode": "llm", "source": "llm",
        })
    if not out:
        raise LLMError("LLM 未抽取出任何观点")
    return out
