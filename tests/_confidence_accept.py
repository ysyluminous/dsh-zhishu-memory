"""一次性人工核验探针（低置信度交给模型复核）—— 连 zhishu 库写 growth.time_entry 并跑自清理。

⚠️ 安全：本仓库不内置任何连接串。运行前必须显式提供 ZHISHU_DSN：

    export ZHISHU_DSN=postgresql://<user>:<password>@<host>:<port>/zhishu?sslmode=disable
    python tests/_confidence_accept.py

未设置该环境变量时本脚本直接 skip 退出（exit 0），不连库、不报错。
（历史版本曾在源码里硬编码生产 DSN，已按 t-20261204-2534a4 移除；对应凭据需用户轮换。）
"""
from __future__ import annotations

import os
import sys

DSN = os.getenv("ZHISHU_DSN", "").strip()
if not DSN:
    sys.stdout.write(
        "skip: ZHISHU_DSN 未设置。\n"
        "本探针会直连 zhishu 库，请显式提供连接串：\n"
        "  export ZHISHU_DSN=postgresql://<user>:<password>@<host>:<port>/zhishu?sslmode=disable\n"
    )
    raise SystemExit(0)

# 原探针用例（OpenAI 兼容端点 + growth.time_entry 自清理）已过期，从略；
# 本文件保留为「如何安全连库」的示例：只从环境变量取 DSN，绝不落明文。
sys.stdout.write("ZHISHU_DSN 已配置（长度 %d，值不打印）。原用例从略，需要时请自行补充。\n" % len(DSN))
