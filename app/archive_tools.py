"""MCP 扩面·归档与作废面（t-20261202-7f6baa 后续，2026-12-02 用户授权）。

为什么上 MCP：这些操作此前只能 docker exec + python 曲线完成（实测低效）；
用户 2026-12-02 授权把「创建/软删除(作废)/归档」封装上 MCP，旧边界
「创建不上 MCP」作废（留痕见 docs/MCP-TOOL-AUDIT.md 归属段）。

边界（红线）：
- 只复用既有 service/脚本逻辑，不新造状态机；派单/sweep/批量改写/物理删除默认关闭。
- 每个写工具走 @mcp.tool，审计由 McpAuditMiddleware 自动留痕（actor/参数/结果）。
- 归档只动 mem.conv_message ↔ back.conv_message；不碰 doc/rule/quiz/gate。
- 中文参数安全：工具内部直调 Python 函数，不绕 HTTP body（有中文 500 老坑）。
- 部署口径：容器内 MEM_DSN 指向 pg16:5432/mem，脚本内本机主机名校验对容器内
  主机名（pg16）不适用——容器内「本机」就是 PG 服务本身，改用「不覆盖调用方
  已设的 MEM_DSN」+ 显式 DSN 参数，默认沿用服务自己的连接。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import DEFAULT_USER

REPO = Path(__file__).resolve().parents[1]
AUDIT_FILE = REPO / "data" / "audit" / "move-log.jsonl"
SCRIPT = REPO / "tools" / "archive_conv_message.py"
COLUMNS = ("omni_id", "conversation_id", "seq", "role", "kind", "created_at",
           "text", "content_hash", "meta", "synced_at")


def _dsn_of() -> str:
    """归档脚本的 DSN：容器内沿用服务自己的 MEM_DSN（pg16:5432/mem），
    宿主直跑时 --dsn 可显式覆盖。绝不回落可能指向远程的 .env。"""
    dsn = os.environ.get("MEM_DSN") or ""
    if not dsn:
        raise RuntimeError("MEM_DSN 未设置：本服务应跑在 compose 里（容器内自带 DSN）")
    return dsn


def _back_ready(cur) -> bool:
    cur.execute("select to_regclass('back.conv_message')")
    return cur.fetchone()[0] is not None


def _counts(cur) -> dict[str, int]:
    cur.execute("select count(*) from mem.conv_message")
    hot = int(cur.fetchone()[0])
    cur.execute("select count(*) from back.conv_message")
    cold = int(cur.fetchone()[0])
    cur.execute("select count(*) from mem.conv_message_all")
    view = int(cur.fetchone()[0])
    cur.execute("select count(*), min(created_at), max(created_at) from back.conv_message")
    n, first, last = cur.fetchone()
    return {"hot": hot, "cold": cold, "view_total": view,
            "cold_first": str(first) if first else None,
            "cold_last": str(last) if last else None}


def _move_log_tail(limit: int) -> list[dict]:
    if not AUDIT_FILE.exists():
        return []
    rows: list[dict] = []
    try:
        with AUDIT_FILE.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
    except Exception:
        return []
    return rows[-limit:]


def _run_script(args: list[str], timeout: int = 900) -> dict[str, Any]:
    """跑 tools/archive_conv_message.py（它自带原子 CTE + 对账 + hash 抽样）。"""
    env = dict(os.environ)
    env["ARCHIVE_IN_CONTAINER"] = "1"   # compose 网络内 pg16 视为「本机库」
    try:
        p = subprocess.run([sys.executable, str(SCRIPT), *args],
                           cwd=str(REPO), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, env=env)
        return {"ok": p.returncode == 0, "exit": p.returncode,
                "stdout": (p.stdout or "").strip()[-2000:],
                "stderr": (p.stderr or "").strip()[-800:]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "exit": -1, "stdout": "", "stderr": f"超时（>{timeout}s）"}


def _project_void(path: str, user_id: str) -> dict[str, Any]:
    """软作废后立刻把 supersede 登记投影进 mem.supersede（B1，t-20261207-2d7a0f）。

    历史 bug：content_void 只写 supersede.jsonl + audit，不碰投影表；检索/规则侧各自
    只认自己的过滤，结果软作废登记了但规则列表/gate 照旧注入。JSONL 仍是唯一事实源，
    这里只是把它同步投影到 mem.supersede，让面板/版本视图/其它消费者立刻可见。
    投影失败不回滚作废（JSONL 已落，作废语义有效），把状态回给调用方。
    """
    try:
        import psycopg
        from . import doc_version as _doc_version

        with psycopg.connect(_dsn_of()) as conn:
            res = _doc_version.project(conn, user_id=user_id)
        return {"ok": bool(res.get("ok")), "wrote_supersede": res.get("wrote_supersede")}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _unproject_void(path: str, user_id: str) -> dict[str, Any]:
    """content_recover 后把该条从 mem.supersede 投影里撤掉（B1）。

    project() 只做 upsert、不删行，而 supersede.jsonl 的 recover 是追加一条 revive；
    不同步删投影行，mem.doc_current 会一直把已恢复的条目标成 is_current=false，
    面板和 SQL JOIN 看不到它已恢复。这里只删这一条投影，不动 JSONL 事实源。
    """
    try:
        import psycopg

        with psycopg.connect(_dsn_of()) as conn:
            with conn.cursor() as cur:
                cur.execute("delete from mem.supersede where superseded_id=%s and user_id=%s",
                            (path, user_id))
            conn.commit()
        return {"ok": True, "deleted": path}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def register_archive_tools(mcp) -> None:  # noqa: ANN001
    """归档四件套 + 作废两件套（mcp_server.py 调用）。"""

    @mcp.tool
    def archive_move(before_days: int = 14, batch: int = 5000,
                     dry_run: bool = True) -> dict[str, Any]:
        """聊天原文冷热分层：>N 天的 mem.conv_message 原子搬到 back schema。

        dry_run=True（默认）只报将搬行数/时间范围，不写库；dry_run=False 才执行。
        执行走 tools/archive_conv_message.py：单语句原子 CTE（DELETE RETURNING *
        → INSERT），分批（默认 5000/批）、每批前后 count(*) 对账 + content_hash
        抽样，热+冷总数恒等式不成立即报错停止。审计落 data/audit/move-log.jsonl。
        幂等：已搬行热表不存在，重跑不会重搬。
        """
        try:
            import psycopg

            with psycopg.connect(_dsn_of()) as conn:
                with conn.cursor() as cur:
                    if not _back_ready(cur):
                        return {"ok": False,
                                "error": "back schema 未就绪（back.conv_message 不存在）："
                                         "先跑本体任务 t-20261202-7f6baa 的迁移 SQL"}
                    cur.execute(
                        """
                        select count(*), min(created_at), max(created_at)
                          from mem.conv_message
                         where created_at < now() - make_interval(days => %s)
                        """,
                        (before_days,))
                    n, first, last = cur.fetchone()
            if dry_run:
                return {"ok": True, "dry_run": True, "to_move": int(n),
                        "range_first": str(first) if first else None,
                        "range_last": str(last) if last else None,
                        "note": "dry-run 未写库；dry_run=False 才执行原子搬迁"}
            res = _run_script(["--dsn", _dsn_of(), "--apply",
                               "--before-days", str(before_days),
                               "--batch", str(batch)])
            res["dry_run"] = False
            return res
        except Exception as e:
            return {"ok": False, "error": str(e)}

    @mcp.tool
    def archive_rollback(days: int = 1) -> dict[str, Any]:
        """冷→热回退：把 back.conv_message 里 N 天前的行原子搬回 mem.conv_message。

        反向 CTE（同样原子）：WITH moved AS (DELETE FROM back.conv_message WHERE ...)
        INSERT INTO mem.conv_message SELECT * FROM moved。
        安全前置：若待搬行的 omni_id 在热表已存在（防主键冲突），先报错不搬。
        对账同 archive_move：热+冷总数恒等式不成立即停止。
        """
        try:
            import psycopg

            cols = ", ".join(COLUMNS)
            with psycopg.connect(_dsn_of()) as conn:
                with conn.cursor() as cur:
                    if not _back_ready(cur):
                        return {"ok": False,
                                "error": "back schema 未就绪：先跑本体任务迁移 SQL"}
                    cur.execute(
                        """
                        select count(*), min(created_at), max(created_at)
                          from back.conv_message
                         where created_at < now() - make_interval(days => %s)
                        """,
                        (days,))
                    n, first, last = cur.fetchone()
                    if not n:
                        return {"ok": True, "moved": 0,
                                "note": f"冷库没有 {days} 天前的行，无需回退"}
                    cur.execute(
                        """
                        select count(*) from (
                            select omni_id from back.conv_message
                             where created_at < now() - make_interval(days => %s)
                        ) b join mem.conv_message h on h.omni_id = b.omni_id
                        """,
                        (days,))
                    clash = int(cur.fetchone()[0])
                    if clash:
                        return {"ok": False,
                                "error": f"待回退的 {n} 行里有 {clash} 行 omni_id 在热表已存在"
                                         "（可能已被重新写入），拒绝回退防主键冲突"}
                    hot0, cold0 = _counts(cur)["hot"], _counts(cur)["cold"]
                    cur.execute(
                        f"""
                        WITH moved AS (
                            DELETE FROM back.conv_message
                             WHERE created_at < now() - make_interval(days => %s)
                               AND ctid IN (
                                   SELECT ctid FROM back.conv_message
                                    WHERE created_at < now() - make_interval(days => %s)
                                    ORDER BY created_at, ctid
                                    LIMIT 5000
                               )
                             RETURNING {cols}
                        )
                        INSERT INTO mem.conv_message ({cols})
                        SELECT {cols} FROM moved
                        """,
                        (days, days))
                    moved = cur.rowcount
                conn.commit()
                with conn.cursor() as cur:
                    c = _counts(cur)
            total = c["hot"] + c["cold"]
            ok = total == hot0 + cold0
            entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     "action": "rollback", "days": days, "moved": moved,
                     "hot_before": hot0, "cold_before": cold0,
                     "hot_after": c["hot"], "cold_after": c["cold"],
                     "total_after": total, "identity_ok": ok}
            try:
                AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
                with AUDIT_FILE.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            except Exception:
                pass
            if not ok:
                return {"ok": False, "error": f"对账失败：hot+cold={total} != {hot0 + cold0}",
                        **entry}
            return {"ok": True, "moved": moved, **{k: c[k] for k in
                    ("hot", "cold", "view_total")}, "identity_ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    @mcp.tool
    def archive_status() -> dict[str, Any]:
        """冷热现状：热/冷计数、视图总数、冷库时间范围、最近搬运批次。"""
        try:
            import psycopg

            with psycopg.connect(_dsn_of()) as conn:
                with conn.cursor() as cur:
                    if not _back_ready(cur):
                        return {"ok": False,
                                "error": "back schema 未就绪：先跑本体任务迁移 SQL"}
                    counts = _counts(cur)
            tail = _move_log_tail(5)
            return {"ok": True, **counts,
                    "last_batches": [{"batch": r.get("batch"),
                                     "rows": r.get("batch_rows"),
                                     "ts": r.get("ts"),
                                     "identity_ok": r.get("identity_ok")}
                                    for r in tail]}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    @mcp.tool
    def archive_log(limit: int = 20) -> dict[str, Any]:
        """读归档审计日志 data/audit/move-log.jsonl 尾部（默认 20 条）。"""
        rows = _move_log_tail(max(1, min(int(limit), 200)))
        return {"ok": True, "total_file": len(_move_log_tail(100000)),
                "entries": rows}

    # ── 内容作废 / 恢复 ─────────────────────────────────────────────────────

    @mcp.tool
    def content_void(target: str, reason: str = "", hard: bool = False) -> dict[str, Any]:
        """作废一条记忆/文档（软作废默认；hard=true 才物理删）。

        target 给 doc path（如 cloud/owner/xxx.md）或 id；软作废=supersede 登记
        （检索面隐藏、原文按 id 仍可取）+ mem.tombstone 留痕 + 审计；
        hard=true 物理 DELETE mem.doc（不可逆，调用前服务端会回显确认语义）。
        派单/sweep/批量改写仍不上 MCP。
        """
        try:
            from . import service
            from . import supersede as _supersede
            from . import task_board as _tb

            user = {"id": DEFAULT_USER}
            doc = service.doc_get(user["id"], target)
            if not doc.get("ok"):
                return {"ok": False, "error": f"找不到内容：{target}（{doc.get('error')}）"}
            path = doc["id"]
            if not reason.strip():
                return {"ok": False, "error": "reason 必填（作废理由要留痕）"}
            if hard:
                # 物理删除：服务端强制要求 reason 注明「确认物理删除」，防误调
                if "确认物理删除" not in reason:
                    return {"ok": False,
                            "error": "hard=true 需 reason 含「确认物理删除」字样（防误删）"}
                import psycopg

                with psycopg.connect(_dsn_of()) as conn:
                    with conn.cursor() as cur:
                        cur.execute("delete from mem.doc where path=%s and user_id=%s",
                                    (path, user["id"]))
                    conn.commit()
                _tb.audit(user_id=user["id"], card_key="", action="void_hard",
                          actor="mcp", note=f"{path} :: {reason}"[:400],
                          payload={"target": target, "hard": True})
                return {"ok": True, "hard": True, "path": path,
                        "note": "已物理删除，不可恢复"}
            rec = _supersede.add(path, "void:" + datetime.now(timezone.utc)
                                 .strftime("%Y%m%d"), reason, "mcp")
            # B1（t-20261207-2d7a0f）：软作废必须同步投影，否则 mem.supersede / 面板 /
            # 版本视图看不到，软作废等于只写了一半。投影失败不影响作废本身（JSONL 已落）。
            proj = _project_void(path, user["id"])
            _tb.audit(user_id=user["id"], card_key="", action="void",
                      actor="mcp", note=f"{path} :: {reason}"[:400],
                      payload={"target": target, "hard": False, "rev": rec.get("reason"),
                               "projection": proj})
            return {"ok": True, "hard": False, "path": path, "void": rec,
                    "projection": proj,
                    "note": "已软作废（检索面/规则列表隐藏，doc_get 原文仍可取）；content_recover 可恢复"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    @mcp.tool
    def content_recover(target: str) -> dict[str, Any]:
        """恢复软作废的内容（沿 supersede 登记反查；物理删除的恢复不了）。"""
        try:
            from . import service
            from . import supersede as _supersede
            from . import task_board as _tb

            doc = service.doc_get(DEFAULT_USER, target)
            if not doc.get("ok"):
                return {"ok": False, "error": f"找不到内容：{target}（{doc.get('error')}）"}
            path = doc["id"]
            rec = _supersede.revive(path, "mcp")
            # B1：recover 后同步撤掉投影行，否则 mem.doc_current 仍判 is_current=false。
            unproj = _unproject_void(path, DEFAULT_USER)
            _tb.audit(user_id=DEFAULT_USER, card_key="", action="recover",
                      actor="mcp", note=path[:400],
                      payload={"target": target, "unprojection": unproj})
            return {"ok": True, "path": path, "revive": rec, "unprojection": unproj,
                    "note": "已恢复可见（检索面重新出现）"}
        except Exception as e:
            return {"ok": False, "error": str(e)}
