# -*- coding: utf-8 -*-
"""Web 可视化：标准库 ThreadingHTTPServer + SSE 实时推送智能体协作轨迹（零第三方依赖）。"""
from __future__ import annotations

import json
import queue
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ..config import AppConfig, ROOT
from ..orchestrator import Orchestrator
from ..tracing import TraceBus

STATIC = Path(__file__).resolve().parent / "static"

PRESETS = [
    {"key": "weekly", "label": "能化周报 · 观点对比",
     "query": "生成 2026-12-18 能化周报：5 家机构观点对比、矛盾挖掘与交易机会"},
    {"key": "hdpe", "label": "HDPE 基差扫描",
     "query": "HDPE 五个细分类基差强弱排序与套利机会"},
    {"key": "recap", "label": "上周策略复盘",
     "query": "上周给的策略这周表现如何？做一次复盘"},
    {"key": "qa", "label": "知识问答",
     "query": "基差走到什么分位算强？HDPE 膜料现在处于什么位置？"},
]


class Handler(BaseHTTPRequestHandler):
    server_version = "FuturesDesk/1.0"
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt, *args):  # 静默日志
        return

    # ------------------------------------------------------------------ 工具
    def _json(self, obj, code: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _bytes(self, data: bytes, ctype: str, code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    # ------------------------------------------------------------------ GET
    def do_GET(self) -> None:
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        cfg: AppConfig = self.server.cfg  # type: ignore[attr-defined]
        if u.path in ("/", "/index.html"):
            p = STATIC / "index.html"
            self._bytes(p.read_bytes(), "text/html; charset=utf-8")
        elif u.path == "/api/meta":
            self._meta(cfg)
        elif u.path == "/api/memory":
            self._memory(cfg)
        elif u.path == "/api/run":
            self._run(cfg, (qs.get("q") or [""])[0], (qs.get("task") or [None])[0])
        elif u.path == "/api/run_sync":
            self._run_sync(cfg, (qs.get("q") or [""])[0], (qs.get("task") or [None])[0])
        elif u.path == "/api/file":
            self._file((qs.get("path") or [""])[0])
        elif u.path == "/favicon.ico":
            self._bytes(b"", "image/x-icon", 204)
        else:
            self._json({"error": "not found"}, 404)

    # ------------------------------------------------------------------ 接口实现
    def _meta(self, cfg: AppConfig) -> None:
        from ..llm import build_llm
        from ..market import MarketData
        from ..memory import KnowledgeBase, MemoryStore
        llm = build_llm(cfg)
        md = MarketData(cfg.data_path / "market")
        kb = KnowledgeBase(cfg.data_path / "knowledge")
        store = MemoryStore(cfg.db_file, cfg.data_path / "memory" / "seed.json")
        self._json({
            "mode": "离线规则推理" if llm.is_offline else "在线大模型",
            "offline": llm.is_offline, "model": "offline-deterministic" if llm.is_offline else cfg.llm.model,
            "week_end": cfg.week_end, "report_date": cfg.report_date,
            "charts": sorted(p.name for p in (cfg.out_path / "charts").glob("*")) if (cfg.out_path / "charts").exists() else [],
            "memory": store.stats(), "kb": kb.stats(), "presets": PRESETS,
            "tools": 22, "agents": 7,
        })
        store.close()

    def _memory(self, cfg: AppConfig) -> None:
        from ..memory import MemoryStore
        store = MemoryStore(cfg.db_file, cfg.data_path / "memory" / "seed.json")
        eps = [{"id": e["id"], "ts": e["ts"], "task_type": e["task_type"], "query": e["query"],
                "summary": e["summary"], "outcome": e["outcome"]} for e in store.episodes(limit=10)]
        self._json({"stats": store.stats(), "preferences": store.preferences(), "episodes": eps,
                    "facts": store.facts(limit=8)})
        store.close()

    def _file(self, rel: str) -> None:
        if not rel:
            self._json({"error": "missing path"}, 400)
            return
        p = (ROOT / rel).resolve()
        if ROOT not in p.parents and p != ROOT:
            self._json({"error": "forbidden"}, 403)
            return
        allowed = {".html", ".svg", ".md", ".json", ".csv", ".png"}
        if p.suffix.lower() not in allowed or not p.exists():
            self._json({"error": "not found", "path": rel}, 404)
            return
        ctype = {".html": "text/html; charset=utf-8", ".svg": "image/svg+xml; charset=utf-8",
                 ".md": "text/markdown; charset=utf-8", ".json": "application/json; charset=utf-8",
                 ".csv": "text/csv; charset=utf-8", ".png": "image/png"}[p.suffix.lower()]
        self._bytes(p.read_bytes(), ctype)

    def _run_sync(self, cfg: AppConfig, query: str, task: str | None) -> None:
        """同步接口：一次性返回完整结果（含全部事件），供脚本/自动化调用。"""
        query = (query or "").strip()
        if not query:
            self._json({"error": "empty query"}, 400)
            return
        try:
            orch = Orchestrator(cfg, bus=TraceBus())
            res = orch.run(query, task_type=task)
            orch.close()
            self._json(res.to_dict())
        except Exception as e:  # noqa: BLE001
            self._json({"error": f"{type(e).__name__}: {e}"}, 500)

    def _run(self, cfg: AppConfig, query: str, task: str | None) -> None:
        query = (query or "").strip()
        if not query:
            self._json({"error": "empty query"}, 400)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        bus = TraceBus()
        q: "queue.Queue" = queue.Queue()
        bus.subscribe(lambda ev: q.put(ev))
        box: dict = {}

        def work() -> None:
            try:
                orch = Orchestrator(cfg, bus=bus)
                box["res"] = orch.run(query, task_type=task)
            except Exception as e:  # noqa: BLE001
                import traceback
                box["err"] = f"{type(e).__name__}: {e}"
                box["trace"] = traceback.format_exc()[-800:]
            finally:
                try:
                    orch.close()
                except Exception:
                    pass
                q.put(None)

        threading.Thread(target=work, daemon=True).start()
        while True:
            ev = q.get()
            if ev is None:
                break
            try:
                self.wfile.write(f"data: {json.dumps(ev.to_dict(), ensure_ascii=False, default=str)}\n\n".encode("utf-8"))
                self.wfile.flush()
            except Exception:
                break
        res = box.get("res")
        payload = {"done": True, "result": res.to_dict() if res else {"error": box.get("err", "unknown"),
                                                                      "trace": box.get("trace", "")}}
        try:
            self.wfile.write(f"event: done\ndata: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n".encode("utf-8"))
            self.wfile.flush()
        except Exception:
            pass


def make_server(cfg: AppConfig) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer((cfg.web_host, cfg.web_port), Handler)
    httpd.cfg = cfg  # type: ignore[attr-defined]
    return httpd


def serve(cfg: AppConfig, open_browser: bool = True) -> None:
    httpd = make_server(cfg)
    url = f"http://{cfg.web_host}:{cfg.web_port}/"
    print("=" * 70)
    print("期研智团 · FuturesDesk 可视化界面已启动")
    print(f"地址：{url}")
    print("按 Ctrl+C 结束服务")
    print("=" * 70)
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止服务。")
    finally:
        httpd.server_close()
