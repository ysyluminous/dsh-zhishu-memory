from __future__ import annotations

import os

import uvicorn

from app import logging_setup, maintenance
from app import boot
from app.config import DB_LABEL, HOST, PORT, SERVICE_ENV
from app.mcp_server import mcp

app = mcp.http_app(path="/mcp")

if __name__ == "__main__":
    # 日志先于一切：这个进程是被 stdio:'ignore' 拉起的，stdout 进黑洞，
    # 不自己落盘就等于没有日志（见 app/logging_setup.py 的说明）。
    log_cfg = logging_setup.configure()
    logging_setup.prune()
    logging_setup.start_janitor()
    # 一行横幅写清「这个实例连的是哪」。2026-11-18 定：非 prod 必须自报本地副本，
    # 别让人把 41016 的本地快照当成线上真源（41023 是本地 Docker PG，不是转发）。
    note = "" if SERVICE_ENV == "prod" else " note=本地快照，不服务线上 mem"
    print(
        f"[dsh-zhishu-memory] env={SERVICE_ENV} host={HOST} port={PORT} "
        f"db={DB_LABEL or '(未标注)'}{note} "
        f"log={'off' if not log_cfg['enabled'] else log_cfg['level']}"
        f"/{log_cfg['keepDays']}d/{log_cfg['maxMB']}MB",
        flush=True,
    )
    # 容器形态必须自留一行启动台账（2026-11-27 定）：
    # 容器不走 tools/run_41012.py，宿主那份 lifecycle 会因此断档；这里补上，
    # 宿主形态不写（lifecycle_hooks 已写），同一份文件不重复。
    boot.record_container_start()
    # L1 索引预热（2026-11-27）：gate(fast) 首查要建 4497 篇的「标题+描述」索引
    # （冷建 ~600ms）和事项 BM25 索引（首查 ~700ms），会吃掉重启后第一个任务的
    # 1 秒预算；两条都放后台线程里先跑一遍。
    try:
        import threading

        from app import issues as _iss
        from app import service as _svc
        from app.config import DEFAULT_USER as _du

        def _warm() -> None:
            try:
                _svc._fast_index(_du)
            except Exception:
                pass
            try:
                _iss.navigate("预热", limit=1, include_cards=True)
            except Exception:
                pass

        threading.Thread(target=_warm, daemon=True).start()
    except Exception:
        pass
    # 维护循环（2026-11-20 用户改向）：默认**不启动**后台定时。
    # 理由：维护应该由对话里的 AI 在合适时机主动做（gate 会注入欠账提示，
    # AI 看到后调 memory_maintain），而不是后台每小时后偷偷跑一遍——
    # 那样 AI 根本不知道发生过什么，用户也无从介入判断。
    # 需要兜底时用 MEM_MAINTENANCE_LOOP=1 打开。
    if os.environ.get("MEM_MAINTENANCE_LOOP", "0").strip() == "1":
        maintenance.start_loop()
    # log_config=None：别让 uvicorn 把 handler 重新指回 stderr，那是黑洞。
    uvicorn.run(
        app, host=HOST, port=PORT, log_config=None, log_level=None,
        access_log=bool(log_cfg.get("access", True)),
    )
