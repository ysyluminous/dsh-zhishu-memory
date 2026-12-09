from __future__ import annotations

import logging
import os

import uvicorn

from app import logging_setup, maintenance
from app import boot
from app.config import DB_LABEL, HOST, PORT, SERVICE_ENV
from app.console_auth import ConsoleAuthMiddleware, startup_note
from app.mcp_server import mcp

# MCP 无状态化（2026-12-09）：连接器「一段时间不用就连不上」的根因是 fastmcp
# 有状态会话 30 分钟空闲回收 + 容器重启丢内存会话，而妙手 CLI 收到
# 404 Session not found 后不会重新 initialize。本服务 100+ 工具全部无状态
# （都走 PG/Qdrant），直接关掉会话：既免疫空闲回收，也不怕重启。
# compose.yml 已注入同名环境变量；这里再按同口径显式传参，避免只改一处、
# 下次重建镜像后被悄悄还原。取值与 docker/compose.yml 保持一致。
_STATELESS = os.environ.get("FASTMCP_STATELESS_HTTP", "1").strip().lower() not in ("0", "false")
_IDLE_RAW = os.environ.get("FASTMCP_HTTP_SESSION_IDLE_TIMEOUT", "none").strip().lower()
if _IDLE_RAW in ("", "null"):
    _IDLE: float | str | None = None        # SDK 语义：不建 idle_scope，会话永不过期
elif _IDLE_RAW == "auto":
    _IDLE = "auto"                          # 回落 MCP SDK 默认（30 分钟）
else:
    try:
        _IDLE = float(_IDLE_RAW)
    except ValueError:
        _IDLE = None

app = mcp.http_app(path="/mcp", stateless_http=_STATELESS, session_idle_timeout=_IDLE)
# 管理面登录门（2026-11-28 用户定）：一处拦住全部 /console/api/*，
# 逐条给端点加鉴权迟早漏一条，所以走中间件。/mcp 与 /api/* 仍走各自 api key。
app.add_middleware(ConsoleAuthMiddleware)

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
    # 管理面登录门自报（2026-11-28 用户定「先加登录，暴露面保持本机」）：
    # 门开没开、暴露面有没有离开本机，启动日志里必须有一行，不能靠人去猜。
    print(f"[dsh-zhishu-memory] {startup_note()}", flush=True)
    # 容器形态必须自留一行启动台账（2026-11-27 定）：
    # 容器不走 tools/run_41012.py，宿主那份 lifecycle 会因此断档；这里补上，
    # 宿主形态不写（lifecycle_hooks 已写），同一份文件不重复。
    boot.record_container_start()
    # 连接池（2026-12-09 P0-C L6）：启动时建池，进程退出统一关闭。
    try:
        from app import service as _svc

        _n = _svc.init_conn_pool()
        print(f"[dsh-zhishu-memory] conn_pool={_n} (max_size=8, timeout=3s)",
              flush=True)
    except Exception as _pool_exc:  # noqa: BLE001 —— 池化没起来不许拖垮启动
        print(f"[dsh-zhishu-memory] WARN conn_pool 未初始化 "
              f"error={type(_pool_exc).__name__}", flush=True)
    # L1 索引预热（2026-11-27）：gate(fast) 首查要建 4497 篇的「标题+描述」索引
    # （冷建 ~600ms）和事项 BM25 索引（首查 ~700ms），会吃掉重启后第一个任务的
    # 1 秒预算；两条都放后台线程里先跑一遍。
    #
    # 2026-11-27 定：**不许静默吞异常**，失败至少留一行 warning（带异常类型）。
    # 全天三个事故（.env 静默回退、writeSettings 静默削键、预热静默空转）同一个毛病：
    # 没有日志的输出，等于没有发生——但读者会以为它在跑。
    warm_log = logging.getLogger("dsh-zhishu-memory.warm")
    try:
        import threading

        from app import issues as _iss
        from app import service as _svc
        from app.config import DEFAULT_USER as _du

        def _warm() -> None:
            try:
                _svc._fast_index(_du)
            except Exception as exc:  # noqa: BLE001
                warm_log.warning("预热失败 step=fast_index error=%s detail=%s",
                                 type(exc).__name__, exc)
            try:
                _iss.navigate("预热", limit=1, include_cards=True)
            except Exception as exc:  # noqa: BLE001
                warm_log.warning("预热失败 step=issues.navigate error=%s detail=%s",
                                 type(exc).__name__, exc)

        threading.Thread(target=_warm, daemon=True).start()
    except Exception as exc:  # noqa: BLE001
        warm_log.warning("预热线程未启动 error=%s detail=%s", type(exc).__name__, exc)
    # 维护循环（2026-11-20 用户改向）：默认**不启动**后台定时。
    # 理由：维护应该由对话里的 AI 在合适时机主动做（gate 会注入欠账提示，
    # AI 看到后调 memory_maintain），而不是后台每小时后偷偷跑一遍——
    # 那样 AI 根本不知道发生过什么，用户也无从介入判断。
    # 需要兜底时用 MEM_MAINTENANCE_LOOP=1 打开。
    if os.environ.get("MEM_MAINTENANCE_LOOP", "0").strip() == "1":
        maintenance.start_loop()
    # 超时巡检上调度（t-20261207-1a0c21）：复用 maintenance.start_loop 同款 daemon 线程，
    # 不新增常驻进程；默认开，COLLAB_SWEEP_LOOP=0 可关，间隔/首跑延迟见 app/collab.py。
    try:
        from app import collab as _collab

        _collab.start_timeout_sweep_loop()
    except Exception as _sweep_exc:  # noqa: BLE001 —— 巡检没起来不许拖垮服务启动
        logging.getLogger("dsh-zhishu-memory.collab").warning(
            "collab timeout sweep loop 未启动 error=%s detail=%s",
            type(_sweep_exc).__name__, _sweep_exc)
    # 流水线常驻执行器（t-20261208-3513f0）：摘要/向量两条流水线，60s 一轮，
    # enabled=false 不取任务；embed 是骨架。PIPELINE_LOOP=0 可关，默认开。
    try:
        from app import pipeline_api as _pipeline

        _pipeline.start_pipeline_loop()
    except Exception as _pipe_exc:  # noqa: BLE001 —— 执行器没起来不许拖垮服务启动
        logging.getLogger("dsh-zhishu-memory.pipeline").warning(
            "pipeline loop 未启动 error=%s detail=%s",
            type(_pipe_exc).__name__, _pipe_exc)
    # log_config=None：别让 uvicorn 把 handler 重新指回 stderr，那是黑洞。
    uvicorn.run(
        app, host=HOST, port=PORT, log_config=None, log_level=None,
        access_log=bool(log_cfg.get("access", True)),
    )
