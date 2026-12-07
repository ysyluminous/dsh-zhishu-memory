#!/usr/bin/env python3
"""ingest_md_corpus: 通用 markdown 语料 -> mem.doc + extract.role（可复用迁移工具）

来源：收编项目 C1（t-20261205-1f0882，WorkBuddy→mem）。
本工具把"某目录下的 md 文档族"按统一 schema 治理入 mem，**不绑定 WorkBuddy**，
任意机器/任意项目都能用：换 --root 即可。

设计依据（冻结）：spec/workbuddy-entity-governance-design-20261205.md

能力：
  - kind 判定（可插拔规则）：报告/方案/产物/评审/计划/规范…
  - version 版本链（-vK → mem.doc.version + prev_id）
  - 增量水位（sha256 不变则跳过；--force 强制重解析）
  - 五段叙事抽取（symptom/root_cause/solution/outcome/reuse_note）→ mem.extract.role
  - 只增不删源；不删任何本地文件
  - dry-run / apply 两段式；幂等可复跑

用法：
  python tools/ingest_md_corpus.py --dry-run --root <dir>
  python tools/ingest_md_corpus.py --apply   --root <dir> [--force]
  python tools/ingest_md_corpus.py --apply   --root <dir> --prefix docs   # path 前缀，默认 workbuddy
  python tools/ingest_md_corpus.py --extract-narrative --root <dir>        # 仅拆五段叙事
"""
from __future__ import annotations
import argparse, hashlib, json, re, sys
from pathlib import Path

DEFAULT_ROOT = Path(r"C:\Users\asywr\WorkBuddy")
SKIP_PARTS = {"node_modules", ".agents", ".git", "__pycache__", ".venv", ".idea"}
DSN = "host=127.0.0.1 port=41023 dbname=mem user=postgres password=local_dev_only sslmode=disable"

# ---- kind 判定（顺序=优先级）----
RULES = [
    (re.compile(r"pending-memory|postmortem|复盘", re.I), "event"),
    (re.compile(r"review-log|审核记录", re.I), "review"),
    (re.compile(r"storyboard|分镜", re.I), "artifact"),
    (re.compile(r"shot-prompts|提示词", re.I), "artifact"),
    (re.compile(r"frames-manifest|frames|首尾帧", re.I), "artifact"),
    (re.compile(r"delivery|交付", re.I), "report"),
    (re.compile(r"方案|蓝图|接入", re.I), "design"),
    (re.compile(r"报告|复检|核查", re.I), "report"),
    (re.compile(r"施工单|计划|清单|todo|排期", re.I), "plan"),
    (re.compile(r"memory[/\\]\d{4}-\d{2}-\d{2}|\.workbuddy", re.I), "event"),
    (re.compile(r"定稿|story|脚本", re.I), "artifact"),
    (re.compile(r"^README", re.I), "doc"),
    (re.compile(r"规范|协议|原则|规则|标准|流程|指南|说明|手册|指北|best-practice|spec", re.I), "spec"),
]
VER_RE = re.compile(r"-v(\d+)(?=\.[^.]+$)")

# ---- 五段叙事判别（用于 .workbuddy/memory/*.md 与 pending-memory）----
NARRATIVE_HINTS = {
    "symptom": r"现象|症状|表现",
    "root_cause": r"根因|原因|为什么",
    "solution": r"解法|方案|处理|改动|修复",
    "outcome": r"结果|结论|效果|收益",
    "reuse_note": r"复用要点|复用|经验|教训|注意",
}
ROLE_KIND = {"symptom": "fact", "root_cause": "fact", "solution": "decision",
             "outcome": "fact", "reuse_note": "summary"}


def classify(rel: str) -> tuple[str, int, str]:
    name = Path(rel).name
    kind = "doc"
    for rx, k in RULES:
        if rx.search(name):
            kind = k
            break
    mv = VER_RE.search(name)
    ver = int(mv.group(1)) if mv else 1
    parts = rel.replace("\\", "/").split("/")
    proj = next((p for p in parts if len(p) > 3 and not p.startswith(".")), parts[-2] if len(parts) > 1 else "misc")
    stem = re.sub(r"-v\d+(?=\.[^.]+$)", "", Path(name).stem)
    return kind, ver, f"{proj}/{kind}/{stem}"


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def title_of(text: str, fallback: str) -> str:
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("# "):
            return s[2:].strip()[:200]
    return fallback[:200]


def collect(root: Path, prefix: str) -> list[dict]:
    out = []
    for p in root.rglob("*"):
        if not p.is_file() or p.suffix.lower() != ".md":
            continue
        rel = p.relative_to(root).as_posix()
        if any(part in SKIP_PARTS for part in p.parts):
            continue
        try:
            raw = p.read_bytes()
            text = raw.decode("utf-8")
        except Exception as e:  # noqa: BLE001
            print(f"  [skip-read] {rel}: {e}")
            continue
        kind, ver, dkey = classify(rel)
        out.append({"path": f"{prefix}/{rel}", "abs_path": str(p), "rel": rel,
                    "sha256": sha256_bytes(raw), "size": len(raw),
                    "kind": kind, "version": ver, "doc_key": dkey,
                    "title": title_of(text, Path(rel).stem), "body": text})
    out.sort(key=lambda x: x["path"])
    return out


def split_narrative(text: str) -> dict[str, str]:
    """从叙事文本中粗抽五段：按小节标题匹配；返回 {role: body}"""
    result: dict[str, str] = {}
    lines = text.splitlines()
    sections: list[tuple[str, str]] = []  # (heading, body)
    cur_h, cur_b = "", []
    for ln in lines:
        if ln.lstrip().startswith("#"):
            if cur_h or cur_b:
                sections.append((cur_h, "\n".join(cur_b).strip()))
            cur_h, cur_b = ln.strip(), []
        else:
            cur_b.append(ln)
    if cur_h or cur_b:
        sections.append((cur_h, "\n".join(cur_b).strip()))
    for role, hint in NARRATIVE_HINTS.items():
        for h, b in sections:
            if re.search(hint, h) and b:
                result[role] = b[:2000]
                break
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--prefix", default="workbuddy")
    ap.add_argument("--extract-narrative", action="store_true", help="仅拆五段叙事到 extract")
    args = ap.parse_args()
    root = Path(args.root)
    files = collect(root, args.prefix)
    print(f"扫描 md：{len(files)} 篇（root={root}, prefix={args.prefix}）")

    if args.dry_run:
        by_kind: dict[str, int] = {}
        for f in files:
            by_kind[f["kind"]] = by_kind.get(f["kind"], 0) + 1
        print("kind 分布：", json.dumps(by_kind, ensure_ascii=False))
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
    n_ins = n_skip = n_role = 0
    for f in files:
        cur.execute("select sha256 from mem.workbuddy_file where path=%s", (f["path"],))
        row = cur.fetchone()
        if row and row[0] == f["sha256"] and not args.force and not args.extract_narrative:
            n_skip += 1
            continue
        prev = ""
        if f["version"] > 1:
            m = re.match(r"^(.*)-v(\d+)(\.[^.]+)$", Path(f["rel"]).name)
            if m:
                cand = f"{m.group(1)}-v{int(m.group(2))-1}{m.group(3)}"
                prev = "workbuddy/" + str(Path(f["rel"]).parent / cand).replace("\\", "/")
        if not args.extract_narrative:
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
        # 五段叙事（对日志/记忆类文本生效）
        roles = split_narrative(f["body"]) if (args.extract_narrative or f["kind"] == "event") else {}
        for role, body in roles.items():
            eid = "ex-" + hashlib.sha256(f"{f['path']}#{role}".encode()).hexdigest()[:12]
            cur.execute(
                """insert into mem.extract(id,user_id,source_item_id,kind,title,body,confidence,state,role)
                   values (%s,'owner',%s,%s,%s,%s,0.8,'extracted',%s)
                   on conflict (id) do update set body=excluded.body,title=excluded.title,kind=excluded.kind""",
                (eid, f["path"], ROLE_KIND[role], f"{f['title']} · {role}", body, role))
            n_role += 1
    conn.commit()
    cur.execute("select count(*) from mem.doc where path like %s", (f"{args.prefix}/%",))
    total_doc = cur.fetchone()[0]
    conn.close()
    print(f"doc 新增/更新 {n_ins}，跳过 {n_skip}，extract(role) 写入 {n_role}")
    print(f"mem.doc {args.prefix}/* = {total_doc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
