# -*- coding: utf-8 -*-
"""生成「Overleaf 轻量版」工程：去掉 biblatex/biber（改内置 thebibliography），压缩 7 张图，
缩短首次编译时间，适配 Overleaf Free 套餐的编译时长限制。

用法：python scripts/make_overleaf_lite.py
产物：futures-desk-agent/docs/overleaf_lite/、futures-desk-agent_Overleaf轻量版.zip
"""
from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "docs" / "overleaf"
DST = ROOT / "docs" / "overleaf_lite"
ZIP = ROOT.parent / "futures-desk-agent_Overleaf轻量版.zip"

BIB_ITEMS = [
    ("ref1", "YAO S, ZHAO J, YU D, et al. ReAct: Synergizing reasoning and acting in language models[C]//Proceedings of the 11th International Conference on Learning Representations (ICLR 2023). Kigali: ICLR, 2023."),
    ("ref2", "SHINN N, CASSANO F, GOPINATH A, et al. Reflexion: Language agents with verbal reinforcement learning[C]//Advances in Neural Information Processing Systems 36 (NeurIPS 2023). New Orleans: NeurIPS, 2023: 8634-8652."),
    ("ref3", "PARK J S, O'BRIEN J C, CAI C J, et al. Generative agents: Interactive simulacra of human behavior[C]//Proceedings of the 36th Annual ACM Symposium on User Interface Software and Technology (UIST 2023). New York: ACM, 2023: 1-22."),
    ("ref4", "HONG S, ZHUGE M, CHEN J, et al. MetaGPT: Meta programming for a multi-agent collaborative framework[C]//Proceedings of the 12th International Conference on Learning Representations (ICLR 2024). Vienna: ICLR, 2024."),
    ("ref5", "SUMERS T R, YAO S, NARASIMHAN K, et al. Cognitive architectures for language agents[J]. Transactions on Machine Learning Research, 2024."),
    ("ref6", "ROBERTSON S, ZARAGOZA H. The probabilistic relevance framework: BM25 and beyond[J]. Foundations and Trends in Information Retrieval, 2009, 3(4): 333-389."),
    ("ref7", "WU Q, BANSAL G, ZHANG J, et al. AutoGen: Enabling next-gen LLM applications via multi-agent conversation[EB/OL]. (2023-08-16)[2026-12-26]. https://arxiv.org/abs/2308.08155."),
    ("ref8", "WEI J, WANG X, SCHUURMANS D, et al. Chain-of-thought prompting elicits reasoning in large language models[C]//Advances in Neural Information Processing Systems 35 (NeurIPS 2022). New Orleans: NeurIPS, 2022: 24824-24837."),
    ("ref9", "SCHICK T, DWIVEDI-YU J, DESSÌ R, et al. Toolformer: Language models can teach themselves to use tools[C]//Advances in Neural Information Processing Systems 36 (NeurIPS 2023). New Orleans: NeurIPS, 2023: 68539-68551."),
    ("ref10", "DeepSeek. DeepSeek API documentation: chat completion[EB/OL]. [2026-12-26]. https://api-docs.deepseek.com/."),
    ("ref11", "智能体基础课程组. 智能体基础（大模型技术原理与实战）课程讲义与示例仓库[Z]. 国家开放大学, 2026."),
]


def shrink(src: Path, dst: Path, max_w: int = 1400, colors: int = 192) -> tuple[int, int]:
    im = Image.open(src).convert("RGB")
    if im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    im = im.quantize(colors=colors, method=Image.MEDIANCUT, dither=Image.NONE)
    im.save(dst, optimize=True)
    return dst.stat().st_size, im.size


def main() -> None:
    (DST / "figures").mkdir(parents=True, exist_ok=True)   # 原地覆盖，不删目录

    tex = (SRC / "main.tex").read_text(encoding="utf-8")

    # 1) 去掉 biblatex / biber
    old = "\\usepackage[backend=biber, style=gb7714-2015, sorting=none]{biblatex}\n\\addbibresource{references.bib}"
    assert old in tex, "biblatex 声明未找到"
    tex = tex.replace(old, "% 轻量版：不用 biblatex/biber，参考文献改用文末 thebibliography（省去 Biber 与多轮重跑）")

    # 2) 文末：thebibliography
    old_end = "\\clearpage\n\\nocite{*}\n\\printbibliography[title={参考文献}]"
    assert old_end in tex, "printbibliography 块未找到"
    lines = ["\\clearpage", "\\begingroup", "\\small", "\\begin{thebibliography}{99}", "\\setlength{\\itemsep}{2pt}"]
    for key, txt in BIB_ITEMS:
        lines.append(f"\\bibitem{{{key}}} {txt}")
    lines += ["\\end{thebibliography}", "\\endgroup"]
    tex = tex.replace(old_end, "\n".join(lines))

    # 3) 顺手把「若提示找不到 gb7714-2015.bbx」的提示改成轻量版注释
    tex = tex.replace("%  若提示找不到 gb7714-2015.bbx，把下面 biblatex 那行换成注释里的 numeric 版\n", "")
    (DST / "main.tex").write_text(tex, encoding="utf-8")

    # 4) 压缩图片
    total = 0
    for p in sorted((SRC / "figures").glob("*.png")):
        size, dim = shrink(p, DST / "figures" / p.name)
        total += size
        print(f"{p.name:10s} {dim[0]}x{dim[1]:<5d} {size // 1024:4d} KB")
    print("figures total KB:", total // 1024)

    readme = """# Overleaf 轻量版说明（Free 套餐编译超时用）

与 `docs/overleaf/` 内容完全相同，只做两处减负：

1. 参考文献不用 biblatex + Biber，改为文末 `thebibliography`（11 条，仍是 GB/T 7714 顺序编码风格，正文 `\\cite{}` 不变）；
2. 7 张图缩到 1400 px 宽、192 色，总体积从约 3.8 MB 降到约 0.8 MB。

用法：Overleaf 首页 → New Project → Existing project (.zip) → 选本压缩包；
打开后 Settings → Compiler → XeLaTeX → Recompile。
"""
    (DST / "README_轻量版.md").write_text(readme, encoding="utf-8")

    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(DST.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(DST).as_posix())
    print("zip:", ZIP, round(ZIP.stat().st_size / 1024), "KB")


if __name__ == "__main__":
    main()
