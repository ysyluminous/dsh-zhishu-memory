# -*- coding: utf-8 -*-
"""post_sync — mem.post（mem.ai_roster）→ ~/.config/opencode/agents/<id>.md 生成器。

真源只有一个：mem.ai_roster（mem.post）。agents/*.md 是生成物，手改会被 --check 判为漂移。
字段归属：
  mem.post 拥有    id / name / post_title→description / duties / model / role / enabled
  生成器拥有       frontmatter 的 mode / permissions（按 id 的小表）、正文四段通用块

用法：
  python tools/post_sync.py --check     只比对不写；0=零漂移，1=有漂移（打印 文件: 差异字段），2=读库失败
  python tools/post_sync.py --render    写入（幂等：连跑两次字节一致）；覆盖前备份旧文件
  python tools/post_sync.py --render --ids auditor,worker   新建/只处理指定岗位
  python tools/post_sync.py --check --json                  机器可读输出（插件护栏用）

环境变量：
  MEM_DSN                 复用 app/config.py 的读取口径；未设置时从 app.config 取
  OPENCODE_AGENTS_DIR     默认 ~/.config/opencode/agents
  POST_SYNC_BACKUP_ROOT   默认 D:/temp/ai/dsh-zhishu-memory/backup-20261207

设计约束（2026-12-07，t-20261207-ab4886）：
  - 幂等：输出里不出现时间戳/随机量，只由 mem.post 行内容和 schema 版本决定。
  - 不凭空造岗位：默认只渲染「目录下已有同名 md」的岗位，避免顺手给 catpaw/reviewer 建文件。
  - 只读校验：--check 不写文件、不写库。
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
AGENTS_DIR = Path(os.getenv("OPENCODE_AGENTS_DIR") or (Path.home() / ".config" / "opencode" / "agents"))
BACKUP_ROOT = Path(os.getenv("POST_SYNC_BACKUP_ROOT") or "D:/temp/ai/dsh-zhishu-memory/backup-20261207")

# schema 版本：模板块有实质改动时 +1，让所有 md 重新渲染一次
SCHEMA = 1

# 权限小表：按 id 决定 deny edit。表里没有的岗位默认可写。
# 只读岗位（审计/调研）不许改文件；全部岗位都不许再派子智能体。
DENY_EDIT_IDS = ("auditor", "scout")

MARK = "<!-- GENERATED from mem.post id={pid} duties_sha256={dh} schema={schema} · 手改会被 `tools/post_sync.py --check` 判为漂移；改岗位请改 mem.post 后跑 `--render` -->"

ROLE_PREAMBLE = """你是「{name}」（post:{pid}）。

## 角色前提（所有岗位通用）
- 你的职责、模型、权限由 mem.post 定义；这份 md 是生成物，手改不算数。
- 开工第一动作：`zhishu-memory.gate({{query: "<任务原话>"}})` 读规则/红线；与任务冲突时以 rule/redline 和最新 decision 为准。
- 有任务卡就先 `collab_task_get({{task_id}})` 读全 brief；认领被拒（已认领）就停手报告。
- 回复用中文，先结论后证据，结论必须能被别人重跑复现。{readonly_line}"""

READONLY_LINE = "\n- 本岗位只读：权限表 deny edit，不改代码/配置，不写业务表。"

BODY_DUTIES_HEAD = "## 岗位职责（mem.post.duties）"

WRITEBACK = """## 写回四件套（做完必做，否则这轮不算完）
1. `collab_task_progress`：每完成一块记一条（note ≤200 字）。
2. `collab_task_finish({ok, anchor:"文件:行号", done_items, undone_items, acceptance_result:"自测结果，待独立验收"})`，**不要自评 passed**。
3. `zhishu-memory.remember({kind:"decision", text:"结论 + 命令原文与输出 + 出处"})`。
4. 有复用价值就 `idea_add`（≤200 字，带 task_id 与 run_log_ref）。"""

HARD_BOUNDS = """## 硬边界（所有岗位通用）
- 不重启 zhishu-mem-app / zhishu-mem-pg / zhishu-qdrant / zhishu-mem-panel。
- 删除/移动文件前必须有可还原备份并校验 sha256；不能确认就不删，改为报告。
- 密钥明文不进代码、不进文档、不进 git。
- 不做任务卡之外的重构，不顺手格式化无关文件。
- 不调用其它子智能体（权限表已 deny subagent）。"""


def _load_dsn() -> tuple[str, str]:
    """复用 app/config.py 的 MEM_DSN / DEFAULT_USER 口径；导入期的 stdout 噪音吞掉。"""
    sys.path.insert(0, str(REPO))
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            from app.config import DEFAULT_USER, MEM_DSN  # type: ignore
        return MEM_DSN, DEFAULT_USER
    except BaseException:
        dsn = os.getenv("MEM_DSN", "")
        if not dsn:
            raise SystemExit("[post_sync] 读不到 MEM_DSN（app/config.py 与 .env 都失败）")
        return dsn, os.getenv("MEM_DEFAULT_USER", "owner")


def fetch_posts() -> list[dict[str, Any]]:
    dsn, uid = _load_dsn()
    import psycopg  # type: ignore

    with psycopg.connect(dsn, connect_timeout=3) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """select id, name, post_title, duties, model, role, enabled, meta
                     from mem.ai_roster
                    where user_id=%s
                    order by id""",
                (uid,),
            )
            cols = [d.name for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]


def _meta(post: dict[str, Any]) -> dict[str, Any]:
    raw = post.get("meta")
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            got = json.loads(raw)
            return got if isinstance(got, dict) else {}
        except Exception:
            return {}
    return {}


def description(post: dict[str, Any]) -> str:
    """description 取 mem.post：meta.description > post_title + duties 第一句。

    description 是主控派单时唯一看到的说明，所以拼上 duties 首句（仍全部来自 mem.post，
    不新增业务数据），避免只剩一个岗位名导致派单选错人。
    """
    meta = _meta(post)
    for key in ("description", "summary"):
        val = str(meta.get(key) or "").strip()
        if val:
            return val
    title = str(post.get("post_title") or post.get("name") or post["id"]).strip()
    first = duties(post).split("。")[0].strip()
    if not first or first in title:
        return title
    text = f"{title}。{first}。"
    return text if len(text) <= 200 else text[:199] + "…"


def duties(post: dict[str, Any]) -> str:
    return str(post.get("duties") or "").strip()


def duties_hash(post: dict[str, Any]) -> str:
    return hashlib.sha256(duties(post).encode("utf-8")).hexdigest()[:16]


def permissions(post: dict[str, Any]) -> list[tuple[str, str, str]]:
    pid = str(post["id"])
    rows: list[tuple[str, str, str]] = []
    if pid in DENY_EDIT_IDS:
        rows.append(("edit", "*", "deny"))
    rows.append(("subagent", "*", "deny"))
    return rows


def render(post: dict[str, Any]) -> str:
    pid = str(post["id"])
    body_duties = duties(post)
    if not body_duties:
        raise SystemExit(f"[post_sync] mem.post {pid} 的 duties 为空，拒绝生成空职责的 md")

    lines = [
        "---",
        f"description: {description(post)}",
        "mode: subagent",
        f"model: {post.get('model') or ''}",
        "permissions:",
    ]
    for action, resource, effect in permissions(post):
        lines.append(f"  - action: {action}")
        lines.append(f'    resource: "{resource}"')
        lines.append(f"    effect: {effect}")
    lines.append("---")
    lines.append("")

    lines.append(MARK.format(pid=pid, dh=duties_hash(post), schema=SCHEMA))
    lines.append(ROLE_PREAMBLE.format(
        name=str(post.get("name") or pid),
        pid=pid,
        readonly_line=READONLY_LINE if pid in DENY_EDIT_IDS else "",
    ).rstrip())
    lines.append("")
    lines.append(BODY_DUTIES_HEAD)
    lines.append(body_duties)
    lines.append("")
    lines.append(WRITEBACK)
    lines.append("")
    lines.append(HARD_BOUNDS)
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 比对

def _split(text: str) -> tuple[str, str, str]:
    """返回 (frontmatter, body, 原始文本)。"""
    if not text.startswith("---"):
        return "", text, text
    end = text.find("\n---", 3)
    if end < 0:
        return "", text, text
    return text[3:end], text[end + 4:], text


def _frontmatter_fields(fm: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    perms: list[str] = []
    in_perms = False
    for raw in fm.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if line.strip() == "permissions:":
            in_perms = True
            continue
        if in_perms:
            stripped = line.strip()
            if stripped.startswith("- action:"):
                perms.append(stripped.split(":", 1)[1].strip())
            elif stripped.startswith("effect:"):
                perms.append("effect:" + stripped.split(":", 1)[1].strip())
            continue
        if ":" in line:
            key, val = line.split(":", 1)
            fields[key.strip()] = val.strip()
    fields["permissions"] = ",".join(perms)
    return fields


def diff_fields(expected: str, actual: str) -> list[str]:
    """列出 expected 与 actual 的差异字段；空列表=一致。"""
    if expected == actual:
        return []
    e_fm, e_body, _ = _split(expected)
    a_fm, a_body, _ = _split(actual)
    drift: list[str] = []
    ef, af = _frontmatter_fields(e_fm), _frontmatter_fields(a_fm)
    for key in ("description", "mode", "model", "permissions"):
        if ef.get(key, "") != af.get(key, ""):
            drift.append(key)
    e_dh = _duties_hash_of(e_body)
    a_dh = _duties_hash_of(a_body)
    if e_dh != a_dh:
        drift.append("duties_hash")
    elif not drift and e_body != a_body:
        drift.append("body")
    return drift or ["unknown"]


def _duties_hash_of(body: str) -> str:
    """从 GENERATED 标记行取 duties_sha256；没有标记行返回空串。"""
    for line in body.splitlines():
        if "duties_sha256=" in line:
            return line.split("duties_sha256=", 1)[1].split(" ")[0].strip()
    return ""


def _backup(path: Path, root: Path, stamp: str, manifest: list[dict[str, str]]) -> None:
    target_dir = root / f"agents-{stamp}"
    target_dir.mkdir(parents=True, exist_ok=True)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    dst = target_dir / path.name
    shutil.copy2(path, dst)
    after = hashlib.sha256(dst.read_bytes()).hexdigest()
    if before != after:
        raise SystemExit(f"[post_sync] 备份校验失败，停止写入：{path} {before} != {after}")
    manifest.append({"file": path.name, "sha256_before": before, "backup": str(dst)})


def _target_posts(posts: list[dict[str, Any]], ids: list[str] | None) -> tuple[list[dict[str, Any]], list[str]]:
    if ids:
        wanted = [i.strip().lower() for i in ids if i.strip()]
        by_id = {str(p["id"]): p for p in posts}
        missing = [i for i in wanted if i not in by_id]
        if missing:
            raise SystemExit("[post_sync] mem.post 里没有这些岗位：" + ", ".join(missing))
        return [by_id[i] for i in wanted], []
    kept, skipped = [], []
    for post in posts:
        pid = str(post["id"])
        if not post.get("enabled", True):
            skipped.append(pid)
            continue
        if (AGENTS_DIR / f"{pid}.md").exists():
            kept.append(post)
        else:
            skipped.append(pid)
    return kept, skipped


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="mem.post → opencode agents/*.md 生成器")
    ap.add_argument("--check", action="store_true", help="只比对不写；有漂移返回 1")
    ap.add_argument("--render", action="store_true", help="写入 md（幂等）")
    ap.add_argument("--ids", default="", help="逗号分隔的岗位 id；留空=目录下已有 md 的岗位")
    ap.add_argument("--json", action="store_true", help="机器可读输出")
    args = ap.parse_args(argv)

    if not args.check and not args.render:
        ap.error("必须给 --check 或 --render")

    try:
        posts = fetch_posts()
    except SystemExit:
        raise
    except Exception as exc:  # 读库失败：护栏场景下只降级，不打断会话
        print(f"[post_sync] 读 mem.post 失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    ids = [x for x in args.ids.split(",")] if args.ids else None
    targets, skipped = _target_posts(posts, ids)

    if args.check:
        drifts: list[dict[str, Any]] = []
        for post in targets:
            path = AGENTS_DIR / f"{post['id']}.md"
            if not path.exists():
                drifts.append({"file": str(path), "fields": ["missing"]})
                continue
            got = diff_fields(render(post), path.read_text(encoding="utf-8"))
            if got:
                drifts.append({"file": str(path), "fields": got, "id": str(post["id"])})
        if args.json:
            print(json.dumps({"ok": not drifts, "drift": drifts, "skipped": skipped,
                              "checked": [p["id"] for p in targets]}, ensure_ascii=False))
        else:
            for item in drifts:
                print(f"{item['file']}: {', '.join(item['fields'])}")
            print(f"[post_sync] check: {len(targets)} 个岗位，{len(drifts)} 处漂移"
                  + (f"，跳过 {','.join(skipped)}" if skipped else ""))
        return 1 if drifts else 0

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    manifest: list[dict[str, str]] = []
    written: list[str] = []
    for post in targets:
        path = AGENTS_DIR / f"{post['id']}.md"
        data = render(post).encode("utf-8")
        if path.exists() and path.read_bytes() == data:
            continue
        if path.exists():
            _backup(path, BACKUP_ROOT, stamp, manifest)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        written.append(str(post["id"]))

    if manifest:
        (BACKUP_ROOT / f"agents-{stamp}" / "MANIFEST.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps({"ok": True, "written": written, "backup": str(BACKUP_ROOT / f"agents-{stamp}"),
                          "unchanged": [p["id"] for p in targets if str(p["id"]) not in written]},
                         ensure_ascii=False))
    else:
        print(f"[post_sync] render: 写入 {len(written)} 个（{','.join(written) or '无变化'}），"
              f"未变 {len(targets) - len(written)}"
              + (f"，备份 {BACKUP_ROOT / f'agents-{stamp}'}" if manifest else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
