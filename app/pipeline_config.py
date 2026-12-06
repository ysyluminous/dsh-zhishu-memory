"""Agentic 管线配置层（A2 消费，A1 先落配置）。

把预算、合并窗口、复核阈值、尝试上限、工具白名单、增量水位列收口到一处，
避免 A2 在代码里散落硬编码。来源优先级：环境变量 > 面板设置 > 默认值。

预算口径与 `nightly_runner.budget_left()` 一致（每用户每日 token 上限），
超限转 pending 并记原因，**不静默丢弃**。
增量口径：按 `mem.entity_registry.lifecycle_cols` 判断每个实体可用水位列，
管线只处理水位之后的新内容（A2 实现，这里只定配置形状）。
"""
from __future__ import annotations

import json
import os
import pathlib
from typing import Any

from .config import _setting, DATA_DIR

VALID_MODES = ("event", "nightly", "fallback")
SWITCH_PATH = pathlib.Path(DATA_DIR) / "pipeline" / "switch.json"


def mode() -> str:
    """管线模式：event=只用事件管线；nightly=只用旧批处理；fallback=事件为主、批处理兜底。"""
    env = os.getenv("MEM_PIPELINE_MODE")
    if env in VALID_MODES:
        return env
    try:
        m = json.loads(SWITCH_PATH.read_text(encoding="utf-8")).get("mode")
    except Exception:
        m = None
    return m if m in VALID_MODES else "fallback"


def set_mode(m: str) -> dict:
    if m not in VALID_MODES:
        raise ValueError(f"mode 只能是 {VALID_MODES}")
    SWITCH_PATH.parent.mkdir(parents=True, exist_ok=True)
    SWITCH_PATH.write_text(json.dumps({"mode": m, "updated_at": __import__("datetime").datetime.now().isoformat()},
                                      ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "mode": m, "path": str(SWITCH_PATH)}

# 默认值（账号主 2026-12-05 确认「按你说的做，可以设置预算，支持增量」）
DEFAULTS: dict[str, Any] = {
    "daily_token_budget": 200_000,   # 每用户每日 token 上限
    "per_job_token_limit": 8_000,    # 单 job token 上限
    "merge_window_sec": 300,         # 事件合并窗口（秒）
    "review_threshold": 0.6,         # 置信度 < 该值 → 人工复核
    "max_attempts": 2,               # 单 job 最大尝试次数
    "tool_whitelist": [
        "read_source", "write_extract", "link_graph",
        "obs_act", "verify_citation", "request_review",
    ],
    "incremental_watermark_col": "",  # 为空时按 entity_registry.lifecycle_cols 自动选
    "nightly_fallback": True,         # 批处理兜底保留
}

_COERCE = {
    "daily_token_budget": int,
    "per_job_token_limit": int,
    "merge_window_sec": int,
    "review_threshold": float,
    "max_attempts": int,
    "nightly_fallback": lambda v: str(v).strip().lower() in ("1", "true", "yes", "on"),
}


def get(key: str, default: Any = None) -> Any:
    if key not in DEFAULTS and default is None:
        return None
    env = os.getenv(f"MEM_PIPELINE_{key.upper()}")
    if env not in (None, ""):
        return _COERCE.get(key, str)(env)
    panel = _setting(f"pipeline_{key}")
    if panel not in (None, ""):
        return _COERCE.get(key, str)(panel)
    return DEFAULTS.get(key, default)


def all() -> dict[str, Any]:
    return {k: get(k) for k in DEFAULTS}
