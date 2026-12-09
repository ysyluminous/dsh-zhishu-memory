"""会话采集纯解析层：Pi / Paseo / 妙手（CatPaw），不碰 PG（写库在 tools/sync_sessions.py）。

为什么要有这一层（2026-11-30 实测）：
- `mem.conv` 里 source='pi' 的 6 行全是门控调用顺手建的空壳（message_count=0），
  `mem.conv_message` 里 pi 会话正文 **0 条**；omnihist 的 sync_state 12 个来源里没有 pi、没有 paseo。
  也就是说 Pi/Paseo 的会话正文一直散在本地，检索取不到。
- Paseo 自己不存正文：`~/.paseo/agents/<工作区>/<agentId>.json` 只有卡片元数据
  （provider / cwd / title / runtimeInfo.sessionId / lastStatus），正文在底层 provider 里。
  实测 provider 分布：pi 3 张、opencode 2 张；provider=pi 时 sessionId 就是
  `~/.pi/agent/sessions/**/*.jsonl` 的文件名后缀（同一 UUID）。

采集口径（三条，写死在这里）：
1. conv.id 口径：Pi 用裸会话 UUID（门控已经这么建行了，改成 `pi:` 前缀会断 gate_log 关联）；
   Paseo 用 `paseo:<agentId>`，并用 meta.linked_conversation_id 指向底层正文所在会话。
2. 正文口径：入库 user/assistant 的 text；thinking 与 toolResult 默认不入库
   （实测 6 个会话：assistant text 30 条、toolResult 320 条、thinking 260 条，
   工具输出体量最大噪音最高）。要全量时 --with-tools。
3. 幂等口径：消息 omni_id = 号段 + sha256(source|conv|seq|role) 前 15 位十六进制，
   同一条消息重跑得到同一个 id，配 `on conflict (omni_id) do nothing` → 重跑不产生副本。
   号段 Pi=8.1e16、Paseo=8.2e16，都在 omnihist 现有 1..7.2e16 号段之外
   （OMNI_BAND_CEILING=8e16 是 live_event 回填可用的上界，见 tools/backfill_conv_message.py）。
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

# ── 号段（omni_id）────────────────────────────────────────────────────────────
OMNI_BAND_CEILING = 80_000_000_000_000_000   # omnihist / live_event 回填不得越过
PI_BAND = 81_000_000_000_000_000
PASEO_BAND = 82_000_000_000_000_000
CATPAW_BAND = 83_000_000_000_000_000         # 妙手本地会话（2026-12-09）

TITLE_LEN = 60      # 标题截断（面板列表一行的宽度）
SNIPPET_LEN = 300   # 摘要截断
TOOL_TEXT_LEN = 800  # --with-tools 时单条工具输出截断


def sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8", "ignore")).hexdigest()


def message_id(band: int, source: str, conv_id: str, seq: int, role: str) -> int:
    """同一条消息永远得到同一个 omni_id：重跑幂等，不会堆副本。"""
    digest = sha(f"{source}|{conv_id}|{seq}|{role}")
    return band + int(digest[:15], 16)


def parse_ts(value: Any) -> datetime | None:
    """ISO8601（带 Z）→ 带时区的 datetime；解析不出来返回 None，不假造时间。"""
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None


def to_ms(value: datetime | None) -> int:
    return int(value.timestamp() * 1000) if value else 0


def _clip(text: str, limit: int) -> str:
    text = (text or "").replace("\x00", "").strip()
    return text[:limit]


# ── 默认路径 ─────────────────────────────────────────────────────────────────
def pi_root() -> Path:
    return Path(os.path.expanduser("~")) / ".pi" / "agent" / "sessions"


def paseo_root() -> Path:
    return Path(os.path.expanduser("~")) / ".paseo" / "agents"


def _jsonl_files(root: Path) -> list[Path]:
    if not root.exists():
        return []
    return sorted(p for p in root.rglob("*.jsonl") if p.is_file())


# ── Pi 会话（~/.pi/agent/sessions/**/*.jsonl）────────────────────────────────
def _parts(content: Any) -> Iterable[dict[str, Any]]:
    if isinstance(content, list):
        for part in content:
            if isinstance(part, dict):
                yield part


def parse_pi_file(path: Path, *, with_tools: bool = False) -> dict[str, Any] | None:
    """一个 .jsonl → 一条会话 + 它的消息序列。文件读不动就返回 None（跳过，不中断整轮）。"""
    header: dict[str, Any] = {}
    rows: list[dict[str, Any]] = []
    model = ""
    last_ts: datetime | None = None
    first_ts: datetime | None = None

    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None

    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = rec.get("type")
        ts = parse_ts(rec.get("timestamp"))
        if kind == "session":
            header = rec
            first_ts = ts
            continue
        if kind != "message":
            continue          # compaction / context_edit 不是对话正文
        msg = rec.get("message") or {}
        role = (msg.get("role") or "").strip()
        if role == "system":
            continue          # 系统提示词不是用户会话内容
        if ts:
            last_ts = ts
            if first_ts is None:
                first_ts = ts
        model = (msg.get("model") or model)
        text = "\n".join(
            (p.get("text") or "").strip()
            for p in _parts(msg.get("content"))
            if p.get("type") == "text" and (p.get("text") or "").strip()
        )
        row_kind = "text"
        meta: dict[str, Any] = {}
        if role == "toolResult":
            if not with_tools:
                continue
            row_kind = "tool"
            text = _clip(text, TOOL_TEXT_LEN)
            meta = {"tool": msg.get("toolName") or "", "is_error": bool(msg.get("isError"))}
        elif role == "assistant":
            calls = [p.get("name") for p in _parts(msg.get("content")) if p.get("type") == "toolCall"]
            meta = {"tool_calls": calls, "model": msg.get("model") or ""}
        if not text.strip():
            continue
        rows.append({
            "role": role,
            "kind": row_kind,
            "created_at": ts,
            "text": text,
            "content_hash": sha(text),
            "meta": meta,
        })

    if not rows:
        return None

    for seq, row in enumerate(rows, start=1):
        row["seq"] = seq

    session_id = (header.get("id") or path.stem.split("_")[-1]).strip()
    cwd = (header.get("cwd") or "").strip()
    first_user = next((r["text"] for r in rows if r["role"] == "user"), "")
    title = _clip(first_user or rows[0]["text"], TITLE_LEN)
    blob = sha("\u241f".join(r["content_hash"] for r in rows))

    return {
        "source": "pi",
        "id": session_id,                       # 门控已用裸 UUID 建过行，口径保持一致
        "external_id": session_id,
        "title": title,
        "project": Path(cwd).name if cwd else "",
        "cwd": cwd,
        "model": model,
        "created_at": first_ts,
        "updated_at": last_ts,
        "message_count": len(rows),
        "snippet": _clip(first_user or rows[0]["text"], SNIPPET_LEN),
        "hash": blob,
        "meta": {"file": path.name, "provider": "pi", "harness_version": header.get("version")},
        "messages": rows,
        "cursor_ms": to_ms(last_ts),
    }


def scan_pi(root: Path | None = None, *, cursor_ms: int = 0, with_tools: bool = False,
            limit: int = 0) -> list[dict[str, Any]]:
    """扫 Pi 会话目录。cursor 口径：按文件 mtime 粗筛，真正的增量靠消息 omni_id 幂等。"""
    root = root or pi_root()
    out: list[dict[str, Any]] = []
    for path in _jsonl_files(root):
        if cursor_ms:
            try:
                if int(path.stat().st_mtime * 1000) < cursor_ms - 6 * 3600_000:
                    continue          # 比游标早 6 小时以上的文件不再读
            except OSError:
                continue
        conv = parse_pi_file(path, with_tools=with_tools)
        if conv:
            out.append(conv)
            if limit and len(out) >= limit:
                break
    out.sort(key=lambda c: to_ms(c["updated_at"]))
    return out


# ── Paseo 卡片（~/.paseo/agents/<工作区>/<agentId>.json）──────────────────────
def parse_paseo_file(path: Path, *, linked_counts: dict[str, int] | None = None) -> dict[str, Any] | None:
    """一张卡片 → 一条会话索引；正文靠 meta.linked_conversation_id 串到底层会话。"""
    try:
        card = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return None
    agent_id = (card.get("id") or path.stem).strip()
    if not agent_id:
        return None
    provider = (card.get("provider") or "").strip()
    runtime = card.get("runtimeInfo") or {}
    persistence = card.get("persistence") or {}
    session_id = (runtime.get("sessionId") or persistence.get("sessionId") or "").strip()
    cwd = (card.get("cwd") or "").strip()
    created = parse_ts(card.get("createdAt"))
    updated = parse_ts(card.get("updatedAt")) or parse_ts(card.get("lastActivityAt"))
    status = (card.get("lastStatus") or "").strip()
    # provider=pi 的底层正文就在 Pi 会话表里（同一个 UUID）；opencode 沿用库里的既有口径。
    linked = ""
    if provider == "pi" and session_id:
        linked = session_id
    elif provider == "opencode" and session_id:
        linked = f"opencode:{session_id}"

    snippet_bits = [f"provider={provider}"]
    if linked:
        snippet_bits.append(f"正文→{linked}")
    if status:
        snippet_bits.append(f"状态={status}")
    metrics = "; ".join(
        f"{m.get('label')}={m.get('value')}" for m in (card.get("sessionMetrics") or []) if isinstance(m, dict)
    )
    if metrics:
        snippet_bits.append(metrics)

    title = _clip((card.get("title") or "").strip() or f"Paseo {agent_id[:8]}", TITLE_LEN)
    message_count = 0
    if linked_counts and linked:
        message_count = int(linked_counts.get(linked, 0) or 0)

    return {
        "source": "paseo",
        "id": f"paseo:{agent_id}",
        "external_id": agent_id,
        "title": title,
        "project": Path(cwd).name if cwd else path.parent.name,
        "cwd": cwd,
        "model": (runtime.get("model") or "").strip(),
        "created_at": created,
        "updated_at": updated,
        "message_count": message_count,
        "snippet": _clip(" · ".join(snippet_bits), SNIPPET_LEN),
        "hash": sha(json.dumps(card, ensure_ascii=False, sort_keys=True)),
        "meta": {
            "provider": provider,
            "native_session_id": session_id,
            "linked_conversation_id": linked,
            "last_status": status,
            "workspace": path.parent.name,
            "requires_attention": bool(card.get("requiresAttention")),
            "labels": card.get("labels") or {},
        },
        "messages": [],
        "cursor_ms": to_ms(updated),
    }


def scan_paseo(root: Path | None = None, *, linked_counts: dict[str, int] | None = None,
              limit: int = 0) -> list[dict[str, Any]]:
    root = root or paseo_root()
    if not root.exists():
        return []
    out: list[dict[str, Any]] = []
    files = sorted(p for p in root.rglob("*.json") if p.is_file() and ".bak" not in p.name)
    for path in files:
        conv = parse_paseo_file(path, linked_counts=linked_counts)
        if conv:
            out.append(conv)
            if limit and len(out) >= limit:
                break
    out.sort(key=lambda c: c["id"])
    return out


def cursor_of(convs: list[dict[str, Any]]) -> int:
    return max((c.get("cursor_ms") or 0) for c in convs) if convs else 0


# ── 妙手（CatPaw）本地会话（catpaw-moon 的 SQLite 真源）─────────────────────
# 为什么能直接读库：妙手的会话正文不在云端可直连的接口里（实测云端 history 一律
# 400），本地 `AppData/Roaming/catpaw-moon/catpaw-memory-<misId>.db` 才是真源。
# compose 以只读方式挂进容器（CATPAW_MEMORY_DIR），采集器只读不写。
#
# 表结构（实测）：
#   sessions(conversation_id, title, status, timestamp, updated_at, archived_at, extra)
#     —— 99 行，含 58 条已归档；归档会话也在这张表里。
#   conversations(conversation_id, project_id, runtime, parent_conversation_id,
#                 first_message_time, last_message_time, round_infos)
#     —— 120 行；messages 恒为 '[]'，正文真源是 ui_sdk_messages。
#   ui_sdk_messages(conversation_id, seq, message_id, role, payload, created_at_ms)
#     —— 2.2 万行：tool 11392 / assistant 10385 / user 419 / retry-banner 69。
#
# 口径（用户 2026-12-09 拍板「默认只入 user + assistant 文本」）：
#   · 只取 role='user' 与 role='assistant'；tool / thinking / retry-banner 不入库。
#   · assistant 只取**自己这一行**的可见文本（顶层 content）。绝不借
#     extra.lastMessage.content —— 该行 8678/10385 的 content 为空，此时
#     lastMessage 的 type 实测 7719 次是 tool、226 次是 user，借来就是工具输出/
#     用户提示词冒充助手正文，污染检索。
#   · seq 沿用库里原生 seq：中途插新消息也不会让 omni_id 漂移（幂等更稳）。
def catpaw_root() -> Path:
    """容器内挂载点（compose: CATPAW_MEMORY_DIR → /root/.catpaw-memory）。"""
    return Path(os.getenv("CATPAW_MEMORY_DIR") or (Path.home() / ".catpaw-memory"))


def catpaw_db(root: Path | None = None) -> Path | None:
    """目录下有多个 misId 的库时取 mtime 最新的那个。"""
    root = root or catpaw_root()
    if not root.exists():
        return None
    dbs = sorted(root.glob("catpaw-memory-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    return dbs[0] if dbs else None


def _open_snapshot(db_path: Path):
    """给妙手正在写的库拍一个一致性快照再读，返回 (连接, 清理函数)。

    为什么不能直接读挂载的原库（2026-12-09 实测）：这个库是 WAL 模式且宿主
    妙手一直在写，容器里只读挂载拿到原库时，并发写入会让查询报
    `database disk image is malformed`。`src.backup(dst)` 在源端是一个只读事务，
    拿到的是一份稳定镜像；镜像放容器本地临时目录，读完即删。
    """
    import shutil
    import sqlite3
    import tempfile

    tmp = tempfile.mkdtemp(prefix="catpaw-snap-")
    snap = os.path.join(tmp, "snap.db")
    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(snap)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    con = sqlite3.connect(f"file:{snap}?mode=ro", uri=True)

    def _cleanup() -> None:
        try:
            con.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    return con, _cleanup


def _as_dt(ms: Any) -> datetime | None:
    try:
        value = int(ms)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    # 妙手两种时间戳并存：秒（sessions.updated_at）与毫秒（ui_sdk_messages.created_at_ms）
    if value < 10_000_000_000:
        value *= 1000
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc)


def _payload_json(raw: str) -> dict[str, Any]:
    try:
        data = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return {}
    if isinstance(data, str):          # 偶发双层 JSON 字符串
        try:
            data = json.loads(data)
        except json.JSONDecodeError:
            return {}
    return data if isinstance(data, dict) else {}


def _own_text(payload: dict[str, Any]) -> str:
    """这一行自己的可见文本：顶层 content 是字符串或文本块列表。"""
    content = payload.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        bits = [p.get("text") or "" for p in content
                if isinstance(p, dict) and p.get("type") == "text"]
        return "\n".join(b for b in bits if b.strip()).strip()
    return ""


def scan_catpaw(db_path: Path | None = None, *, cursor_ms: int = 0, limit: int = 0,
                with_tools: bool = False) -> list[dict[str, Any]]:
    """扫妙手本地会话库 → 会话 + 消息序列（纯解析，不碰 PG）。

    cursor 口径：按会话最后一条消息时间粗筛（真正的增量仍靠 omni_id 幂等）。
    """
    db_path = Path(db_path) if db_path else catpaw_db()
    if not db_path:
        return []
    con, cleanup = _open_snapshot(db_path)
    try:
        sessions: dict[str, dict[str, Any]] = {}
        for cid, title, status, ts, upd, arch, extra in con.execute(
            """select conversation_id, title, status, timestamp, updated_at,
                      archived_at, extra from sessions"""
        ):
            raw = {}
            try:
                raw = json.loads(extra or "{}")
            except json.JSONDecodeError:
                pass
            sessions[cid] = {
                "title": (title or "").strip(),
                "status": (status or "").strip(),
                "created_ms": int(ts or 0),
                "updated_ms": int(upd or ts or 0),
                "archived_ms": int(arch or 0),
                "extra": raw if isinstance(raw, dict) else {},
            }

        convs: dict[str, dict[str, Any]] = {}
        for cid, pid, runtime, parent, first_ms, last_ms, rounds in con.execute(
            """select conversation_id, project_id, runtime, parent_conversation_id,
                      first_message_time, last_message_time, round_infos
               from conversations"""
        ):
            convs[cid] = {"project_id": pid or "", "runtime": runtime or "",
                          "parent": parent or "", "first_ms": int(first_ms or 0),
                          "last_ms": int(last_ms or 0), "round_infos": rounds or ""}

        # 只取有正文的会话；assistant 用 json_extract 提前滤掉没有可见文本的行
        rows_by_conv: dict[str, list[tuple[int, str, str, int]]] = {}
        query = """
            select conversation_id, seq, role, payload, created_at_ms
              from ui_sdk_messages
             where role = ? and coalesce(json_extract(payload, '$.content'), '') <> ''
             order by seq
        """
        for role in ("user", "assistant"):
            for cid, seq, _, payload, ms in con.execute(query, (role,)):
                rows_by_conv.setdefault(cid, []).append((int(seq), role, payload, int(ms or 0)))
    finally:
        cleanup()

    out: list[dict[str, Any]] = []
    for cid, rows in rows_by_conv.items():
        meta_row = sessions.get(cid) or {}
        info = convs.get(cid) or {}
        extra = meta_row.get("extra") or {}

        rows.sort(key=lambda r: r[0])
        messages: list[dict[str, Any]] = []
        models: list[str] = []
        first_user = ""
        for seq, role, raw, ms in rows:
            payload = _payload_json(raw)
            text = _own_text(payload)
            if not text:
                continue
            model = (payload.get("modelDisplayName") or "").strip()
            if model:
                models.append(model)
            if role == "user" and not first_user:
                first_user = text
            ts = parse_ts((payload.get("meta") or {}).get("createdAt")) or _as_dt(ms)
            messages.append({
                "role": role,
                "kind": "text",
                "seq": seq,
                "created_at": ts,
                "text": text,
                "content_hash": sha(text),
                "meta": {"message_id": payload.get("id") or "", "native_seq": seq},
            })
        if not messages:
            continue

        last_ts = messages[-1]["created_at"] or _as_dt(rows[-1][3])
        updated_ms = to_ms(last_ts) or int(meta_row.get("updated_ms") or 0) or int(info.get("last_ms") or 0)
        if cursor_ms and updated_ms < cursor_ms - 6 * 3600_000:
            continue

        cwd = (extra.get("projectPath") or extra.get("orphanedProjectPath") or "").strip()
        title = meta_row.get("title") or _clip(first_user or messages[0]["text"], TITLE_LEN)
        model = max(set(models), key=models.count) if models else ""
        archived = bool(meta_row.get("archived_ms"))
        archived_at = _as_dt(meta_row.get("archived_ms"))
        out.append({
            "source": "catpaw",
            "id": f"catpaw:{cid}",
            "external_id": cid,
            "title": title,
            "project": Path(cwd).name if cwd else "",
            "cwd": cwd,
            "model": model,
            "created_at": messages[0]["created_at"] or _as_dt(meta_row.get("created_ms") or info.get("first_ms")),
            "updated_at": last_ts or _as_dt(updated_ms),
            "message_count": len(messages),
            "snippet": _clip(first_user or messages[0]["text"], SNIPPET_LEN),
            "hash": sha("\u241f".join(m["content_hash"] for m in messages)),
            "meta": {
                "conversation_id": cid,
                "provider": "catpaw",
                "db": db_path.name,
                "status": meta_row.get("status") or "",
                "archived": archived,
                "archived_at": archived_at.isoformat() if archived and archived_at else "",
                "runtime": info.get("runtime") or "",
                "parent_conversation_id": info.get("parent") or "",
                "has_session_row": bool(meta_row),
            },
            "messages": messages,
            "cursor_ms": updated_ms,
        })
        if limit and len(out) >= limit:
            break
    out.sort(key=lambda c: c["cursor_ms"])
    return out
