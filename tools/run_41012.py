"""以 41012 身份启动 dsh-zhishu-memory，并在进程内装上生命周期钩子。

2026-11-25 要求：41012 死的时候必须「死得有记录」——启动时刻、退出时刻、
退出码、未捕获异常四样都落盘。run.py 本身是上游/仓库入口，不在里面塞钩子，
改用本启动器包一层：效果等价于 `python run.py`，只是多了 lifecycle_hooks。

用法（由看门狗或人工调用）：
    python tools/run_41012.py
"""
from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO))

import lifecycle_hooks  # noqa: E402

EXIT = {"code": 0}


def main() -> None:
    lifecycle_hooks.install("41012", REPO / "logs")
    os.chdir(REPO)
    try:
        runpy.run_path(str(REPO / "run.py"), run_name="__main__")
        EXIT["code"] = 0
    except SystemExit as exc:
        code = exc.code
        EXIT["code"] = code if isinstance(code, int) else (0 if code is None else 1)
        lifecycle_hooks.record_exit(EXIT["code"])
        raise
    except BaseException:
        # 未捕获异常已由 sys.excepthook 记为 uncaught_exception，这里补退出码
        EXIT["code"] = 1
        lifecycle_hooks.record_exit(1)
        raise
    else:
        lifecycle_hooks.record_exit(0)


if __name__ == "__main__":
    main()
