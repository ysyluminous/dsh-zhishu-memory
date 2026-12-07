#!/usr/bin/env python3
"""ingest_workbuddy: WorkBuddy 本地 md -> mem.doc（C1 / t-20261205-1f0882）

依据冻结设计 spec/workbuddy-entity-governance-design-20261205.md：
  - path=workbuddy/<rel>，kind 按 4.2 判定表，version 从文件名 -vK 取
  - 原文全文入 doc.body；source_path/source_hash 记溯源
  - 增量水位 mem.workbuddy_file：sha256 不变则跳过
  - 只增不删源；本脚本不删任何本地文件

用法：
  python tools/ingest_workbuddy.py --dry-run                 # 预览
  python tools/ingest_workbuddy.py --apply                   # 正式写入
  python tools/ingest_workbuddy.py --apply --root <dir>      # 指定根目录
"""
from __future__ import annotations
import argparse, hashlib, json, re, sys
from pathlib import Path

ROOT = Path(r"C:\Users\asywr\WorkBuddy")
SKIP_PARTS = {"node_modules", ".agents", ".git", "__pycache__", ".venv"}
DSN = "host=127.0.0.1 port=41023 dbname=mem user=postgres password=local_dev_only sslmode=disable"

# kind 判定（顺序即优先级；见设计 §4.2）
RULES = [
    (re.compile(r"review-log|审核记录", re.I), "review"),
    (re.compile(r"storyboard|分镜", re.I), "artifact"),
    (re.compile(r"shot-prompts|提示词", re.I), "artifact"),
    (re.compile(r"frames-manifest|frames", re.I), "artifact"),
    (re.compile(r"delivery|交付", re.I), "report"),
    (re.compile(r"方案|蓝图|接入", re.I), "design"),
    (re.compile(r"报告|复检|核查|复盘", re.I), "report"),
    (re.compile(r"施工单|计划|清单|todo", re.I), "plan"),
    (re.compile(r"pending-memory", re.I), "event"),
    (re.compile(r"^SKILL\.md$", re.I), "skill"),
    (re.compile(r"\.workbuddy[/\\]memory[/\\]", re.I), "event"),
    # story/定稿：放在 README 之后，避免被 README 截断
    (re.compile(r"定稿|story", re.I), "artifact"),
    (re.compile(r"^README", re.I), "doc"),
    (re.compile(r"规范|协议|原则|规则|标准|流程|指南|说明|手册|指北|best-practice", re.I), "spec"),
]
VER_RE = re.compile(r"-v(\d+)(?=\.[^.]+$)")
PROJ_HINT = re.compile(r"^(silk-scarf-film|伤寒论|zhishu|国学|mysql|资源详情|explain|同步机制)")


def classify(rel: str) -> tuple[str, int, str]:
    """返回 (kind, version, doc_key)"""
    name = Path(rel).name
    kind = "doc"
    for rx, k in RULES:
        if rx.search(name):
            kind = k
            break
    mv = VER_RE.search(name)
    ver = int(mv.group(1)) if mv else 1
    parts = rel.replace("\\", "/").split("/")
    proj = next((p for p in parts if PROJ_HINT.match(p)), parts[-2] if len(parts) > 1 else "misc")
    stem = re.sub(r"-v\d+(?=\.[^.]+$)", "", Path(name).stem)
    return kind, ver, f"{proj}/{kind}/{stem}"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def title_of(text: str, fallback: str) -> str:
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("# "):
            return s[2:].strip()[:200]
    return fallback[:200]


def collect(root: Path) -> list[dict]:
    out = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if any(part in SKIP_PARTS for part in p.parts):
            continue
        if p.suffix.lower() != ".md":
            continue
        try:
            raw = p.read_bytes()
            text = raw.decode("utf-8")
        except Exception as e:  # noqa: BLE001
            print(f"  [skip-read] {rel}: {e}")
            continue
        kind, ver, dkey = classify(rel)
        out.append({
            "path": "workbuddy/" + rel,
            "abs_path": str(p),
            "rel": rel,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "size": len(raw),
            "kind": kind,
            "version": ver,
            "doc_key": dkey,
            "title": title_of(text, Path(rel).stem),
            "body": text,
        })
    out.sort(key=lambda x: x["path"])
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true", help="忽略水位，强制重写（用于修正 kind/解析）")
    ap.add_argument("--root", default=str(ROOT))
    args = ap.parse_args()
    root = Path(args.root)
    files = collect(root)
    print(f"扫描 md：{len(files)} 篇（root={root}）")

    if args.dry_run:
        by_kind: dict[str, int] = {}
        for f in files:
            by_kind[f["kind"]] = by_kind.get(f["kind"], 0) + 1
        print("kind 分布：", json.dumps(by_kind, ensure_ascii=False))
        v = sum(1 for f in files if f["version"] > 1)
        print(f"版本链(v>1)：{v} 篇")
        print("样例 5 条：")
        for f in files[:5]:
            print(f"  {f['kind']:9s} v{f['version']} {f['doc_key']}  <- {f['rel']}")
        return 0

    if not args.apply:
        print("需 --dry-run 或 --apply")
        return 2

    import psycopg
    conn = psycopg.connect(DSN)
    cur = conn.cursor()
    n_ins = n_skip = 0
    for f in files:
        cur.execute("select sha256 from mem.workbuddy_file where path=%s", (f["path"],))
        row = cur.fetchone()
        if row and row[0] == f["sha256"] and not args.force:
            n_skip += 1
            continue
        # prev_id：同 doc_key 且 version-1 的 path
        prev = ""
        if f["version"] > 1:
            # 同前缀前推一版
            m = re.match(r"^(.*)-v(\d+)(\.[^.]+)$", Path(f["rel"]).name)
            if m:
                cand = f"{m.group(1)}-v{int(m.group(2))-1}{m.group(3)}"
                prev_rel = str(Path(f["rel"]).parent / cand).replace("\\", "/")
                prev = "workbuddy/" + prev_rel
        cur.execute(
            """insert into mem.doc(path,kind,title,body,hash,visibility,version,prev_id,doc_key,source_path,source_hash)
               values (%s,%s,%s,%s,%s,'personal',%s,%s,%s,%s,%s)
               on conflict (path) do update set kind=excluded.kind,title=excluded.title,body=excluded.body,
                 hash=excluded.hash,version=excluded.version,prev_id=excluded.prev_id,doc_key=excluded.doc_key,
                 source_path=excluded.source_path,source_hash=excluded.source_hash,updated_at=now()""",
            (f["path"], f["kind"], f["title"], f["body"], f["sha256"], f["version"],
             prev, f["doc_key"], f["abs_path"], f["sha256"]))
        cur.execute(
            """insert into mem.workbuddy_file(path,abs_path,sha256,size,imported_at)
               values (%s,%s,%s,%s,now())
               on conflict (path) do update set abs_path=excluded.abs_path,sha256=excluded.sha256,
                 size=excluded.size,imported_at=now(),deleted_at=null""",
            (f["path"], f["abs_path"], f["sha256"], f["size"]))
        n_ins += 1
    conn.commit()
    cur.execute("select count(*) from mem.doc where path like 'workbuddy/%'")
    total_doc = cur.fetchone()[0]
    cur.execute("select count(*) from mem.workbuddy_file")
    total_wm = cur.fetchone()[0]
    conn.close()
    print(f"新增/更新 {n_ins}，跳过(未变) {n_skip}")
    print(f"mem.doc workbuddy/* = {total_doc}；mem.workbuddy_file = {total_wm}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
