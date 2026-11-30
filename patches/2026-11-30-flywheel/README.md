flywheel_eval.py 补丁（2026-11-30，技术副总 → 审计线落地）

目标脚本：C:\Users\<user>\.dsh\bot\workspace\scripts\flywheel_eval.py（723 行，34178 B）
本补丁**只动三处**，不动主流程、不动判定、不动产物结构（只加字段）：

  1. 探针身份：`x-client: flywheel` → `x-client: probe:flywheel`（2 处）
     原因（ 2026-11-30 第 4 条）：探针和真实调用方共用名字，翻 REQUIRE_KEY=1 时
     会把「故意不带 key」的探针误判成「漏带 key 的真实调用方」。
  2. 空召回行保留原始 query：给 count==0 的行补 `full_query`
     原因：现有 `query` 字段截到 100 字（第 488 行），拿它复现会改变检索输入，
     复现结论不可信。
  3. 收尾挂一次复现：`summary["empty_repro"] = attach_repro(...)`
     产出「首采 / 复现」两栏 + 当轮索引快照（documents、uptime、index.ready/age_ms）。

---
diff --git a/scripts/flywheel_eval.py b/scripts/flywheel_eval.py
--- a/scripts/flywheel_eval.py
+++ b/scripts/flywheel_eval.py
@@ -45,8 +45,8 @@
 def _auth_headers(extra=None):
-    h = {"x-client": "flywheel"}          # 2026-11-26 定：追调用方用 x-client，不用 IP（本机全是 127.0.0.1）
+    h = {"x-client": "probe:flywheel"}    # 2026-11-30 定：探针单独身份，别和真实调用方同名
@@ -59,7 +59,7 @@
-    headers = {"content-type": "application/json; charset=utf-8", "x-client": "flywheel"}
+    headers = {"content-type": "application/json; charset=utf-8", "x-client": "probe:flywheel"}
@@ -485,6 +485,10 @@
     gate_rows.append({
         "at": q["at"], "query": text[:100].replace("\n", " "), "qtype": qtype_of(text),
         "count": len(ids),
         "ids": ids,
         "titles": [(r.get("title") or r.get("snippet", "")[:30]) for r in (g.get("results") or [])
                    if r.get("id") in snap_docs or r.get("id") in snap_convs],
         "ms": round(gms, 1),
     })
+    # 2026-11-30 补：空召回要能原样复现，query 字段截断过不能拿来复现
+    if not ids:
+        gate_rows[-1]["full_query"] = text
@@ -717,6 +721,13 @@
         "queue_pending": (queue.get("by_status") or {}).get("pending"),
     },
 }
 
+# 2026-11-30 补：空召回抽 ≤5 条复现 + 当轮索引快照（技术副总交，审计线落地）
+try:
+    from flywheel_repro import attach_repro
+    summary["empty_repro"] = attach_repro(gate_rows, BASE)
+except Exception as _e:
+    summary["empty_repro"] = {"error": "%s: %s" % (type(_e).__name__, _e)}
+
 _write({"summary": summary, "gate_rows": gate_rows, "stability": stab})
 print(json.dumps(summary, ensure_ascii=False, indent=2))
 print("wrote", OUT)
---

应用方式（Windows 上 `patch` 不一定有，二选一）：
  A. `git apply --reject 2026-11-30-flywheel.patch`（在 workspace 目录，若它是 git 仓库）
  B. `python apply_patch.py`（本目录自带，按精确字符串替换并逐处打印 OK/FAIL，失败不动文件）

落地后自验（三条）：
  1. `python scripts/flywheel_eval.py --probe-only` → 探针那两次请求 `x-client` 应是 `probe:flywheel`，
     在 `logs/access.log` 或 `auth-events.jsonl` 的 `xc` 字段里能看到。
  2. 跑一轮真实测评 → 产物 `data/audit/eval-*.json` 里 `summary.empty_repro` 有
     `sampled / samples[].first / repro_1 / repro_2 / recovered / env{index...}`。
  3. 当天 `gate` 返回体里应带 `index{ready,docs,age_ms}` 与 `partial`（记忆服务 2026-11-30 已上线，
     见 commit 5e8d42c）；若字段缺失说明服务没重建，先查服务再怀疑补丁。
