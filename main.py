# -*- coding: utf-8 -*-
"""期研智团 · FuturesDesk —— 期货投研多智能体数字团队（命令行入口）。

用法：
  python main.py run "生成 2026-12-18 能化周报：机构观点对比与交易机会"
  python main.py run "HDPE 五个细分类基差强弱排序与套利机会" --task hdpe
  python main.py run "上周给的策略这周表现如何？" --task recap
  python main.py run "基差走到什么分位算强？" --task qa
  python main.py demo all
  python main.py web                 # 启动可视化界面 http://127.0.0.1:8765
  python main.py eval                # 运行评估并输出 outputs/eval_report.md
  python main.py tools               # 列出全部工具
  python main.py memory              # 查看记忆库
  python main.py chat                # 交互式问答
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import load_config  # noqa: E402
from src.orchestrator import Orchestrator  # noqa: E402
from src.tracing import TraceBus  # noqa: E402

DEMOS = {
    "weekly": "生成 2026-12-18 能化周报：5 家机构观点对比、矛盾挖掘与交易机会",
    "hdpe": "HDPE 五个细分类基差强弱排序与结构套利机会",
    "recap": "上周给的策略这周表现如何？做一次复盘",
    "qa": "基差走到什么分位算强？HDPE 膜料现在处于什么位置？",
}


def _print_banner(cfg, orch: Orchestrator) -> None:
    mode = "离线规则推理（无需 API Key）" if orch.llm.is_offline else f"在线大模型 {cfg.llm.model}"
    print("=" * 78)
    print("期研智团 · FuturesDesk ｜ 期货投研多智能体数字团队")
    print(f"推理模式：{mode} ｜ 数据截止：{cfg.week_end} ｜ 报告期：{cfg.report_date}")
    print("=" * 78)


def _print_result(res) -> None:
    print("\n" + "─" * 78)
    print(f"【任务】{res.title}（意图：{res.intent_label}）")
    print(f"【答案】\n{res.answer}")
    if res.highlights.get("opportunities"):
        print("\n【机会评级】")
        for o in res.highlights["opportunities"]:
            print(f"  {o['id']} {o['label']:<36} {o['grade']:<4} 置信度 {o['confidence']}  {o['verdict']}")
    s = res.stats
    print(f"\n【效率】智能体 {s['n_agents']} 个 ｜ ReAct 步数 {s['steps']} ｜ 工具调用 {s['tool_calls']} 次 ｜ "
          f"事件 {s['n_events']} 条 ｜ 耗时 {s['elapsed_ms']} ms ｜ 模式 {s['mode']}")
    if res.episode_id:
        print(f"【记忆】本次结论已写入情节记忆 #{res.episode_id}")
    print("─" * 78)


def cmd_run(args) -> int:
    cfg = load_config(args.config)
    bus = TraceBus()
    brief = getattr(args, "brief", False)
    if not brief:
        bus.subscribe(bus.printer(verbose=not args.quiet))
    orch = Orchestrator(cfg, bus=bus)
    if not args.quiet and not brief:
        _print_banner(cfg, orch)
    res = orch.run(args.query, task_type=args.task)
    _print_result(res)
    if args.json:
        print(json.dumps(res.to_dict(), ensure_ascii=False, indent=2)[:4000])
    return 0


def cmd_demo(args) -> int:
    cfg = load_config(args.config)
    keys = list(DEMOS) if args.which == "all" else [args.which]
    for k in keys:
        bus = TraceBus()
        bus.subscribe(bus.printer(verbose=True))
        orch = Orchestrator(cfg, bus=bus)
        print(f"\n\n████ 演示场景：{k} ｜ {DEMOS[k]}")
        _print_banner(cfg, orch)
        res = orch.run(DEMOS[k])
        _print_result(res)
    return 0


def cmd_web(args) -> int:
    from src.web.server import serve
    cfg = load_config(args.config)
    cfg.web_port = args.port or cfg.web_port
    serve(cfg, open_browser=not args.no_browser)
    return 0


def cmd_eval(args) -> int:
    from src.eval import run_eval
    cfg = load_config(args.config)
    report = run_eval(cfg, verbose=False)      # 报告由这里统一打印一次（避免重复输出）
    if not args.quiet:
        print(report)
        print(f"\n评估报告已写入：{cfg.out_path / 'eval_report.md'}")
    return 0


def cmd_tools(args) -> int:
    cfg = load_config(args.config)
    orch = Orchestrator(cfg)
    orch.new_session()
    print(orch.registry.describe())
    print(f"\n共 {len(orch.registry.names())} 个工具。")
    return 0


def cmd_memory(args) -> int:
    cfg = load_config(args.config)
    orch = Orchestrator(cfg)
    st = orch.store.stats()
    print(f"记忆库：{cfg.db_file}\n统计：{st}")
    print("\n[程序性记忆 · 偏好]")
    for k, v in orch.store.preferences().items():
        print(f"  {k}：{v}")
    print("\n[情节记忆 · 最近 5 条]")
    for e in orch.store.episodes(limit=5):
        print(f"  #{e['id']} [{e['task_type']}] {e['ts']} {e['query'][:40]}…")
        print(f"      {e['summary'][:150]}")
    print("\n[语义事实 · 最近 5 条]")
    for f in orch.store.facts(limit=5):
        print(f"  · {f['key']}：{f['value'][:120]}")
    print(f"\n[知识库] {orch.kb.stats()}")
    return 0


def cmd_reset(args) -> int:
    cfg = load_config(args.config)
    if not cfg.db_file.exists():
        print("记忆库不存在，首次运行会自动从种子记忆（seed.json）重建。")
        return 0
    from src.memory import MemoryStore
    st = MemoryStore(cfg.db_file, None)          # 不播种，先清空
    n = st.clear()
    st.close()
    print(f"已清空记忆库 {cfg.db_file}（episodes/facts/preferences/feedback 共 {n} 条）；"
          f"下次运行时会自动从 seed.json 重新播种（1 条上周复盘 + 6 条偏好 + 4 条事实）。")
    return 0


def cmd_chat(args) -> int:
    cfg = load_config(args.config)
    bus = TraceBus()
    orch = Orchestrator(cfg, bus=bus)
    _print_banner(cfg, orch)
    print("输入研究需求开始对话；/memory 查看记忆；/reset 清空记忆；/quit 退出。\n")
    while True:
        try:
            q = input("研究员> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q:
            continue
        if q in ("/quit", "/exit", "exit", "quit"):
            break
        if q == "/memory":
            cmd_memory(args)
            continue
        if q == "/reset":
            cmd_reset(args)
            orch = Orchestrator(cfg, bus=bus)
            continue
        bus.events.clear()
        res = orch.run(q)
        print(f"\n{res.answer}\n")
        if res.report_path:
            print(f"报告：{res.report_path}\n")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="期研智团 · 期货投研多智能体数字团队")
    p.add_argument("--config", default=None, help="配置文件路径（默认 config.yaml）")
    sub = p.add_subparsers(dest="cmd")

    r = sub.add_parser("run", help="运行一次研究任务")
    r.add_argument("query", help="自然语言研究需求")
    r.add_argument("--task", default=None, help="强制指定任务类型（weekly/hdpe/recap/qa）")
    r.add_argument("--quiet", action="store_true", help="只打印结果，不打印过程事件")
    r.add_argument("--brief", action="store_true", help="完全静默过程，只输出任务结果摘要（脚本化运行用）")
    r.add_argument("--json", action="store_true", help="输出 JSON 结果")
    r.set_defaults(func=cmd_run)

    d = sub.add_parser("demo", help="运行演示场景")
    d.add_argument("which", nargs="?", default="all", choices=["all", "weekly", "hdpe", "recap", "qa"])
    d.set_defaults(func=cmd_demo)

    w = sub.add_parser("web", help="启动 Web 可视化界面")
    w.add_argument("--port", type=int, default=None)
    w.add_argument("--no-browser", action="store_true")
    w.set_defaults(func=cmd_web)

    e = sub.add_parser("eval", help="运行评估（抽取准确率 / 工具正确性 / 端到端）")
    e.add_argument("--quiet", action="store_true")
    e.set_defaults(func=cmd_eval)

    t = sub.add_parser("tools", help="列出全部工具")
    t.set_defaults(func=cmd_tools)

    m = sub.add_parser("memory", help="查看记忆库")
    m.set_defaults(func=cmd_memory)

    rs = sub.add_parser("reset-memory", help="重置记忆库（删除 memory.db）")
    rs.set_defaults(func=cmd_reset)

    c = sub.add_parser("chat", help="交互式对话")
    c.set_defaults(func=cmd_chat)
    return p


def _make_output_safe() -> None:
    """Windows 管道/重定向默认用 GBK 等本地编码：把无法编码的符号换成 ASCII 等价物，避免
    UnicodeEncodeError 中断命令（控制台直连时 Python 走 UTF-16 API，不受影响）。

    - `−`(U+2212) → `-`，`✅/✔` → `[OK]`，`❌/✖` → `[X]`，`▶` → `>` 等；
    - 其余字符兜底为 `?`。设置 PYTHONUTF8=1 或 PYTHONIOENCODING=utf-8 可输出完整 UTF-8。
    """
    import codecs

    table = {"\u2212": "-", "\u2705": "[OK]", "\u2714": "[OK]", "\u274c": "[X]", "\u2716": "[X]",
             "\u25b6": ">", "\u25a3": "#", "\u25a4": "*", "\u25a9": "*", "\u2696": "[风控]",
             "\u25c6": "*", "\u00b7": ".", "\u25b7": ">"}

    def console_safe(err):
        if not isinstance(err, UnicodeEncodeError):
            raise err
        chunk = err.object[err.start:err.end]
        return "".join(table.get(c, "?") for c in chunk), err.end

    try:
        codecs.lookup_error("console_safe")
    except LookupError:
        codecs.register_error("console_safe", console_safe)
    for stream in (sys.stdout, sys.stderr):
        try:
            enc = (stream.encoding or "").lower().replace("-", "").replace("_", "")
            stream.reconfigure(errors="replace" if enc.startswith("utf") else "console_safe")
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    _make_output_safe()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
