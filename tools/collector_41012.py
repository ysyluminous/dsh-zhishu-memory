#!/usr/bin/env python
"""41012 采集器 v5（2026-12-01 重建）。

背景：v4 的原始脚本不在任何仓库里（dsh-zhishu-memory/tools、yunxiao/zhishu、bot workspace
全搜过都没有），2026-11-30 17:14:48 之后 `collector-poll` 断档约 16 小时，
期间 09:07:48 / 09:08:13 两次未登记重启无人报警。本文件按 events 既有字段重建最小可用版。

字段口径（与 v4 的差异都写在这里，不许猜）：
- `code` / `container_sha` / `git_sha` / `git_head` / `diff_files` / `code_error`
  ← `tools/check_code_drift.py` 单行 JSON 原样搬运；检查跑不动就是 `unknown`，不冒充 `same`。
- `changes` ← 本轮差异文件数（`diff_files` 长度）；`code=same` 时为 0。
- `unregistered_restarts` ← lifecycle start 行数 − restarts.log 非空行数，下限 0。
  这是**近似**：backfill 行与手工补登记都算「已登记」，所以它只会低估、不会高估。
- `gate_partial_pct` / `gate_partial_alert` ← `/health.gate_partial_today`。

每 300 秒一轮，追加一行到 logs/docker-events-41012.jsonl（UTF-8，一行一条）。
前台常驻：`python tools/collector_41012.py`；停掉即不再采集，没有隐藏守护。
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTAINER = "zhishu-mem-app"
EVENTS = ROOT / "logs" / "docker-events-41012.jsonl"
LIFECYCLE = ROOT / "logs" / "lifecycle-41012.jsonl"
# 2026-12-07 老大定：台账挪出 logs/（容器挂载点 + 外部清理首选），落 data/audit/ops/，
# 由本地私有 git（无 remote）跟踪；logs/ 不留副本。
RESTARTS = ROOT / "data" / "audit" / "ops" / "restarts.log"
HEALTH_URL = "http://127.0.0.1:41012/health"
INTERVAL = 300

# 2026-12-02 定：回环豁免的可信度完全依赖宿主映射仍是回环。
# 41012 只许发布到 127.0.0.1；一旦变成 0.0.0.0，远程流量进容器后源 IP 可能被改写成
# docker 网关，服务端的「非 loopback 401」就形同虚设。采集器每轮核，不为删，只为当场看见。
LOOPBACK_REQUIRED = {"127.0.0.1", "::1"}
# 与服务端 app/service.py::_P1_LOG 同一个文件（/app/logs 绑定到本目录 logs）。
P1_EVENTS = ROOT / "logs" / "p1-events.jsonl"


def check_drift() -> dict:
    try:
        out = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "check_code_drift.py")],
            capture_output=True, text=True, timeout=90,
        )
        line = (out.stdout or "").strip().splitlines()[-1]
        return json.loads(line)
    except Exception as e:  # 检查本身跑不动 = unknown，绝不冒充 same
        return {"status": "unknown", "container_sha": "", "git_sha": "", "head": "",
                "diff_files": [], "error": f"{type(e).__name__}: {e}"}


_LEDGER_MISSING = False


def _note_ledger_missing() -> None:
    """台账文件缺失本身 = P1（2026-12-07 老大定）：不许变成「今日 0 次未登记」。"""
    global _LEDGER_MISSING
    if _LEDGER_MISSING:
        return
    _LEDGER_MISSING = True
    try:
        P1_EVENTS.parent.mkdir(parents=True, exist_ok=True)
        with P1_EVENTS.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "level": "P1", "kind": "restarts_ledger_missing",
                "client": "collector",
                "detail": "data/audit/ops/restarts.log 不存在：重启台账失明，未登记数不可信（≠0）"},
                ensure_ascii=False) + "\n")
    except OSError:
        pass


def unregistered_restarts() -> int | None:
    global _LEDGER_MISSING
    try:
        lines = RESTARTS.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        _note_ledger_missing()
        return None
    _LEDGER_MISSING = False
    starts = 0
    for line in LIFECYCLE.read_text(encoding="utf-8", errors="replace").splitlines():
        if '"event": "start"' in line or '"event":"start"' in line:
            starts += 1
    # 重建件有 # 头行，不算登记；否则头几行会把缺口数冲成 0（2026-12-07）
    regs = sum(1 for line in lines
               if line.strip() and not line.lstrip().startswith("#"))
    return max(0, starts - regs)


def health() -> dict:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=5) as r:
            return json.loads(r.read())
    except Exception:
        return {}


def container_facts() -> dict:
    """运行容器的版本三样（2026-12-01 定）：StartedAt / image ID / manifest digest。

    为什么要记：日期 tag 可以被后来者覆盖（12-01 就发生过 20261201 被顶掉、
    旧 manifest 被删），只看 tag 说不清「跑着的是哪版」。digest 一旦产生不会再变。
    """
    facts = {"started_at": "", "image_id": "", "manifest_digest": "", "config_image": ""}
    try:
        out = subprocess.run(
            ["docker", "inspect", CONTAINER, "--format",
             "{{.State.StartedAt}}|{{.Image}}|{{.Config.Image}}"],
            capture_output=True, text=True, timeout=15,
        )
        if out.returncode == 0 and out.stdout.strip():
            parts = out.stdout.strip().split("|")
            if len(parts) == 3:
                facts["started_at"], facts["image_id"], facts["config_image"] = parts
        if facts["config_image"]:
            out2 = subprocess.run(
                ["docker", "image", "inspect", facts["config_image"], "--format",
                 "{{.Id}}|{{json .RepoDigests}}"],
                capture_output=True, text=True, timeout=15,
            )
            if out2.returncode == 0 and out2.stdout.strip():
                mid, digests = out2.stdout.strip().split("|", 1)
                facts["manifest_digest"] = mid
                try:
                    digs = json.loads(digests)
                    if isinstance(digs, list) and digs:
                        facts["manifest_digest"] = digs[0].split("@")[-1]
                except Exception:
                    pass
    except Exception:
        pass
    return facts


def last_poll() -> dict | None:
    """读上一轮 collector-poll，用来对比 digest / StartedAt。"""
    try:
        lines = EVENTS.read_text(encoding="utf-8").strip().splitlines()
        for line in reversed(lines):
            try:
                row = json.loads(line)
            except Exception:
                continue
            if row.get("event") == "collector-poll":
                return row
    except Exception:
        pass
    return None


def disk_free_gb(drive: str = "D") -> float | None:
    """D 盘剩余（GB）。2026-12-01 要每 30 分钟一个点，采集器每 5 分钟记一次更密。"""
    try:
        import shutil

        total, used, free = shutil.disk_usage(f"{drive}:\\")
        return round(free / (1024 ** 3), 2)
    except Exception:
        return None


def _judge_bind(binds: list[dict]) -> tuple[bool | None, str]:
    """宿主端口映射的判定（纯函数，便于单测）。

    True  = 已发布且每条 HostIp 都在 LOOPBACK_REQUIRED 里
    False = 已发布但存在非回环 HostIp —— 豁免失效，等于鉴权关闭
    True + reason=not_published = 端口没发布（不可达，不算后门，但必须可见）
    """
    ips = [str(b.get("HostIp") or "") for b in binds]
    if not binds:
        return True, "not_published"
    if all(ip in LOOPBACK_REQUIRED for ip in ips):
        return True, "loopback"
    return False, "bind_not_loopback"


def port_bind() -> dict:
    """宿主 41012 的发布地址。ok=None 表示读不到 —— 无法证明安全，按失效处理。"""
    res = {"ok": None, "host_ips": [], "published": False, "reason": "", "error": ""}
    try:
        out = subprocess.run(
            ["docker", "inspect", CONTAINER, "--format",
             "{{json .NetworkSettings.Ports}}"],
            capture_output=True, text=True, timeout=15,
        )
        if out.returncode != 0 or not out.stdout.strip():
            res["reason"] = "docker_inspect_failed"
            res["error"] = (out.stderr or "").strip()[:200]
            return res
        ports = json.loads(out.stdout)
    except Exception as e:
        res["reason"] = "docker_unreadable"
        res["error"] = f"{type(e).__name__}: {e}"
        return res
    binds = ports.get("41012/tcp") or []
    res["host_ips"] = [str(b.get("HostIp") or "") for b in binds]
    res["published"] = bool(binds)
    res["ok"], res["reason"] = _judge_bind(binds)
    return res


_BIND_SIG = ""


def _note_bind(pb: dict) -> dict | None:
    """绑定异常时写 P1（同一签名只写一次；恢复时留一条 restored）。

    2026-12-02 定：守卫掉线 = 豁免失效，不能因为采集器停了就当没事。
    """
    global _BIND_SIG
    sig = f'{pb["ok"]}|{",".join(pb["host_ips"])}|{pb["reason"]}'
    if sig == _BIND_SIG:
        return None
    was_bad = bool(_BIND_SIG) and not _BIND_SIG.startswith("True|")
    _BIND_SIG = sig
    ts = time.strftime("%Y-%m-%dT%H:%M:%S+08:00")
    if pb["ok"] is True:
        if was_bad:
            return {"ts": ts, "event": "loopback-bind-restored",
                    "host_ips": pb["host_ips"], "reason": pb["reason"]}
        return None
    detail = (f"41012 宿主映射不是回环：host_ips={pb['host_ips']} "
              f"reason={pb['reason']}；回环豁免失效=鉴权等同于关闭")
    try:
        P1_EVENTS.parent.mkdir(parents=True, exist_ok=True)
        with P1_EVENTS.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "level": "P1", "kind": "loopback_host_bind_lost",
                "client": "collector", "detail": detail}, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return {"ts": ts, "event": "loopback-bind-violation",
            "ok": pb["ok"], "host_ips": pb["host_ips"],
            "reason": pb["reason"], "error": pb["error"], "detail": detail}


def _restarts_has(started_at: str, code_sha: str) -> bool:
    """restarts.log 里是否已有这次启动的登记（按 ISO 时刻或 code_sha 前 8 位认）。"""
    try:
        text = RESTARTS.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return False
    iso = started_at.replace("Z", "").replace("T", " ")[:19]
    if iso and iso in text:
        return True
    if code_sha and code_sha[:8] in text:
        return True
    return False


def auto_register_restart(cf: dict, code_sha: str) -> str | None:
    """发现新 start 且 restarts.log 无同刻登记 → 自动追加一行（2026-12-02 定）。

    台账由机器写，人只补「原因」字段，不改时间与身份。
    字段：auto=1 / source=lifecycle / code_sha / image_id / manifest_digest / StartedAt，
    执行者 `auto(unattributed)`，原因留空占位。
    """
    if not cf.get("started_at"):
        return None
    if _restarts_has(cf["started_at"], code_sha):
        return None
    iso = cf["started_at"].replace("Z", "").replace("T", " ")[:19]
    line = (
        f"{iso}\t41012\tauto(unattributed)\t"
        f"未登记重启（auto=1；source=lifecycle）code_sha={code_sha or 'unknown'} "
        f"image_id={cf.get('image_id', '')} manifest={cf.get('manifest_digest', '')} "
        f"started={cf['started_at']}\t原因="
    )
    try:
        with RESTARTS.open("a", encoding="utf-8", newline="") as f:
            f.write(line + "\r\n")
        return line
    except OSError:
        return None


def one_round() -> list[dict]:
    d = check_drift()
    h = health()
    gp = h.get("gate_partial_today") or {}
    cf = container_facts()
    pb = port_bind()
    prev = last_poll()

    events: list[dict] = []
    # 2026-12-02 定：守卫与豁免同批上。宿主映射一旦不是回环，
    # 至少一条 event + 一条 p1-events 落盘，不等审计去发现。
    bind_ev = _note_bind(pb)
    if bind_ev:
        events.append(bind_ev)
    # 2026-12-01 定：同 tag 被覆盖 → 写 tag-overwritten（带前后 digest），不追人只留证
    if prev and prev.get("manifest_digest") and cf["manifest_digest"]:
        if prev["manifest_digest"] != cf["manifest_digest"] and prev.get("config_image") == cf["config_image"]:
            events.append({
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
                "event": "tag-overwritten",
                "tag": cf["config_image"],
                "prev_digest": prev["manifest_digest"],
                "new_digest": cf["manifest_digest"],
                "prev_image_id": prev.get("image_id", ""),
                "new_image_id": cf["image_id"],
            })
    # 容器被 recreate：StartedAt 变了
    if prev and prev.get("started_at") and cf["started_at"] and prev["started_at"] != cf["started_at"]:
        events.append({
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
            "event": "container-recreated",
            "prev_started_at": prev["started_at"],
            "new_started_at": cf["started_at"],
            "image_id": cf["image_id"],
            "manifest_digest": cf["manifest_digest"],
        })
        # 2026-12-02 定：台账由机器写，人只补原因。发现新 start 且无登记 → 自动追加一行。
        auto_line = auto_register_restart(cf, d.get("container_sha", ""))
        if auto_line:
            events.append({
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
                "event": "restart-auto-registered",
                "line": auto_line,
            })

    events.append({
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "event": "collector-poll",
        "changes": len(d.get("diff_files") or []),
        "code": d.get("status", "unknown"),
        "container_sha": d.get("container_sha", ""),
        "git_sha": d.get("git_sha", ""),
        "git_head": d.get("head", ""),
        "diff_files": d.get("diff_files") or [],
        "directions": d.get("directions") or {},
        "eol_only_files": d.get("eol_only_files") or [],
        "code_error": d.get("error", ""),
        "unregistered_restarts": unregistered_restarts(),
        "ledger_status": "ok" if RESTARTS.exists() else "missing",
        "gate_partial_pct": gp.get("pct"),
        "gate_partial_alert": bool(gp.get("alert", False)),
        # 2026-12-01 起：同一 tag 被换掉 / 容器被 recreate 都能从台账直接看出来
        "started_at": cf["started_at"],
        "image_id": cf["image_id"],
        "manifest_digest": cf["manifest_digest"],
        "config_image": cf["config_image"],
        "disk_free_gb": disk_free_gb("D"),
        # 2026-12-02 定：豁免的可信度全在宿主映射上，每轮留证。
        # ok=None 表示读不到 docker —— 按失效处理，不许当没事。
        "port_host_ips": pb["host_ips"],
        "port_published": pb["published"],
        "loopback_bind_ok": pb["ok"],
    })
    return events


def main() -> int:
    once = "--once" in sys.argv
    while True:
        rows = one_round()
        with EVENTS.open("a", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
        if once:
            return 0
        time.sleep(INTERVAL)


if __name__ == "__main__":
    raise SystemExit(main())
