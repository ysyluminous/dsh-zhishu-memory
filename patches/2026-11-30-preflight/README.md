preflight_41012.py 补丁（2026-11-30，技术副总 → 审计线落地）

目标脚本：`C:\Users\<user>\.dsh\bot\workspace\scripts\preflight_41012.py`（8341 B，14 处 x-client 相关行里只有 2 处是设置头）
- `:63`  POST 探针（/gate）
- `:77`  GET 探针

**只改身份字符串**：`preflight` → `probe:preflight`。**不动超时、不动取数逻辑、不动判定**。
理由（ 2026-11-30 第 4 条）：探针与真实调用方同名时，翻 `MEM_REQUIRE_KEY=1` 会把
「故意不带 key 的探针」误判成「漏带 key 的真实调用方」。preflight 是验收前置探针，
改坏了会把「环境不对」和「探针不对」混起来，所以这一版只碰身份。

---
diff --git a/scripts/preflight_41012.py b/scripts/preflight_41012.py
--- a/scripts/preflight_41012.py
+++ b/scripts/preflight_41012.py
@@ -60,9 +60,9 @@
     body = json.dumps({"query": "preflight", "limit": 1}, ensure_ascii=False).encode("utf-8")
-    headers = {"Content-Type": "application/json; charset=utf-8", "x-client": "preflight"}
+    headers = {"Content-Type": "application/json; charset=utf-8", "x-client": "probe:preflight"}
@@ -74,7 +74,7 @@
-    headers = {"x-client": "preflight"}
+    headers = {"x-client": "probe:preflight"}
---

应用（与飞轮补丁同一套做法，审计线自己跑）：
```
python apply_patch.py --file C:\Users\<user>\.dsh\bot\workspace\scripts\preflight_41012.py --dry-run
```
本目录 dry-run 实测输出（2026-11-30，技术副总跑的，`rc=0`）：
```
[OK] x-client (POST probe)
[OK] x-client (GET probe)
[dry-run] 会改动 2 处，未落盘
```

落盘后自验（两条，缺一不算）：
1. `python scripts/preflight_41012.py` 正常跑完，退出码与之前一致（探针 PASS 才算数）；
2. `data\audit\preflight-41012.jsonl` 末行的 `x-client` 应为 `probe:preflight`
   （若这行不带 x-client 字段，就去 `logs/auth-events.jsonl` 找同一时刻的 `xc`）。

**注意**：翻开关之前跑这次验证，「不带 key」仍应 200；翻完之后「不带 key」应当 401——
那时探针身份是 `probe:preflight`，401 名单里出现它属于**预期**，不要当成漏带 key。
