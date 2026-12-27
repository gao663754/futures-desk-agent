# -*- coding: utf-8 -*-
"""配置加载：默认值 <- config.yaml（可选） <- 环境变量。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class LLMConfig:
    mode: str = "auto"                 # auto（有 key 则在线，否则离线）| offline | api（OpenAI 兼容接口）
    base_url: str = "https://api.deepseek.com/v1"
    api_key: str = ""
    model: str = "deepseek-chat"
    temperature: float = 0.2
    max_tokens: int = 1200
    timeout: int = 90


@dataclass
class MemoryConfig:
    db_path: str = "data/memory/memory.db"
    max_working_chars: int = 5000
    top_k: int = 4


@dataclass
class AppConfig:
    llm: LLMConfig = field(default_factory=LLMConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    data_dir: str = "data"
    output_dir: str = "outputs"
    week_end: str = "2026-12-18"
    report_date: str = "20261218"
    account_equity: float = 5_000_000.0     # 模拟账户权益（元）
    risk_per_trade: float = 0.01            # 单笔风险 1%
    web_host: str = "127.0.0.1"
    web_port: int = 8765

    # ---- 路径工具 ----
    @property
    def data_path(self) -> Path:
        return ROOT / self.data_dir

    @property
    def out_path(self) -> Path:
        return ROOT / self.output_dir

    @property
    def db_file(self) -> Path:
        return ROOT / self.memory.db_path


def _apply_yaml(cfg: AppConfig, path: Path) -> None:
    if not path.exists():
        return
    try:
        import yaml  # type: ignore
    except Exception:
        return
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return
    llm = raw.get("llm") or {}
    for k in ("mode", "base_url", "api_key", "model"):
        if llm.get(k):
            setattr(cfg.llm, k, str(llm[k]))
    for k in ("temperature", "max_tokens", "timeout"):
        if llm.get(k) is not None:
            setattr(cfg.llm, k, type(getattr(cfg.llm, k))(llm[k]))
    mem = raw.get("memory") or {}
    for k in ("db_path", "max_working_chars", "top_k"):
        if mem.get(k) is not None:
            setattr(cfg.memory, k, type(getattr(cfg.memory, k))(mem[k]))
    for k in ("data_dir", "output_dir", "week_end", "report_date"):
        if raw.get(k):
            setattr(cfg, k, str(raw[k]))


def _apply_env(cfg: AppConfig) -> None:
    env = os.environ
    if env.get("FUTURES_DESK_MODE"):
        cfg.llm.mode = env["FUTURES_DESK_MODE"].strip().lower()
    if env.get("FUTURES_DESK_API_KEY"):
        cfg.llm.api_key = env["FUTURES_DESK_API_KEY"].strip()
    base = env.get("FUTURES_DESK_BASE_URL") or env.get("FUTURES_DESK_API_BASE")   # 兼容别名
    if base:
        cfg.llm.base_url = base.strip()
    if env.get("FUTURES_DESK_MODEL"):
        cfg.llm.model = env["FUTURES_DESK_MODEL"].strip()
    if env.get("DEEPSEEK_API_KEY") and not cfg.llm.api_key:
        cfg.llm.api_key = env["DEEPSEEK_API_KEY"].strip()
    # 未显式指定 mode（auto）时：配置了 key 就进在线模式，否则离线
    if cfg.llm.mode == "auto" or (cfg.llm.api_key and env.get("FUTURES_DESK_MODE", "").lower() == "auto"):
        cfg.llm.mode = "api" if cfg.llm.api_key else "offline"


def load_config(config_file: str | os.PathLike | None = None) -> AppConfig:
    cfg = AppConfig()
    path = Path(config_file) if config_file else ROOT / "config.yaml"
    _apply_yaml(cfg, path)
    _apply_env(cfg)
    if cfg.llm.mode not in ("offline", "api"):
        cfg.llm.mode = "offline"
    if cfg.llm.mode == "api" and not cfg.llm.api_key:
        cfg.llm.mode = "offline"
    return cfg
