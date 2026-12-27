# -*- coding: utf-8 -*-
"""语义记忆：把研究所知识库（研究框架/品种手册/风控规则/写作规范）切块并建 BM25 索引，
供 rag_search 工具检索，作为智能体的"长期专业知识"。"""
from __future__ import annotations

import re
from pathlib import Path

from .textutil import BM25


class KnowledgeBase:
    def __init__(self, knowledge_dir: str | Path) -> None:
        self.dir = Path(knowledge_dir)
        self.bm25 = BM25()
        self.chunks: list[dict] = []
        self._load()

    def _load(self) -> None:
        if not self.dir.exists():
            return
        for f in sorted(self.dir.glob("*.md")):
            text = f.read_text(encoding="utf-8")
            file_title = ""
            m = re.search(r"^#\s+(.+)$", text, flags=re.M)
            if m:
                file_title = m.group(1).strip()
            # 按二级标题切块
            parts = re.split(r"^##\s+", text, flags=re.M)
            idx = 0
            for part in parts:
                part = part.strip()
                if not part:
                    continue
                lines = part.splitlines()
                heading = lines[0].strip() if lines else ""
                body = "\n".join(lines[1:]).strip()
                if not body:
                    continue
                for seg in self._split_long(body, 520):
                    cid = f"{f.stem}#{idx}"
                    idx += 1
                    chunk = {"id": cid, "source": f.name, "doc_title": file_title,
                             "heading": heading, "text": seg}
                    self.chunks.append(chunk)
                    self.bm25.add(cid, f"{file_title} {heading} {seg}", chunk)
        self.bm25.build()

    @staticmethod
    def _split_long(text: str, limit: int) -> list[str]:
        if len(text) <= limit:
            return [text]
        out, cur = [], ""
        for para in text.split("\n"):
            if len(cur) + len(para) > limit and cur:
                out.append(cur.strip())
                cur = ""
            cur += para + "\n"
        if cur.strip():
            out.append(cur.strip())
        return out

    def search(self, query: str, top_k: int = 3) -> list[dict]:
        hits = self.bm25.search(query, top_k=top_k)
        return [{
            "id": h["id"], "score": h["score"], "source": h["meta"]["source"],
            "doc_title": h["meta"]["doc_title"], "heading": h["meta"]["heading"], "text": h["text"],
        } for h in hits]

    def stats(self) -> dict:
        files = sorted({c["source"] for c in self.chunks})
        return {"files": len(files), "chunks": len(self.chunks), "file_names": files}
