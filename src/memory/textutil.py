# -*- coding: utf-8 -*-
"""轻量文本检索工具：中文二元分词 + BM25（纯标准库实现，无第三方依赖）。"""
from __future__ import annotations

import math
import re
from collections import Counter

_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]+")


def tokenize(text: str) -> list[str]:
    """英文数字按词切分；中文连续串切成二元 bigram（单字保留）。"""
    toks: list[str] = []
    for m in _TOKEN_RE.finditer((text or "").lower()):
        w = m.group(0)
        if w[0].isascii():
            toks.append(w)
        elif len(w) == 1:
            toks.append(w)
        else:
            toks.extend(w[i:i + 2] for i in range(len(w) - 1))
    return toks


class BM25:
    """Okapi BM25 检索器。"""

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self.docs: dict[str, dict] = {}
        self._df: Counter = Counter()
        self._avgdl = 1.0
        self._built = False

    def add(self, doc_id: str, text: str, meta: dict | None = None) -> None:
        toks = tokenize(text)
        self.docs[doc_id] = {"text": text, "meta": meta or {}, "tf": Counter(toks), "len": max(1, len(toks))}
        self._built = False

    def build(self) -> None:
        self._df = Counter()
        for d in self.docs.values():
            for t in d["tf"]:
                self._df[t] += 1
        n = max(1, len(self.docs))
        self._avgdl = sum(d["len"] for d in self.docs.values()) / n
        self._n = n
        self._built = True

    def _idf(self, term: str) -> float:
        df = self._df.get(term, 0)
        return math.log(1 + (self._n - df + 0.5) / (df + 0.5))

    def search(self, query: str, top_k: int = 3) -> list[dict]:
        if not self._built:
            self.build()
        q = tokenize(query)
        scored = []
        for doc_id, d in self.docs.items():
            s = 0.0
            for t in q:
                f = d["tf"].get(t, 0)
                if not f:
                    continue
                denom = f + self.k1 * (1 - self.b + self.b * d["len"] / self._avgdl)
                s += self._idf(t) * f * (self.k1 + 1) / denom
            if s > 0:
                scored.append((s, doc_id))
        scored.sort(key=lambda x: -x[0])
        out = []
        for s, doc_id in scored[:top_k]:
            d = self.docs[doc_id]
            out.append({"id": doc_id, "score": round(s, 3), "meta": d["meta"], "text": d["text"]})
        return out


def overlap(query: str, text: str) -> float:
    """查询词在文本中的覆盖率（0~1），用于记忆召回的粗排。"""
    q = set(tokenize(query))
    if not q:
        return 0.0
    d = set(tokenize(text))
    return len(q & d) / len(q)
