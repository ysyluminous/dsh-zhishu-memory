"""以 41016 身份启动 dsh-zhishu-memory：凭据从 .secrets 读入环境变量，不落任何配置文件。

2026-11-25 技术副总：`.env.local-dev` 里的 ZHISHU_DSN 已换成占位符（口令只许存一处）。
但 todo/growth 类工具需要真实 DSN，所以改由本启动器在进程内注入环境变量，
再用 runpy 执行 run.py —— 等价于 `python run.py`，只是 env 多了一条。

为什么不用 PowerShell 启动器：WMI 起的无控制台进程里 Start-Process 重定向实测不起
（端口始终不监听），而 cmd.exe 重定向这条路径在 41012 上已验证可用。

用法（由看门狗或人工调用）：
    python tools/run_41016.py
"""
from __future__ import annotations

import os
import re
import runpy
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# 公开仓库不内置生产地址与本机凭据路径：必须由调用方显式提供。
SECRETS = Path(os.environ.get("ZHISHU_PG_SECRETS", ""))
DB_HOST = os.environ.get("ZHISHU_DB_HOST", "")
DB_PORT = int(os.environ.get("ZHISHU_DB_PORT", "<prod-port>"))
DB_NAME = os.environ.get("ZHISHU_DB_NAME", "zhishu")
if not SECRETS or not DB_HOST:
    raise SystemExit(
        "请设置 ZHISHU_PG_SECRETS（凭据文件绝对路径）与 ZHISHU_DB_HOST；"
        "本仓库不内置任何生产地址。"
    )


def _read_cred(text: str) -> tuple[str, str]:
    user = re.search(r"(?m)^\s*用户名[：:]\s*(\S+)\s*$", text)
    pwd = re.search(r"(?m)^\s*密码[：:]\s*(\S+)\s*$", text)
    if not user or not pwd:
        raise SystemExit("凭据文件里找不到「用户名：」「密码：」两行，格式变了就改本脚本")
    return user.group(1), pwd.group(1)


def main() -> None:
    sys.path.insert(0, str(REPO / "tools"))
    import lifecycle_hooks

    lifecycle_hooks.install("41016", REPO / "logs")
    if not SECRETS.exists():
        raise SystemExit(f"缺凭据文件：{SECRETS}")
    user, pwd = _read_cred(SECRETS.read_text(encoding="utf-8-sig"))
    os.environ["ZHISHU_DSN"] = (
        f"postgresql://{user}:{pwd}@{DB_HOST}:{DB_PORT}/{DB_NAME}?sslmode=disable"
    )
    os.environ["PORT"] = "41016"
    os.environ["MEM_ENV_FILE"] = str(REPO / ".env.local-dev")
    os.chdir(REPO)
    sys.path.insert(0, str(REPO))
    print(f"[run_41016] user={user} dsn={DB_HOST}:{DB_PORT}/{DB_NAME} port=41016", flush=True)
    sys.argv = ["run.py"]
    runpy.run_path(str(REPO / "run.py"), run_name="__main__")


if __name__ == "__main__":
    main()
