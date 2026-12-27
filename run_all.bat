@echo off
chcp 65001 >nul
set PYTHONUTF8=1
rem ===========================================================================
rem  期研智团 · FuturesDesk —— 终端全流程运行脚本（Windows CMD / PowerShell）
rem  用法：在项目目录下执行  run_all.bat
rem ===========================================================================
cd /d "%~dp0"
if "%PYTHON%"=="" (set PY=python) else (set PY=%PYTHON%)

echo ==============================================================================
echo  期研智团 · FuturesDesk - 终端全流程运行
echo ==============================================================================

echo.
echo === [1/7] 重置记忆库 ===
%PY% main.py reset-memory

echo.
echo === [2/7] 重新生成合成行情数据与金标准 ===
%PY% scripts\make_market_data.py
%PY% scripts\make_golden.py

echo.
echo === [3/7] 单元测试（16 个） ===
%PY% -m unittest discover -s tests -v

echo.
echo === [4/7] 主场景：能化周报（完整 ReAct 轨迹） ===
%PY% main.py run "生成 2026-12-18 能化周报：5 家机构观点对比、矛盾挖掘与交易机会"

echo.
echo === [5/7] 场景二：HDPE 基差扫描 ===
%PY% main.py run "HDPE 五个细分类基差强弱排序与套利机会" --brief

echo.
echo === [5/7] 场景三：上周策略复盘 ===
%PY% main.py run "上周给的策略这周表现如何？做一次复盘" --brief

echo.
echo === [5/7] 场景四：知识问答 ===
%PY% main.py run "基差走到什么分位算强？HDPE 膜料现在处于什么位置？" --brief

echo.
echo === [6/7] 工具清单与记忆库 ===
%PY% main.py tools
%PY% main.py memory

echo.
echo === [7/7] 评估套件 ===
%PY% main.py eval

echo.
echo 全部完成。产物见 outputs\ 目录。
if /i not "%~1"=="--nopause" pause
