"""回收站服务层契约测试（t-20261202-a8ddbf）。

只测**不连库的纯逻辑与「必须拒绝」的守卫**：彻底删除三重校验、理由必填、噪声前缀口径。
数据库读写链路（软删/还原/硬删 + psql 前后对照）由 trash_verify.py 在真库端到端覆盖，
见 trash_evidence.json。避免本测试依赖网络/凭据。

运行：python tests/test_trash_tools.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 本测试不连任何库：把 env 文件指向空文件（app.config 启动校验只认 MEM_ENV_FILE），
# 避免读到本机 .env 的 ZHISHU_DSN 副本（副本漂移是既有问题，非本卡引入）。
import tempfile as _tf

_tmpdir = Path(_tf.mkdtemp(prefix="trash-test-env-"))
(_tmpdir / ".env").write_text("", encoding="utf-8")
os.environ["MEM_ENV_FILE"] = str(_tmpdir / ".env")
os.environ["MEM_DSN"] = "postgresql://none:none@127.0.0.1:1/none"

FAILS: list[str] = []


def ok(name: str, cond: bool) -> None:
    print(("  [OK] " if cond else "  [NO] ") + name)
    if not cond:
        FAILS.append(name)


def main() -> int:
    from app import trash_tools as tt

    # ── 理由必填（守卫）─────────────────────────────────────────────
    print("== soft_delete 守卫 ==")
    res = tt.soft_delete("doc", "cloud/owner/x.md", reason="", user_id="owner")
    ok("空理由被拒", res.get("ok") is False and "reason" in (res.get("error") or ""))

    # ── 硬删三重守卫（未确认/无字样都在查库前返回）──────────────────
    print("== hard_delete 守卫 ==")
    res = tt.hard_delete("doc", "cloud/owner/x.md", reason="确认彻底删除",
                         confirm=False, user_id="owner")
    ok("未二次确认被拒", res.get("ok") is False and "确认" in (res.get("error") or ""))

    res = tt.hard_delete("doc", "cloud/owner/x.md", reason="直接删",
                         confirm=True, user_id="owner")
    ok("缺「确认彻底删除」字样被拒", res.get("ok") is False)

    res = tt.hard_delete("unknown_type", "x", reason="确认彻底删除",
                         confirm=True, user_id="owner")
    ok("未知类型被拒", res.get("ok") is False)

    # ── 噪声前缀口径（扫描规则）──────────────────────────────────────
    print("== 噪声前缀 ==")
    from app.trash_tools import NOISE_PREFIX, KEEP_DAYS_DEFAULT
    ok("识别 selftest/hooktest/ping", all(
        NOISE_PREFIX.search(s) for s in ("dsh:selftest-41012", "probe:hooktest-x", "pi-ping-1")))
    ok("不误伤正常工作会话", not NOISE_PREFIX.search("workbuddy:handoff-5c8341"))
    ok("默认保留期 7 天", KEEP_DAYS_DEFAULT == 7)

    print()
    if FAILS:
        print(f"FAILED {len(FAILS)}: {FAILS}")
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
