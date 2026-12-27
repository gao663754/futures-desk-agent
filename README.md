# 期研智团 · FuturesDesk —— 期货投研多智能体数字团队

> 课程结课实验（智能体基础 / 大模型技术原理与实战）｜自拟课题：**期货研究方向多智能体应用**
> 一句话：把"读研报 → 对数据 → 挖分歧 → 给策略 → 挑毛病 → 写报告 → 做复盘"这条期货研究所的周度工作流，交给一个由 7 个岗位组成的数字团队自动完成。

---

## 1. 选题定位

期货研究所每周要做四件事：读 5 家以上机构周报、把观点整理成对比矩阵、找出机构之间的分歧与预期差、结合基差/月差/库存给出可执行的策略并写成一封周报。这套工作**重复度高、格式固定、但判断需要经验**，非常适合用智能体承接。

本项目不是"调一次大模型写一篇研报"，而是把研究所的工作方法拆成**岗位 + 工具 + 记忆 + 流程**：

| 智能体岗位 | 承担的环节 | 用到的工具 |
| --- | --- | --- |
| 规划智能体 Planner | 意图识别 → 任务分解为 DAG → 失败重试/降级重规划 | —（规划逻辑内建） |
| 研报抽取员 Extractor | 感知：读取机构周报，抽取方向/强度/逻辑标签/关键价位 | `list_reports` `read_report` `extract_views` |
| 数据研究员 DataAnalyst | 复盘对账 + 行情/基差/月差/价差/库存取数 | `compute_recap` `hdpe_scan` `basis_query` `calendar_spread` `pair_spread` `fundamental_snapshot` `market_quote` |
| 策略研究员 Strategist | 跨机构对比 → 数据验证 → 矛盾挖掘 → 生成交易机会 | `compare_views` `evidence_matrix` `find_contradictions` `find_opportunities` |
| 风控官 Critic | 反方质询：止损、盈亏比、证据背离、拥挤度、复盘惩罚、可执行性 | `critique_opportunities` `position_size` |
| 报告撰写员 Writer | 生成 SVG 图表并组装 HTML 研报 | `make_chart` `export_report` |
| 复盘研究员 Reviewer | 上期策略逐条对账、归因、经验写回长期记忆 | `compute_recap` `recall_memory` `rag_search` `save_fact` |
| 研究助理 QA | 知识库 + 历史记忆的带出处问答 | `rag_search` `recall_memory` `get_preferences` |

共 **7 个智能体岗位（另加总控编排）+ 22 个工具**。

## 2. 智能体核心能力映射

| 核心能力 | 本项目的落地 |
| --- | --- |
| **感知** | 读取 `.md/.txt/.pdf` 机构周报并结构化抽取观点（规则抽取器 34/34 准确）；行情/库存/开工多源数据接入 |
| **思考** | ReAct 循环（思考→行动→观察）；任务规划与分解（DAG）；四因子数据验证；矛盾挖掘（方向对立/论据冲突/价位重叠）；风控反方质询 |
| **行动** | 22 个带 JSON Schema 的工具：基差、月差、跨品种价差、HDPE 细分类强度扫描、机会生成、仓位计算、SVG 图表、HTML 研报导出 |
| **记忆** | 四层记忆：工作记忆（上下文压缩）、情节记忆（SQLite，历史结论与策略，可按 query 检索）、语义记忆（知识库 BM25 检索）、程序性记忆（研究员偏好：写作风格/风险约束/关注品种） |

## 3. 课程技术覆盖

| 课程技术 | 实现位置 |
| --- | --- |
| 提示词工程 | `src/agents/*.py` 中每个岗位的 `duty` 职责提示、ReAct 系统提示（`src/core/react.py`）、结构化 JSON 输出协议 |
| 工具调用 | `src/core/registry.py`（Schema 描述、参数校验与类型转换、异常隔离、耗时统计）+ `src/tools/` |
| ReAct 模式 | `src/core/react.py` 统一循环：在线 `ApiLLM` 与离线 `OfflineLLM` 共用同一循环体 |
| 任务规划与分解 | `src/agents/planner.py`（意图识别 + DAG 计划）、`src/orchestrator.py`（按依赖执行、失败重试、降级继续） |
| 记忆机制 | `src/memory/`（`working.py` `store.py` `semantic.py` `textutil.py` BM25） |
| 多智能体协作 | 共享黑板（`core/blackboard.py`）+ 岗位分工 + 风控独立复核（策略研究员与风控官"对抗式"协作） |
| 可观测/追踪 | `src/tracing.py` 事件总线：agent_start / thought / tool_call / tool_result / final / memory 全链路事件，CLI 打印 + Web SSE 实时推送 |

## 4. 系统架构

```
                    ┌──────────────────────────── 研究员（自然语言需求）────────────────────────────┐
                    │                                                                               │
             ┌──────▼──────┐      ┌──────────────┐      ┌──────────────┐      ┌──────────────┐
             │ 规划智能体   │─────▶│  编排器 DAG   │─────▶│  共享黑板     │◀────▶│  事件总线     │──▶ CLI / Web(SSE)
             │ 意图+任务分解│      │ 重试/降级     │      │ 中间结论      │      │ 全链路可观测  │
             └─────────────┘      └──────┬───────┘      └──────────────┘      └──────────────┘
                                       │ 调度
        ┌──────────────┬───────────────┼───────────────┬──────────────┬──────────────┐
        ▼              ▼               ▼               ▼              ▼              ▼
   研报抽取员 ──▶ 数据研究员 ──▶ 策略研究员 ──▶ 风控官 ──▶ 报告撰写员      复盘研究员 / 研究助理
        │              │               │               │              │
        └──────────────┴───────┬───────┴───────────────┴──────────────┘
                               ▼
                 ┌──────────────────────────────┐
                 │ 工具层 22 个（JSON Schema）    │
                 │ 行情·基差·月差·价差·库存       │
                 │ 研报解析·观点对比·矛盾·机会     │
                 │ 复盘·记忆·图表·报告·仓位        │
                 └──────────────┬───────────────┘
                               ▼
      ┌────────────────────────────────────────────────────────────────┐
      │ 记忆层：工作记忆(上下文压缩) / 情节记忆(SQLite) / 语义记忆(BM25) / 程序性记忆(偏好) │
      └────────────────────────────────────────────────────────────────┘
                               ▲
                 ┌─────────────┴─────────────┐
                 │ 双大脑：ApiLLM（OpenAI 兼容）│
                 │        OfflineLLM（确定性推理桩，同协议）│
                 └───────────────────────────┘
```

### 两种大脑，同一套协议

- `ApiLLM`：任何 OpenAI 兼容接口（DeepSeek / Qwen / 智谱 / OpenAI），按 ReAct JSON 协议输出 `{"thought":..., "action":..., "action_input":{...}}` 或 `{"final_answer":...}`。
- `OfflineLLM`：**离线确定性推理桩**。各岗位把"推理剧本"注册到自己的 tag 上，产出与在线模式**完全一致的 JSON 动作**，因此循环体、工具调用、黑板写入、事件追踪、报告渲染全部复用同一份代码。不需要 API Key 就能完整演示与回归测试；接入真实模型只需改 `config.yaml`。

## 5. 快速开始

### 5.1 一键终端全流程（推荐首次体验）

```bash
cd futures-desk-agent
bash run_all.sh              # Git Bash / WSL：重置记忆 → 数据 → 单测 → 4 个场景 → 工具/记忆 → 评估（约 10 秒）
bash run_all.sh --shots      # 额外重新生成 docs/screenshots/ 截图（需要本机 Edge/Chrome）
run_all.bat                  # Windows CMD / 双击：同样流程（不含截图）
```

完整终端输出留档在 `docs/终端运行全记录.txt`（约 540 行，含单元测试、93 条 ReAct 事件、评估报告；留档时为 16 项测试，现为 17 项）。
脚本支持 `PYTHON=/path/to/python bash run_all.sh` 指定解释器。

### 5.2 报告与截图材料

| 文件 | 说明 |
| --- | --- |
| `docs/实验报告.md` | 按课程要求重写的正式报告：首页（题目/个人信息/两个链接占位）+ 摘要与关键词 + 第 1 章引言 + 第 2 章设计与实现 + 第 3 章实验与结果分析 + 第 4 章总结与展望 + 参考文献（GB/T 7714）。正文目标 ≤ 16 页（A4、宋体小四、1.5 倍行距） |
| `docs/run.png` | 主场景运行截图（报告图 3-1），可上传到 Overleaf 模板根目录后重新编译 |
| `docs/screenshots/arch.png` / `arch.svg` | 系统架构图（报告图 2-1，由 `scripts/make_arch_diagram.py` 生成） |
| `docs/screenshots/steps/` | 21 张终端运行截图按步骤拆分后的 27 张图片（`stepXX_*.png`） |
| `docs/运行记录与截图.md` | 截图与步骤 1–12 的逐一对照（补充材料） |
| `docs/实验报告_详细版备份.md` | 重写前的长版报告（原「五、实验步骤」12 步与全部细节保留作备份） |
| `docs/overleaf/` | **Overleaf 工程**：`main.tex`（XeLaTeX + ctex + biblatex GB/T 7714，A4/宋体小四/1.5 倍行距；正文 11 处 `\footnote` 页脚引注）+ `references.bib` + `figures/` 7 张图 + `README_Overleaf.md`。由 `python scripts/build_overleaf.py` 从 `docs/实验报告.md` 同源生成（改完 md 重跑脚本即可） |
| `futures-desk-agent_Overleaf实验报告.zip` | Overleaf 上传包：New Project → Upload Project 后，Compiler 选 **XeLaTeX**，点 Recompile（Biber 自动跑） |
| `docs/overleaf_template/` | **适配老师 Overleaf 模板**（项目含 `config.tex` / `main.tex` / `references.bib`）：把这里的 `main.tex`、`references.bib` 整份替换模板同名文件，再把 7 张根目录 png（`arch.png`、`run.png`、`fig32~fig36.png`）上传到项目根目录即可；`main.tex` 沿用模板的 `\input{config}`、首页版式（`\heiti\zihao{2}\color{ink}`、`\rule`、摘要 `quotation`）与 structure（1 引言 / 2 智能体设计与实现 2.1 需求分析 2.2 系统总体架构 2.3 核心技术与功能实现 / 3 实验与结果分析 3.1 实验环境 3.2 系统运行与效果展示 3.3 测试结果与分析 / 4 总结与展望） |
| `futures-desk-agent_Overleaf模板文件.zip` | `docs/overleaf_template/` 的压缩包（含 `README_替换说明.md`：一步步替换/上传说明） |
| `docs/overleaf_lite/` · `futures-desk-agent_Overleaf轻量版.zip` | **Overleaf 轻量版**（Free 套餐编译超时用）：去掉 biblatex/Biber，文末改 `thebibliography`（11 条），7 张图压到 1400 px/192 色（3.8 MB→1.3 MB）；`New Project → Existing project (.zip)` 上传后 Compiler 选 XeLaTeX |
| `docs/参考文献核对与引用对照.md` | 11 条参考文献逐条核对表（是否编造、改了什么）+ 正文脚注落点（每条文献对应哪一句） |

### 5.2 分步命令

```bash
# 1) 运行环境：Python 3.10+，核心功能零第三方依赖（PyYAML 可选）
pip install -r requirements.txt        # 可选：pyyaml；读取 PDF 周报再装 pdfplumber

# 2) 生成合成行情数据与金标准（仓库已带，可重跑复现）
python scripts/make_market_data.py
python scripts/make_golden.py

# 3) 一条命令看完整团队协作（离线模式，无需任何 Key）
python main.py run "生成 2026-12-18 能化周报：5 家机构观点对比、矛盾挖掘与交易机会"
python main.py run "HDPE 五个细分类基差强弱排序与套利机会"
python main.py run "上周给的策略这周表现如何？做一次复盘"
python main.py run "基差走到什么分位算强？HDPE 膜料现在处于什么位置？"

# 4) 可视化界面（推荐演示用）
python main.py web                     # http://127.0.0.1:8765

# 5) 评估与测试
python main.py eval                    # 输出 outputs/eval_report.md
python -m unittest discover -s tests -v
```

### 接入真实大模型（在线模式）

```bash
# 方式 A：环境变量
set FUTURES_DESK_MODE=api
set FUTURES_DESK_API_KEY=sk-xxxx
set FUTURES_DESK_BASE_URL=https://api.deepseek.com
set FUTURES_DESK_MODEL=deepseek-chat

# 方式 B：复制 config.yaml.example 为 config.yaml 并填写 llm.api_key / model
```

## 6. 命令行

| 命令 | 说明 |
| --- | --- |
| `bash run_all.sh [--shots]` | **一键全流程**：重置记忆 → 生成数据 → 单测 → 4 个场景 → 工具/记忆 → 评估（`run_all.bat` 为 Windows 版） |
| `python main.py run "<需求>" [--task weekly\|hdpe\|recap\|qa] [--quiet] [--brief]` | 运行一次研究任务：默认打印完整 ReAct 轨迹；`--quiet` 隐藏工具返回；`--brief` 只输出结果摘要（脚本化用） |
| `python main.py demo all` | 依次演示 4 个场景（周报 / HDPE / 复盘 / 问答） |
| `python main.py web` | 启动可视化界面（SSE 实时轨迹 + 记忆面板 + 报告预览） |
| `python main.py eval` | 运行评估：抽取准确率、工具断言、端到端、记忆消融 |
| `python main.py tools` | 列出全部工具与参数 |
| `python main.py memory` | 查看记忆库（偏好 / 情节 / 事实 / 知识库统计） |
| `python main.py chat` | 交互式多轮对话（`/memory` `/reset` `/quit`） |
| `python main.py reset-memory` | 删除 `memory.db`，下次运行从 `seed.json` 重建 |

## 7. 目录结构

```
futures-desk-agent/
├── main.py                     # CLI 入口
├── config.yaml.example         # 配置样例（复制为 config.yaml）
├── requirements.txt
├── src/
│   ├── config.py               # 配置（默认值 ← yaml ← 环境变量）
│   ├── domain.py               # 品种、方向词典、逻辑标签、互斥标签对
│   ├── llm.py                  # ApiLLM / OfflineLLM / scripted 剧本 / ReAct JSON 解析
│   ├── tracing.py              # 事件总线 + CLI 打印器
│   ├── market.py               # 行情数据访问层（基差/月差/价差/HDPE 扫描/库存）
│   ├── deliver.py              # HTML 研报模板（含 CSS、卡片、表格）
│   ├── orchestrator.py         # 总控：规划→调度→重试降级→记忆归档
│   ├── eval.py                 # 评估套件
│   ├── core/                   # registry.py（工具注册表） blackboard.py react.py（ReAct 基类）
│   ├── memory/                 # working / store(SQLite) / semantic(BM25) / textutil
│   ├── tools/                  # registry 装配 + reports(抽取) analysis(对比/矛盾/机会/质询/复盘) charts(SVG)
│   ├── agents/                 # planner / extractor / data_analyst / strategist / critic / writer / reviewer / qa
│   └── web/                    # server.py（ThreadingHTTPServer + SSE） static/index.html
├── data/
│   ├── market/                 # 合成行情：期货日线、现货、HDPE 细分类、库存、开工
│   ├── reports/20261218/       # 5 家（虚构）机构周报
│   ├── knowledge/              # 研究框架 / 品种手册 / 风控规则 / 写作规范 / 上周复盘
│   ├── eval/golden_views.json  # 观点抽取金标准（34 条）
│   └── memory/seed.json        # 长期记忆种子（偏好 + 事实 + 上周策略）
├── scripts/                    # 数据生成、金标准生成、截图脚本、架构图生成（make_arch_diagram.py）
├── tests/test_agent.py         # 17 个单元/集成测试（含在线通道 Mock 与配置自动切换）
├── outputs/                    # 运行时产物：研报 HTML、SVG 图表、评估报告
├── run_all.sh  run_all.bat     # 终端一键全流程脚本（详见 5.1）
├── docs/                       # 实验报告（课程模板）、详细版备份、运行记录与截图、run.png、选题申报书、演示脚本、screenshots/
└── README.md
```

## 8. 数据说明（重要）

- **全部数据为课程演示用合成数据**：9 个能化品种 125 个交易日的期货/现货价格、HDPE 五个细分类现货、7 项周度库存、6 项开工/日产，以及 5 家**虚构机构**（华期期货研究所、东岚期货能化组、中衍投研、南岭期货研究所、磐石资管商品组）的周报文本，机构名称与观点均为虚构，不构成任何投资建议。
- 数据由 `scripts/make_market_data.py` 以固定种子生成，**可完全复现**；行情锚点按"本周能化市场剧本"设定（甲醇/苯乙烯/尿素强、聚烯烃弱、HDPE 膜料一枝独秀），使智能体的分析结论有明确、可检验的落点。
- 替换为真实数据：把 `data/market/*.csv` 换成真实行情（如 AkShare / Wind / iFinD 导出）、把 `data/reports/20261218/` 换成真实周报文本，工具层与智能体无需改动。

## 9. 评估摘要（`python main.py eval`）

| 维度 | 结果 |
| --- | --- |
| 观点抽取 | 34 条观点方向五分类准确率 **100%**；关闭结论句识别后退化到 58.8%（消融）；止损价位 100%、目标价位 92.3% |
| 工具层 | 22 条断言全部通过（基差/月差/价差计算、分位、扫描排序、仓位公式、复盘盈亏、报告导出…） |
| 端到端 | 4 个场景全部成功；确定性复现通过；单次周报 5 个智能体 / 28 步 ReAct / 23 次工具调用 / 约 20ms |
| 记忆 | 知识库检索 hit@3 = 6/6；情节记忆召回命中；**消融**：保留复盘记忆时 L-PP 价差机会被扣 10 分并附加"等待确认"条件（65 分），清空记忆后为 75 分且无条件 |
| 在线通道 | 本地 Mock 服务回归 ApiLLM 的 HTTP 协议与 ReAct 闭环（2 步）通过；实机 `deepseek-chat` 问答场景 4 步 / 3 次工具调用 / 7.8 s 给出带出处答案 |
| 单元测试 | 17/17 通过（`python -m unittest discover -s tests`；新增「仅设 API Key 自动切在线」用例） |

详细结果见 `outputs/eval_report.md`。

## 10. 已知局限与扩展方向

1. **离线与在线不是同等智能**：离线剧本保证流程与结论可复现，适合演示/评测；在线模式的推理质量取决于模型，需配置有效 Key 后使用。两种模式产出的结构化结果（观点、机会、评级）格式完全一致。
2. **研报感知以文本为主**：当前支持 md/txt/pdf 文本；图表截图/研报图片的视觉理解（多模态）尚未接入，可扩展为"PDF 页面截图 → VLM 抽取图表数据"。
3. **数据为合成数据**：结论的"正确性"仅指标方法一致，不代表真实市场判断。
4. **可扩展**：新增品种只需在 `domain.py`/`market.py` 加映射与数据；新增岗位继承 `ReActAgent` 并注册剧本即可；把 `data/reports` 接入定时抓取即可变成每日/每周自动运行的数字员工。
