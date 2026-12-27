# -*- coding: utf-8 -*-
"""把 docs/实验报告.md 转成可直接上传 Overleaf 的 XeLaTeX 工程（docs/overleaf/）。

用法：python scripts/build_overleaf.py
产物：docs/overleaf/{main.tex, references.bib, figures/*.png, README_Overleaf.md}
     以及压缩包 futures-desk-agent_Overleaf实验报告.zip
"""
from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OUT = DOCS / "overleaf"
FIG = OUT / "figures"

# 正文里的图片 -> (输出文件名, 宽度系数)
IMG_MAP = {
    "screenshots/arch.png": ("arch.png", 0.92),
    "run.png": ("run.png", 0.82),
    "screenshots/steps/step05_2_weekly_data_tools.png": ("fig32.png", 0.88),
    "screenshots/steps/step05_3_weekly_contradictions_opportunities.png": ("fig33.png", 0.88),
    "screenshots/steps/step10_1_eval_overview.png": ("fig34.png", 0.84),
    "screenshots/steps/step10_2_eval_memory_ablation.png": ("fig35.png", 0.84),
    "screenshots/steps/step12_10_online_answer.png": ("fig36.png", 0.80),
}

# 表格列宽权重（按表号；未列出的等宽）
COL_W = {
    "1-1": [0.35, 1.05, 1.55, 1.35, 0.45],
    "2-1": [1.05, 0.55, 1.55, 1.05],
    "2-2": [1.0, 2.05, 1.05],
    "2-3": [1.0, 2.15, 1.5, 1.05],
    "2-4": [1.05, 1.35, 1.55, 1.65],
    "3-1": [0.85, 2.55],
    "3-2": [0.3, 0.78, 1.35, 1.95],
    "3-3": [0.95, 1.05, 1.55, 1.45],
    "3-4": [0.32, 1.15, 0.45, 0.95, 0.5, 0.72, 0.45, 1.3],
    "3-5": [0.38, 1.0, 1.05, 1.1, 0.72, 1.4],
    "4-1": [1.2, 0.75, 1.9],
}

BIB = r"""@inproceedings{ref1,
  author    = {Yao, Shunyu and Zhao, Jeffrey and Yu, Dian and Du, Nan and Shafran, Izhak and Narasimhan, Karthik and Cao, Yuan},
  title     = {{ReAct}: Synergizing Reasoning and Acting in Language Models},
  booktitle = {Proceedings of the 11th International Conference on Learning Representations (ICLR 2023)},
  address   = {Kigali},
  year      = {2023}
}

@inproceedings{ref2,
  author    = {Shinn, Noah and Cassano, Federico and Gopinath, Ashwin and Narasimhan, Karthik and Yao, Shunyu},
  title     = {Reflexion: Language Agents with Verbal Reinforcement Learning},
  booktitle = {Advances in Neural Information Processing Systems 36 (NeurIPS 2023)},
  address   = {New Orleans},
  pages     = {8634--8652},
  year      = {2023}
}

@inproceedings{ref3,
  author    = {Park, Joon Sung and O'Brien, Joseph C. and Cai, Carrie J. and Morris, Meredith Ringel and Liang, Percy and Bernstein, Michael S.},
  title     = {Generative Agents: Interactive Simulacra of Human Behavior},
  booktitle = {Proceedings of the 36th Annual ACM Symposium on User Interface Software and Technology (UIST 2023)},
  address   = {New York},
  publisher = {ACM},
  pages     = {1--22},
  year      = {2023}
}

@inproceedings{ref4,
  author    = {Hong, Sirui and Zhuge, Mingchen and Chen, Jonathan and Zheng, Xiawu and Cheng, Yuheng and Zhang, Ceyao and Wang, Jinlin and Wang, Zili and Yau, Steven Ka Shing and Lin, Zijuan and Zhou, Liyang and Ran, Chenyu and Xiao, Lingfeng and Wu, Chenglin and Schmidhuber, Jürgen},
  title     = {{MetaGPT}: Meta Programming for a Multi-Agent Collaborative Framework},
  booktitle = {Proceedings of the 12th International Conference on Learning Representations (ICLR 2024)},
  address   = {Vienna},
  year      = {2024}
}

@article{ref5,
  author  = {Sumers, Theodore R. and Yao, Shunyu and Narasimhan, Karthik and Griffiths, Thomas L.},
  title   = {Cognitive Architectures for Language Agents},
  journal = {Transactions on Machine Learning Research},
  year    = {2024}
}

@article{ref6,
  author  = {Robertson, Stephen and Zaragoza, Hugo},
  title   = {The Probabilistic Relevance Framework: {BM25} and Beyond},
  journal = {Foundations and Trends in Information Retrieval},
  volume  = {3},
  number  = {4},
  pages   = {333--389},
  year    = {2009}
}

@online{ref7,
  author  = {Wu, Qingyun and Bansal, Gagan and Zhang, Jieyu and Wu, Yiran and Li, Beibin and Zhu, Erkang and Jiang, Li and Zhang, Xiaoyun and Zhang, Shaokun and Liu, Jiale and Awadallah, Ahmed Hassan and White, Ryen W. and Burger, Doug and Wang, Chi},
  title   = {{AutoGen}: Enabling Next-Gen {LLM} Applications via Multi-Agent Conversation},
  url     = {https://arxiv.org/abs/2308.08155},
  urldate = {2026-12-26},
  year    = {2023}
}

@inproceedings{ref8,
  author    = {Wei, Jason and Wang, Xuezhi and Schuurmans, Dale and Bosma, Maarten and Ichter, Brian and Xia, Fei and Chi, Ed and Le, Quoc and Zhou, Denny},
  title     = {Chain-of-Thought Prompting Elicits Reasoning in Large Language Models},
  booktitle = {Advances in Neural Information Processing Systems 35 (NeurIPS 2022)},
  address   = {New Orleans},
  pages     = {24824--24837},
  year      = {2022}
}

@inproceedings{ref9,
  author    = {Schick, Timo and Dwivedi-Yu, Jane and Dess{\`i}, Roberto and Raileanu, Roberta and Lomeli, Maria and Hambro, Eric and Zettlemoyer, Luke and Cancedda, Nicola and Scialom, Thomas},
  title     = {Toolformer: Language Models Can Teach Themselves to Use Tools},
  booktitle = {Advances in Neural Information Processing Systems 36 (NeurIPS 2023)},
  address   = {New Orleans},
  pages     = {68539--68551},
  year      = {2023}
}

@online{ref10,
  author  = {{DeepSeek}},
  title   = {{DeepSeek API} Documentation: Chat Completion},
  url     = {https://api-docs.deepseek.com/},
  urldate = {2026-12-26},
  year    = {2026}
}

@misc{ref11,
  author = {{智能体基础课程组}},
  title  = {智能体基础（大模型技术原理与实战）课程讲义与示例仓库},
  address = {北京},
  publisher = {国家开放大学},
  year   = {2026}
}
"""


# ----------------------------------------------------------------------
# 转义 / 行内标记
# ----------------------------------------------------------------------
def _protect_cite(m: re.Match) -> str:
    n = int(m.group(1))
    return f"\x01{n}\x02" if 1 <= n <= 11 else m.group(0)


def _restore_cite(s: str) -> str:
    return re.sub(r"\x01(\d+)\x02", lambda m: r"\cite{ref" + m.group(1) + "}", s)


def esc_text(t: str) -> str:
    t = re.sub(r"(?<![A-Za-z0-9_\)])\[(\d{1,2})\]", _protect_cite, t)
    out = []
    for ch in t:
        if ch == "\\":
            out.append(r"\textbackslash{}")
        elif ch in "{}":
            out.append("\\" + ch)
        elif ch == "_":
            out.append(r"\_")
        elif ch == "&":
            out.append(r"\&")
        elif ch == "%":
            out.append(r"\%")
        elif ch == "$":
            out.append(r"\$")
        elif ch == "#":
            out.append(r"\#")
        elif ch == "~":
            out.append(r"\textasciitilde{}")
        elif ch == "^":
            out.append(r"\textasciicircum{}")
        elif ch == "−":
            out.append("$-$")
        elif ch == "↔":
            out.append(r"$\leftrightarrow$")
        elif ch == "✅":
            out.append("[OK]")
        elif ch == "–":
            out.append("-")
        elif ch == "·":
            out.append(r"$\cdot$")
        else:
            out.append(ch)
    return _restore_cite("".join(out))


def esc_code(c: str) -> str:
    """行内代码：\texttt 内允许在 / _ . 后断行，避免长路径溢出。"""
    out = []
    for ch in c:
        if ch == "\\":
            out.append(r"\textbackslash{}")
        elif ch in "{}":
            out.append("\\" + ch)
        elif ch == "_":
            out.append(r"\_\allowbreak{}")
        elif ch == "&":
            out.append(r"\&")
        elif ch == "%":
            out.append(r"\%")
        elif ch == "$":
            out.append(r"\$")
        elif ch == "#":
            out.append(r"\#")
        elif ch == "^":
            out.append(r"\^{}")
        elif ch == "~":
            out.append(r"\~{}")
        elif ch == "/":
            out.append(r"/\allowbreak{}")
        elif ch == ".":
            out.append(r".\allowbreak{}")
        elif ch == "×":
            out.append(r"$\times$")
        elif ch == "−":
            out.append("$-$")
        elif ch == "→":
            out.append(r"$\rightarrow$")
        elif ch == "·":
            out.append(r"$\cdot$")
        elif ch == "✅":
            out.append("[OK]")
        else:
            out.append(ch)
    return "".join(out)


INLINE_RE = re.compile(r"`([^`]+)`|\*\*(.+?)\*\*", re.S)

# 脚注：key -> GB/T 7714 著录文本（main() 从 Markdown 的 [^key]: ... 定义中读取）
FOOTNOTES: dict[str, str] = {}
FN_RE = re.compile(r"\[\^([\w-]+)\]")


def cap_inline(text: str) -> str:
    """图表标题用：去掉 \\allowbreak{}，避免写入 .lof/.lot 的脆弱命令。"""
    return inline(text).replace(r"\allowbreak{}", "")


def inline(text: str) -> str:
    # 先把 [^key] 换成私有标记 key，避免被转义/被当普通方括号
    text = FN_RE.sub(lambda mm: "\x03" + mm.group(1) + "\x04", text)
    out, pos = [], 0
    for m in INLINE_RE.finditer(text):
        out.append(esc_text(text[pos:m.start()]))
        if m.group(1) is not None:
            out.append(r"\texttt{" + esc_code(m.group(1)) + "}")
        else:
            out.append(r"\textbf{" + inline(m.group(2)) + "}")
        pos = m.end()
    out.append(esc_text(text[pos:]))
    res = "".join(out)

    def _fn(mm: "re.Match[str]") -> str:
        body = FOOTNOTES.get(mm.group(1))
        if body is None:
            print("WARN: 未定义的脚注", mm.group(1))
            return mm.group(0)
        return r"\footnote{" + inline(body) + "}"

    return re.sub("\x03" + r"([\w-]+)" + "\x04", _fn, res)


# ----------------------------------------------------------------------
# 块级元素
# ----------------------------------------------------------------------
TAB_CAP_RE = re.compile(r"^\*\*(表 (\d+-\d+)　.*)\*\*$")
FIG_CAP_RE = re.compile(r"^\*\*(图 (\d+-\d+)　.*)\*\*$")

PREAMBLE = r"""% !TeX program = xelatex
% !TeX encoding = UTF-8
% =====================================================================
%  面向能化期货周度研究的投研数字团队智能体（期研智团 · FuturesDesk）
%  结课实验报告 —— Overleaf 工程主文件（XeLaTeX）
%  ---------------------------------------------------------------------
%  编译：Overleaf 菜单 Compiler 选 XeLaTeX，点 Recompile（会自动跑 Biber）
%  若提示找不到 gb7714-2015.bbx，把下面 biblatex 那行换成注释里的 numeric 版
%  TODO：填写首页的姓名 / 学号 / 专业 / 学习中心 / GitHub / Overleaf 只读链接
% =====================================================================
\documentclass[UTF8, a4paper, 12pt, fontset=fandol]{ctexart}

\usepackage{geometry}
\geometry{a4paper, left=2.4cm, right=2.4cm, top=2.2cm, bottom=2.2cm}
\usepackage{graphicx}
\usepackage{booktabs}
\usepackage{tabularx}
\usepackage{array}
\usepackage{caption}
\usepackage{enumitem}
\usepackage{xcolor}
\usepackage[hidelinks]{hyperref}
\usepackage{xurl}   % 长 URL（如 Overleaf 分享链接）可在任意位置断行
\definecolor{ink}{RGB}{31,45,61}

% ---- 参考文献：GB/T 7714-2015（若模板不可用，改下一行为 style=numeric） ----
\usepackage[backend=biber, style=gb7714-2015, sorting=none]{biblatex}
\addbibresource{references.bib}

\linespread{1.5}
\setlength{\parindent}{2em}
\setlength{\parskip}{0pt}
\setlist{nosep, leftmargin=2.2em}
\captionsetup{font=small, labelsep=quad}
\renewcommand{\arraystretch}{1.12}

% 图表按章编号：图 2-1 / 表 3-4
\counterwithin{figure}{section}
\counterwithin{table}{section}
\renewcommand{\thefigure}{\thesection-\arabic{figure}}
\renewcommand{\thetable}{\thesection-\arabic{table}}

\begin{document}
\pagestyle{plain}

% ---------------------------------------------------------------------
% 首页（版式与课程 Overleaf 模板一致）
% ---------------------------------------------------------------------
\noindent\rule{\linewidth}{3.6pt}\par
\begin{center}
{\heiti\zihao{2}\color{ink}面向能化期货周度研究的投研数字团队智能体\par}
\vspace{3pt}
\noindent\rule{\linewidth}{1pt}\par
\vspace{5pt}
{\heiti 国家开放大学《智能体基础》结课实验报告\par}
\vspace{6pt}
{\zihao{5}
姓名：\underline{\hspace{2.2cm}}\quad 学号：\underline{\hspace{2.4cm}}\quad 专业：\underline{\hspace{2.0cm}}\quad 学习中心：\underline{\hspace{2.2cm}}\par
\vspace{3pt}
GitHub：\underline{\hspace{7.0cm}}\quad Overleaf 只读链接：\underline{\hspace{5.0cm}}\par}
\end{center}
\vspace{2pt}
"""



PREAMBLE_TEMPLATE = r"""% !TeX program = xelatex
% =====================================================================
%  面向能化期货周度研究的投研数字团队智能体（期研智团 · FuturesDesk）
%  结课实验报告 —— 适配课程 Overleaf 模板（沿用模板项目里的 config.tex 样式）
%  用法：把本文件内容整体替换模板项目中的 main.tex；把 references.bib 与
%        本目录的 7 张 png（arch.png / run.png / fig32~fig36.png）上传到
%        项目根目录（与 main.tex 同级）后点 Recompile。
%  TODO：填写首页的姓名 / 学号 / 专业 / 学习中心 / GitHub / Overleaf 只读链接。
% =====================================================================
\documentclass[UTF8,fontset=fandol,zihao=-4,linespread=1.5]{ctexart}
\input{config}

% ---- 本报告使用的宏包（config 已加载时不会重复生效） ----
\usepackage{graphicx}
\usepackage{booktabs}
\usepackage{tabularx}
\usepackage{array}
\usepackage{caption}
\usepackage{enumitem}
\usepackage{float}
\usepackage{hyperref}
\usepackage{xurl}
% ---- config 若未配置 biblatex，则补上课程要求的 GB/T 7714 配置 ----
\ifdefined\printbibliography\else
  \usepackage[backend=biber,style=gb7714-2015,sorting=none]{biblatex}
  \addbibresource{references.bib}
\fi
% ---- 图表按章编号：图 2-1 / 表 2-5 ----
\counterwithin{figure}{section}
\counterwithin{table}{section}
\renewcommand{\thefigure}{\thesection-\arabic{figure}}
\renewcommand{\thetable}{\thesection-\arabic{table}}
\captionsetup{font=small,labelsep=quad}
\setlist{nosep,leftmargin=2.2em}
\renewcommand{\arraystretch}{1.12}

\begin{document}
\pagestyle{plain}

% ---------------- 首页（沿用课程模板的版式与命令） ----------------
\noindent\rule{\linewidth}{3.6pt}\par
\begin{center}
{\heiti\zihao{2}\color{ink}面向能化期货周度研究的投研数字团队智能体\par}
\noindent\rule{\linewidth}{1pt}\par
{\heiti 国家开放大学《智能体基础》结课实验报告\par}
姓名（填写）\qquad 学号（填写）\qquad 专业（填写）\\
学习中心（填写）\\
% 将下方两个示例网址整体替换为自己的链接，Overleaf 使用只读链接。
{\small GitHub\quad\url{https://github.com/USER/REPO}\\
Overleaf\quad\url{https://www.overleaf.com/read/REPLACE}}
\end{center}
"""

def latex_table(tno: str, caption: str, rows: list[list[str]]) -> str:
    ncol = len(rows[0])
    weights = COL_W.get(tno, [1.0] * ncol)
    if len(weights) != ncol:
        weights = [1.0] * ncol
    s = sum(weights)
    specs = []
    for w in weights:
        coeff = w * ncol / s
        specs.append(r">{\hsize=%.2f\hsize\raggedright\arraybackslash}X" % coeff)
    spec = "@{}" + "".join(specs) + "@{}"
    font = r"\footnotesize" if ncol <= 4 else r"\scriptsize"
    sep = "2pt" if ncol >= 7 else ("2.5pt" if ncol >= 5 else "3.5pt")
    lines = [
        r"\begin{table}[htbp]",
        r"\centering",
        r"\caption{" + cap_inline(caption) + "}",
        font,
        r"\setlength{\tabcolsep}{" + sep + "}",
        r"\begin{tabularx}{\linewidth}{" + spec + "}",
        r"\toprule",
        " & ".join(inline(c) for c in rows[0]) + r" \\",
        r"\midrule",
    ]
    for row in rows[1:]:
        lines.append(" & ".join(inline(c) for c in row) + r" \\")
    lines += [r"\bottomrule", r"\end{tabularx}", r"\end{table}"]
    return "\n".join(lines)


def split_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def convert_body(md: str, template: bool = False, fig_prefix: str = "figures/") -> str:
    lines = md.splitlines()
    # 摘要起点 / 关键词行 / 参考文献起点
    i0 = next(i for i, l in enumerate(lines) if l.strip() == "## 摘要")
    i_kw = next(i for i, l in enumerate(lines) if l.startswith("**关键词**"))
    i_ref = next(i for i, l in enumerate(lines) if l.strip() == "## 参考文献")

    abstract_lines = [l.strip() for l in lines[i0 + 1:i_kw] if l.strip() and l.strip() != "---"]
    kw_line = lines[i_kw].strip()
    kw = kw_line.split("：", 1)[1].rstrip("*").strip() if "：" in kw_line else kw_line

    out: list[str] = []
    if template:  # 课程模板风格：居中「摘要」+ quotation/small + 独立关键词行
        out.append(r"\begin{center}\heiti 摘要\end{center}")
        out.append(r"\begin{quotation}\small")
        out.append(inline(" ".join(abstract_lines)))
        out.append(r"\end{quotation}")
        out.append(r"\noindent\textbf{关键词}\quad " + inline(kw.replace("；", "，")))
    else:
        out.append(r"\begin{abstract}")
        out.append(inline(" ".join(abstract_lines)))
        out.append(r"\par\vspace{6pt}")
        out.append(r"\noindent\textbf{关键词：}" + inline(kw))
        out.append(r"\end{abstract}")
    out.append("")

    i = i_kw + 1
    while i < i_ref:
        line = lines[i].rstrip()
        st = line.strip()
        if not st:
            i += 1
            continue
        if st == "---":
            i += 1
            continue

        # 代码块
        if st.startswith("```"):
            j = i + 1
            code = []
            while j < len(lines) and not lines[j].strip().startswith("```"):
                code.append(lines[j].rstrip())
                j += 1
            out.append("{\\small\\linespread{1.15}\\selectfont")
            out.append("\\begin{verbatim}")
            out.extend(code)
            out.append("\\end{verbatim}")
            out.append("}")
            out.append("")
            i = j + 1
            continue

        # 图片 + 下一非空行图题
        if st.startswith("!["):
            m = re.match(r"!\[[^\]]*\]\(([^)]+)\)", st)
            path = m.group(1) if m else ""
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            nxt = lines[j].strip() if j < len(lines) else ""
            mc = FIG_CAP_RE.match(nxt)
            cap = ""
            if mc:
                cap = re.sub(r"^图 \d+-\d+　", "", mc.group(1))
                j += 1
            fname, width = IMG_MAP.get(path, (Path(path).name, 0.9))
            out += [
                r"\begin{figure}[htbp]",
                r"\centering",
                r"\includegraphics[width=%.2f\linewidth]{%s%s}" % (width, fig_prefix, fname),
                r"\caption{" + cap_inline(cap) + "}",
                r"\end{figure}",
                "",
            ]
            i = j
            continue

        # 表题 + 表格
        mc = TAB_CAP_RE.match(st)
        if mc:
            tno = mc.group(2)
            cap = re.sub(r"^表 \d+-\d+　", "", mc.group(1))
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and lines[j].strip().startswith("|"):
                rows = []
                while j < len(lines) and lines[j].strip().startswith("|"):
                    row = split_row(lines[j])
                    if not all(re.fullmatch(r":?-+:?", c) for c in row if c != ""):
                        rows.append(row)
                    j += 1
                out.append(latex_table(tno, cap, rows))
                out.append("")
                i = j
                continue

        # 标题
        if st.startswith("#### "):
            out.append(r"\subsubsection*{" + inline(st[5:].strip()) + "}")
            out.append("")
            i += 1
            continue
        if st.startswith("### "):
            t = re.sub(r"^\d+(?:\.\d+)*\s+", "", st[4:].strip())
            out.append(r"\subsection{" + inline(t) + "}")
            out.append("")
            i += 1
            continue
        if st.startswith("## "):
            t = re.sub(r"^\d+\s+", "", st[3:].strip())
            out.append(r"\section{" + inline(t) + "}")
            out.append("")
            i += 1
            continue

        # 无序列表
        if re.match(r"^[-*]\s+", st):
            out.append(r"\begin{itemize}[leftmargin=1.6em]")
            while i < i_ref and re.match(r"^[-*]\s+", lines[i].strip()):
                item = re.sub(r"^[-*]\s+", "", lines[i].strip())
                out.append(r"  \item " + inline(item))
                i += 1
            out.append(r"\end{itemize}")
            out.append("")
            continue

        # 有序列表
        if re.match(r"^\d+\.\s+", st):
            out.append(r"\begin{enumerate}[leftmargin=2.0em]")
            while i < i_ref and re.match(r"^\d+\.\s+", lines[i].strip()):
                item = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                out.append(r"  \item " + inline(item))
                i += 1
            out.append(r"\end{enumerate}")
            out.append("")
            continue

        # 其余：单行段落
        out.append(inline(st))
        out.append("")
        i += 1

    out.append(r"\clearpage")
    out.append(r"\nocite{*}")
    out.append(r"\printbibliography[title={参考文献}]")
    out.append("")
    out.append(r"\end{document}")
    return "\n".join(out)


def main() -> None:
    global FOOTNOTES
    md = (DOCS / "实验报告.md").read_text(encoding="utf-8")
    FOOTNOTES = {m.group(1): m.group(2).strip()
                 for m in re.finditer(r"^\[\^([\w-]+)\]:\s*(.+)$", md, flags=re.M)}
    print("footnotes loaded:", len(FOOTNOTES))

    # ---------- (A) 独立工程（自带完整导言区，New Project 直接上传） ----------
    body = convert_body(md)
    OUT.mkdir(parents=True, exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)
    (OUT / "main.tex").write_text(PREAMBLE + "\n" + body + "\n", encoding="utf-8")
    (OUT / "references.bib").write_text(BIB, encoding="utf-8")
    for src_rel, (fname, _w) in IMG_MAP.items():
        src = DOCS / src_rel
        if not src.exists():
            raise FileNotFoundError(src)
        shutil.copy2(src, FIG / fname)

    readme = """# Overleaf 工程说明（期研智团 · FuturesDesk 实验报告）

本目录是可直接上传 Overleaf 的 XeLaTeX 工程：

| 文件 | 说明 |
| --- | --- |
| `main.tex` | 报告主文件（XeLaTeX + ctex + biblatex GB/T 7714） |
| `references.bib` | 11 条参考文献（Biber 管理，正文用 `\\cite` 引用） |
| `figures/arch.png` | 图 2-1 系统架构图 |
| `figures/run.png` | 图 3-1 主场景运行截图（也可放到老师模板根目录） |
| `figures/fig32.png` ~ `fig36.png` | 图 3-2 ~ 图 3-6 |

## 上传步骤

1. Overleaf → **New Project → Upload Project**，上传 `futures-desk-agent_Overleaf实验报告.zip`（或本目录压缩包）；
2. 左上角 Menu → **Compiler 选 XeLaTeX**，点 **Recompile**（Biber 会自动运行；若没自动跑，在日志里点 "Run Biber" 再 Recompile 两次）；
3. 填写首页的姓名 / 学号 / 专业 / 学习中心 / GitHub 链接 / Overleaf 只读链接（`main.tex` 顶部第 16 行附近有 `TODO` 注释）；
4. 下载 PDF 核对：**正文（第 1 页标题到第 4 章结束）≤ 16 页**，参考文献另起一页。

## 若老师给了 Agent-Final-Report 模板

- 不要覆盖模板的 `main.tex` 结构，只把本工程 `main.tex` 中 `\\begin{document}` 到 `\\end{document}` 之间的内容（含 `\\begin{center}` 首页块）粘贴进模板对应位置；
- 把 `figures/` 下 7 张图与 `references.bib` 一起上传到模板根目录；
- 模板若已有标题页/个人信息表，删掉粘贴内容里的首页块，把个人信息填进模板表格；
- 模板若没有 `biblatex`，保留本工程的 `\\usepackage[...]{biblatex}` 与 `\\addbibresource{references.bib}` 两行即可。

## 常见问题

- **找不到 `gb7714-2015.bbx`**：把 `\\usepackage[backend=biber, style=gb7714-2015, sorting=none]{biblatex}` 改成 `style=numeric`（Overleaf 全量 TeX Live 一般自带 gb7714-2015）；
- **页数超了**：优先把 `\\includegraphics` 的宽度系数改小（如 0.96→0.86）、表格字体已是最小档（`\\scriptsize`）；或删减 3.5 偏差分析与 4.2/4.3 的条目；
- **字体**：用 `fontset=fandol` 是为了在 Overleaf 上用 Fandol 宋体/黑体，无需上传本地字体；本机用 TeX Live 编译时会自动用系统字体。
"""
    (OUT / "README_Overleaf.md").write_text(readme, encoding="utf-8")

    # 打 zip（独立工程：Overleaf Upload Project 用）
    zpath = ROOT.parent / "futures-desk-agent_Overleaf实验报告.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(OUT.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(OUT).as_posix())
    print("built", OUT / "main.tex", (OUT / "main.tex").stat().st_size, "bytes")
    print("zip", zpath, round(zpath.stat().st_size / 1024), "KB")

    # ---------- (B) 适配课程模板（沿用模板 config.tex，仅替换 main.tex + 上传文件） ----------
    tdir = DOCS / "overleaf_template"
    if tdir.exists():
        shutil.rmtree(tdir)
    tdir.mkdir(parents=True)
    tbody = convert_body(md, template=True, fig_prefix="")
    (tdir / "main.tex").write_text(PREAMBLE_TEMPLATE + "\n" + tbody + "\n", encoding="utf-8")
    (tdir / "references.bib").write_text(BIB, encoding="utf-8")
    for src_rel, (fname, _w) in IMG_MAP.items():
        shutil.copy2(DOCS / src_rel, tdir / fname)

    treadme = r"""# 适配课程 Overleaf 模板的替换说明

你的 Overleaf 项目（`智能体基础课程结课实验报告`）里有 `config.tex`、`main.tex`、`README.md`、`references.bib`。
本目录是**只替换内容**的一组文件，保留模板的 `config.tex` 与版式：

| 本目录文件 | 在 Overleaf 项目中的操作 |
| --- | --- |
| `main.tex` | 全选替换项目里 `main.tex` 的全部内容 |
| `references.bib` | 全选替换项目里 `references.bib` 的全部内容 |
| `arch.png` / `run.png` / `fig32.png` ~ `fig36.png` | 点文件树左上角 Upload，上传到项目根目录（与 `main.tex` 同级，不要建文件夹） |

## 操作步骤

1. 在 Overleaf 打开项目 → 左侧 `main.tex` → 全选（Ctrl+A）→ 粘贴本目录 `main.tex` 全部内容；
2. 左侧 `references.bib` → 全选替换为本目录 `references.bib`；
3. 文件树左上角 Upload → 一次选 7 张 png 上传（`arch.png`、`run.png`、`fig32.png`、`fig33.png`、`fig34.png`、`fig35.png`、`fig36.png`）；
4. 右上角 **Recompile**（编译器保持模板的 XeLaTeX；参考文献自动跑 Biber，若提示 Biber 未运行，在日志里点 "Run Biber" 后再 Recompile）；
5. 在 `main.tex` 首页把「姓名（填写）/ 学号（填写）/ 专业（填写）/ 学习中心（填写）/ GitHub 链接 / Overleaf 只读链接」替换成你的信息；
6. 下载 PDF 核对：正文（首页到第 4 章结束）≤ 16 页，参考文献另起一页。

## 说明

- 正文结构按模板 outline：1 引言；2 智能体设计与实现（2.1 需求分析 / 2.2 系统总体架构 / 2.3 核心技术与功能实现）；3 实验与结果分析（3.1 实验环境 / 3.2 系统运行与效果展示 / 3.3 测试结果与分析）；4 总结与展望；参考文献。
- 若日志报 `gb7714-2015.bbx not found`：把 `main.tex` 里 biblatex 回退块中的 `style=gb7714-2015` 改 `style=numeric`（若 `config.tex` 已配置 biblatex，则无需改动）。
- 若 `config.tex` 已经加载了 `caption` / `tabularx` 等宏包，重复的 `\usepackage` 会自动跳过；若出现 `Command ... already defined` 之类报错，把报错行发我即可。
"""
    (tdir / "README_替换说明.md").write_text(treadme, encoding="utf-8")

    tzip = ROOT.parent / "futures-desk-agent_Overleaf模板文件.zip"
    with zipfile.ZipFile(tzip, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(tdir.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(tdir).as_posix())
    print("template main.tex", (tdir / "main.tex").stat().st_size, "bytes | zip", tzip, round(tzip.stat().st_size / 1024), "KB")


if __name__ == "__main__":
    main()
