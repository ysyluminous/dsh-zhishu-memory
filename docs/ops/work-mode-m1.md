# 工作模式 M1 后端：单一真源 + MCP 读写口 + ask 行为分支

卡片：t-20261207-63bca4（模式·M1）
规则原文：cloud/owner/20261207-66a66295.md（2026-12-07 账号主定「自由模式/决策模式」）
落码：2026-12-07，执行 AI opencode

## 1. 单一真源

`mem.item_state` 一行，不新建表（TABLE_REUSE_FIRST）：

| 字段 | 取值 |
| --- | --- |
| subject_type | `work_mode`（固定） |
| subject_id | `owner`（固定） |
| state | `free` / `decision`（只认这两个；默认档 decision） |
| reason | 生效原因（谁在什么场景定的） |
| changed_by | 切换者：`ai_id` / `page:owner` / `auto:until` / `opencode:M1-seed` |
| changed_at | 最近切换时刻（每次 set 刷新） |
| until_at | 到期时间，可空；**2026-12-07 新增可空列**，只给 work_mode 用 |

DDL：`migrations/2026-12-07-work-mode.sql`（`add column if not exists`，幂等），已同步
`install/init.sql` 末尾；应用侧 `app/work_mode.py:ensure_schema()` 同样做一次自愈式 DDL
（先例 app/doc_version.py:39），所以迁移顺序不会出现「代码等 DDL」。

## 2. MCP 工具

- `work_mode_get()`（只读）
  返回 `mode/state`、`reason`、`changed_by`、`changed_at`、`until`、`expired`、
  `expired_from`、`default`、`source`。
  - 无行 → `decision`（default=true）。
  - `until_at` 到期 → 当场回落 `decision`，`expired=true`、`expired_from=原模式`，
    reason 追加「自动回落：until … 到期…」，`until_at` 置空（只触发一次）。
  - 库不可达 → fail-safe 返回 `decision` + `ok=false`（不允许读不到就放水）。
- `work_mode_set(state, reason="", until="", by="")`（写，立即生效）
  - `state` 非 `free/decision` → 直接报错，不改库。
  - `until`：空=长期；ISO8601（可带 `Z`/`+08:00`）；纯日期=当日 23:59（+08:00）；
    不带时区按 Asia/Shanghai 解释；非法直接报错。
  - 每次 set 写一条 `mem.collab_event(type='note', task_id='work_mode')` 留痕
    （payload 含 from/to/reason/until/by/changed）。
  - 返回体与 get 同形，另加 `changed` / `prev`。

REST 镜像（面板 M2 用）：`GET /console/api/work-mode`（同看板只读口径）；
`POST /console/api/work-mode`（`write_auth`：登录会话或 x-review-token），body
`{state, reason, until, by}`。

help/capabilities：`_HELP_GUIDE.tools` 已登记两项，`capabilities().tools` 自动带出；
`help(topic='work_mode'|'mode'|'ask')` 可见。

## 3. ask 分支（不改既有字段）

`app/asks.py:create_ask` 末尾调用 `app/work_mode.py:annotate_ask`，对返回体：

- free：`mode='free'`、`blocking=false`、`notify='pending'`、`mode_reason`、
  `mode_note`；并把 `mem.ask.result.notify` 置 `'pending'`（M3 邮件通道直接扫这条，
  本卡不发邮件）。`notify_persisted` 回显是否落库成功。
- decision：`mode='decision'`、`blocking=true`、`notify='none'`，其余语义原样。
- 建单失败（如 ask_key 重复）：只附 `mode`，不附 `blocking`，避免调用方误判。
- 既有字段 `ok/row/ask_key/card/due_note` 一律不改名、不改值。

## 4. 自测

```
cd D:\code\dsh-zhishu-memory
$env:MEM_DSN="postgresql://postgres:<pwd>@127.0.0.1:41023/mem?sslmode=disable"
python -m pytest tests/test_work_mode.py -q
```

17 passed。真库用例先快照 work_mode 行与 collab_event 水位，结束原样还原；
连不上库自动 skip。覆盖：默认值、set→get 往返（含 changed_by/changed_at）、
非法 state/until 拒写、until 过期回落（含只回落一次）、free/decision 两种 ask 返回、
create_ask 接线、每次 set 留痕。

## 5. 边界与后续

- 本卡不改 collab.py 状态机、不改面板（M2）、不发邮件（M3）、不重启 / 不重建容器。
- 容器里跑的是旧镜像，**代码需账号主决定部署**后才在线上生效；部署前 `work_mode_*`
  在线上不存在属预期。
- 夜间 22:00-08:00 自动 free 的“时间窗自动切换”未实现：规则里写了，但属调度/定时任务，
  本卡只提供状态真源与读写口，自动切换需要另开卡（含 until 用法已就绪）。
