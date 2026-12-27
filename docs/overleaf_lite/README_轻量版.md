# Overleaf 轻量版说明（Free 套餐编译超时用）

与 `docs/overleaf/` 内容完全相同，只做两处减负：

1. 参考文献不用 biblatex + Biber，改为文末 `thebibliography`（11 条，仍是 GB/T 7714 顺序编码风格，正文 `\cite{}` 不变）；
2. 7 张图缩到 1400 px 宽、192 色，总体积从约 3.8 MB 降到约 0.8 MB。

用法：Overleaf 首页 → New Project → Existing project (.zip) → 选本压缩包；
打开后 Settings → Compiler → XeLaTeX → Recompile。
