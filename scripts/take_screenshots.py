# -*- coding: utf-8 -*-
"""自动生成演示截图（Windows + Edge/Chrome headless；无浏览器时跳过）。

用法：
    python scripts/take_screenshots.py
输出：
    docs/screenshots/report_weekly_full.png   周报全文长图
    docs/screenshots/report_hdpe.png          HDPE 专题
    docs/screenshots/ui_home.png              Web 界面初始态
    docs/screenshots/ui_weekly.png            Web 界面（跑完周报任务）
    docs/screenshots/ui_weekly_key.png        Web 界面（只看关键事件）
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.config import load_config  # noqa: E402
from src.orchestrator import Orchestrator  # noqa: E402
from src.web.server import make_server  # noqa: E402

OUT = ROOT / "docs" / "screenshots"
TASKS = [
    ("weekly", "生成 2026-12-18 能化周报：5 家机构观点对比、矛盾挖掘与交易机会"),
    ("hdpe", "HDPE 五个细分类基差强弱排序与套利机会"),
    ("recap", "上周给的策略这周表现如何？做一次复盘"),
]


def find_browser() -> str | None:
    cands = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for c in cands:
        if Path(c).exists():
            return c
    return shutil.which("msedge") or shutil.which("chrome") or None


def shot(browser: str, url: str, out: Path, w: int, h: int, budget: int = 8000) -> bool:
    profile = Path(tempfile.mkdtemp(prefix="fd_shot_"))
    cmd = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
           f"--user-data-dir={profile}", f"--window-size={w},{h}",
           f"--virtual-time-budget={budget}", f"--screenshot={out}", url]
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
    except Exception as e:  # noqa: BLE001
        print("截图失败：", e)
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    ok = out.exists()
    print(("  ✔ " if ok else "  ✖ ") + out.name)
    return ok


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    browser = find_browser()
    print(f"[1/3] 重新生成研报产物 …")
    for _, q in TASKS:
        oc = Orchestrator(cfg)
        oc.run(q)
        oc.close()
    if not browser:
        print("未找到 Edge/Chrome，跳过截图。研报产物已生成在 outputs/。")
        return 0
    print(f"[2/3] 启动本地服务并截图（{Path(browser).name}）…")
    httpd = make_server(cfg)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    time.sleep(0.8)
    try:
        base = f"http://{cfg.web_host}:{cfg.web_port}"
        shot(browser, base + "/", OUT / "ui_home.png", 1480, 1150, 4000)
        shot(browser, base + "/?auto=weekly", OUT / "ui_weekly.png", 1480, 2150, 30000)
        shot(browser, base + "/?auto=weekly&only=key", OUT / "ui_weekly_key.png", 1480, 1780, 30000)
    finally:
        httpd.shutdown()
        httpd.server_close()
    print("[3/3] 研报长图 …")
    shot(browser, (ROOT / "outputs" / "weekly_report_20261218.html").as_uri(), OUT / "report_weekly_full.png", 1060, 9200, 4000)
    shot(browser, (ROOT / "outputs" / "hdpe_report_20261218.html").as_uri(), OUT / "report_hdpe.png", 1060, 3500, 4000)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
