# -*- coding: utf-8 -*-
"""单元测试与集成测试：python -m unittest discover -s tests -v"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import load_config  # noqa: E402
from src.domain import PRODUCTS, match_product, score_direction, score_to_label  # noqa: E402
from src.market import MarketData  # noqa: E402
from src.memory import KnowledgeBase, MemoryStore, WorkingMemory  # noqa: E402
from src.memory.textutil import BM25, tokenize  # noqa: E402
from src.orchestrator import Orchestrator  # noqa: E402
from src.tools.reports import institution_from_filename, parse_report, read_text  # noqa: E402

REPORT_DIR = ROOT / "data" / "reports" / "20261218"


class TestDomainAndExtraction(unittest.TestCase):
    def test_match_product(self):
        self.assertEqual(match_product("甲醇 MA"), "MA")
        self.assertEqual(match_product("聚乙烯 L"), "L")
        self.assertEqual(match_product("PVC V"), "V")
        self.assertEqual(match_product("PTA TA"), "TA")
        self.assertIsNone(match_product("完全不相关的标题"))

    def test_direction_lexicon(self):
        s, _ = score_direction("短期震荡偏强")
        self.assertEqual(score_to_label(s), "偏多")
        s, _ = score_direction("中期偏空")
        self.assertEqual(score_to_label(s), "偏空")
        s, _ = score_direction("短期中性")
        self.assertEqual(score_to_label(s), "中性")

    def test_extract_all_reports(self):
        views = []
        for f in sorted(REPORT_DIR.glob("*.md")):
            parsed = parse_report(read_text(f), str(f), institution_from_filename(f))
            views.extend(parsed["views"])
        self.assertEqual(len(views), 34)
        got = {(v["institution"], v["product"]): v["direction"] for v in views}
        self.assertEqual(got[("华期期货研究所", "MA")], "偏多")
        self.assertEqual(got[("南岭期货研究所", "MA")], "偏空")      # 逆向观点
        self.assertEqual(got[("磐石资管商品组", "UR")], "偏空")
        self.assertEqual(got[("中衍投研", "TA")], "中性")
        ma = next(v for v in views if v["institution"] == "华期期货研究所" and v["product"] == "MA")
        self.assertEqual(ma["levels"]["stop"], 2360)
        self.assertEqual(ma["levels"]["target"], 2550)
        self.assertIn("低库存", ma["tags"])

    def test_pdf_reader_hint(self):
        # 不存在的文件应抛 FileNotFoundError
        with self.assertRaises(FileNotFoundError):
            read_text(ROOT / "data" / "reports" / "no_such_file.md")


class TestMarketLayer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.md = MarketData(ROOT / "data" / "market")

    def test_basis(self):
        st = self.md.basis_stats("MA", "2026-12-18")
        self.assertEqual(st["basis"], round(self.md.spot["MA"]["2026-12-18"] - self.md.close("MA", "2026-12-18"), 1))
        self.assertTrue(0 <= st["pct_rank_60d"] <= 100)

    def test_hdpe_scan(self):
        hd = self.md.hdpe_scan("2026-12-18")
        self.assertEqual(len(hd["rows"]), 5)
        self.assertEqual(hd["rows"][0]["grade"], "膜料")
        self.assertEqual([r["rank"] for r in hd["rows"]], [1, 2, 3, 4, 5])
        self.assertTrue(all(hd["rows"][i]["strength"] >= hd["rows"][i + 1]["strength"] for i in range(4)))
        self.assertEqual(hd["rows"][0]["basis"], 260.0)

    def test_calendar_and_pair(self):
        cal = self.md.calendar("PP", "2026-12-18")
        self.assertEqual(cal["spread"], round(self.md.futures["PP"]["2026-12-18"]["next_close"]
                                              - self.md.futures["PP"]["2026-12-18"]["close"], 1))
        ps = self.md.pair_spread("L", "PP", "2026-12-18")
        self.assertEqual(ps["spread"], round(self.md.close("L", "2026-12-18") - self.md.close("PP", "2026-12-18"), 1))
        self.assertEqual(ps["pair"], "L-PP")

    def test_date_resolution(self):
        self.assertEqual(self.md.resolve_date("2026-12-20"), self.md.last_date)   # 周末回退到最近交易日
        self.assertEqual(self.md.resolve_date(None), "2026-12-18")


class TestMemory(unittest.TestCase):
    def test_bm25_and_tokenize(self):
        toks = tokenize("甲醇MTO负反馈")
        self.assertIn("甲醇", toks)
        self.assertIn("mto", toks)
        bm = BM25()
        bm.add("a", "甲醇港口低库存，基差走强")
        bm.add("b", "尿素日产高位，出口预期升温")
        bm.build()
        hits = bm.search("甲醇 库存", top_k=1)
        self.assertEqual(hits[0]["id"], "a")

    def test_working_memory_compress(self):
        wm = WorkingMemory(max_chars=120, keep_recent=2)
        for i in range(8):
            wm.add("user", f"第 {i} 条比较长的历史消息内容" * 3)
        self.assertGreaterEqual(wm.compressions, 1)
        self.assertLessEqual(len(wm.turns), 2)
        self.assertTrue(wm.summary)

    def test_knowledge_base_search(self):
        kb = KnowledgeBase(ROOT / "data" / "knowledge")
        self.assertGreaterEqual(kb.stats()["files"], 7)
        hits = kb.search("基差 80% 分位 正套", top_k=3)
        self.assertTrue(any(h["source"] == "01_基差分析框架.md" for h in hits))

    def test_store_roundtrip(self):
        tmp = Path(tempfile.mkdtemp(prefix="fd_test_"))
        try:
            db = tmp / "mem.db"
            st = MemoryStore(db, ROOT / "data" / "memory" / "seed.json")
            self.assertGreaterEqual(st.count("episodes"), 1)
            self.assertIn("写作风格", st.preferences())
            hits = st.recall("上周 策略 复盘", top_k=1)
            self.assertEqual(len(hits), 1)
            self.assertIn("2026-12-11", hits[0]["episode"]["query"])
            eid = st.add_episode("unit", "测试任务", "摘要内容", {"k": 1}, "测试", "")
            self.assertGreaterEqual(eid, 1)
            st.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fd_pipe_"))
        self.cfg = load_config()
        self.cfg.memory.db_path = str(self.tmp / "mem.db")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_weekly_pipeline(self):
        oc = Orchestrator(self.cfg)
        res = oc.run("生成 2026-12-18 能化周报：5 家机构观点对比、矛盾挖掘与交易机会")
        self.assertEqual(res.intent, "weekly_review")
        self.assertFalse(res.degraded)
        self.assertEqual(len(res.agents), 5)
        self.assertIsNotNone(res.report_path)
        self.assertTrue(Path(res.report_path).exists())
        bb = oc.bb
        self.assertEqual(len(bb.get("views")), 34)
        self.assertEqual(len(bb.get("contradictions")), 13)
        opps = bb.get("opportunities")["opportunities"]
        self.assertGreaterEqual(len(opps), 6)
        # 硬约束：每条机会都有止损、盈亏比 >= 1.5，且仓位受保证金上限约束
        for o in opps:
            self.assertIsNotNone(o["stop"])
            self.assertGreaterEqual(o["rr"], 1.5)
            self.assertGreaterEqual(o["lots"], 1)
        reviews = bb.get("critique")["reviews"]
        self.assertTrue(all(not (r["final_grade"] == "推荐" and r["rr"] < 1.5) for r in reviews))
        final = {r["label"]: r["final_grade"] for r in reviews}
        self.assertEqual(sum(1 for g in final.values() if g == "推荐"), 2)
        # 周报中的复盘记忆应被引用（L-PP 价差上周止损）
        lpp = next(o for o in opps if "价差" in o["label"] and "PP" in o["label"])
        self.assertIn("上周同策略亏损", lpp["flags"])
        # 记忆归档
        self.assertIsNotNone(res.episode_id)
        oc.close()

    def test_other_intents(self):
        oc = Orchestrator(self.cfg)
        hd = oc.run("HDPE 五个细分类基差强弱排序与套利机会")
        self.assertEqual(hd.intent, "hdpe_basis")
        self.assertIsNotNone(hd.report_path)
        rc = oc.run("上周给的策略这周表现如何？做一次复盘")
        self.assertEqual(rc.intent, "recap")
        self.assertIn("胜率", rc.answer)
        qa = oc.run("基差走到什么分位算强？")
        self.assertEqual(qa.intent, "qa")
        self.assertIn("基差", qa.answer)
        oc.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)


# ==========================================================================
# 在线通道（OpenAI 兼容 HTTP 协议）回归：用本地 Mock 服务验证 ApiLLM + ReAct 闭环
# ==========================================================================
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from src.llm import ApiLLM, parse_react_output


class _MockLLMHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        return

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n).decode("utf-8"))
        msgs = body.get("messages", [])
        seen_obs = any("观察[" in m.get("content", "") for m in msgs)
        if seen_obs:
            content = json.dumps({"thought": "已拿到检索结果，直接作答。",
                                  "final_answer": "（MockLLM）基差处于近 60 日 80% 分位以上且驱动向上时，考虑期现正套或逢低多期货。"},
                                 ensure_ascii=False)
        else:
            content = json.dumps({"thought": "先检索研究所知识库。", "action": "rag_search",
                                  "action_input": {"query": "基差 分位 正套"}}, ensure_ascii=False)
        payload = json.dumps({"choices": [{"message": {"role": "assistant", "content": content}}],
                              "usage": {"total_tokens": 88}}, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class TestOnlineChannel(unittest.TestCase):
    def test_parse_react_output_variants(self):
        r1 = parse_react_output('```json\n{"thought":"t","action":"basis_query","action_input":"{\\"product\\": \\"MA\\"}"}\n```')
        self.assertEqual(r1.tool_calls[0].name, "basis_query")
        self.assertEqual(r1.tool_calls[0].arguments, {"product": "MA"})
        r2 = parse_react_output('{"thought":"想好了","final_answer":"结论是偏多"}')
        self.assertEqual(r2.text, "结论是偏多")
        r3 = parse_react_output("纯文本回答，不是 JSON")
        self.assertEqual(r3.text, "纯文本回答，不是 JSON")

    def test_config_autoswitch_by_api_key(self):
        """仅设置 FUTURES_DESK_API_KEY（不设 MODE）时应自动进入在线模式；无 key 时保持离线。"""
        import os
        from unittest import mock
        clean = {k: v for k, v in os.environ.items()
                 if not k.startswith("FUTURES_DESK_") and k != "DEEPSEEK_API_KEY"}
        with mock.patch.dict(os.environ, clean, clear=True):
            self.assertEqual(load_config("__no_such_config__.yaml").llm.mode, "offline")
        with mock.patch.dict(os.environ, {**clean, "FUTURES_DESK_API_KEY": "sk-test"}, clear=True):
            cfg = load_config("__no_such_config__.yaml")
            self.assertEqual(cfg.llm.mode, "api")
            self.assertEqual(cfg.llm.api_key, "sk-test")
        with mock.patch.dict(os.environ, {**clean, "FUTURES_DESK_API_KEY": "sk-test",
                                           "FUTURES_DESK_MODE": "offline"}, clear=True):
            self.assertEqual(load_config("__no_such_config__.yaml").llm.mode, "offline")

    def test_online_react_loop_with_mock_server(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), _MockLLMHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        tmp = Path(tempfile.mkdtemp(prefix="fd_online_"))
        try:
            cfg = load_config()
            cfg.memory.db_path = str(tmp / "mem.db")
            cfg.llm.mode, cfg.llm.api_key, cfg.llm.model = "api", "test-key", "mock-llm"
            cfg.llm.base_url = f"http://127.0.0.1:{port}"
            llm = ApiLLM(cfg.llm.base_url, cfg.llm.api_key, cfg.llm.model, timeout=10)
            self.assertFalse(llm.is_offline)
            self.assertTrue(llm.endpoint.endswith("/v1/chat/completions"))
            oc = Orchestrator(cfg, llm=llm)
            res = oc.run("基差走到什么分位算强？")
            self.assertEqual(res.intent, "qa")
            self.assertFalse(res.degraded)
            self.assertIn("MockLLM", res.answer)
            self.assertEqual(res.stats["tool_calls"], 1)        # 一次 rag_search
            self.assertEqual(res.stats["steps"], 2)            # 两步：调用工具 → 最终答复
            self.assertEqual(llm.calls, 2)
            self.assertGreater(llm.total_tokens, 0)
            oc.close()
        finally:
            srv.shutdown()
            srv.server_close()
            shutil.rmtree(tmp, ignore_errors=True)
