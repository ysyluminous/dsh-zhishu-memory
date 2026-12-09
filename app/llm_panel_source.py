"""从面板配置（mem.llm_vendor / mem.llm_model）读取默认端点。

消费链（A1）：面板「组织与模型」把某个模型设为**默认** → `llm_config.get_endpoint()`
取到它 → curator / growth_llm / 未来的 Agentic 管线都用同一个端点。

只读，不写库；密钥解密后只在进程内存，不落日志、不落响应。
选择口径：`is_default=true` 且 `enabled` 且供应商 `status=active`；
没有默认时回退到「启用 + 免费优先 + 排序升序」的第一条（与派单口径一致）。
"""
from __future__ import annotations

import psycopg

from .config import DEFAULT_USER, MEM_DSN, BIND_IN_CONTAINER
from . import apikey_crypto

_SELECT = """
    select m.id            as model_pk,
           m.model_id      as model_id,
           m.context_len   as context_len,
           m.max_output    as max_output,
           m.priority_order as priority_order,
           m.is_free       as is_free,
           v.id            as vendor_id,
           v.vendor_key    as vendor_key,
           v.base_url      as base_url,
           v.auth_style    as auth_style,
           v.api_key_enc   as api_key_enc,
           v.meta          as meta
      from mem.llm_model m
      join mem.llm_vendor v on v.id = m.vendor_id
     where m.user_id = %s and m.enabled and v.status = 'active'
"""


def _rows(sql: str, params: tuple) -> list[dict]:
    with psycopg.connect(MEM_DSN, connect_timeout=8) as c:
        with c.cursor() as cur:
            cur.execute(sql, params)
            cols = [d.name for d in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]


def find_default_model(user_id: str = "") -> dict | None:
    uid = user_id or DEFAULT_USER
    rows = _rows(
        _SELECT + " and m.is_default order by m.priority_order, m.is_free desc, m.model_id limit 1",
        (uid,),
    )
    if not rows:
        rows = _rows(
            _SELECT + " order by m.is_free desc, m.priority_order, m.model_id limit 1",
            (uid,),
        )
    return rows[0] if rows else None


def find_model_by_pk(model_pk: str, user_id: str = "") -> dict | None:
    """按主键取一条模型行（与供应商 join），给「指定模型跑摘要」这类用途。"""
    rows = _rows(_SELECT + " and m.id = %s limit 1", (user_id or DEFAULT_USER, model_pk))
    return rows[0] if rows else None


def endpoint_for_row(row: dict):
    """一行模型+供应商 → llm_config.Endpoint（密钥解密后只在内存）。"""
    if not row:
        return None
    base = str(row.get("base_url") or "").rstrip("/")
    # host.docker.internal 只在容器内可解析；宿主（Windows）上换回 127.0.0.1
    if "host.docker.internal" in base and not BIND_IN_CONTAINER:
        base = base.replace("host.docker.internal", "127.0.0.1")
    model = str(row.get("model_id") or "")
    if not base or not model:
        return None
    from .llm_config import Endpoint  # 延迟导入，避免循环依赖

    max_out = int(row.get("max_output") or 0)
    # 供应商可声明附加请求体（如 Strata 关思考）；缺失则不附加。
    meta = row.get("meta") if isinstance(row.get("meta"), dict) else {}
    extra = {
        "model_pk": row.get("model_pk"),
        "vendor_id": row.get("vendor_id"),
        "auth_style": row.get("auth_style") or "bearer",
    }
    if isinstance(meta.get("body"), dict):
        extra["body"] = meta["body"]
    return Endpoint(
        base=base,
        model=model,
        key=apikey_crypto.decrypt(str(row.get("api_key_enc") or "")),
        max_tokens=max_out or 3000,
        source=f"panel:{row.get('vendor_key') or ''}",
        extra=extra,
    )


def panel_endpoint(user_id: str = ""):
    """返回 llm_config.Endpoint 或 None（没配/没启用时）。"""
    return endpoint_for_row(find_default_model(user_id))


def panel_endpoint_for_model(model_pk: str, user_id: str = ""):
    """指定模型行的端点（摘要等场景想换模型时用；找不到返回 None）。"""
    return endpoint_for_row(find_model_by_pk(model_pk, user_id))
