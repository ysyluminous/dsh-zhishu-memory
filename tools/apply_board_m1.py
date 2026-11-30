"""看板 M1 迁移执行器（2026-11-30）：跑 migrations/2026-11-30-board-taxonomy-m1.sql。

口径：本地 .env 的 MEM_DSN（本地库）与线上 :41023 是两套数据，`--online` 才动线上。
线上口令不进仓库（仓里没有线上 DSN，凭据只在部署侧），所以 --online 要自己把 DSN 传到环境变量：

  MEM_ONLINE_DSN='postgresql://…@192.168.10.200:41023/mem' python tools/apply_board_m1.py --online

脚本幂等，可重复跑。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.config import MEM_DSN  # noqa: E402  （读 .env 的本地 DSN）

SQL = ROOT / "migrations" / "2026-11-30-board-taxonomy-m1.sql"


def main() -> int:
    online = "--online" in sys.argv
    if online:
        dsn = (os.getenv("MEM_ONLINE_DSN") or "").strip()
        if not dsn:
            print("--online 需要先把线上 DSN 放进环境变量 MEM_ONLINE_DSN（仓里不存线上凭据）")
            return 2
        print("目标 = 线上库（DSN 来自环境变量，口令不打印）")
    else:
        dsn = MEM_DSN
        print(f"目标 = 本地库 {dsn.split('@')[-1].split('?')[0]}")
    with psycopg.connect(dsn, connect_timeout=8, autocommit=True) as conn:
        before = conn.execute(
            "select count(*) from information_schema.columns where table_schema='mem' "
            "and table_name='task_board' and column_name in ('gate','ask_key','accept_criteria','accept_result')"
        ).fetchone()[0]
        print(f"迁移前这四列存在 {before} 个")
        raw = SQL.read_text(encoding="utf-8")
        # 先整行剔掉 -- 注释（不剔的话「注释行 + SQL」会被当成注释整块跳过）
        raw = "\n".join(l for l in raw.splitlines() if not l.strip().startswith("--"))
        for stmt in [s.strip() for s in raw.split(";") if s.strip()]:
            conn.execute(stmt)
        after = conn.execute(
            "select count(*) from information_schema.columns where table_schema='mem' "
            "and table_name='task_board' and column_name in ('gate','ask_key','accept_criteria','accept_result')"
        ).fetchone()[0]
        rows = conn.execute(
            "select gate, count(*) from mem.task_board group by gate order by gate"
        ).fetchall()
        cols = conn.execute(
            "select col, count(*) from mem.task_board where closed=false group by col order by col"
        ).fetchall()
    print(f"迁移后这四列存在 {after} 个（应为 4）")
    print("gate 分布：", rows)
    print("未闭合卡栏位分布：", cols)
    return 0 if after == 4 else 1


if __name__ == "__main__":
    sys.exit(main())
