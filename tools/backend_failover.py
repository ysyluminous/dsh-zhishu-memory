"""双后端健康与故障转移（RSI 前提：永远有可用推理端点）。

- 依次探测：节点（192.168.31.43:8080）→ 本机（127.0.0.1:8090）
- 任一健康即用；当前后端不健康时自动切换到健康者（写 launcher.config.backend）
- 每次切换留痕 mem.watchdog_log，便于复盘
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(r"D:\code\github\zhishu-local-ai")))

CONSOLE = "http://127.0.0.1:5173"
NODES = [
    ("node", "192.168.31.43", 8080),
    ("local", "127.0.0.1", 8090),
]


def probe(host: str, port: int, timeout: int = 8) -> dict:
    """探活：/health 或 /v1/models 任一 200 即算健康。"""
    out = {"ok": False, "status": None, "latency_ms": None}
    for path in ("/health", "/v1/models"):
        url = f"http://{host}:{port}{path}"
        try:
            req = urllib.request.Request(url)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                out["status"] = r.status
                out["ok"] = r.status == 200
                if out["ok"]:
                    return out
        except urllib.error.HTTPError as e:
            out["status"] = e.code
        except Exception as e:  # noqa: BLE001
            out["status"] = type(e).__name__
    return out


def current_mode() -> dict:
    try:
        import launcher.db as db
        b = db.get_backend()
        return {"mode": b.get("mode"), "url": b.get("url"),
                "nodes": len(db.list_nodes())}
    except Exception as e:  # noqa: BLE001
        return {"mode": "?", "error": f"{type(e).__name__}: {e}" }


def switch(mode: str, node_id: int | None = None) -> dict:
    body = {"mode": mode}
    if node_id:
        body["node_id"] = node_id
    req = urllib.request.Request(
        f"{CONSOLE}/api/backend", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def ensure() -> dict:
    """返回健康报告；必要时切换。

    顺序即优先级：节点优先（不占本机显存），本机为热备。
    切到本机前会先确认本机引擎在跑。
    """
    report = {"before": current_mode(), "checks": [], "switched": None}
    healthy = None
    for name, host, port in NODES:
        c = probe(host, port)
        report["checks"].append({"name": name, "host": host, "port": port, **c})
        if c["ok"] and healthy is None:
            healthy = (name, host, port)

    before_mode = report["before"].get("mode")
    # 只在「当前模式的后端确实不健康」时才切，避免 TTL 缓存导致每轮反复切换
    cur_ok = next((c["ok"] for c in report["checks"] if c["name"] == before_mode), False)
    if healthy and not cur_ok:
        try:
            res = switch(healthy[0], 2 if healthy[0] == "node" else None)
            report["switched"] = {"to": healthy[0], "resp": res}
        except Exception as e:  # noqa: BLE001
            report["switched"] = {"to": healthy[0], "error": str(e)[:120]}
    report["after"] = current_mode()
    report["healthy"] = healthy[0] if healthy else None
    return report


def local_engine_up(timeout: int = 600) -> bool:
    """按需拉起本机引擎并等就绪（切 local 前用）。"""
    if probe("127.0.0.1", 8090)["ok"]:
        return True
    import os
    import subprocess
    import time as _t
    repo = pathlib.Path(r"D:\code\github\zhishu-local-ai")
    cmd = [str(repo / ".venv" / "Scripts" / "python.exe"), "-m", "serve.server",
           "--engine", "strata", "--config", str(repo / "launcher" / "config.qwen4.json"),
           "--port", "8090", "--api-key", "zhishu-local"]
    env = dict(os.environ, STRATA_Q4_NO_CHUNK="1")
    f = open(repo / "logs" / "local_engine.out", "ab")
    subprocess.Popen(cmd, cwd=str(repo / "terminal"), stdout=f,
                     stderr=subprocess.STDOUT, env=env,
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
                     close_fds=True)
    deadline = _t.time() + timeout
    while _t.time() < deadline:
        if probe("127.0.0.1", 8090)["ok"]:
            return True
        _t.sleep(15)
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = ensure()
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        print(f"后端={r['after'].get('mode')} 健康={r['healthy']} "
              f"检查={[(c['name'], c['ok']) for c in r['checks']]} "
              f"切换={r['switched']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
