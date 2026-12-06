#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A1 验收自检（在容器内跑：docker exec zhishu-mem-app python /app/tools/verify_a1.py）。

只打印结论与掩码，不打印任何密钥本体。
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, "/app")

from app import apikey_crypto, llm_config, llm_panel_source, org_supply, pipeline_config

OK = []
BAD = []


def check(name: str, cond: bool, detail: str = "") -> None:
    (OK if cond else BAD).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f" | {detail}" if detail else ""))


# 1) 面板默认端点被 llm_config 取到
ep = llm_config.get_endpoint()
check("get_endpoint 取到端点", ep is not None, ep.masked() if ep else "None")
check("端点来源=panel", bool(ep and ep.source.startswith("panel:")), ep.source if ep else "-")
check("端点模型=默认模型", bool(ep and ep.model == "tencent/hy4-flash"), ep.model if ep else "-")

# 2) 显式传参优先
exp = llm_config.get_endpoint(base="https://example.invalid/v1", model="explicit-model", key="sk-test")
check("显式传参优先", bool(exp and exp.source == "explicit" and exp.model == "explicit-model"), exp.masked() if exp else "-")

# 3) 环境变量优先于面板
os.environ["LLM_BASE_URL"] = "https://env.example/v1"
os.environ["LLM_MODEL"] = "env-model"
env_ep = llm_config.get_endpoint()
check("环境变量优先于面板", bool(env_ep and env_ep.source == "env"), env_ep.source if env_ep else "-")
del os.environ["LLM_BASE_URL"]
del os.environ["LLM_MODEL"]

# 4) 面板列表只回掩码
vl = org_supply.vendor_list("owner")
vendors = vl.get("vendors") or []
check("vendor_list 有数据", len(vendors) > 0, f"{len(vendors)} 家")
check("vendor_list 无明文密钥字段", all(("api_key" not in v and "api_key_enc" not in v) for v in vendors))
check("vendor_list 有掩码", all(v.get("api_key_mask") for v in vendors if v.get("has_key")))

# 5) 库内无明文
import psycopg
from app.config import MEM_DSN
with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
    with c.cursor() as cur:
        cur.execute("select count(*) from mem.llm_vendor where coalesce(api_key,'') <> ''")
        plain = cur.fetchone()[0]
        cur.execute("select count(*) from mem.llm_vendor where coalesce(api_key_enc,'') <> '' "
                    "and api_key_enc like 'enc:v1:%'")
        enc = cur.fetchone()[0]
check("库内 api_key 明文行数=0", plain == 0, f"明文 {plain} 行")
check("库内密文行已加密", enc > 0, f"密文 {enc} 行")

# 6) 连通性测试（用默认供应商）
with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
    with c.cursor() as cur:
        cur.execute("select id from mem.llm_vendor where vendor_key='qiniu' limit 1")
        row = cur.fetchone()
if row:
    t = org_supply.vendor_test(row[0], "owner")
    check("vendor_test 连通", bool(t.get("ok")), f"latency={t.get('latency_ms')} err={t.get('error','')}")
else:
    check("vendor_test 连通", False, "未找到 qiniu 供应商")

# 7) 管线配置默认值
pc = pipeline_config.all()
check("管线预算已配置", isinstance(pc.get("daily_token_budget"), int) and pc["daily_token_budget"] > 0,
      f"daily_token_budget={pc.get('daily_token_budget')}")
check("工具白名单含增量/复核", "request_review" in (pc.get("tool_whitelist") or []))
check("主密钥状态可读", apikey_crypto.key_status().get("source") in ("env", "file"),
      str(apikey_crypto.key_status()))

print(f"\n结论：PASS {len(OK)} / FAIL {len(BAD)}")
if BAD:
    print("未过项：" + "、".join(BAD))
    sys.exit(1)
