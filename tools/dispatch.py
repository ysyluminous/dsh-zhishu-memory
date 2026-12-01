"""派活通道：把任务从 zhishu memory 递给 pi（或其他无头 agent），再把结果收回来。

设计依据见 docs/ops/dispatch-to-pi-20261201.md。

用法：
    python tools/dispatch.py --selftest                  # 只跑通「写任务文件 -> pi 读 -> 回写」，不碰库
    python tools/dispatch.py --limit 3                    # 从 mem.queue_item 抢 pending 单
    python tools/dispatch.py --source conversation --limit 5
    python tools/dispatch.py --reclaim-stale              # 回收超时的 lease

为什么不用 MCP 工具（2026-12-01 实测）：
    pi 在 codemode 下用 1.5B 模型，给它 mcp__zhishu__* 工具时 tool_calls=0，
    模型把 `<tool_call><function=...>` 当纯文本打印，不会真调。
    但它内置的 read/write/bash 是真的会执行的（tool_execution_start/end 事件可见）。
    所以交接媒介是文件，不是 MCP。

为什么新建 mem.task_lease 而不复用 mem.task：
    mem.task 是定时任务表（schedule_type/next_run_at，33 条全是 cron），
    语义是「几点跑」，不是「这个活被谁领走了」。硬塞会污染既有语义。
    mem.task_board 是给人看的 Kanban，没有认领人/租约/心跳，也没有租约回收。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from app.config import MEM_DSN  # noqa: E402

TASKS_DIR = REPO / "data" / "tasks"

# pi CLI 入口：node dist/cli.js（实测可用，--help 正常）。
# dist/bundle/cli.js 是 160 字节的转发 shim，也能用但多一层；
# 这里直接用 dist/cli.js。
_PI_CANDIDATES = [
    Path(os.path.expanduser(
        "~/.openmausbot/tools/npm/node_modules/@earendil-works/pi-coding-agent/dist/cli.js"
    )),
    Path(os.path.expanduser(
        "~/.openmausbot/tools/npm/node_modules/@earendil-works/pi-coding-agent/dist/bundle/cli.js"
    )),
]
PI_CLI = next((p for p in _PI_CANDIDATES if p.exists()), _PI_CANDIDATES[0])

# 租约超时：超过这个分钟数没有 heartbeat，就认为 agent 挂了，允许重新抢
STALE_MINUTES = 30

# pi 的固定收口提示：只许做 instructions 里的事，不许自己改库
SYSTEM_PROMPT = (
    "你是 zhishu 记忆系统的执行 worker。只做 instructions 里写的事。\n"
    "绝对不要自己连数据库、不要改任何表、不要发网络请求。\n"
    "你需要的信息都在任务文件里，需要读原文就自己用 read 工具去找。\n"
    "干完之后把结果写进 result_path 指定的文件，然后结束，不要多做。"
)


def now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- lease 表
def ensure_lease_table(cur) -> None:
    """建表只在这里发生，别在别处 DDL。"""
    cur.execute("""
        create table if not exists mem.task_lease (
          task_id      text primary key,
          agent        text not null,
          claimed_at   timestamptz not null default now(),
          heartbeat_at timestamptz,
          status       text not null default 'leased',
          result_path  text,
          error        text,
          updated_at   timestamptz not null default now()
        )
    """)


# ---------------------------------------------------------------- 任务文件
def write_task_file(task_id: str, instructions: str, input_ref: str,
                    timeout_min: int = STALE_MINUTES) -> Path:
    TASKS_DIR.mkdir(parents=True, exist_ok=True)
    safe = task_id.replace(":", "_").replace("/", "_")
    path = TASKS_DIR / f"T{safe}.json"
    payload = {
        "task_id": task_id,
        "instructions": instructions,
        "input_ref": input_ref,
        "result_path": str(TASKS_DIR / f"T{safe}.result.json"),
        "timeout_minutes": timeout_min,
        "created_at": now().isoformat(),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


# ---------------------------------------------------------------- 拉起 pi
# 实测本地 1.5B 引擎约 1/3 概率挂死（exit 124/143），所以每次尝试用较短的
# 超时（默认 300s），多试几次比一次死等更划算。
_PI_ATTEMPT_TIMEOUT = 300
_PI_ATTEMPTS = 3


def run_pi(task_file: Path, timeout: int = _PI_ATTEMPT_TIMEOUT,
           retries: int = _PI_ATTEMPTS) -> tuple[bool, str]:
    """调 pi -p 干完任务文件里的活。返回 (ok, 输出摘要)。

    硬约束都来自实测，写死在这里：
      - 必须 < /dev/null，否则挂死等 stdin
      - 不给 MCP 工具，只给 read/write/bash
      - 必须带 --system-prompt 收口
      - 必须 --no-extensions：跳过 zhishu-memory-gate 的 MCP 连接

    重试（实测本地 1.5B 引擎约 1/3 概率挂死）：
      - 每次超时/非零退出就重试，最多 retries 次
      - 全部失败才返回 False，由调用方标 lease=failed
    """
    if not PI_CLI.exists():
        return False, f"pi CLI 不存在：{PI_CLI}"
    prompt = (
        f"读 {task_file.as_posix()}，按里面的 instructions 干完，"
        f"把结果写进 result_path 指定的文件。只做这一件事。"
    )
    base_cmd = [
        "node", str(PI_CLI),
        "-p", "--no-session", "--mode", "json",
        "--no-extensions",
        "--system-prompt", SYSTEM_PROMPT,
        "--tools", "read,write,bash",
        prompt,
    ]
    last = ""
    for attempt in range(1, retries + 1):
        try:
            with open(os.devnull, "rb") as devnull:
                proc = subprocess.run(
                    base_cmd, cwd=str(REPO), stdin=devnull,
                    capture_output=True, text=True, timeout=timeout,
                )
        except subprocess.TimeoutExpired:
            last = f"第 {attempt} 次超时（{timeout}s）"
            print(f"  {last}", flush=True)
            continue
        except OSError as e:
            last = f"拉起失败：{e}"
            print(f"  {last}", flush=True)
            continue
        if proc.returncode == 0:
            return True, (proc.stdout or "")[:500]
        last = f"第 {attempt} 次退出码 {proc.returncode}: {(proc.stderr or '')[:200]}"
        print(f"  {last}", flush=True)
    return False, last


def read_result(task_file: Path) -> dict | None:
    """读 pi 写回的结果文件。不存在/不合法都返回 None，由调用方标 failed。"""
    safe = task_file.stem  # Txxx
    result_path = TASKS_DIR / f"{safe}.result.json"
    if not result_path.exists():
        return None
    try:
        obj = json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return obj if isinstance(obj, dict) else None


def validate_result(obj: dict) -> tuple[bool, str]:
    """pi 写回来的东西不直接信，过字段白名单。"""
    if not isinstance(obj.get("summary"), str) or not obj["summary"].strip():
        return False, "summary 缺失或为空"
    for key in ("decisions", "facts", "preferences"):
        if key in obj and not isinstance(obj[key], list):
            return False, f"{key} 不是数组"
    return True, ""


# ---------------------------------------------------------------- 抢单
def claim_next(cur, source: str, agent: str) -> dict | None:
    """原子地抢一单：先回收超时的，再取最老的一单并写 lease。"""
    ensure_lease_table(cur)
    cur.execute(
        """update mem.task_lease set status='failed', error='stale lease reclaimed',
                  updated_at=now()
            where status in ('leased','running')
              and claimed_at < now() - interval '%s minutes'""",
        (STALE_MINUTES,),
    )
    sql = """select id, source_type, source_id, title from mem.queue_item
              where user_id='owner' and status='pending'"""
    params: list = []
    if source:
        sql += " and source_type=%s"; params.append(source)
    sql += """ and not exists (select 1 from mem.task_lease l
                                 where l.task_id=mem.queue_item.id
                                   and l.status in ('leased','running'))
            order by priority asc, score desc nulls last, created_at asc limit 1"""
    cur.execute(sql, params)
    row = cur.fetchone()
    if not row:
        return None
    task_id, stype, sid, title = row
    cur.execute(
        """insert into mem.task_lease (task_id, agent, status, result_path)
           values (%s,%s,'leased',null)
           on conflict (task_id) do update set agent=excluded.agent, status='leased',
             claimed_at=now(), heartbeat_at=null, error=null, updated_at=now()""",
        (task_id, agent),
    )
    return {"task_id": task_id, "source_type": stype, "source_id": sid, "title": title}


def build_instructions(item: dict, content: str) -> str:
    """给 pi 的任务说明：告诉它去哪读原文，别让它自己瞎找。"""
    return (
        f"这是一条队列条目（{item['source_type']}: {item['source_id']}），标题：{item['title']}。\n\n"
        f"任务：把这条内容抽取成记忆。\n"
        f"- summary：3~5 句，说清这段解决了什么、结论是什么\n"
        f"- decisions：[{{question, decision, rationale}}] 数组\n"
        f"- facts：[{{statement, evidence}}] 数组\n"
        f"- preferences：用户明确表达的偏好，字符串数组\n\n"
        f"输出严格 JSON，不要 Markdown 代码块，不要解释。"
    )


def dispatch_once(cur, source: str = "", agent: str = "pi") -> str:
    item = claim_next(cur, source, agent)
    if not item:
        return "no pending task"
    task_file = write_task_file(
        item["task_id"], build_instructions(item, ""),
        f"{item['source_type']}:{item['source_id']}",
    )
    ok, detail = run_pi(task_file)
    result = read_result(task_file)
    if ok and result:
        valid, why = validate_result(result)
        if valid:
            cur.execute(
                "update mem.task_lease set status='done', heartbeat_at=now(), updated_at=now() where task_id=%s",
                (item["task_id"],),
            )
            return f"done {item['task_id']}: summary={len(result.get('summary') or '')}c"
        cur.execute(
            "update mem.task_lease set status='failed', error=%s, updated_at=now() where task_id=%s",
            (f"schema 不合格：{why}", item["task_id"]),
        )
        return f"failed {item['task_id']}: {why}"
    cur.execute(
        "update mem.task_lease set status='failed', error=%s, updated_at=now() where task_id=%s",
        (detail[:300], item["task_id"]),
    )
    return f"failed {item['task_id']}: {detail[:200]}"


def selftest() -> int:
    """端到端冒烟：写一张假单 -> 拉起 pi -> 看它能不能读回并写结果。不碰库。"""
    if not PI_CLI.exists():
        print(f"pi CLI 不存在：{PI_CLI}")
        return 2
    TASKS_DIR.mkdir(parents=True, exist_ok=True)
    probe = TASKS_DIR / "_selftest_input.txt"
    probe.write_text("这是自检用的输入文件，里面只有一句话：42。\n", encoding="utf-8")
    task_file = TASKS_DIR / "T_selftest.json"
    task_file.write_text(json.dumps({
        "task_id": "selftest",
        "instructions": "读 _selftest_input.txt，把里面的数字原样写进 result 文件的 answer 字段。",
        "input_ref": "selftest",
        "result_path": str(TASKS_DIR / "T_selftest.result.json"),
        "created_at": now().isoformat(),
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    ok, detail = run_pi(task_file, timeout=240)
    print(f"pi ok={ok}\n{detail[:300]}")
    result = read_result(task_file)
    print(f"result={json.dumps(result, ensure_ascii=False)[:300] if result else None}")
    if ok and result:
        print("SELFTEST PASS")
        return 0
    print("SELFTEST FAIL")
    return 1


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=1)
    ap.add_argument("--source", default="")
    ap.add_argument("--agent", default="pi")
    ap.add_argument("--reclaim-stale", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        sys.exit(selftest())

    with psycopg.connect(MEM_DSN, connect_timeout=8) as mem:
        with mem.cursor() as cur:
            if args.reclaim_stale:
                ensure_lease_table(cur)
                cur.execute(
                    """update mem.task_lease set status='failed', error='stale reclaimed',
                              updated_at=now()
                        where status in ('leased','running')
                          and claimed_at < now() - interval '%s minutes'""",
                    (STALE_MINUTES,),
                )
                print(f"reclaimed {cur.rowcount} stale leases")
                mem.commit()
                return
            for i in range(args.limit):
                print(dispatch_once(cur, args.source, args.agent), flush=True)
        mem.commit()


if __name__ == "__main__":
    main()
