# -*- coding: utf-8 -*-
"""Flow MCP tools (t-20261202-808f66): flow_list / flow_get / flow_nodes.

Read-only views over mem.flow_process/flow_node/flow_edge (source-carrying nodes).
"""
from __future__ import annotations

from typing import Any

from .collab import _rows, _one
from .config import DEFAULT_USER


def register_flow_tools(mcp) -> None:  # noqa: ANN001

    @mcp.tool
    def flow_list(active_only: bool = True) -> dict[str, Any]:
        """Flow list (read-only): all processes with node/edge counts and owner post."""
        uid = DEFAULT_USER
        rows = _rows(
            """select f.id, f.title, f.description, f.status, f.owner_post, f.source_doc,
                      (select count(*) from mem.flow_node n where n.flow_id=f.id) as node_count,
                      (select count(*) from mem.flow_edge e where e.flow_id=f.id) as edge_count,
                      f.updated_at
                 from mem.flow_process f
                where f.user_id=%s
                order by (f.status='active') desc, f.updated_at desc""",
            (uid,))
        if active_only:
            rows = [r for r in rows if r["status"] == "active"]
        return {"ok": True, "flows": rows}

    @mcp.tool
    def flow_get(flow_id: str) -> dict[str, Any]:
        """Single flow detail (read-only): process + nodes + edges as a path list."""
        uid = DEFAULT_USER
        fid = (flow_id or "").strip()
        proc = _one("select * from mem.flow_process where user_id=%s and id=%s", (uid, fid))
        if not proc:
            return {"ok": False, "error": "flow not found: " + str(flow_id)}
        nodes = _rows(
            "select seq, title, executor, gate, artifact, status, source "
            "from mem.flow_node where flow_id=%s order by seq", (fid,))
        edges = _rows(
            "select from_seq, to_seq, relation, note from mem.flow_edge "
            "where flow_id=%s order by id", (fid,))
        return {"ok": True, "flow": proc, "nodes": nodes, "edges": edges}

    @mcp.tool
    def flow_nodes(flow_id: str) -> dict[str, Any]:
        """Node sequence of a flow (read-only): ordered steps with executor/gate/status/source."""
        uid = DEFAULT_USER
        fid = (flow_id or "").strip()
        proc = _one("select id from mem.flow_process where user_id=%s and id=%s", (uid, fid))
        if not proc:
            return {"ok": False, "error": "flow not found: " + str(flow_id)}
        nodes = _rows(
            "select seq, title, executor, gate, artifact, status, source "
            "from mem.flow_node where flow_id=%s order by seq", (fid,))
        return {"ok": True, "flow_id": fid, "nodes": nodes}