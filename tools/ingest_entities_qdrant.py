#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ingest_entities_qdrant.py — 夜间飞轮 worker A（数据侧）

把 mem.entity 批量灌进 Qdrant collection `mem_entities`（2560 维 Cosine）。

做法：
  1. 从 mem.entity 取 name<>'' 的实体（只读，走 docker exec psql）。
  2. 跳过已在 Qdrant 里的点（point id = uuid5("mem.entity", entity_id)）。
  3. 文本 = name + "\\n" + kind；调本地 embedding 服务（18081）拿 2560 维向量。
  4. upsert 到 Qdrant，payload: {id, kind, name}。
  5. 同 id 幂等、失败重试 2 次、每 10 条打印进度、--dry-run 只看不写。

边界：只读 mem 库；不删 Qdrant 点；不调用付费模型；单次 <= --limit（默认 50，硬上限 500）。

用法：
  python ingest_entities_qdrant.py --dry-run            # 看会处理哪些
  python ingest_entities_qdrant.py --limit 50           # 真跑 50 条
  python ingest_entities_qdrant.py --limit 50 --user owner
"""

import argparse
import json
import sys
import time
import uuid
import urllib.request
import urllib.error

# ---- 配置（环境已验证可用，见任务卡）----
EMB_URL = "http://127.0.0.1:18081/v1/embeddings"
EMB_MODEL = "x"
EMB_TIMEOUT = 60
QDRANT_URL = "http://127.0.0.1:41024"
COLLECTION = "mem_entities"
PG_CONTAINER = "zhishu-mem-pg"
PG_DB = "mem"
PG_USER = "postgres"
FIELD_SEP = chr(0x1f)  # ASCII unit separator，避免与 name 内容冲突
MAX_LIMIT_HARD_CAP = 500  # 单次硬上限
RETRIES = 2


# ---- point id 派生：可复现、可检索复用 ----
def point_id_for(entity_id: str) -> str:
    """uuid5("mem.entity", id)：先由命名空间名 'mem.entity' 派生 UUID 命名空间，再对 id 派生。"""
    ns = uuid.uuid5(uuid.NAMESPACE_DNS, "mem.entity")
    return str(uuid.uuid5(ns, str(entity_id)))


# ---- 只读 mem 库：docker exec psql ----
def fetch_entities(conn_user=None, limit=None):
    sql = "select id, kind, name, user_id from mem.entity where name <> ''"
    if conn_user:
        sql += " and user_id = '" + conn_user.replace("'", "''") + "'"
    sql += " order by updated_at desc"
    if limit:
        sql += " limit %d" % int(limit)
    args = [
        "docker", "exec", PG_CONTAINER, "psql",
        "-U", PG_USER, "-d", PG_DB, "-t", "-A", "-F", FIELD_SEP, "-c", sql,
    ]
    import subprocess
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8")
    if p.returncode != 0:
        raise RuntimeError("psql failed rc=%d: %s" % (p.returncode, p.stderr.strip()))
    rows = []
    for line in p.stdout.splitlines():
        line = line.rstrip("\n")
        if not line.strip():
            continue
        parts = line.split(FIELD_SEP)
        if len(parts) < 3:
            continue
        rows.append({
            "id": parts[0],
            "kind": parts[1] if len(parts) > 1 else "",
            "name": parts[2] if len(parts) > 2 else "",
            "user_id": parts[3] if len(parts) > 3 else "",
        })
    return rows


# ---- 已有 point id（scroll 全量，分页）----
def existing_point_ids():
    ids = set()
    offset = None
    while True:
        body = {"limit": 1000, "with_payload": False, "with_vector": False}
        if offset:
            body["offset"] = offset
        data = _qdrant_post("/collections/%s/points/scroll" % COLLECTION, body, timeout=60)
        pts = data.get("result", {}).get("points", [])
        if not pts:
            break
        for pt in pts:
            ids.add(str(pt.get("id")))
        nxt = data.get("result", {}).get("next_page_offset")
        if not nxt:
            break
        offset = nxt
    return ids


# ---- HTTP helpers ----
class QdrantHTTPError(Exception):
    """携带 Qdrant 错误响应体，便于 failed.jsonl 记录真实原因。"""
    def __init__(self, status, body):
        self.status = status
        self.body = body
        super().__init__("HTTP %d: %s" % (status, body[:300]))


def _http_json(method, url, payload, timeout):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        raise QdrantHTTPError(e.code, body)


def _qdrant_post(path, payload, timeout=30):
    return _http_json("POST", QDRANT_URL + path, payload, timeout)


def _embed(text):
    """调 embedding，返回 2560 维 list。"""
    body = _http_json("POST", EMB_URL, {"model": EMB_MODEL, "input": text}, EMB_TIMEOUT)
    return body["data"][0]["embedding"]


def _embed_with_retry(text):
    last = None
    for attempt in range(RETRIES + 1):
        try:
            return _embed(text)
        except Exception as e:  # noqa
            last = e
            if attempt < RETRIES:
                time.sleep(1.5 * (attempt + 1))
    raise last


def _upsert_with_retry(points):
    """PUT /collections/{name}/points 用标准 {points:[...]} 格式。

    注：Qdrant 1.20.2 的 POST /points 要求 batch 结构 {ids,vectors,payloads}，
    而 PUT /points 接受标准 {points:[...]}（实测 POST 报 missing field `ids`）。
    """
    last = None
    for attempt in range(RETRIES + 1):
        try:
            return _http_json("PUT", QDRANT_URL + "/collections/%s/points?wait=true" % COLLECTION,
                              {"points": points}, timeout=120)
        except Exception as e:  # noqa
            last = e
            if attempt < RETRIES:
                time.sleep(1.5 * (attempt + 1))
    raise last


# ---- 主流程 ----
def main():
    ap = argparse.ArgumentParser(description="mem.entity -> Qdrant mem_entities 批量向量化")
    ap.add_argument("--limit", type=int, default=50, help="本次最多处理条数（默认 50，硬上限 500）")
    ap.add_argument("--dry-run", action="store_true", help="只打印将处理哪些，不写 Qdrant")
    ap.add_argument("--user", default=None, help="可选：只取该 user_id 的实体")
    args = ap.parse_args()

    limit = args.limit
    if limit > MAX_LIMIT_HARD_CAP:
        print("[warn] --limit=%d 超过硬上限 %d，已收敛到 %d" % (limit, MAX_LIMIT_HARD_CAP, MAX_LIMIT_HARD_CAP))
        limit = MAX_LIMIT_HARD_CAP
    if limit <= 0:
        print("[err] --limit 必须 > 0")
        sys.exit(2)

    print("[init] 读取 mem.entity (name<>'') ...")
    # 不设窗口：全量读取（当前约 2,000 行，很小）。
    # 旧实现 fetch_n = max(limit*3, limit+200) 配合 order by updated_at desc
    # 只会读到最近更新的 250 条，入库满 250 后永远轮不到第 251 条之后。
    rows = fetch_entities(conn_user=args.user)
    print("[init] mem.entity 总数 %d（name 非空）" % len(rows))

    print("[init] 读取 Qdrant 已有 point id ...")
    have = existing_point_ids()
    print("[init] Qdrant mem_entities 现有 %d 点" % len(have))

    todo = []
    skipped = 0
    for r in rows:
        pid = point_id_for(r["id"])
        if pid in have:
            skipped += 1
            continue
        todo.append((r, pid))
        if len(todo) >= limit:
            break

    # 剩余未入库 = 总数 - 已有 point 数（跨多次运行口径一致）
    remaining = len(rows) - len(have)
    print("[plan] 本轮将入库 %d 条 / 剩余未入库 %d 条%s" %
          (len(todo), remaining, "  (DRY-RUN，不写)" if args.dry_run else ""))
    for i, (r, pid) in enumerate(todo[:20]):
        print("  - [%s] kind=%s name=%s -> %s" % (r["id"], r["kind"], r["name"], pid))
    if len(todo) > 20:
        print("  ... 其余 %d 条省略" % (len(todo) - 20))

    if args.dry_run:
        print("[dry-run] 结束，未写入。")
        return

    added = 0
    failures = []
    for i, (r, pid) in enumerate(todo, 1):
        text = "%s\n%s" % (r["name"], r["kind"])
        try:
            vec = _embed_with_retry(text)
            if not vec or len(vec) != 2560:
                raise RuntimeError("embedding 维度异常: %s" % (len(vec) if vec else 0))
            _upsert_with_retry([{
                "id": pid,
                "vector": vec,
                "payload": {"id": r["id"], "kind": r["kind"], "name": r["name"]},
            }])
            added += 1
        except Exception as e:  # noqa
            failures.append({"id": r["id"], "name": r["name"], "err": str(e)})
            print("[fail] %s : %s" % (r["id"], e))
        if i % 10 == 0 or i == len(todo):
            print("[progress] %d/%d 已入库 %d 失败 %d" % (i, len(todo), added, len(failures)))

    # 失败隔离到 failed.jsonl
    if failures:
        try:
            import os
            fp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "failed_entities.jsonl")
            with open(fp, "a", encoding="utf-8") as f:
                for rec in failures:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print("[fail] %d 条失败已写入 %s" % (len(failures), fp))
        except Exception as e:  # noqa
            print("[warn] 写 failed.jsonl 失败: %s" % e)

    print("[done] 入库 %d 条 / 失败 %d 条" % (added, len(failures)))
    # 机器可读结果，便于 status 文件读取
    print("RESULT_JSON=" + json.dumps({"added": added, "failures": len(failures),
                                        "candidate": len(todo), "skipped": skipped},
                                       ensure_ascii=False))


if __name__ == "__main__":
    main()
