"""智能体规则覆盖检查（2026-11-30 用户拍板 B 方案，pi 夜间实现）。

要解决的问题：各家 AI 的常驻指令文件各写一份，规则库改了没人知道。
版本比对只能看出「块是不是最新」，看不出「少了哪几条规则」。
本模块按规则库逐条核对每个智能体的指令文件，给出覆盖比例与缺的条目。

设计约束：
- 文件型存储，零 DDL：data/compat/watch.json + data/compat/coverage-state.json。
- 只读为主：coverage() 不写任何工具文件；只有 sync() 显式调用 compat.apply。
- 报警复用现有请示卡（app.asks.create_ask），不新建消息表。
  报警卡的 priority 用「阻塞」语义 = 各家提问前必须先处理这条。
- 定时检测与自动覆盖的开关只存配置，真正的定时执行由外部计划任务调用 check()。
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from . import compat, compat_rules
from .config import DATA_DIR

_DIR = Path(DATA_DIR) / "compat"
_WATCH = _DIR / "watch.json"
_STATE = _DIR / "coverage-state.json"

_DEFAULT_WATCH = {
    "enabled": False,
    "interval_minutes": 60,
    "auto_apply": False,
    "alert_threshold": 3,
    "updated_at": "",
}

_WS_RE = re.compile(r"\s+")
_MARK_RE = re.compile(r"[#*`>\-\[\]()!|]+")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _norm(text: str) -> str:
    """归一化：去空白、去 markdown 标记，便于跨工具格式比对。"""
    s = _WS_RE.sub("", str(text or ""))
    s = _MARK_RE.sub("", s)
    return s.lower()


def _key_snippet(rule: dict[str, Any]) -> str:
    """一条规则的比对指纹：标题 + 正文前 80 个有效字符。"""
    title = _norm(rule.get("title") or "")
    body = _norm(rule.get("text") or "")
    return (title + body[:80])[:160]


def _enabled_rules() -> list[dict[str, Any]]:
    data = compat_rules.list_rules()
    return [r for r in data.get("rules", [])
            if r.get("enabled") and not r.get("deleted") and str(r.get("text") or "").strip()]


def _read_tool_text(item: dict[str, Any]) -> tuple[str, str]:
    """返回 (文件文本, 状态)；块存在只取块内文本，避免把工具自己的其它规则算成覆盖。"""
    path = Path(str(item.get("path") or ""))
    if not path.parent.exists():
        return "", "parent_missing"
    if not path.exists():
        return "", "no_file"
    try:
        raw = path.read_text(encoding="utf-8")
    except Exception:
        return "", "unreadable"
    hit = compat._BLOCK_RE.search(raw)
    return (hit.group(0) if hit else raw), ("block" if hit else "no_block")


def coverage() -> dict[str, Any]:
    """逐条规则核对每个智能体：覆盖比例、缺的条目、颜色。"""
    rules = _enabled_rules()
    scan = compat.scan()
    rows: list[dict[str, Any]] = []
    for item in scan.get("tools", []):
        entry: dict[str, Any] = {
            "id": item["id"], "name": item["name"], "path": item.get("path", ""),
            "note": item.get("note", ""), "auto": bool(item.get("auto")),
        }
        if item.get("auto"):
            entry.update(status="auto", covered=len(rules), total=len(rules),
                         ratio=1.0 if rules else 1.0, missing=[], color="green",
                         detail="插件每轮自动注入规则库，不落文件")
            rows.append(entry)
            continue
        text, file_state = _read_tool_text(item)
        if file_state == "parent_missing":
            # 未安装：目录都不存在，不计入报警，也不给「补齐」按钮。
            entry.update(status="parent_missing", covered=0, total=len(rules), ratio=0.0,
                        missing=[], color="gray", chars=0)
            rows.append(entry)
            continue
        norm = _norm(text)
        missing = []
        for r in rules:
            snippet = _key_snippet(r)
            if not snippet or snippet not in norm:
                missing.append({"rule_id": r.get("id"), "title": r.get("title") or r.get("id")})
        covered = len(rules) - len(missing)
        ratio = round(covered / len(rules), 4) if rules else 1.0
        color = "green" if rules and covered == len(rules) else ("red" if covered == 0 else "yellow")
        entry.update(
            status=scan_status(item, rules), file_state=file_state,
            covered=covered, total=len(rules), ratio=ratio, missing=missing, color=color,
            chars=len(text),
        )
        rows.append(entry)
    counts = {}
    for row in rows:
        counts[row["color"]] = counts.get(row["color"], 0) + 1
    return {"ok": True, "rule_version": scan.get("version"), "rule_count": len(rules),
            "rules": [{"rule_id": r.get("id"), "title": r.get("title") or r.get("id")} for r in rules],
            "tools": rows, "counts": counts, "checked_at": _now()}


def scan_status(item: dict[str, Any], rules: list[dict[str, Any]]) -> str:
    """沿用 compat 的状态词，便于面板沿用现有配色。"""
    path = Path(str(item.get("path") or ""))
    if not path.parent.exists():
        return "parent_missing"
    if not path.exists():
        return "no_file"
    try:
        raw = path.read_text(encoding="utf-8")
    except Exception:
        return "unreadable"
    hit = compat._BLOCK_RE.search(raw)
    if not hit:
        return "no_block"
    ver = int(hit.group(1))
    return "current" if ver == compat_rules.list_rules()["version"] else "stale"


def _bad(counts: dict[str, int]) -> int:
    """报警口径：只算已安装的缺口，未安装（gray）不算。"""
    return int(counts.get("red") or 0) + int(counts.get("yellow") or 0)


def sync(tool_ids: list[str] | None = None) -> dict[str, Any]:
    """一键增量：把缺规则的智能体按规则库重写块，然后复查。"""
    before = coverage()
    ids = tool_ids or [r["id"] for r in before["tools"] if r["color"] in ("red", "yellow")]
    results = []
    for tid in ids:
        try:
            res = compat.apply(str(tid))
        except Exception as exc:
            results.append({"id": tid, "ok": False, "error": str(exc)})
            continue
        results.append({"id": tid, "ok": bool(res.get("ok")), "status": res.get("status"),
                        "path": res.get("path", "")})
    after = coverage()
    record = _record(after)
    return {"ok": True, "applied": results, "before": before["counts"],
            "after": after["counts"], "state_path": record}


def _json_read(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return dict(default)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else dict(default)
    except Exception:
        return dict(default)


def _json_write(path: Path, data: dict[str, Any]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return str(path)


def watch_get() -> dict[str, Any]:
    data = _json_read(_WATCH, _DEFAULT_WATCH)
    return {"ok": True, "watch": data, "path": str(_WATCH)}


def watch_set(enabled: bool | None, interval_minutes: int | None,
             auto_apply: bool | None, alert_threshold: int | None) -> dict[str, Any]:
    data = _json_read(_WATCH, _DEFAULT_WATCH)
    if enabled is not None:
        data["enabled"] = bool(enabled)
    if auto_apply is not None:
        data["auto_apply"] = bool(auto_apply)
    if interval_minutes is not None:
        data["interval_minutes"] = max(5, min(1440, int(interval_minutes)))
    if alert_threshold is not None:
        data["alert_threshold"] = max(1, min(20, int(alert_threshold)))
    data["updated_at"] = _now()
    _json_write(_WATCH, data)
    return {"ok": True, "watch": data}


def _record(result: dict[str, Any]) -> str:
    state = _json_read(_STATE, {"checks": 0, "consecutive_bad": 0, "history": [], "alerted_at": ""})
    bad = _bad(result["counts"])
    state["checks"] = int(state.get("checks") or 0) + 1
    state["consecutive_bad"] = int(state.get("consecutive_bad") or 0) + 1 if bad > 0 else 0
    state["last_counts"] = result["counts"]
    state["last_checked_at"] = result["checked_at"]
    state["history"] = (state.get("history") or [])[-49:] + [
        {"at": result["checked_at"], "counts": result["counts"]}]
    return _json_write(_STATE, state)


def check() -> dict[str, Any]:
    """给外部计划任务调用：跑一次覆盖检查，按配置决定是否自动覆盖与报警。

    连续 alert_threshold 次检查都有缺口 → 复用请示卡发一条「阻塞」报警，
    各家在提问前必须先看到这条（由门控/插件读 pending 卡实现）。
    """
    watch = watch_get()["watch"]
    result = coverage()
    bad = _bad(result["counts"])
    state_path = _record(result)
    alert = None

    if bad and watch.get("auto_apply"):
        sync()
        result = coverage()
        _record(result)
        bad = _bad(result["counts"])

    state = _json_read(_STATE, {"consecutive_bad": 0})
    threshold = int(watch.get("alert_threshold") or 3)
    if bad and int(state.get("consecutive_bad") or 0) >= threshold:
        alert = _raise_alert(result, threshold)
        _json_write(_STATE, {**state, "consecutive_bad": 0, "alerted_at": _now()})

    return {"ok": True, "coverage": result, "watch": watch, "state_path": state_path,
            "consecutive_bad": state.get("consecutive_bad"), "alert": alert}


def _raise_alert(result: dict[str, Any], threshold: int) -> dict[str, Any]:
    """报警走现有请示卡：不新建表，priority 用阻塞语义，各家提问前先看它。"""
    from . import asks  # 延迟导入：避免模块级循环依赖

    bad = [r for r in result["tools"] if r["color"] in ("red", "yellow")]
    lines = []
    for row in bad:
        miss = "、".join(str(m.get("title") or m.get("rule_id")) for m in (row.get("missing") or [])[:6])
        lines.append(f"{row['name']}：覆盖 {row['covered']}/{row['total']}，缺 {miss or '全部'}")
    title = "智能体规则过期，已连发多次检测"
    body = (
        f"连续 {threshold} 次检测到有智能体的常驻规则没覆盖全规则库，共 {len(bad)} 家："
        + "；".join(lines)
        + "。影响：夜里自动跑任务时，规则过期的那家会按旧口径干活。"
    )
    options = [
        {"key": "A", "label": "现在一键增量补齐", "desc": "按规则库重写过期那几家的块",
         "pros": "十分钟补齐，不改服务", "cons": "各家手工加的那段会被覆盖掉"},
        {"key": "B", "label": "只报警，先不动文件", "desc": "保持现状，人工逐家核",
         "pros": "不误覆盖手工内容", "cons": "过期继续存在，夜里仍按旧口径干活"},
    ]
    try:
        res = asks.create_ask("owner", {
            "title": title, "body": body,
            "options": json.dumps(options, ensure_ascii=False),
            "recommend": "推荐 A：增量只重写我们标记的块，不动各家自己的内容。",
            "priority": "阻塞",
            "source": "compat-coverage",
            "anchor": "ask-1cd97ff2fc",
        }, "compat-coverage")
        return {"ok": bool(res.get("ok")), "ask_key": res.get("ask_key") or res.get("key"),
                "error": res.get("error")}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def summary_for_console() -> dict[str, Any]:
    result = coverage()
    return {"ok": True, "rule_count": result["rule_count"], "counts": result["counts"],
            "bad": [{"id": r["id"], "name": r["name"], "covered": r["covered"],
                     "total": r["total"], "color": r["color"],
                     "missing": [m.get("title") or m.get("rule_id") for m in (r.get("missing") or [])]}
                    for r in result["tools"] if r["color"] != "green"]}
