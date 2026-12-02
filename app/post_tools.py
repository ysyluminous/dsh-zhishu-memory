# -*- coding: utf-8 -*-
"""MCP post management tools (t-20261202-e593ad, depends on t-post-model schema).

Five @mcp.tool: agent_post_list / get / save / update / disable.
- Reuse collab._rows/_exec; no new state machine.
- Exclusive conflict double-guard: service-layer precheck + DB partial unique index fallback.
"""
from __future__ import annotations

from typing import Any

from .collab import _rows, _exec, _one, _VALID_ROLE, _VALID_HEALTH
from .config import DEFAULT_USER


def _check_exclusive_conflict(uid, role, exclude_id, exclusive, enabled):
    if not (exclusive and enabled):
        return None
    row = _one(
        "select id, name from mem.ai_roster "
        "where user_id=%s and role=%s and exclusive and enabled and id<>%s limit 1",
        (uid, role, exclude_id))
    if row:
        return {"conflict": True, "existing_owner": row["id"],
                "existing_name": row["name"] or row["id"], "role": role}
    return None


def register_post_tools(mcp):

    @mcp.tool
    def agent_post_list(enabled_only: bool = False) -> dict[str, Any]:
        """Post list (read-only): all posts with full post fields."""
        uid = DEFAULT_USER
        rows = _rows(
            """select id, name, post_title, duties, rules_refs, context_pack_path,
                      handover_doc_path, exclusive, role, model, vendor, enabled,
                      health_status, health_note, preferred_order, is_free,
                      is_preferred, tool_type, base_url, current_task_id, meta
                 from mem.ai_roster
                where user_id=%s
                order by case when exclusive then 0 else 1 end, preferred_order, id""",
            (uid,))
        if enabled_only:
            rows = [r for r in rows if r["enabled"]]
        return {"ok": True, "posts": rows}

    @mcp.tool
    def agent_post_get(post_id: str) -> dict[str, Any]:
        """Single post detail (read-only)."""
        uid = DEFAULT_USER
        row = _one(
            """select id, name, post_title, duties, rules_refs, context_pack_path,
                      handover_doc_path, exclusive, role, model, vendor, enabled,
                      health_status, health_note, preferred_order, is_free,
                      is_preferred, tool_type, base_url, current_task_id, meta
                 from mem.ai_roster where user_id=%s and id=%s""",
            (uid, (post_id or "").strip().lower()))
        if not row:
            return {"ok": False, "error": "post not found: " + str(post_id)}
        return {"ok": True, "post": row}

    @mcp.tool
    def agent_post_save(post_id: str, name: str = "", role: str = "worker",
                        post_title: str = "", duties: str = "",
                        rules_refs: str = "", context_pack_path: str = "",
                        handover_doc_path: str = "", exclusive: bool = False,
                        enabled: bool = True, model: str = "",
                        vendor: str = "", health_status: str = "unknown",
                        health_note: str = "") -> dict[str, Any]:
        """Create/save a post (write, upsert).

        Exclusive guard: exclusive=true+enabled=true means at most one post per
        role (service precheck + DB unique index). rules_refs = JSON array string.
        """
        uid = DEFAULT_USER
        aid = (post_id or "").strip().lower()
        if not aid:
            return {"ok": False, "error": "post_id required"}
        if role not in _VALID_ROLE:
            return {"ok": False, "error": "role must be one of " + "/".join(_VALID_ROLE)}
        if health_status not in _VALID_HEALTH:
            return {"ok": False, "error": "health_status invalid"}
        conflict = _check_exclusive_conflict(uid, role, aid, exclusive, enabled)
        if conflict:
            return {"ok": False, **conflict,
                    "error": ("exclusive conflict: current owner of role=" + role +
                             " is " + conflict["existing_owner"] +
                             " (" + conflict["existing_name"] + "); disable it first or change role")}
        import json as _json

        try:
            refs = _json.loads(rules_refs) if rules_refs.strip() else []
        except Exception:
            return {"ok": False, "error": "rules_refs must be a JSON array string"}
        if not isinstance(refs, list):
            return {"ok": False, "error": "rules_refs must be a JSON array"}
        try:
            _exec(
                """insert into mem.ai_roster
                     (id, user_id, name, model, vendor, role, health_status,
                      health_note, enabled, exclusive, post_title, duties,
                      rules_refs, context_pack_path, handover_doc_path, updated_at)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,now())
                   on conflict (id) do update set
                     name=excluded.name, model=excluded.model, vendor=excluded.vendor,
                     role=excluded.role, health_status=excluded.health_status,
                     health_note=excluded.health_note, enabled=excluded.enabled,
                     exclusive=excluded.exclusive, post_title=excluded.post_title,
                     duties=excluded.duties, rules_refs=excluded.rules_refs,
                     context_pack_path=excluded.context_pack_path,
                     handover_doc_path=excluded.handover_doc_path, updated_at=now()""",
                (aid, uid, (name or aid).strip(), model or "", vendor or "", role,
                 health_status, health_note or "", enabled, exclusive,
                 post_title or "", duties or "", _json.dumps(refs, ensure_ascii=False),
                 context_pack_path or "", handover_doc_path or ""))
        except Exception as e:
            if "uq_ai_roster_exclusive_role" in str(e):
                row = _one("select id, name from mem.ai_roster "
                           "where user_id=%s and role=%s and exclusive and enabled "
                           "and id<>%s limit 1", (uid, role, aid))
                return {"ok": False, "conflict": True,
                        "error": ("exclusive conflict (DB guard): current owner of role=" +
                                  role + " is " + (row["id"] if row else "unknown"))}
            raise
        return {"ok": True, "id": aid, "saved": True}

    @mcp.tool
    def agent_post_update(post_id: str, post_title: str = "", duties: str = "",
                          rules_refs: str = "", context_pack_path: str = "",
                          handover_doc_path: str = "", role: str = "",
                          exclusive: bool | None = None, enabled: bool | None = None,
                          health_note: str = "", model: str = "",
                          vendor: str = "") -> dict[str, Any]:
        """Update post fields (write; None = keep). rules_refs = JSON array string."""
        uid = DEFAULT_USER
        aid = (post_id or "").strip().lower()
        if not aid:
            return {"ok": False, "error": "post_id required"}
        cur = _one("select role, exclusive, enabled from mem.ai_roster "
                   "where user_id=%s and id=%s", (uid, aid))
        if not cur:
            return {"ok": False, "error": "post not found: " + str(post_id)}
        if role and role not in _VALID_ROLE:
            return {"ok": False, "error": "role invalid"}
        new_role = role or cur["role"]
        new_exclusive = cur["exclusive"] if exclusive is None else exclusive
        new_enabled = cur["enabled"] if enabled is None else enabled
        conflict = _check_exclusive_conflict(uid, new_role, aid, new_exclusive, new_enabled)
        if conflict:
            return {"ok": False, **conflict,
                    "error": ("exclusive conflict: current owner of role=" + new_role +
                             " is " + conflict["existing_owner"] + "; cannot set this post exclusive+enabled")}
        import json as _json

        try:
            refs = _json.loads(rules_refs) if rules_refs.strip() else None
        except Exception:
            return {"ok": False, "error": "rules_refs must be a JSON array string"}
        sets, params = [], []
        if post_title:
            sets.append("post_title=%s"); params.append(post_title)
        if duties:
            sets.append("duties=%s"); params.append(duties)
        if refs is not None:
            sets.append("rules_refs=%s::jsonb"); params.append(_json.dumps(refs, ensure_ascii=False))
        if context_pack_path:
            sets.append("context_pack_path=%s"); params.append(context_pack_path)
        if handover_doc_path:
            sets.append("handover_doc_path=%s"); params.append(handover_doc_path)
        if role:
            sets.append("role=%s"); params.append(role)
        if exclusive is not None:
            sets.append("exclusive=%s"); params.append(exclusive)
        if enabled is not None:
            sets.append("enabled=%s"); params.append(enabled)
        if health_note:
            sets.append("health_note=%s"); params.append(health_note)
        if model:
            sets.append("model=%s"); params.append(model)
        if vendor:
            sets.append("vendor=%s"); params.append(vendor)
        if not sets:
            return {"ok": True, "id": aid, "updated": 0, "note": "nothing to update"}
        sets.append("updated_at=now()")
        params += [uid, aid]
        try:
            _exec("update mem.ai_roster set " + ", ".join(sets) +
                  " where user_id=%s and id=%s", tuple(params))
        except Exception as e:
            if "uq_ai_roster_exclusive_role" in str(e):
                return {"ok": False, "conflict": True,
                        "error": "exclusive conflict (DB guard): another enabled+exclusive post shares this role"}
            raise
        return {"ok": True, "id": aid, "updated": len(sets) - 1}

    @mcp.tool
    def agent_post_disable(post_id: str) -> dict[str, Any]:
        """Disable a post (enabled=false; frees the exclusive slot for successor)."""
        uid = DEFAULT_USER
        aid = (post_id or "").strip().lower()
        if not aid:
            return {"ok": False, "error": "post_id required"}
        n = _exec("update mem.ai_roster set enabled=false, updated_at=now() "
                  "where user_id=%s and id=%s", (uid, aid))
        if not n:
            return {"ok": False, "error": "post not found: " + str(post_id)}
        return {"ok": True, "id": aid, "enabled": False}