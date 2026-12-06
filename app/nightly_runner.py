"""连夜自动执行器：每 10 分钟一跳，把「思路 → 决策/待办/计划」的循环跑满整夜。

设计口径（2026-12-01 用户指令）：
- 每跳顺序：① 体检（红线自检，不通立刻停并记事故）→ ② 接盘已拍板的请示 →
  ③ 跑一条 AI 待办 → ④ 每 3 跳拆一条未拆的思路 → ⑤ 每日一次聊天原文冷热分层归档 →
  ⑥ 凌晨无活时做复盘。
- 单槽串行：模型一次只喂一个任务，绝不并发；每任务 15 分钟硬超时。
- 红线：绝不重启/改线上容器与模型；改动只落本地 dev/副本仓库，Pi 自带 AGENTS.md 红线。
- 需要拍板的事一律走问卡（五段式），时段外自动顺延，早上由用户拍板。
- 早上 7:15 写收尾摘要，7:30 起出全量复盘报告。
- 全部动作追加记进 data/nightly/report.md，配合 README 备注说明「什么时候跑什么」。

由 scripts/nightly_loop.ps1 以 10 分钟节奏循环调用；每次调用跑完一跳即退出，
锁文件防重入（锁龄 > 50 分钟视为残留，自动接管）。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import asks, service, todo_store  # noqa: E402
from app.work_window import window_of  # noqa: E402

TZ = timezone(timedelta(hours=8))
USER = "owner"   # mem.app_user.id 与 growth ledger 本机口径一致
ASK_USER = "owner"
PI = os.environ.get("ZHISHU_PI_CMD", "pi")
NIGHTLY = Path(os.environ.get("ZHISHU_NIGHTLY_DIR", str(ROOT / "data" / "nightly")))
REPORT = NIGHTLY / "report.md"
STATE = NIGHTLY / "state.json"
LOCK = NIGHTLY / "runner.lock"
LOCK_STALE = 50 * 60
TASK_TIMEOUT = 900              # 单任务 15 分钟硬超时
TICK_WALL = 42 * 60             # 单跳硬墙钟

REDLINE = (
    "硬红线：不许重启/停止/重建任何线上容器（zhishu-mem-app/panel/pg/qdrant）、"
    "不许动 18500 模型引擎、不许改 Pi 配置；一切改动只落本地 dev/副本容器与本仓库文件。"
)

_review_slot = 0
_tick_start = time.time()


def now_local() -> datetime:
    return datetime.now(TZ)


def log_line(line: str) -> None:
    NIGHTLY.mkdir(parents=True, exist_ok=True)
    stamp = now_local().strftime("%m-%d %H:%M:%S")
    with REPORT.open("a", encoding="utf-8") as f:
        f.write(f"- {stamp} {line}\n")


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"broken_ideas": [], "counter": 0, "reviews": 0}


def save_state(st: dict) -> None:
    NIGHTLY.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, STATE)


# ── 体检（红线自检，不通即停）──────────────────────────────────────
def health() -> tuple[bool, str]:
    import urllib.request

    checks = [("41012 门控/写回", "http://127.0.0.1:41012/health"),
              ("18500 模型引擎", "http://127.0.0.1:18500/health")]
    for name, url in checks:
        try:
            with urllib.request.urlopen(url, timeout=8) as r:
                if r.status != 200:
                    return False, f"{name} 状态码 {r.status}"
        except Exception as exc:
            return False, f"{name} 不通：{type(exc).__name__}"
    return True, ""


# ── Pi 无头执行（占模型槽，串行）──────────────────────────────────
def run_pi(prompt: str, label: str, cwd: str = str(ROOT)) -> dict:
    """Windows 下 subprocess 超时只杀直接子进程，孙进程占住管道会让 timeout 失效；
    这里自带倒计时 + 进程树强杀（taskkill /T）。"""
    t0 = time.time()
    out, err, code = "", "", -1
    try:
        p = subprocess.Popen(
            [PI, "-p", "--no-session", "--", prompt],
            cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace")
        deadline = t0 + TASK_TIMEOUT
        while p.poll() is None and time.time() < deadline:
            time.sleep(5)
        if p.poll() is None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            try:
                p.wait(timeout=30)
            except Exception:
                pass
            code, tail = -1, "超时 15 分钟，进程树已强杀"
        else:
            code = p.returncode
            try:
                out, err = p.communicate(timeout=30)
            except Exception:
                out, err = "", ""
            tail = (out or "").strip()[-1200:] or (err or "")[-400:]
        ok = code == 0
    except Exception as exc:
        ok, tail = False, f"调用失败：{exc}"
    dur = int(time.time() - t0)
    log_line(f"[{label}] {'完成' if ok else '失败'}（{dur}s）：{' '.join(str(tail).split())[:180]}")
    return {"ok": ok, "dur": dur}


def budget_left() -> bool:
    return time.time() - _tick_start < TICK_WALL


# ── ② 接盘已拍板请示 ─────────────────────────────────────────────
def pick_answered() -> dict | None:
    rows = asks.answered_asks(ASK_USER, limit=5)
    return rows[0] if rows else None


def execute_ask(row: dict) -> None:
    key = row.get("ask_key") or str(row.get("id"))
    opts = row.get("options") or []
    if isinstance(opts, str):
        try:
            opts = json.loads(opts)
        except Exception:
            opts = []
    ak = (row.get("answer_key") or "").strip()
    label = ""
    for o in opts:
        if str(o.get("key", "")).upper() == ak.upper():
            label = str(o.get("label") or "")
    note = (row.get("answer_note") or "").strip()
    asks.ack_ask(ASK_USER, key, "连夜执行器接盘，已派 Pi 执行")
    prompt = (
        f"用户对请示「{row.get('title','')}」拍板：选 {ak}（{label}）。"
        f"批注：{note or '无'}。原请示背景：{(row.get('body') or '')[:300]}\n"
        f"{REDLINE}\n"
        "请执行这条拍板：先在记忆与仓库里找到相关事项与待办，做第一步真实落地"
        "（改本地 dev/副本仓库代码、补文档、用 mcp__zhishu 工具更新相关待办状态并记录决策落地）；"
        "涉及线上的部分只写执行清单进记忆，不要自己动线上。"
        "30 分钟内做完第一步就停，输出不超过 300 字的执行摘要。"
    )
    r = run_pi(prompt, f"拍板 {key}「{(row.get('title') or '')[:20]}」")
    if not r["ok"]:
        # 接盘痕迹保留，备注写明本轮失败；请示状态不变，用 result 标记重派次数
        asks.ack_ask(ASK_USER, key, f"本轮执行失败（{r['dur']}s），下一跳重派")


def ack_backlog() -> int:
    """历史积压：已拍板但没接盘的旧请示，只补接盘留痕，不重复执行。"""
    rows = asks.answered_asks(ASK_USER, limit=100)
    n = 0
    for r in rows:
        answered = str(r.get("answered_at") or "")
        key = r.get("ask_key") or str(r.get("id"))
        # 12-01 凌晨之后拍板的要执行；更早的按历史积压补留痕
        if answered and answered < "2026-11-30T16:00":
            asks.ack_ask(ASK_USER, key, "历史积压补接盘：答复已按当时口径落地，此处仅补留痕")
            n += 1
    if n:
        log_line(f"[积压] 补接盘留痕 {n} 条历史请示")
    return n


# ── ③ AI 待办队列 ────────────────────────────────────────────────
def pick_todo() -> dict | None:
    res = todo_store.todo_query(USER, status="pending", owner="ai", limit=100)
    items = res.get("todos") or []
    return items[0] if items else None


def run_todo(todo: dict) -> None:
    tid = str(todo.get("id"))
    title = (todo.get("title") or "").strip()
    detail = (todo.get("detail") or todo.get("note") or "").strip()
    todo_store.todo_update(USER, tid, status="doing")
    prompt = (
        f"你是连夜作业执行者，现在只做这一条待办：「{title}」。"
        f"补充说明：{detail[:200] or '无'}。\n"
        f"{REDLINE}\n"
        "严格遵守：改动只落本地 dev/副本容器与本仓库；涉及线上只做书面执行清单；"
        "不动模型引擎、不动 Pi 配置、不改红线文档与 AGENTS.md；不做 git push。\n"
        "做完（或到 25 分钟）后：用 mcp__zhishu__todo_update 把这条待办标 done，"
        "note 写清产出（文件路径/测试名/数字）；做不动就标 done 并在 note 写明卡点。"
        "最后输出不超过 300 字摘要。"
    )
    r = run_pi(prompt, f"待办 #{tid}「{title[:24]}」")
    if not r["ok"]:
        todo_store.todo_update(
            USER, tid, status="pending",
            detail=(detail + f" ｜ 夜间执行失败（{r['dur']}s）重派").strip(" ｜"))


# ── ④ 思路拆解（每 3 跳一条）────────────────────────────────────
def pick_idea(st: dict) -> dict | None:
    res = service.idea_list(USER, status="open", limit=50)
    done = set(st.get("broken_ideas") or [])
    for it in res.get("ideas") or []:
        if it["id"] in done:
            continue
        steps = service.idea_steps(USER, it["id"])
        # 没有已拆步骤的才拆
        if steps.get("steps"):
            done.add(it["id"])
            continue
        return it
    return None


def breakdown_idea(idea: dict, st: dict) -> None:
    prompt = (
        f"把思路「{idea.get('title','')}」（{(idea.get('body') or '')[:200]}）拆成 3~5 个可执行小步骤："
        "调用 mcp__zhishu__idea_breakdown（参数 idea_id、steps 字符串数组）把步骤记进系统，"
        "再调用 mcp__zhishu__idea_to_todos 转成待办。\n"
        "如果这条思路里有需要用户拍板的问题（选 A 还是 B、要不要做、谁定规矩这类），"
        "用 mcp__zhishu__ask 提一张五段式问卡：标题不超过 20 字、大白话、不夹英文缩写；"
        "每个选项都要写 label/desc/pros/cons 四项，推荐放末尾；"
        "priority=高，source=pi:nightly，anchor 填思路 id。\n"
        "只拆解与建卡，不写代码、不改文件。输出不超过 200 字。"
    )
    r = run_pi(prompt, f"拆思路「{(idea.get('title') or '')[:20]}」")
    st.setdefault("broken_ideas", []).append(idea["id"])


# ── ⑤ 凌晨复盘（无待办时轮换）────────────────────────────────────
REVIEWS = [
    ("复盘昨日会话",
     "用 mcp__zhishu__search / conv_search 回看昨天（2026-11-30）的会话与决策，"
     "挑出 3~5 条对后续有用的结论，用 mcp__zhishu__remember 各记一条复盘笔记"
     "（kind=note，anchor 指向原事项，正文写清「当时怎么想的、现在怎么看」）。不改代码。输出不超过 300 字。"),
    ("整理历史文档",
     "用 mcp__zhishu__search 抽查已通过审核的历史文档，挑 3~5 篇主题相近的，"
     "用 mcp__zhishu__remember 记一条归并建议（kind=note：哪些可合并、哪篇为主、topic 建议）。"
     "只建议不动库，不改代码。输出不超过 300 字。"),
    ("记忆队列体检",
     "检查记忆队列积压：统计待审区条目数量与最老几条，用 mcp__zhishu__remember 记一条"
     "kind=note 的清理建议清单（哪些该 pass、哪些该回炉、理由）。只建议不审核。输出不超过 300 字。"),
]


def run_review(st: dict) -> None:
    global _review_slot
    idx = st.get("reviews", 0) % len(REVIEWS)
    name, body = REVIEWS[idx]
    r = run_pi(f"你是连夜复盘员。{body}\n{REDLINE}", f"复盘·{name}")
    st["reviews"] = int(st.get("reviews", 0)) + 1


# ── 收尾摘要 ────────────────────────────────────────────────────
def morning_summary() -> None:
    if not REPORT.exists():
        return
    lines = REPORT.read_text(encoding="utf-8").splitlines()
    today = datetime.now(TZ).strftime("%m-%d")
    mine = [l for l in lines if l.startswith(f"- {today}")]
    st = load_state()
    res = todo_store.todo_query(USER, status="done", owner="ai", limit=200)
    done_today = [t for t in res.get("todos") or []
                  if str(t.get("updated_at") or t.get("created_at") or "").startswith(today)]
    pend = asks.pending_asks(ASK_USER, limit=30)
    NIGHTLY.mkdir(parents=True, exist_ok=True)
    (NIGHTLY / f"morning-{today}.md").write_text(
        "\n".join([
            f"# 连夜作业早报 {today}",
            "",
            f"- 夜间记录条数：{len(mine)}",
            f"- AI 完成待办：{len(done_today)}",
            f"- 待拍板问卡：{len(pend)} 张（时段内推送）",
            f"- 已拆思路：{len(st.get('broken_ideas') or [])} 条，复盘 {st.get('reviews', 0)} 轮",
            "",
            "## 夜间流水",
            *mine,
        ]),
        encoding="utf-8")
    log_line("[早报] 收尾摘要已写 data/nightly/morning-" + today + ".md")


def _pipeline_mode() -> str:
    """管线模式（A2）：event=只用事件管线；nightly=只用旧批处理；fallback=事件为主、批处理兜底。"""
    try:
        from app import pipeline_config
        return pipeline_config.mode()
    except Exception:
        return "fallback"


def _endpoint_ok() -> bool:
    try:
        from app import llm_config
        return bool(llm_config.get_endpoint())
    except Exception:
        return False


def run_agent_round(st: dict) -> None:
    """事件管线单轮（A2）：subprocess 调 tools/agent_job_runner.py --once。"""
    st["last_agent_run"] = now_local().isoformat()
    try:
        p = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "agent_job_runner.py"),
             "--once", "--limit", "10"],
            cwd=str(ROOT), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=TASK_TIMEOUT)
        tail = (p.stdout or "").strip()[-300:]
        log_line("[管线] exit=" + str(p.returncode) + " " + " ".join(tail.split())[:240])
    except subprocess.TimeoutExpired:
        log_line("[管线] 超时（>15min），下一跳重试（job 幂等，不会重复写）")
    except Exception as exc:
        log_line(f"[管线] 失败：{type(exc).__name__}: {str(exc)[:150]}")


def run_queue_round(st: dict) -> None:
    """队列 daemon 单轮：复用 tools/queue_daemon.py（幂等认领 + collab_event 留痕 + 断档告警）。

    独立 subprocess，15 分钟硬超时；结果摘要进 report，state 记 last_queue_run。
    """
    st["last_queue_run"] = now_local().isoformat()
    try:
        p = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "queue_daemon.py"),
             "--once", "--limit", "10"],
            cwd=str(ROOT), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=TASK_TIMEOUT)
        tail = (p.stdout or "").strip()[-300:]
        log_line("[队列] exit=" + str(p.returncode) + " " + " ".join(tail.split())[:240])
    except subprocess.TimeoutExpired:
        log_line("[队列] 超时（>15min），下一跳重试（daemon 幂等，不会重复消费）")
    except Exception as exc:
        log_line(f"[队列] 失败：{type(exc).__name__}: {str(exc)[:150]}")


def run_daily_archive(st: dict) -> None:
    """每天一次：聊天原文冷热分层（14 天前原子搬进 back schema）。

    - 只跑本机库：DSN 从 docker/.env 的 MEM_PG_PASSWORD 显式拼 127.0.0.1:41023，
      绝不沿用 env/.env 的 MEM_DSN（可能指向远程库，脚本内部还会再做本机校验）。
    - 幂等：热表已无 14 天前行时 moved=0 直接退出；每批前后 count(*) 对账 +
      content_hash 抽样，恒等式不成立脚本以退出码 2 停止。
    - 审计：data/audit/move-log.jsonl 逐批留痕。
    """
    last = st.get("last_archive_day") or ""
    today = now_local().strftime("%Y-%m-%d")
    if last == today:
        return
    dsn = ""
    try:
        for line in (ROOT / "docker" / ".env").read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("MEM_PG_PASSWORD="):
                dsn = ("postgresql://postgres:" + line.split("=", 1)[1].strip()
                       + "@127.0.0.1:41023/mem")
                break
    except OSError:
        dsn = ""
    if not dsn:
        log_line("[归档] 找不到 docker/.env 的 MEM_PG_PASSWORD，本轮跳过（不影响其他步骤）")
        return
    try:
        p = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "archive_conv_message.py"),
             "--dsn", dsn, "--apply", "--before-days", "14", "--batch", "5000"],
            cwd=str(ROOT), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=TASK_TIMEOUT)
    except subprocess.TimeoutExpired:
        log_line("[归档] 超时（>15min），下轮重试（幂等，不会重搬已搬的行）")
        return
    tail = [l for l in (p.stdout or "").splitlines() if l.strip()][-3:]
    log_line("[归档] exit=" + str(p.returncode) + " " + " | ".join(tail))
    if p.returncode != 0:
        log_line(f"[归档] 失败：{(p.stderr or '')[-300:]}")
        return
    st["last_archive_day"] = today


def run_nightly_audit(st: dict) -> None:
    """每天一次：六项对账，产出 data/audit/audit-<date>.json，差异自动进 issues（t-20261202-1d298a）。

    只读业务库；唯一写动作是 issues 条目追加（ensure_issue），不批量回填、不改业务数据。
    与归档同触发点（同一跳内先归档后对账），失败不影响其他步骤。
    """
    last = st.get("last_audit_day") or ""
    today = now_local().strftime("%Y-%m-%d")
    if last == today:
        return
    try:
        p = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "nightly_audit.py")],
            cwd=str(ROOT), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=300)
    except Exception as exc:  # noqa: BLE001
        log_line(f"[对账] 失败：{type(exc).__name__}: {str(exc)[:150]}")
        return
    m = re.search(r'"diff_count":\s*(\d+)', p.stdout or "")
    n = int(m.group(1)) if m else -1
    path = NIGHTLY.parent / "audit" / f"audit-{today}.json"
    log_line(f"[对账] exit={p.returncode} diff={n} → {path}")
    if p.returncode != 0:
        log_line(f"[对账] 失败：{(p.stderr or '')[-300:]}")
        return
    st["last_audit_day"] = today


def tick() -> None:
    st = load_state()
    st["counter"] = int(st.get("counter", 0)) + 1
    save_state(st)

    ok, why = health()
    if not ok:
        log_line(f"[事故] 体检不通：{why}，本跳终止，自动任务停摆等人")
        return
    log_line("[体检] 通过")

    ack_backlog()

    # ② 接盘拍板
    row = pick_answered()
    if row and budget_left():
        execute_ask(row)

    # ③ AI 待办
    todo = pick_todo() if budget_left() else None
    if todo:
        run_todo(todo)

    # ③.5 记忆消化（每小时最多一跳）：
    #   mode=event/fallback → 走 A2 事件管线（agent_job_runner）；
    #   mode=nightly 或 fallback 但端点不可用 → 退回旧批处理（queue_daemon，固定提示词）。
    if budget_left():
        mode = _pipeline_mode()
        last_q = str(st.get("last_queue_run") or "")
        last_a = str(st.get("last_agent_run") or "")
        due_q = not last_q or (now_local() - datetime.fromisoformat(last_q)) >= timedelta(minutes=60)
        due_a = not last_a or (now_local() - datetime.fromisoformat(last_a)) >= timedelta(minutes=60)
        if mode == "nightly":
            if due_q:
                run_queue_round(st)
        elif mode == "fallback" and not _endpoint_ok():
            if due_q:
                run_queue_round(st)
        else:
            if due_a:
                run_agent_round(st)

    # ④ 每 3 跳拆一条思路
    if st["counter"] % 3 == 1 and budget_left():
        idea = pick_idea(st)
        if idea:
            breakdown_idea(idea, st)
            save_state(st)

    # ⑤ 每日一次：聊天原文冷热分层（14 天前原子搬进 back schema）
    run_daily_archive(st)
    # ⑤b 每日一次：六项对账（t-20261202-1d298a），差异自动进 issues
    run_nightly_audit(st)
    save_state(st)

    # ⑥ 凌晨无活 → 复盘轮换
    t = now_local()
    idle = not todo and not row
    if idle and budget_left() and t.hour >= 3 and t.hour < 7:
        run_review(st)
        save_state(st)

    if t.hour == 7 and t.minute >= 15:
        morning_summary()


def acquire_lock() -> bool:
    NIGHTLY.mkdir(parents=True, exist_ok=True)
    if LOCK.exists():
        try:
            age = time.time() - LOCK.stat().st_mtime
            if age < LOCK_STALE:
                return False
        except OSError:
            return False
    LOCK.write_text(f"{os.getpid()} {now_local().isoformat()}\n", encoding="utf-8")
    return True


def main() -> int:
    if not acquire_lock():
        log_line("[跳过] 上一跳还在跑，本跳让位")
        return 0
    try:
        tick()
    except Exception as exc:
        log_line(f"[异常] {type(exc).__name__}: {str(exc)[:200]}")
    finally:
        LOCK.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
