"""自动动作注册表：时机、开关、审计（2026-11-20 用户要求）。

## 为什么单独做一层

用户问「AI 自动更新事项、复盘、文档的规则什么时候触发」，审计发现三个维护动作
（会话归类 / 树整理 / 树清理）**从来没被自动触发过**；而 gate、写回这些虽然自动，
却散在插件和服务里，没有一个地方能一眼看全「现在有哪些自动动作、各自多久跑一次、
上一次什么时候跑的、跑成功没有」。

这个模块做三件事：

1. **注册表**：每个自动动作一行，写清时机（每轮 / 每 8 轮 / 每小时 / 人工）、
   归属（服务端 / 插件侧）、开关。
2. **开关**：存 `data/actions/settings.json`，默认全开——用户明确说「默认全部自动」。
   服务端能直接控的动作（维护类）开关立刻生效；插件侧动作（gate / 写回）这里只做
   记账与展示，真开关在插件配置里（标注出来，不假装能关）。
3. **审计**：每次执行 append 一行 `data/actions/audit.jsonl`（谁、什么时候、耗时、
   成功失败、摘要）。插件侧动作的日志本来就在 `~/.dsh/zhishu-memory/audit.jsonl`，
   这里聚合读，不复制。

设计原则：**只读聚合 + 追加审计**，不改任何既有数据结构；关掉某个动作只影响它自己。
"""
from __future__ import annotations

import json
import os
import pathlib
import time
from datetime import datetime, timezone
from typing import Any

from .config import DATA_DIR

_DIR = pathlib.Path(os.environ.get("MEM_ACTIONS_DIR", str(DATA_DIR / "actions")))
_SETTINGS = _DIR / "settings.json"
_AUDIT = _DIR / "audit.jsonl"
PLUGIN_AUDIT = pathlib.Path.home() / ".dsh" / "zhishu-memory" / "audit.jsonl"

# 注册表：id / 名称 / 时机 / 归属 / 说明 / 默认开
ACTIONS: list[dict[str, Any]] = [
    {
        "id": "gate", "name": "记忆检索注入", "schedule": "每轮（pre-step）",
        "owner": "plugin", "default": True,
        "desc": "每轮提问前按事项树检索，命中就注入事项卡 + 该节点下的料，不命中回落全表。",
        "knob": "MEM_NAV=0 关闭导航层（退回纯全文召回）",
    },
    {
        "id": "ctx-plan", "name": "上下文压缩", "schedule": "每轮（pre-step）",
        "owner": "plugin", "default": True,
        "desc": "按 pressureTokens 判定要不要丢历史段，只观测或真压缩。",
        "knob": "ctxGuardEnabled / ctxGuardMode（面板配置区）",
    },
    {
        "id": "writeback", "name": "对话写回", "schedule": "每 8 轮（noteEveryTurns）",
        "owner": "plugin", "default": True,
        "desc": "把本轮结论写成 decision 并落 mem.doc，摘要进事件流。",
        "knob": "writeBack（面板配置区）",
    },
    {
        "id": "assign", "name": "结论归位", "schedule": "每次写回",
        "owner": "plugin", "default": True,
        "desc": "新结论自动挂到本会话最近导航过的那个事项，不散建碎片。",
        "knob": "随写回一起（gate-hint 30 分钟内有效）",
    },
    {
        "id": "classify", "name": "会话归类", "schedule": "每小时",
        "owner": "service", "default": True,
        "desc": "按证据把会话推进到 classified（有结论挂到事项）。reviewed/merged 仍需人工。",
        "knob": "本面板开关",
    },
    {
        "id": "organize", "name": "事项树整理", "schedule": "每小时",
        "owner": "service", "default": True,
        "desc": "把还没进树的碎片事项按主题词表挂到对应分支。",
        "knob": "本面板开关",
    },
    {
        "id": "maintain", "name": "事项树清理", "schedule": "每小时",
        "owner": "service", "default": True,
        "desc": "清掉非法 path、把磁盘路径型标题收敛成「本机配置」。",
        "knob": "本面板开关",
    },
    {
        "id": "curate", "name": "AI 策展（批量兜底）", "schedule": "按需",
        "owner": "service", "default": False,
        "desc": "**已被对话内语义归位取代**：gate 会列出碎片和可用分支，对话里的 AI 直接判断"
                "并调 memory_attach，不需要额外调模型。这个动作只在「完全不对话、又有大量积压」"
                "时作为批量兜底，且必须配 LLM 端点。",
        "knob": "LLM_BASE_URL / LLM_MODEL；平时不用开",
    },
    {
        "id": "collect", "name": "工具会话汇集", "schedule": "定时（collectEveryMinutes）",
        "owner": "plugin", "default": False,
        "desc": "扫各 AI 工具本地会话文件，增量入 mem.conv。默认关，需要时在配置区打开。",
        "knob": "collectEnabled / collectEveryMinutes（面板配置区）",
    },
    {
        "id": "backup", "name": "库备份", "schedule": "每 N 小时（backupEveryHours）",
        "owner": "plugin", "default": True,
        "desc": "pg_dump + Qdrant snapshot，按保留份数自动清理。",
        "knob": "backupEveryHours / backupKeep（面板配置区）",
    },
    {
        "id": "review", "name": "每日复盘", "schedule": "每天 21:30（独立会话）",
        "owner": "scheduled", "default": True,
        "desc": "由 DSH 定时任务在独立会话里跑，不占主任务。检索当天结论 → 沉淀 decision → "
                "检查维护欠账 → 汇报≤8 行。≥2 天没复盘时，gate 会在任意对话里直接提示。",
        "knob": "时间在 DSH 日程里改（当前 21:30）；执行时调 memory_review_mark 记一笔",
    },
]

_BY_ID = {a["id"]: a for a in ACTIONS}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_json(path: pathlib.Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_json(path: pathlib.Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def settings() -> dict[str, bool]:
    """当前开关；没写过的动作按注册表默认值（用户要求默认全自动）。"""
    saved = _read_json(_SETTINGS).get("enabled") or {}
    out: dict[str, bool] = {}
    for action in ACTIONS:
        value = saved.get(action["id"])
        out[action["id"]] = bool(action["default"] if value is None else value)
    return out


def is_enabled(action_id: str) -> bool:
    return settings().get(action_id, True)


def set_enabled(action_id: str, enabled: bool) -> dict[str, Any]:
    if action_id not in _BY_ID:
        return {"ok": False, "error": f"unknown action: {action_id}"}
    data = _read_json(_SETTINGS)
    data.setdefault("enabled", {})[action_id] = bool(enabled)
    data["updated_at"] = _now()
    _write_json(_SETTINGS, data)
    record(action_id, True, detail={"toggle": "on" if enabled else "off"}, by="user")
    return {"ok": True, "id": action_id, "enabled": bool(enabled)}


def record(action_id: str, ok: bool, ms: int | None = None,
           detail: Any = None, by: str = "service") -> None:
    """append 一行审计。永不抛出——记账不能影响主流程。"""
    try:
        _AUDIT.parent.mkdir(parents=True, exist_ok=True)
        rec = {"ts": _now(), "action": action_id, "ok": bool(ok),
               "ms": ms, "by": by, "detail": detail}
        with _AUDIT.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _service_audit(limit: int = 200) -> list[dict[str, Any]]:
    if not _AUDIT.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in _AUDIT.read_text(encoding="utf-8").splitlines()[-limit:]:
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    return rows


def _plugin_audit(limit: int = 200) -> list[dict[str, Any]]:
    """插件侧动作的日志（gate / ctx-plan / writeback / write-back-digest）。"""
    if not PLUGIN_AUDIT.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in PLUGIN_AUDIT.read_text(encoding="utf-8").splitlines()[-limit:]:
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except Exception:
            continue
        event = rec.get("event") or ""
        mapped = {
            "gate": "gate", "gate-failed": "gate",
            "ctx-plan": "ctx-plan", "ctx-plan-failed": "ctx-plan",
            "write-back": "writeback", "write-back-digest": "writeback",
        }.get(event)
        if not mapped:
            continue
        rows.append({"ts": rec.get("ts"), "action": mapped,
                     "ok": not (rec.get("ok") is False or event.endswith("failed")),
                     "ms": rec.get("ms"), "by": "plugin",
                     "detail": {"event": event, "error": rec.get("error"),
                                "count": rec.get("count"), "mode": rec.get("recall_mode")}})
    return rows


def logs(action_id: str = "", limit: int = 50) -> dict[str, Any]:
    """审计日志：服务端维护动作 + 插件侧动作合并，按时间倒序。"""
    rows = _service_audit(limit * 4) + _plugin_audit(limit * 4)
    if action_id:
        rows = [r for r in rows if r.get("action") == action_id]
    rows.sort(key=lambda r: r.get("ts") or "", reverse=True)
    return {"ok": True, "action": action_id, "count": len(rows), "items": rows[:limit]}


def days_since(action_id: str) -> float | None:
    """距上次成功执行多少天；从没执行过返回 None。

    2026-11-20 用户要求：复盘每天一次，但「2 天没开电脑」时定时任务不会触发，
    所以打开时要直接提示。这个函数就是那个判断依据。
    """
    rows = [r for r in _service_audit(400) if r.get("action") == action_id]
    if not rows:
        return None
    last = max(rows, key=lambda r: r.get("ts") or "")
    try:
        dt = datetime.fromisoformat(str(last.get("ts")).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).total_seconds() / 86400
    except Exception:
        return None


def mark_reviewed(detail: Any = None, by: str = "review") -> dict[str, Any]:
    """复盘完成后记一笔，供 gate 判断「多久没复盘了」。"""
    record("review", True, detail=detail, by=by)
    return {"ok": True, "reviewed_at": _now()}


def list_actions() -> dict[str, Any]:
    """面板主数据：每个动作的时机、开关、最近一次执行、成功率。"""
    enabled = settings()
    all_logs = (_service_audit(400) + _plugin_audit(400))
    out: list[dict[str, Any]] = []
    for action in ACTIONS:
        aid = action["id"]
        mine = [r for r in all_logs if r.get("action") == aid]
        mine.sort(key=lambda r: r.get("ts") or "", reverse=True)
        last = mine[0] if mine else None
        # 全量成功率会被历史事故拖死（ctx-plan 曾因旧服务抢端口连续失败 68 次，
        # 全量口径显示 0.2，但最近 6 次全成功）。所以同时给「最近 20 次」的口径。
        recent = mine[:20]
        ok_recent = sum(1 for r in recent if r.get("ok"))
        ok_all = sum(1 for r in mine if r.get("ok"))
        out.append({
            "id": aid,
            "name": action["name"],
            "schedule": action["schedule"],
            "owner": action["owner"],
            "desc": action["desc"],
            "knob": action["knob"],
            "controllable": action["owner"] == "service",
            "enabled": enabled.get(aid, action["default"]),
            "last_run": (last or {}).get("ts"),
            "last_ok": (last or {}).get("ok"),
            "last_detail": (last or {}).get("detail"),
            "runs": len(mine),
            "recent_runs": len(recent),
            "recent_ok_rate": round(ok_recent / len(recent), 3) if recent else None,
            "ok_rate": round(ok_all / len(mine), 3) if mine else None,
        })
    return {"ok": True, "actions": out,
            "settings_path": str(_SETTINGS), "audit_path": str(_AUDIT),
            "updated_at": _now()}
