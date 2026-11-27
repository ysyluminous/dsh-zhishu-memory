"""维护循环（2026-11-20）：把「渐进整理」从手动变成自动。

## 为什么需要

用户问「AI 自动更新事项、复盘、文档的规则什么时候触发」。审计结果：

    gate 检索        每轮 pre-step     ✅ 自动
    ctx-plan 压缩    每轮 pre-step     ✅ 自动
    write-back 写回  每 8 轮           ✅ 自动
    auto_assign 归类 每次写回          ✅ 自动
    auto_classify    没人调            ❌ 手动
    organize 树整理  没人调            ❌ 手动
    maintain 树清理  没人调            ❌ 手动

也就是说「文档会长、事项会挂」，但**树不会自己整理、会话状态机不会自己推进**。
这个模块补的就是那三个从没被触发的动作。

## 触发策略

- 启动后等 `INITIAL_DELAY`（默认 60s）跑第一次，避开服务刚起来的抖动
- 之后每 `interval`（默认 1 小时）跑一次
- `MEM_MAINTENANCE=0` 可整体关闭
- 全程 best-effort：任何一步失败只记日志，绝不影响检索与写入
- 所有子动作都是幂等的（append-only + 状态折叠），重复跑安全
"""
from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

_log = logging.getLogger("dsh-zhishu-memory.maintenance")

INITIAL_DELAY = int(os.environ.get("MEM_MAINTENANCE_DELAY") or 60)
INTERVAL = int(os.environ.get("MEM_MAINTENANCE_INTERVAL") or 3600)


def _curate_round(user_id: str, dry_run: bool) -> dict[str, Any]:
    """AI 策展：把规则判不了归属的碎片交给 LLM 判断该挂哪一枝。

    只应用 confidence ≥ 0.8 的 attach；低于阈值的只报告不落地——
    宁可留在原地等下一轮，也不要猜错了把树搞乱。
    """
    from . import curator, issues

    if not curator.available():
        return {"ok": False, "skipped": "LLM 未配置（LLM_BASE_URL / LLM_MODEL）"}

    tree = issues.tree()
    nodes = [{"path": p, "title": n.get("title") or p, "count": n.get("count") or 0}
             for p, n in tree["nodes"].items()]
    pending = [
        {"id": iid, "title": (item.get("title") or "")[:120],
         "summary": item.get("summary") or ""}
        for iid, item in issues.load_issues(include_archived=False).items()
        if not (item.get("path") or "").strip() and not iid.startswith("theme-")
    ]
    if not pending:
        return {"ok": True, "pending": 0, "applied": 0}

    result = curator.propose_placements(pending[:20], nodes)
    applied = 0
    if result.get("ok") and not dry_run:
        for row in result.get("placements") or []:
            if row.get("action") != "attach" or float(row.get("confidence") or 0) < 0.8:
                continue
            path = row.get("path") or ""
            if not path or path not in tree["nodes"]:
                continue  # 只允许挂到已存在的节点，避免 LLM 编造路径
            iid = row.get("id")
            try:
                issues.set_path(iid, path, reason=f"AI 策展：{row.get('reason') or ''}"[:120])
                applied += 1
            except Exception:
                continue
    return {"ok": bool(result.get("ok")), "pending": len(pending),
            "asked": result.get("asked"), "ms": result.get("ms"),
            "applied": applied, "reason": result.get("reason"),
            "placements": (result.get("placements") or [])[:10]}


def run_once(user_id: str = "owner", dry_run: bool = False) -> dict[str, Any]:
    """跑一轮维护：会话归类 → 树整理 → 树清理 →（可选）AI 策展。返回每步的摘要。

    每步先问 actions 开关，关掉就跳过（面板上可单独关某个动作）；
    每步都写一行审计，面板「动作」页能看历史。
    """
    from . import actions as _actions
    from . import issues, sessions

    out: dict[str, Any] = {"ok": True, "dry_run": dry_run, "steps": {}, "skipped": []}

    plan = [
        ("classify", "sessions", lambda: sessions.auto_classify(user_id, dry_run=dry_run)),
        ("organize", "organize", lambda: issues.organize(dry_run=dry_run)),
        ("maintain", "maintain", lambda: issues.maintain(dry_run=dry_run)),
        ("curate", "curate", lambda: _curate_round(user_id, dry_run)),
    ]
    for action_id, key, fn in plan:
        if not dry_run and not _actions.is_enabled(action_id):
            out["skipped"].append(action_id)
            continue
        started = time.perf_counter()
        ok = True
        try:
            out["steps"][key] = fn()
        except Exception as exc:
            ok = False
            out["steps"][key] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            _log.exception("%s failed", action_id)
        if not dry_run:
            ms = int((time.perf_counter() - started) * 1000)
            step = out["steps"].get(key) or {}
            _actions.record(action_id, ok, ms=ms, by="service", detail={
                k: step.get(k) for k in ("moved", "skipped", "fixes", "initialized")
                if step.get(k) is not None
            })

    if not dry_run:
        moved = (out["steps"].get("sessions") or {}).get("moved") or 0
        organized = (out["steps"].get("organize") or {}).get("moved") or 0
        fixed = (out["steps"].get("maintain") or {}).get("fixes") or 0
        _log.info("maintenance done: sessions+%s organize+%s maintain-fixes=%s",
                  moved, organized, fixed)
    return out


def start_loop(user_id: str = "owner") -> threading.Thread | None:
    """后台每小时跑一次；daemon 线程，不阻止进程退出。"""
    if os.environ.get("MEM_MAINTENANCE", "1").strip() == "0":
        _log.info("maintenance disabled by MEM_MAINTENANCE=0")
        return None

    def loop() -> None:
        time.sleep(INITIAL_DELAY)
        while True:
            try:
                run_once(user_id)
            except Exception:
                _log.exception("maintenance round failed")
            time.sleep(INTERVAL)

    thread = threading.Thread(target=loop, name="memory-maintenance", daemon=True)
    thread.start()
    _log.info("maintenance loop started (initial %ss, interval %ss)", INITIAL_DELAY, INTERVAL)
    return thread
