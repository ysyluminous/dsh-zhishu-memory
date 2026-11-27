#!/usr/bin/env python
"""smoke_container.py — 41012 镜像重建后的「在临时容器里先验」三项冒烟。

为什么有它（2026-11-27 定）：生产镜像重建前，先在换端口的临时容器里验这三项，
过了再 `up -d --no-build --force-recreate`；不过就停在临时容器，原样不动。

用法（宿主执行，容器名换成临时容器）：

    docker cp tools/smoke_container.py <容器>:/tmp/smoke.py
    docker exec -w /app -e PYTHONPATH=/app <容器> python /tmp/smoke.py

    # 起临时容器（换端口、连同一 pg16）：
    docker run -d --name zhishu-mem-app-smoke --network zhishu-memory_default \
      -p 127.0.0.1:41099:41012 \
      -e "MEM_DSN=postgresql://postgres:<pw>@pg16:5432/mem" \
      -e HOST=0.0.0.0 -e PORT=41012 -e MEM_ALLOW_REMOTE_BIND=1 -e MEM_BIND_IN_CONTAINER=1 \
      -e MEM_DEFAULT_USER=owner -e MEM_REQUIRE_KEY=0 -e MEM_DATA_DIR=/data \
      -e MEM_CONTAINER_NAME=zhishu-mem-app-smoke -e MEM_IMAGE_TAG=<tag> -e TZ=Asia/Shanghai \
      -v "D:/code/yunxiao/zhishu/data:/data" zhishu-mem-app:<tag>

⚠ 副作用：第 2 项会往**真实的** data/audit/rules.jsonl 追加一对行
（一条 smoke 规则 + 一条 remove 墓碑，路径 `smoke/<日期>-mandatory-check`），
跑完 active() 里不残留。要在零副作用下跑，给容器设 MEM_RULES_PATH=/tmp/rules-smoke.jsonl。

退出码：0 = 三项全过；2 = 有项没过（JSON 里看到具体哪项）。
"""
import json
import sys
import traceback

results = {}

# ---- 1) 事项导航：navigate 真返回、不抛 ----
try:
    from app import issues

    r = issues.navigate("预热", limit=1, include_cards=True)
    assert isinstance(r, dict), f"返回类型异常: {type(r)}"
    results["navigate"] = {"ok": True, "keys": sorted(r)[:8]}
except Exception as exc:  # noqa: BLE001
    results["navigate"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                           "tb": traceback.format_exc().splitlines()[-3:]}

# ---- 2) mandatory 强制规则：落盘 → 读回 → 排序在前 → 清掉 ----
SMOKE_PATH = "smoke/20261127-mandatory-check"
try:
    from app import rules

    before = rules.get(SMOKE_PATH)
    rules.set_rule(SMOKE_PATH, uid="owner", kind="rule",
                   title="冒烟：mandatory 往返测试（跑完即删）",
                   summary="临时容器冒烟，验证 mandatory 字段能落盘并读回",
                   priority=99, pinned=True, mandatory=True,
                   source="smoke", anchor="tools/smoke_container.py", by="ai")
    got = rules.get(SMOKE_PATH)
    act = rules.active("owner")
    first = act[0] if act else {}
    rules.remove(SMOKE_PATH)
    after = rules.get(SMOKE_PATH)
    results["mandatory"] = {
        "ok": bool(got and got.get("mandatory") is True and after is None),
        "before_exists": bool(before),
        "written_mandatory": None if not got else got.get("mandatory"),
        "read_back_pinned": None if not got else got.get("pinned"),
        "active_first_mandatory": None if not first else first.get("mandatory"),
        "after_remove_exists": after is not None,
    }
except Exception as exc:  # noqa: BLE001
    results["mandatory"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                            "tb": traceback.format_exc().splitlines()[-3:]}

# ---- 3) console 的 compat 路由：契约见 app/console.html ----
try:
    from app.mcp_server import mcp

    app = mcp.http_app(path="/mcp")
    want = {
        "/console/api/compat": {"GET"},          # 列表
        "/console/api/compat/preview": {"GET"},  # 预览（需 ?id=）
        "/console/api/compat/apply": {"POST"},   # 追加
        "/console/api/compat/prompt": {"GET", "POST"},  # 读 / 保存同一路径
    }
    found: dict[str, list[str]] = {}
    for route in app.routes:
        p = getattr(route, "path", "")
        if "compat" in p:
            got = set(getattr(route, "methods", set()) or [])
            found[p] = sorted(set(found.get(p) or []) | got)
    missing = [p for p in want if p not in found]
    wrong = {p: {"want": sorted(want[p]), "got": found.get(p)} for p in want
             if p in found and not want[p].issubset(set(found[p] or []))}
    results["compat_routes"] = {"ok": not missing and not wrong, "found": found,
                                "missing": missing, "wrong": wrong}
except Exception as exc:  # noqa: BLE001
    results["compat_routes"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                                "tb": traceback.format_exc().splitlines()[-3:]}

ok = all(v.get("ok") for v in results.values())
print(json.dumps({"ok": ok, "results": results}, ensure_ascii=False, indent=2, default=str))
sys.exit(0 if ok else 2)
