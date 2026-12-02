# -*- coding: utf-8 -*-
"""MCP test_report tools (t-20261202-22d80f): save/get/list.

Cases jsonb: [{name, expected, actual, verdict, evidence}];
manual_review jsonb: {status, reviewer, at, note}.
"""
from __future__ import annotations

from typing import Any

from .collab import _rows, _exec, _one
from .config import DEFAULT_USER


def register_test_report_tools(mcp) -> None:  # noqa: ANN001

    @mcp.tool
    def test_report_save(task_id: str, kind: str = "unit", env: str = "",
                         cases: str = "", summary: str = "", issues: str = "",
                         avoid_tips: str = "", rebuild_required: bool = False,
                         rebuild_reason: str = "") -> dict[str, Any]:
        """Save test report (write): cases/issues are JSON array strings.

        cases: [{name, expected, actual, verdict, evidence}];
        issues: [{title, severity}];
        manual_review defaults pending; rebuild_required=true must carry rebuild_reason.
        """
        import json as _json

        uid = DEFAULT_USER
        tid = (task_id or "").strip()
        if not tid:
            return {"ok": False, "error": "task_id required"}
        if kind not in ("unit", "integration", "browser", "regression", "smoke"):
            return {"ok": False, "error": "kind must be unit/integration/browser/regression/smoke"}
        if rebuild_required and not rebuild_reason.strip():
            return {"ok": False, "error": "rebuild_required=true must carry rebuild_reason"}
        try:
            cases_arr = _json.loads(cases) if cases.strip() else []
            issues_arr = _json.loads(issues) if issues.strip() else []
        except Exception:
            return {"ok": False, "error": "cases/issues must be JSON array strings"}
        if not isinstance(cases_arr, list):
            return {"ok": False, "error": "cases must be a JSON array"}
        _exec(
            """insert into mem.test_report
                 (user_id, task_id, kind, env, cases, summary, issues, avoid_tips,
                  manual_review, rebuild_required, rebuild_reason)
               values (%s,%s,%s,%s,%s::jsonb,%s,%s::jsonb,%s,
                 '{"status":"pending"}'::jsonb, %s, %s)""",
            (uid, tid, kind, env or "",
             _json.dumps(cases_arr, ensure_ascii=False), summary or "",
             _json.dumps(issues_arr, ensure_ascii=False), avoid_tips or "",
             bool(rebuild_required), rebuild_reason or ""),
        )
        return {"ok": True, "task_id": tid, "saved": True}

    @mcp.tool
    def test_report_get(task_id: str = "") -> dict[str, Any]:
        """Get test report (read-only): full body by task_id; empty=latest."""
        uid = DEFAULT_USER
        if task_id:
            rows = _rows(
                """select id, user_id, task_id, kind, env, cases, summary, issues,
                          avoid_tips, manual_review, rebuild_required, rebuild_reason,
                          created_at
                     from mem.test_report
                    where user_id=%s and task_id=%s
                    order by id desc limit 1""",
                (uid, (task_id or "").strip()),
            )
        else:
            rows = _rows(
                """select id, user_id, task_id, kind, env, cases, summary, issues,
                          avoid_tips, manual_review, rebuild_required, rebuild_reason,
                          created_at
                     from mem.test_report
                    where user_id=%s
                    order by id desc limit 20""",
                (uid,),
            )
        return {"ok": True, "reports": rows}

    @mcp.tool
    def test_report_list(task_id: str = "", verdict: str = "",
                         manual_review: str = "") -> dict[str, Any]:
        """List test reports (read-only): filter by task_id / verdict / manual_review status."""
        uid = DEFAULT_USER
        where = ["user_id=%s"]
        params: list[Any] = [uid]
        if task_id:
            where.append("task_id=%s")
            params.append((task_id or "").strip())
        if manual_review and manual_review in ("pending", "done"):
            where.append("manual_review->>'status' = %s")
            params.append(manual_review)
        if verdict and verdict in ("pass", "fail", "skip"):
            where.append("cases @> %s::jsonb")
            params.append('[{"verdict":"%s"}]' % verdict)
        rows = _rows(
            f"""select id, task_id, kind, env, summary, issues, avoid_tips,
                       manual_review, rebuild_required, rebuild_reason, created_at
                  from mem.test_report
                 where {' and '.join(where)}
                 order by id desc limit 100""",
            tuple(params),
        )
        return {"ok": True, "reports": rows}