import sys
sys.path.insert(0, "/app")
from app import org_supply as os_
from app import agent_pipeline as ap

# 1) 供应商：走 zhishu-local-ai 控制台代理（自动注入节点 key）
r = os_.vendor_save({
    "vendor_key": "zhishu-local-ai",
    "name": "智枢本地AI控制台（Strata 节点）",
    "base_url": "http://host.docker.internal:5173/v1",
    "auth_style": "bearer",
    "is_free": True,
    "priority_order": 1,
    "status": "active",
    "meta": {
        "body": {"chat_template_kwargs": {"enable_thinking": False}},
        "note": "经 zhishu-local-ai 控制台代理到 Strata 节点；必须关思考，否则 token 全烧在 reasoning",
    },
}, "owner")
print("vendor:", {k: r.get(k) for k in ("id", "vendor_key", "base_url", "api_key_mask", "status")})

# 2) 拉取模型
vid = os_._rows("select id from mem.llm_vendor where user_id='owner' and vendor_key='zhishu-local-ai'")[0]["id"]
print("sync:", os_.vendor_sync(vid, "owner"))

# 3) 设为默认端点
rows = os_._rows("select m.id, m.model_id from mem.llm_model m join mem.llm_vendor v on v.id=m.vendor_id "
                 "where v.vendor_key='zhishu-local-ai' and m.enabled")
print("models:", rows)
for m in rows:
    os_.model_save({"id": m["id"], "is_default": True}, "owner")
    print("default ->", m["model_id"])

ep = ap._endpoint()
print("endpoint:", ep.masked(), "| source:", ep.source)
