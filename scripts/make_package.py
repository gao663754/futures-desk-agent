# -*- coding: utf-8 -*-
"""把项目打包成课程提交用的 zip（排除缓存与运行期临时文件）。

用法：
    python scripts/make_package.py
输出：
    ../futures-desk-agent_提交包.zip
"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT.parent / "futures-desk-agent_提交包.zip"

EXCLUDE_DIRS = {"__pycache__", ".venv", ".git", ".idea", ".vscode"}
EXCLUDE_SUFFIX = {".pyc", ".pyo"}
# 不打包的内容：运行时缓存、浏览器临时目录、数据库（首次运行会自动从 seed.json 重建）
SKIP_PREFIX = ("data/memory/memory.db", "outputs/_", "outputs/charts/_")


def main() -> None:
    n = 0
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(ROOT.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(ROOT)
            rel_s = rel.as_posix()
            if any(part in EXCLUDE_DIRS for part in rel.parts):
                continue
            if p.suffix in EXCLUDE_SUFFIX or rel_s.startswith(SKIP_PREFIX):
                continue
            z.write(p, f"futures-desk-agent/{rel_s}")
            n += 1
    print(f"已打包 {n} 个文件 -> {OUT}（{OUT.stat().st_size / 1024:.0f} KB）")


if __name__ == "__main__":
    main()
