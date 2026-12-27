# -*- coding: utf-8 -*-
"""长期记忆存储（SQLite）。

四类记忆落在一处：
  * 情节记忆 episodes   —— 每次任务的结论、策略、产物（可检索、可复盘）
  * 语义事实 facts      —— 跨任务沉淀的稳定结论/经验
  * 程序性记忆 preferences —— 用户偏好（关注品种、写作风格、风险约束）
  * 反馈 feedback       —— 用户对某次输出的评价（用于后续调整）
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from .textutil import BM25, overlap

SCHEMA = """
CREATE TABLE IF NOT EXISTS episodes(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT, task_type TEXT, query TEXT, summary TEXT,
  payload TEXT, tags TEXT, outcome TEXT
);
CREATE TABLE IF NOT EXISTS facts(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT, key TEXT, value TEXT, source TEXT, confidence REAL
);
CREATE TABLE IF NOT EXISTS preferences(
  key TEXT PRIMARY KEY, value TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS feedback(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT, target TEXT, verdict TEXT, note TEXT
);
"""


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class MemoryStore:
    def __init__(self, db_path: str | Path, seed_file: str | Path | None = None) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()
        self.seed_file = Path(seed_file) if seed_file else None
        self._seed_if_empty()

    # ------------------------------------------------------------------ 基础
    def _seed_if_empty(self) -> None:
        if not self.seed_file or not self.seed_file.exists():
            return
        if self.count("episodes") > 0 or self.count("preferences") > 0:
            return
        try:
            data = json.loads(self.seed_file.read_text(encoding="utf-8"))
        except Exception:
            return
        for k, v in (data.get("preferences") or {}).items():
            self.set_preference(k, str(v))
        for f in data.get("facts") or []:
            self.add_fact(f.get("key", ""), f.get("value", ""), f.get("source", "种子记忆"),
                          float(f.get("confidence", 0.8)))
        for ep in data.get("episodes") or []:
            self.add_episode(ep.get("task_type", "weekly_review"), ep.get("query", ""),
                             ep.get("summary", ""), ep.get("payload") or {},
                             ep.get("tags", ""), ep.get("outcome", ""), ts=ep.get("ts"))

    def count(self, table: str) -> int:
        with self._lock:
            return int(self._conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])

    def stats(self) -> dict:
        return {"episodes": self.count("episodes"), "facts": self.count("facts"),
                "preferences": self.count("preferences"), "feedback": self.count("feedback")}

    def clear(self) -> int:
        """清空全部长期记忆（保留表结构）；下次创建 MemoryStore 时会自动从 seed.json 重新播种。

        用 SQL 删除而不是删文件，避免 Windows 下文件被占用时无法重置。
        """
        with self._lock:
            n = 0
            for t in ("episodes", "facts", "preferences", "feedback"):
                n += int(self._conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
                self._conn.execute(f"DELETE FROM {t}")
            try:  # 重置自增序列，使情节记忆编号从 #1 重新开始
                self._conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('episodes','facts','feedback')")
            except Exception:
                pass
            self._conn.commit()
        return n

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass

    # ------------------------------------------------------------------ 情节记忆
    def add_episode(self, task_type: str, query: str, summary: str, payload: dict,
                    tags: str = "", outcome: str = "", ts: str | None = None) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO episodes(ts, task_type, query, summary, payload, tags, outcome) VALUES (?,?,?,?,?,?,?)",
                (ts or _now(), task_type, query, summary, json.dumps(payload, ensure_ascii=False, default=str),
                 tags, outcome))
            self._conn.commit()
            return int(cur.lastrowid)

    def episodes(self, task_type: str | None = None, limit: int = 50) -> list[dict]:
        with self._lock:
            if task_type:
                rows = self._conn.execute(
                    "SELECT * FROM episodes WHERE task_type=? ORDER BY id DESC LIMIT ?", (task_type, limit)).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM episodes ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["payload"] = json.loads(d.get("payload") or "{}")
            except Exception:
                d["payload"] = {}
            out.append(d)
        return out

    def recall(self, query: str, top_k: int = 3, task_type: str | None = None) -> list[dict]:
        """情节记忆检索：BM25 相关性 × 时间新鲜度。"""
        eps = self.episodes(task_type=task_type, limit=200)
        if not eps:
            return []
        bm = BM25()
        for e in eps:
            bm.add(str(e["id"]), f"{e['query']} {e['summary']} {e['tags']} {e['outcome']}")
        bm.build()
        hits = bm.search(query, top_k=top_k * 2)
        n = len(eps)
        order = {str(e["id"]): i for i, e in enumerate(eps)}   # 0 = 最新
        out = []
        for h in hits:
            e = next(x for x in eps if str(x["id"]) == h["id"])
            freshness = 1.0 + 0.15 * max(0.0, 1 - order[h["id"]] / max(1, n))
            out.append({"episode": e, "score": round(h["score"] * freshness, 3),
                        "match": round(overlap(query, f"{e['query']} {e['summary']}"), 3)})
        out.sort(key=lambda x: -x["score"])
        return out[:top_k]

    # ------------------------------------------------------------------ 语义事实
    def add_fact(self, key: str, value: str, source: str = "", confidence: float = 0.8) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO facts(ts, key, value, source, confidence) VALUES (?,?,?,?,?)",
                (_now(), key, value, source, confidence))
            self._conn.commit()
            return int(cur.lastrowid)

    def facts(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM facts ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------ 程序性记忆（偏好）
    def set_preference(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO preferences(key, value, updated_at) VALUES (?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (key, value, _now()))
            self._conn.commit()

    def preferences(self) -> dict[str, str]:
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM preferences ORDER BY key").fetchall()
        return {r["key"]: r["value"] for r in rows}

    def get_preference(self, key: str, default: str = "") -> str:
        return self.preferences().get(key, default)

    # ------------------------------------------------------------------ 反馈
    def add_feedback(self, target: str, verdict: str, note: str = "") -> int:
        with self._lock:
            cur = self._conn.execute("INSERT INTO feedback(ts, target, verdict, note) VALUES (?,?,?,?)",
                                     (_now(), target, verdict, note))
            self._conn.commit()
            return int(cur.lastrowid)

    def feedback(self, limit: int = 20) -> list[dict]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM feedback ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
