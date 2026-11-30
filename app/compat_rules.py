"""通道端规则库（2026-11-30 用户定）。

为什么有这个模块：兼容 AI 页原来只有「一份提示词」，改一次要整体重写，
无法增量管理，也看不到哪条规则生效。本模块把提示词拆成「多条规则」，
支持在 panel 新建 / 删除 / 在线编辑 / 启停，拼装时按 order 合成为一份文本，
再交给 compat.apply 写进各 AI 工具的常驻指令文件。

设计约束（沿用 compat.py 的规矩）：
- 文件型存储，零 DDL：data/compat/rules.json，读写原子替换。
- 单一真源：规则库是唯一可编辑对象；compat 的 prompt.json 由规则库拼装而成
  （保留旧接口兼容，老 prompt 只在规则库为空时作为初始规则导入）。
- 幂等 / 可追溯：每条规则带 id、version、updated_at；删除走 tombstone，
  不物理丢历史；拼装结果版本号 = 规则库变更计数，任一规则改动即升版。
- 只认本模块自己的路径，不接受任意路径输入。
"""
from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import DATA_DIR

_DIR = Path(DATA_DIR) / "compat"
_RULES = _DIR / "rules.json"
_PROMPT = _DIR / "prompt.json"  # 兼容旧接口：由规则库拼装写入

# 规则 id：小写字母数字 + 连字符，避免注入路径
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")

# 首条规则 = 旧 DEFAULT_PROMPT 的内容，保证升级后行为不变
_SEED_TEXT = """你有 zhishu-memory MCP。**每个任务的第一步**先调 `gate(query=用户原话)`，再动手：

1. **规则/红线**：先读返回的 rules；与任务冲突时以 rule/redline 和最新 decision 为准。
2. **事项**：看 `context` 里的「事项导航 / 事项路径」，确认这活属于哪一支、做到哪。
3. **文档**：读该事项下的口径/方案；文档不全就先深挖或补文档，不许凭记忆直接开工。
4. **做完写回**：`remember(kind=decision|rule, 正文带出处) + 更新事项状态 + 复盘`。

未调 gate 不许动手；会话原文只在显式 `conv_search` 时读，不再自动注入。"""


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _empty() -> dict[str, Any]:
    return {"version": 0, "updated_at": "", "rules": []}


def _read() -> dict[str, Any]:
    try:
        data = json.loads(_RULES.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("rules"), list):
            rules = [r for r in data["rules"] if isinstance(r, dict) and r.get("id")]
            return {"version": int(data.get("version") or 0),
                    "updated_at": data.get("updated_at") or "", "rules": rules}
    except Exception:
        pass
    return _empty()


def _migrate_from_prompt() -> dict[str, Any]:
    """规则库为空时，把老 prompt.json（或内置默认）导成一条规则，行为不变。"""
    text = ""
    try:
        data = json.loads(_PROMPT.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("text"):
            text = str(data["text"]).strip()
    except Exception:
        pass
    if not text:
        from .compat import DEFAULT_PROMPT
        text = DEFAULT_PROMPT.strip()
    # 去掉旧提示词的标题行，标题由规则库统一管理
    text = re.sub(r"^##\s+.*?\n+", "", text, count=1).strip() or text
    return {"version": 1, "updated_at": _now(),
            "rules": [{"id": "memory-order", "title": "记忆服务使用顺序",
                       "text": text, "enabled": True, "order": 1,
                       "version": 1, "updated_at": _now(), "deleted": False}]}


def _write(data: dict[str, Any]) -> None:
    _DIR.mkdir(parents=True, exist_ok=True)
    tmp = _RULES.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, _RULES)
    # 同步拼装到 prompt.json，compat.prompt()/apply 继续按老接口工作
    assembled = assemble(data)
    ptmp = _PROMPT.with_suffix(".tmp")
    ptmp.write_text(json.dumps(
        {"version": data["version"], "text": assembled, "updated_at": data["updated_at"]},
        ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(ptmp, _PROMPT)


def assemble(data: dict[str, Any] | None = None) -> str:
    """按 order 把启用的规则拼成一份提示词；标题行由拼装器统一生成。"""
    d = data if data is not None else _read()
    active = [r for r in d.get("rules", [])
              if r.get("enabled") and not r.get("deleted") and str(r.get("text") or "").strip()]
    active.sort(key=lambda r: (int(r.get("order") or 0), str(r.get("id") or "")))
    if not active:
        return ""
    parts = []
    for r in active:
        title = str(r.get("title") or r.get("id") or "").strip()
        body = str(r.get("text") or "").strip()
        parts.append(f"### {title}\n{body}" if title else body)
    return "## 记忆服务使用顺序（强制，先依据后动作）\n\n" + "\n\n".join(parts)


def ensure_seeded() -> dict[str, Any]:
    """保证规则库至少有一条规则；老数据平滑迁移。"""
    data = _read()
    if not data.get("rules"):
        data = _migrate_from_prompt()
        _write(data)
    return data


def list_rules(include_deleted: bool = False) -> dict[str, Any]:
    data = ensure_seeded()
    rules = [dict(r) for r in data["rules"] if include_deleted or not r.get("deleted")]
    rules.sort(key=lambda r: (int(r.get("order") or 0), str(r.get("id") or "")))
    return {"ok": True, "version": data["version"], "updated_at": data["updated_at"],
            "assembled_chars": len(assemble(data)), "rules": rules,
            "path": str(_RULES)}


def _bump(data: dict[str, Any]) -> dict[str, Any]:
    data["version"] = int(data.get("version") or 0) + 1
    data["updated_at"] = _now()
    return data


def create_rule(title: str, text: str, order: int | None = None,
                enabled: bool = True, rule_id: str = "") -> dict[str, Any]:
    title = str(title or "").strip()
    text = str(text or "").strip()
    if not title or not text:
        raise ValueError("标题和内容不能为空")
    data = ensure_seeded()
    rid = str(rule_id or "").strip().lower() or uuid.uuid4().hex[:8]
    if not _ID_RE.match(rid):
        raise ValueError("规则 id 只能用小写字母、数字和连字符（≤64）")
    if any(r.get("id") == rid and not r.get("deleted") for r in data["rules"]):
        raise ValueError(f"规则 id 已存在：{rid}")
    max_order = max([int(r.get("order") or 0) for r in data["rules"]
                     if not r.get("deleted")] or [0])
    data["rules"].append({"id": rid, "title": title, "text": text,
                          "enabled": bool(enabled),
                          "order": int(order) if order is not None else max_order + 1,
                          "version": 1, "updated_at": _now(), "deleted": False})
    _bump(data)
    _write(data)
    return {"ok": True, "id": rid, "version": data["version"]}


def update_rule(rule_id: str, *, title: str | None = None, text: str | None = None,
                order: int | None = None, enabled: bool | None = None) -> dict[str, Any]:
    data = ensure_seeded()
    hit = None
    for r in data["rules"]:
        if r.get("id") == rule_id and not r.get("deleted"):
            hit = r
            break
    if hit is None:
        raise ValueError(f"规则不存在：{rule_id}")
    if title is not None:
        t = str(title).strip()
        if not t:
            raise ValueError("标题不能为空")
        hit["title"] = t
    if text is not None:
        b = str(text).strip()
        if not b:
            raise ValueError("内容不能为空")
        hit["text"] = b
    if order is not None:
        hit["order"] = int(order)
    if enabled is not None:
        hit["enabled"] = bool(enabled)
    hit["version"] = int(hit.get("version") or 0) + 1
    hit["updated_at"] = _now()
    _bump(data)
    _write(data)
    return {"ok": True, "id": rule_id, "rule_version": hit["version"], "version": data["version"]}


def delete_rule(rule_id: str) -> dict[str, Any]:
    data = ensure_seeded()
    hit = None
    for r in data["rules"]:
        if r.get("id") == rule_id and not r.get("deleted"):
            hit = r
            break
    if hit is None:
        raise ValueError(f"规则不存在：{rule_id}")
    hit["deleted"] = True
    hit["updated_at"] = _now()
    _bump(data)
    _write(data)
    return {"ok": True, "id": rule_id, "version": data["version"]}
