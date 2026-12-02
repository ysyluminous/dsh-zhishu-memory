# -*- coding: utf-8 -*-
"""HostIp 守卫的单元测试（不碰真实 logs、不碰 docker、不改任何东西）。

2026-12-02 定：回环豁免的可信度完全依赖宿主映射仍是回环，守卫与豁免同批上。
跑法：`python tools/test_bind_guard.py`（退出码 0 = 全过）。
"""
import importlib.util
import json
import pathlib
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("collector_41012", HERE / "collector_41012.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

tmp = pathlib.Path(tempfile.mkdtemp())
m.P1_EVENTS = tmp / "p1-test.jsonl"

fails = []


def eq(name, got, want):
    ok = got == want
    print(("PASS " if ok else "FAIL ") + name + f"  got={got!r} want={want!r}")
    if not ok:
        fails.append(name)


# 1) 判定：纯函数
eq("empty -> not_published", m._judge_bind([]), (True, "not_published"))
eq("127 only -> loopback", m._judge_bind([{"HostIp": "127.0.0.1"}]), (True, "loopback"))
eq("v6 only -> loopback", m._judge_bind([{"HostIp": "::1"}]), (True, "loopback"))
eq("0.0.0.0 -> violation", m._judge_bind([{"HostIp": "0.0.0.0"}]), (False, "bind_not_loopback"))
eq("mixed -> violation", m._judge_bind([{"HostIp": "127.0.0.1"}, {"HostIp": "0.0.0.0"}]),
   (False, "bind_not_loopback"))
eq("lan ip -> violation", m._judge_bind([{"HostIp": "192.168.1.20"}]), (False, "bind_not_loopback"))

# 2) 非回环：写 P1 + 一条事件
bad = {"ok": False, "host_ips": ["0.0.0.0"], "published": True,
       "reason": "bind_not_loopback", "error": ""}
eq("violation emits event", (m._note_bind(bad) or {}).get("event"), "loopback-bind-violation")

# 3) 同签名去重
eq("same signature deduped", m._note_bind(bad), None)

# 4) 读不到 docker = P1（ok=None，按失效处理）
m._BIND_SIG = ""
unk = {"ok": None, "host_ips": [], "published": False,
       "reason": "docker_unreadable", "error": "boom"}
eq("unverifiable emits P1", (m._note_bind(unk) or {}).get("event"), "loopback-bind-violation")

# 5) 恢复 / 正常状态静默
m._BIND_SIG = "False|0.0.0.0|bind_not_loopback"
okpb = {"ok": True, "host_ips": ["127.0.0.1"], "published": True,
        "reason": "loopback", "error": ""}
eq("restored emits event", (m._note_bind(okpb) or {}).get("event"), "loopback-bind-restored")
eq("healthy quiet", m._note_bind(okpb), None)

# 6) P1 文件格式（与服务端 app/service.py::_p1_event 同一口径）
lines = [json.loads(x) for x in m.P1_EVENTS.read_text(encoding="utf-8").splitlines() if x.strip()]
eq("p1 rows", len(lines), 2)
eq("p1 level", lines[0]["level"], "P1")
eq("p1 kind", lines[0]["kind"], "loopback_host_bind_lost")
eq("p1 client", lines[0]["client"], "collector")

print("\nFAILURES:", fails or "none")
raise SystemExit(1 if fails else 0)
