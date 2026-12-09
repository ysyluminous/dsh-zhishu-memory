"""流水线后端（t-20261208-3513f0，P1）：两条流水线（摘要/向量）的配置、进度、日志、单批触发 + 常驻执行器。

设计文档：D:/temp/ai/dsh-zhishu-memory/review/pipeline-panel-design-20261208.md（2026-12-08 账号主定）

口径（复用优先，不建新表、不新增列）：
- 配置：mem.prompt_template，一个 key 一行（pipeline-summarize-doc / pipeline-embed-entity）；
  model/template/enabled/output_target/batch_size/concurrency 全用该表现成列
  （live 表 2026-12-07 迁移已有 output_target/batch_size/concurrency 列）；
- 进度：mem.agent_job 按 recipe_key 聚合（pending/running/done/failed）；
- 日志：logs/pipeline/<key>.jsonl（容器内 /app/logs，与 MCP 审计同一份宿主挂载）；
- 执行器：仿 app/collab.py:1360 start_timeout_sweep_loop 的 daemon 线程模式，
  60s 一轮，enabled=false 不取任务；本地/远端 concurrency 强制 1（单槽模型，UI 传什么都是 1）。

边界：不改 chat 主链路、不改 collab 状态机、不动 zhishu 仓库；密钥只在进程内解密，不进日志。
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from . import apikey_crypto
from . import vector_queue as vq
from .config import BASE, DATA_DIR, DEFAULT_USER
from .json_out import SafeJSONResponse as JSONResponse
from .task_board import _exec, _one, _rows

log = logging.getLogger("dsh-zhishu-memory.pipeline")

PIPELINE_KEYS = ("pipeline-summarize-doc", "pipeline-embed-entity")
KEY_SUMMARIZE = "pipeline-summarize-doc"
KEY_EMBED = "pipeline-embed-entity"

# 现有摘要 prompt（与 tools/summarize_local.py 同源，换 prompt 走 PUT，不动代码）
SUMMARIZE_PROMPT = (
    "只输出一段不超过80字的摘要正文，概括下面内容的要点；"
    '不要输出"思考过程/要点/字数/用户要求"等任何前言；不要分行。'
)
EMBED_TEMPLATE = "{{name}}\n{{kind}}"  # embed 文本 = name + \n + kind（tools/ingest_entities_qdrant.py 同口径）

DEFAULTS: dict[str, dict[str, Any]] = {
    KEY_SUMMARIZE: {
        "title": "文档摘要流水线",
        "description": "mem.doc 正文 → 80 字摘要（chat 模型，纯补全不带工具）",
        "template": SUMMARIZE_PROMPT,
        "output_target": "summaries/",
        "batch_size": 20,
        "concurrency": 1,
        # vend-aa8a28 local-qwen4（http://host.docker.internal:8090/v1）
        "model": "mdl-d35a8f6a4f51",
        "enabled": False,  # 默认关，等人在面板打开
    },
    KEY_EMBED: {
        "title": "实体向量流水线",
        "description": "mem.entity → embedding → Qdrant mem_entities（2560 维 Cosine）",
        "template": EMBED_TEMPLATE,
        "output_target": "qdrant:mem_entities",
        "batch_size": 20,
        "concurrency": 1,
        # vend-local-embed（http://host.docker.internal:18081/v1），_seed_embed_model() 幂等登记
        "model": "mdl-local-embed-0001",
        "enabled": False,
    },
}

RUN_LIMIT_CAP = 50      # 单批硬上限（与 tools/summarize_local.py MAX_LIMIT 对齐）
ITEM_TIMEOUT_S = max(5, int(os.getenv("PIPELINE_ITEM_TIMEOUT_S") or "180"))
MAX_ATTEMPTS = 2        # 失败 2 次进 failed（设计第五节）
BODY_CAP = 60000        # 正文截断上限
DOC_KINDS = ("event", "artifact", "note")
EMBED_DIM = 2560        # mem_entities 集合维度（Qwen3-Embedding-4B 实测）
EMBED_NS_NAME = "mem.entity"  # point id 命名空间（uuid5，与 tools/ingest_entities_qdrant.py 同口径）
EMBED_STAGES = ("embed", "write")  # A 识别 / B 写库（t-20261208-227903 两段式）
EMBED_COLLECTION = "mem_entities"  # Qdrant 集合（2560 维 Cosine，与 ingest 脚本同口径）

_LOG_DIR = Path(os.getenv("MEM_PIPELINE_LOG_DIR") or (BASE / "logs")) / "pipeline"


# ── 配置（mem.prompt_template） ───────────────────────────────────────────────

def _seed_embed_model() -> None:
    """embed 默认模型行幂等登记：本机 18081 embedding 服务（Qwen3-Embedding-4B，2560 维实测）。

    服务端 /v1/models 暴露的 model 名是 gguf 路径，但 /v1/embeddings 对任意 model 名
    都返回向量（2026-12-08 实测），故 model_id 用可读名。
    """
    _exec(
        """insert into mem.llm_vendor (id,user_id,vendor_key,name,base_url,auth_style,api_key,status)
           values ('vend-local-embed','owner','local-embed','本机 Embedding 服务（18081）',
                   'http://host.docker.internal:18081/v1','bearer','','active')
           on conflict (user_id,vendor_key) do nothing""")
    _exec(
        """insert into mem.llm_model (id,user_id,vendor_id,model_id,label,enabled,description,meta)
           values ('mdl-local-embed-0001','owner','vend-local-embed','Qwen3-Embedding-4B',
                   '本机 Qwen3-Embedding-4B（18081）',true,
                   '本机 embedding 服务；服务端 model 名为 gguf 路径，调用传任意名均可（实测）',
                   '{"pipeline":"embed"}'::jsonb)
           on conflict (user_id,vendor_id,model_id) do nothing""")


def _config_row(key: str) -> dict[str, Any] | None:
    return _one(
        "select * from mem.prompt_template where key=%s order by version desc limit 1", (key,))


def _ensure_default(key: str) -> None:
    """默认配置行（幂等）：不存在才插；embed 的模型行一并幂等登记。"""
    if key == KEY_EMBED:
        _seed_embed_model()
    d = DEFAULTS[key]
    _exec(
        """insert into mem.prompt_template
             (key,version,source_type,title,description,template,output_schema,model,
              temperature,enabled,output_target,batch_size,concurrency)
           values (%s,1,'pipeline',%s,%s,%s,%s::jsonb,%s,0,%s,%s,%s,%s)
           on conflict (key,version) do nothing""",
        (key, d["title"], d["description"], d["template"],
         json.dumps({}, ensure_ascii=False), d["model"], d["enabled"],
         d["output_target"], d["batch_size"], d["concurrency"]))
    # 兼容旧行（首次插入用旧代码留下的 output_target/batch_size 为空的行）：补齐默认
    _exec(
        "update mem.prompt_template set output_target=coalesce(nullif(output_target,''),%s), "
        "batch_size=coalesce(batch_size,%s), concurrency=coalesce(concurrency,%s) "
        "where key=%s and (output_target is null or output_target='' or batch_size is null)",
        (d["output_target"], d["batch_size"], d["concurrency"], key))


def _config(key: str) -> dict[str, Any]:
    if key not in PIPELINE_KEYS:
        raise ValueError(f"未知流水线：{key}")
    row = _config_row(key)
    if row is None:
        _ensure_default(key)
        row = _config_row(key)
    return {
        "key": key,
        "title": row.get("title") or "",
        "description": row.get("description") or "",
        "model": row.get("model") or "",
        "template": row.get("template") or "",
        "output_target": str(row.get("output_target") or ""),
        "batch_size": int(row.get("batch_size") or 20),
        "concurrency": int(row.get("concurrency") or 1),
        "enabled": bool(row.get("enabled")),
        "version": int(row.get("version") or 1),
    }


def config_list() -> dict:
    rows = []
    for key in PIPELINE_KEYS:
        cfg = _config(key)
        cfg["stats"] = stats(key)
        rows.append(cfg)
    return {"ok": True, "pipelines": rows, "keys": list(PIPELINE_KEYS)}


def put_config(key: str, body: dict[str, Any]) -> dict:
    """改配置（模型/prompt/批次/开关）：一个 key 一行，就地更新最新版，不产生版本 churn。"""
    if key not in PIPELINE_KEYS:
        raise ValueError(f"未知流水线：{key}")
    cur = _config(key)
    model = str((body or {}).get("model") or "").strip() or cur["model"]
    template = body.get("template")
    template = cur["template"] if template is None else str(template)
    output_target = str((body or {}).get("output_target") or "").strip() or cur["output_target"]
    try:
        batch_size = int((body or {}).get("batch_size") if (body or {}).get("batch_size") is not None else cur["batch_size"])
        concurrency = int((body or {}).get("concurrency") if (body or {}).get("concurrency") is not None else cur["concurrency"])
    except (TypeError, ValueError):
        raise ValueError("batch_size/concurrency 必须是整数")
    if not 1 <= batch_size <= RUN_LIMIT_CAP:
        raise ValueError(f"batch_size 须在 1~{RUN_LIMIT_CAP}")
    # 本地/远端单槽：concurrency 传什么都强制 1（设计第五节）
    concurrency = 1
    enabled = bool((body or {}).get("enabled", cur["enabled"]))
    _ensure_default(key)
    row = _config_row(key)
    assert row is not None
    _exec(
        "update mem.prompt_template set model=%s, template=%s, "
        "output_target=%s, batch_size=%s, concurrency=%s, enabled=%s "
        "where key=%s and version=%s",
        (model, template, output_target, batch_size, concurrency, enabled, key, row["version"]))
    _log_line(key, {"event": "config_update", "model": model, "batch_size": batch_size,
                    "enabled": enabled})
    return _config(key)


def pause(key: str) -> dict:
    if key not in PIPELINE_KEYS:
        raise ValueError(f"未知流水线：{key}")
    cfg = put_config(key, {"enabled": False})
    _log_line(key, {"event": "paused"})
    return {"ok": True, "key": key, "enabled": False, "config": cfg}


# ── 进度（mem.agent_job 按 recipe_key 聚合） ──────────────────────────────────

def stats(key: str) -> dict:
    if key not in PIPELINE_KEYS:
        raise ValueError(f"未知流水线：{key}")
    if key == KEY_SUMMARIZE:
        total_row = _one(
            f"select count(*) as n from mem.doc where kind = any(%s) and char_length(body) > 200",
            (list(DOC_KINDS),))
        source = "doc"
    else:
        total_row = _one("select count(*) as n from mem.entity where name <> ''")
        source = "entity"
    total = int((total_row or {}).get("n") or 0)
    by_state = {r["state"]: int(r["c"]) for r in _rows(
        "select state, count(*) as c from mem.agent_job where recipe_key=%s group by 1", (key,))}
    done = by_state.get("done", 0)
    failed = by_state.get("failed", 0)
    pending = by_state.get("pending", 0)
    running = by_state.get("running", 0)
    last = _one("select max(updated_at) as last_at from mem.agent_job where recipe_key=%s", (key,))
    cfg = _config(key)
    out: dict[str, Any] = {
        "ok": True, "key": key, "source": source, "total": total,
        "done": done, "pending": pending, "running": running, "failed": failed,
        "remaining": max(0, total - done - failed - pending - running),
        "last_run_at": (last or {}).get("last_at") or None,
        "enabled": cfg["enabled"], "batch_size": cfg["batch_size"],
    }
    if key == KEY_EMBED:
        # 两段式对账（t-20261208-227903）：已识别 = 已写库 + 失败待重试 + 待写库；
        # written/failed/embedded 均按 vector_queue 文件行数对账（幂等，不重复计数）。
        q = vq.counts(DATA_DIR)
        out["embedded_done"] = q["written"] + q["failed"] + q["embedded"]
        out["written_done"] = q["written"]
        out["pending_write"] = q["embedded"]
        out["failed_write"] = q["failed"]
    return out


# ── 日志（logs/pipeline/<key>.jsonl） ─────────────────────────────────────────

def _log_line(key: str, event: dict[str, Any]) -> None:
    try:
        _LOG_DIR.mkdir(parents=True, exist_ok=True)
        rec = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "key": key,
               **event}
        with open(_LOG_DIR / f"{key}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 —— 日志失败不许影响流水线本身
        log.exception("pipeline log write failed key=%s", key)


def logs(key: str, tail: int = 200) -> dict:
    if key not in PIPELINE_KEYS:
        raise ValueError(f"未知流水线：{key}")
    path = _LOG_DIR / f"{key}.jsonl"
    if not path.exists():
        return {"ok": True, "key": key, "file": str(path), "total": 0, "lines": []}
    try:
        tail = max(1, min(int(tail or 200), 500))
    except (TypeError, ValueError):
        tail = 200
    lines = path.read_text(encoding="utf-8").splitlines()
    out = []
    for line in lines[-tail:]:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            out.append({"raw": line[:300]})
    return {"ok": True, "key": key, "file": str(path), "total": len(lines), "lines": out}


# ── 模型调用 ──────────────────────────────────────────────────────────────────

def _vendor_base(model_row_id: str) -> tuple[str, str, str]:
    """llm_model 行 id → (base_url, api_key, auth_style)。密钥只在本进程内解密。"""
    row = _one(
        "select v.base_url, v.auth_style, coalesce(v.api_key_enc,'') as api_key_enc, m.model_id "
        "from mem.llm_model m join mem.llm_vendor v on v.id = m.vendor_id "
        "where m.id=%s and m.user_id=%s", (model_row_id, DEFAULT_USER))
    if not row:
        raise ValueError(f"模型不存在：{model_row_id}（先在模型供应链里登记）")
    base = str(row["base_url"] or "").rstrip("/")
    if "host.docker.internal" in base and os.getenv("MEM_BIND_IN_CONTAINER", "").strip() != "1":
        # 宿主直跑实例：容器专用域名换回环（8090/18081 都只听 127.0.0.1）
        base = base.replace("host.docker.internal", "127.0.0.1")
    api_key = apikey_crypto.decrypt(str(row["api_key_enc"] or "")) or ""
    return base, api_key, str(row["auth_style"] or "bearer")


def _chat(model_row_id: str, prompt: str, content: str,
          timeout_s: int = ITEM_TIMEOUT_S) -> tuple[str, int]:
    """纯 chat 补全（不带工具）。返回 (正文, 耗时ms)。

    思考模式（2026-12-08 账号主要求打开）：enable_thinking=true + max_tokens=2048，
    思考内容走 message.reasoning_content，正文只取 message.content（不受思考挤占，
    前提是 max_tokens 给足）；clean_summary 兜底防前言。
    """
    m = _one("select model_id from mem.llm_model where id=%s and user_id=%s",
             (model_row_id, DEFAULT_USER))
    if not m:
        raise ValueError(f"模型不存在：{model_row_id}")
    base, api_key, style = _vendor_base(model_row_id)
    payload = {
        "model": m["model_id"],
        "messages": [{"role": "user", "content": prompt + "\n\n" + content}],
        "temperature": 0.0,
        "max_tokens": 2048,
        "chat_template_kwargs": {"enable_thinking": True},
    }
    req = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    if api_key:
        if style == "header":
            req.add_header("x-api-key", api_key)
        else:
            req.add_header("Authorization", "Bearer " + api_key)
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=timeout_s) as r:
        data = json.loads(r.read().decode("utf-8"))
    ms = int((time.monotonic() - t0) * 1000)
    msg = ((data.get("choices") or [{}])[0].get("message") or {})
    text = (msg.get("content") or "").strip()
    # 观测：思考内容长度 + token 用量（reasoning_content 不进正文，只计数）
    usage = data.get("usage") or {}
    log.info("chat model=%s content_len=%s reasoning_len=%s ms=%s "
             "prompt_tokens=%s completion_tokens=%s total_tokens=%s finish=%s",
             m["model_id"], len(text), len(msg.get("reasoning_content") or ""), ms,
             usage.get("prompt_tokens"), usage.get("completion_tokens"),
             usage.get("total_tokens"),
             ((data.get("choices") or [{}])[0].get("finish_reason")) or "")
    if not text:
        raise RuntimeError("模型返回空内容")
    return text, ms


def _clean_summary(text: str) -> str:
    """清洗摘要：复用 tools/summarize_local.clean_summary（去前言/压空白/≤80字），导入失败兜底截断。"""
    try:
        import sys
        tools_dir = str(Path(__file__).resolve().parent.parent / "tools")
        if tools_dir not in sys.path:
            sys.path.insert(0, tools_dir)
        import summarize_local  # noqa: PLC0415
        return summarize_local.clean_summary(text) or ""
    except Exception:  # noqa: BLE001
        return " ".join((text or "").split())[:80]


# ── 向量两段式（t-20261208-227903）：A 识别 / B 写库 ─────────────────────────

def _qdrant_url() -> str:
    """Qdrant HTTP 根（不含 /collections）。容器内走 compose 网络，宿主直跑走发布端口。

    实测（2026-12-08，zhishu-mem-app 容器）：127.0.0.1:6333 被拒、zhishu-qdrant:6333 通；
    宿主侧 127.0.0.1:41024 通。可用 MEM_QDRANT_URL 显式覆盖。
    """
    url = os.getenv("MEM_QDRANT_URL", "").strip()
    if url:
        return url.rstrip("/")
    if os.getenv("MEM_BIND_IN_CONTAINER", "").strip() == "1":
        return "http://zhishu-qdrant:6333"
    return "http://127.0.0.1:41024"


def _point_id(entity_id: str) -> str:
    """point id = uuid5("mem.entity", id)：先由命名空间名派生 UUID 命名空间，再对 id 派生。"""
    ns = uuid.uuid5(uuid.NAMESPACE_DNS, EMBED_NS_NAME)
    return str(uuid.uuid5(ns, str(entity_id)))


def _embed_vector(model_row_id: str, text: str,
                  timeout_s: int = ITEM_TIMEOUT_S) -> list[float]:
    """调 embedding 服务拿向量（复用 _vendor_base：容器内 host.docker.internal、宿主 127.0.0.1）。

    实测（2026-12-08）：服务端 /v1/models 暴露的 model 名是 gguf 路径，但 /v1/embeddings
    对任意 model 名都返回向量，故传 llm_model 行的 model_id。
    """
    base, api_key, style = _vendor_base(model_row_id)
    m = _one("select model_id from mem.llm_model where id=%s and user_id=%s",
             (model_row_id, DEFAULT_USER))
    if not m:
        raise ValueError(f"模型不存在：{model_row_id}")
    payload = {"model": str(m["model_id"]), "input": text}
    req = urllib.request.Request(
        base + "/embeddings",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    if api_key:
        if style == "header":
            req.add_header("x-api-key", api_key)
        else:
            req.add_header("Authorization", "Bearer " + api_key)
    with urllib.request.urlopen(req, timeout=timeout_s) as r:
        data = json.loads(r.read().decode("utf-8"))
    vec = ((data.get("data") or [{}])[0].get("embedding")) or []
    if len(vec) != EMBED_DIM:
        raise RuntimeError(f"embedding 维度异常: {len(vec)}（期望 {EMBED_DIM}）")
    return vec


def _qdrant_request(method: str, path: str, payload: Any,
                    timeout_s: int = 120) -> dict[str, Any]:
    req = urllib.request.Request(
        _qdrant_url() + path,
        data=json.dumps(payload).encode("utf-8") if payload is not None else None,
        headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req, timeout=timeout_s) as r:
        return json.loads(r.read().decode("utf-8"))


def _qdrant_upsert_points(points: list[dict[str, Any]]) -> None:
    """PUT /collections/{name}/points?wait=true（标准 {points:[...]} 格式，同 ingest 脚本实测口径）。"""
    _qdrant_request("PUT",
                    f"/collections/{EMBED_COLLECTION}/points?wait=true",
                    {"points": points})


def _render_template(template: str, name: str, kind: str) -> str:
    """{{name}}/{{kind}} 占位符渲染（embed 文本 = name + \\n + kind，与 ingest 脚本同口径）。"""
    return (template or EMBED_TEMPLATE).replace("{{name}}", name).replace("{{kind}}", kind)


# ── agent_job 薄封装 ──────────────────────────────────────────────────────────

def _source_hash(source_id: str) -> str:
    return hashlib.sha1(source_id.encode("utf-8")).hexdigest()


def _job_for(key: str, source_type: str, source_id: str, batch_id: str,
             model: str) -> dict[str, Any]:
    """取/建本流水线的一条任务行（一个 source 只一行，幂等）。"""
    job = _one(
        "select * from mem.agent_job where recipe_key=%s and source_type=%s and source_id=%s",
        (key, source_type, source_id))
    if job is None:
        sh = _source_hash(source_id)
        _exec(
            """insert into mem.agent_job
                 (id,user_id,source_type,source_id,kind,state,priority,plan,plan_hash,
                  source_hash,recipe_key,batch_id,model,created_at,updated_at)
               values (%s,%s,%s,%s,'pipeline','pending',2,%s,%s,%s,%s,%s,%s,now(),now())
               on conflict (user_id,source_type,source_id,plan_hash) do nothing""",
            (str(uuid.uuid4()), DEFAULT_USER, source_type, source_id,
             json.dumps({"pipeline": key, "batch_id": batch_id}, ensure_ascii=False),
             sh, sh, key, batch_id, model))
        job = _one(
            "select * from mem.agent_job where recipe_key=%s and source_type=%s and source_id=%s",
            (key, source_type, source_id))
    return job


def _job_update(job_id: str, **fields: Any) -> None:
    sets: list[str] = []
    vals: list[Any] = []
    for k, v in fields.items():
        if isinstance(v, (dict, list)):
            sets.append(f"{k}=%s::jsonb")
            vals.append(json.dumps(v, ensure_ascii=False))
        else:
            sets.append(f"{k}=%s")
            vals.append(v)
    sets.append("updated_at=now()")
    _exec(f"update mem.agent_job set {', '.join(sets)} where id=%s",
          (*vals, job_id))


def _pick_sources(key: str, source_type: str, limit: int,
                  skip_states: tuple[str, ...] = ("done", "running", "pending")
                  ) -> list[dict[str, Any]]:
    """取待处理条目：skip_states 里的状态跳过，其余允许（produce 传 ("done","running")
    让骨架遗留的 pending 行也能被识别；failed 始终允许人工重跑）。"""
    states = ",".join(f"'{s}'" for s in skip_states)
    if source_type == "doc":
        return _rows(
            f"""select d.path, d.title, d.body from mem.doc d
                where d.kind = any(%s) and char_length(d.body) > 200
                  and not exists (select 1 from mem.agent_job j
                                 where j.recipe_key=%s and j.source_type='doc'
                                   and j.source_id=d.path
                                   and j.state in ({states}))
                order by d.updated_at asc nulls last, d.path asc limit %s""",
            (list(DOC_KINDS), key, limit))
    return _rows(
        f"""select e.id, e.kind, e.name from mem.entity e
            where e.name <> ''
              and not exists (select 1 from mem.agent_job j
                             where j.recipe_key=%s and j.source_type='entity'
                               and j.source_id=e.id
                               and j.state in ({states}))
            order by e.updated_at desc, e.id asc limit %s""",
        (key, limit))


# ── run（单批触发，接口与执行器共用） ──────────────────────────────────────────

def _run_summarize(cfg: dict[str, Any], limit: int | None) -> dict[str, Any]:
    key = KEY_SUMMARIZE
    batch_id = "batch-" + datetime.now().strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]
    n = max(1, min(int(limit or cfg["batch_size"]), RUN_LIMIT_CAP))
    rows = _pick_sources(key, "doc", n)
    _log_line(key, {"event": "batch_start", "batch_id": batch_id, "picked": len(rows),
                    "model": cfg["model"], "limit": n})
    if not rows:
        return {"ok": True, "key": key, "batch_id": batch_id, "picked": 0, "done": 0,
                "failed": 0, "note": "没有待处理条目"}

    out_dir = DATA_DIR / cfg["output_target"].strip().strip("/")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / (datetime.now().strftime("%Y%m%d") + ".jsonl")

    t0 = time.monotonic()
    done = failed = 0
    times: list[int] = []
    for r in rows:
        path = str(r["path"])
        body = (r.get("body") or "")[:BODY_CAP]
        t_item = time.monotonic()
        job = _job_for(key, "doc", path, batch_id, cfg["model"])
        if job.get("state") == "failed":  # 人工重跑：清零重新计
            _job_update(job["id"], state="running", started_at=datetime.now(),
                        attempts=0, fail_code="", fail_msg="", progress={})
        else:
            _job_update(job["id"], state="running", started_at=datetime.now(),
                        progress={"stage": "summarize"})

        summary, err, attempts = None, None, 0
        for _ in range(MAX_ATTEMPTS):
            attempts += 1
            try:
                raw, ms = _chat(cfg["model"], cfg["template"], body)
                summary = _clean_summary(raw)
                if not summary:
                    raise RuntimeError("清洗后摘要为空")
                err = None
                break
            except Exception as exc:  # noqa: BLE001
                err = f"{type(exc).__name__}: {exc}"
        item_ms = int((time.monotonic() - t_item) * 1000)

        if summary:
            done += 1
            times.append(ms)
            rec = {"id": path, "path": path, "summary": summary,
                   "model": cfg["model"], "ms": ms}
            with open(out_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            _job_update(job["id"], state="done", finished_at=datetime.now(),
                        attempts=attempts, output_ref=str(out_file),
                        progress={"ms": ms, "summary_len": len(summary), "attempts": attempts})
            _log_line(key, {"event": "item_done", "batch_id": batch_id, "id": path,
                            "ms": ms, "attempts": attempts})
        else:
            failed += 1
            _job_update(job["id"], state="failed", finished_at=datetime.now(),
                        attempts=MAX_ATTEMPTS, fail_code="llm_error",
                        fail_msg=(err or "")[:300],
                        progress={"error": (err or "")[:200]})
            _log_line(key, {"event": "item_failed", "batch_id": batch_id, "id": path,
                           "error": (err or "")[:200]})

    duration_ms = int((time.monotonic() - t0) * 1000)
    avg_ms = int(sum(times) / len(times)) if times else 0
    _log_line(key, {"event": "batch_done", "batch_id": batch_id, "picked": len(rows),
                    "done": done, "failed": failed, "duration_ms": duration_ms,
                    "avg_ms": avg_ms})
    return {"ok": True, "key": key, "batch_id": batch_id, "picked": len(rows),
            "done": done, "failed": failed, "duration_ms": duration_ms, "avg_ms": avg_ms,
            "output_file": str(out_file)}


def _run_embed_produce(cfg: dict[str, Any], limit: int | None) -> dict[str, Any]:
    """阶段 A · 识别（GPU）：entity → embedding → 追加 queue/embedded-<date>.jsonl。

    不写 Qdrant（那是阶段 B）；逐条落盘，崩了不丢已识别的。
    agent_job 记识别进度（done/failed），B 的进度由 written/failed 文件对账。
    """
    key = KEY_EMBED
    batch_id = "batch-" + datetime.now().strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]
    n = max(1, min(int(limit or cfg["batch_size"]), RUN_LIMIT_CAP))
    # 骨架遗留的 pending 行也允许识别（skip done/running；failed 人工重跑）
    rows = _pick_sources(key, "entity", n, skip_states=("done", "running"))
    _log_line(key, {"event": "embed_produce_start", "batch_id": batch_id,
                    "picked": len(rows), "model": cfg["model"], "limit": n})
    if not rows:
        return {"ok": True, "key": key, "stage": "embed", "batch_id": batch_id,
                "picked": 0, "done": 0, "failed": 0, "note": "没有待识别条目"}

    t0 = time.monotonic()
    done = failed = 0
    times: list[int] = []
    out_file = None
    for r in rows:
        entity_id, kind, name = str(r["id"]), str(r.get("kind") or ""), str(r.get("name") or "")
        t_item = time.monotonic()
        job = _job_for(key, "entity", entity_id, batch_id, cfg["model"])
        if job.get("state") == "failed":  # 人工重跑：清零重新计
            _job_update(job["id"], state="running", started_at=datetime.now(),
                        attempts=0, fail_code="", fail_msg="", progress={})
        else:
            _job_update(job["id"], state="running", started_at=datetime.now(),
                        progress={"stage": "embed_produce"})

        vec, err, attempts = None, None, 0
        for _ in range(MAX_ATTEMPTS):
            attempts += 1
            try:
                text = _render_template(cfg["template"], name, kind)
                vec = _embed_vector(cfg["model"], text)
                err = None
                break
            except Exception as exc:  # noqa: BLE001
                err = f"{type(exc).__name__}: {exc}"
        ms = int((time.monotonic() - t_item) * 1000)

        if vec is not None:
            done += 1
            times.append(ms)
            # 逐条落盘：A 完成即落盘，B 挂了不丢向量（重跑只重 B）
            out_file = vq.append_embedded(DATA_DIR, [{
                "id": entity_id, "vector": vec, "kind": kind, "name": name}])
            _job_update(job["id"], state="done", finished_at=datetime.now(),
                        attempts=attempts, output_ref=str(out_file),
                        progress={"stage": "embed_produce", "dim": EMBED_DIM,
                                  "ms": ms, "attempts": attempts})
            _log_line(key, {"event": "embed_item_done", "batch_id": batch_id,
                            "id": entity_id, "ms": ms, "attempts": attempts})
        else:
            failed += 1
            _job_update(job["id"], state="failed", finished_at=datetime.now(),
                        attempts=MAX_ATTEMPTS, fail_code="embed_error",
                        fail_msg=(err or "")[:300],
                        progress={"stage": "embed_produce", "error": (err or "")[:200]})
            _log_line(key, {"event": "embed_item_failed", "batch_id": batch_id,
                            "id": entity_id, "error": (err or "")[:200]})

    duration_ms = int((time.monotonic() - t0) * 1000)
    avg_ms = int(sum(times) / len(times)) if times else 0
    _log_line(key, {"event": "embed_produce_done", "batch_id": batch_id,
                    "picked": len(rows), "done": done, "failed": failed,
                    "duration_ms": duration_ms, "avg_ms": avg_ms})
    return {"ok": True, "key": key, "stage": "embed", "batch_id": batch_id,
            "picked": len(rows), "done": done, "failed": failed,
            "duration_ms": duration_ms, "avg_ms": avg_ms,
            "queue_file": str(out_file) if out_file else None}


def _run_embed_write(cfg: dict[str, Any], limit: int | None) -> dict[str, Any]:
    """阶段 B · 写库（IO）：读 embedded-*.jsonl + failed-*.jsonl → Qdrant upsert。

    point id = uuid5("mem.entity", id)，重复 upsert 覆盖同一点（幂等）；
    成功把行移入 written-<date>.jsonl，失败移入 failed-<date>.jsonl（带 error，下一轮再取）。
    不读 mem.entity、不调 embedding——A 停掉时 B 仍能把队列里剩余的写完。
    """
    key = KEY_EMBED
    batch_id = "batch-" + datetime.now().strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]
    n = max(1, min(int(limit or cfg["batch_size"]), RUN_LIMIT_CAP))
    written_ids = vq.read_written_ids(DATA_DIR)  # 幂等：已写过的跳过（崩溃在移行之间的兜底）
    pending = [rec for rec in vq.read_embedded(DATA_DIR)
               if str(rec.get("id")) not in written_ids]
    retries = [rec for rec in vq.read_failed(DATA_DIR)
               if str(rec.get("id")) not in written_ids]
    todo = (pending + retries)[:n]
    _log_line(key, {"event": "embed_write_start", "batch_id": batch_id,
                    "pending": len(pending), "retries": len(retries), "limit": n})
    if not todo:
        return {"ok": True, "key": key, "stage": "write", "batch_id": batch_id,
                "picked": 0, "done": 0, "failed": 0, "note": "队列里没有待写库条目"}

    t0 = time.monotonic()
    done_ids: list[str] = []
    fail_ids: list[str] = []
    errors: dict[str, str] = {}
    batch: list[dict[str, Any]] = []
    for rec in todo:
        entity_id = str(rec.get("id"))
        vec = rec.get("vector")
        if not vec or len(vec) != EMBED_DIM:
            errors[entity_id] = f"队列行向量缺失/维度异常: {len(vec) if isinstance(vec, list) else type(vec).__name__}"
            fail_ids.append(entity_id)
            continue
        batch.append({
            "id": _point_id(entity_id),
            "vector": vec,
            "payload": {"id": entity_id, "kind": str(rec.get("kind") or ""),
                        "name": str(rec.get("name") or "")},
        })

    # 批量 upsert（同 point 幂等覆盖）；逐条记成败，失败带真实错误
    if batch:
        try:
            _qdrant_upsert_points(batch)
            done_ids = [str((pt.get("payload") or {}).get("id")) for pt in batch]
        except Exception as exc:  # noqa: BLE001 —— 整批失败：逐条降级重试定位坏点
            _log_line(key, {"event": "embed_write_batch_failed", "batch_id": batch_id,
                            "error": f"{type(exc).__name__}: {exc}"[:300]})
            for pt in batch:
                try:
                    _qdrant_upsert_points([pt])
                    done_ids.append(str((pt.get("payload") or {}).get("id")))
                except Exception as perr:  # noqa: BLE001
                    eid = str((pt.get("payload") or {}).get("id"))
                    errors[eid] = f"{type(perr).__name__}: {perr}"[:300]
                    fail_ids.append(eid)

    for rec in todo:
        entity_id = str(rec.get("id"))
        if entity_id in done_ids:
            continue
        if entity_id not in errors:
            errors[entity_id] = "unknown"

    # 移行：成功 → written；失败 → failed（带 error，可被下一轮 B 再取）
    if done_ids:
        vq.drop_ids(DATA_DIR, vq.embedded_paths(DATA_DIR) + vq.failed_paths(DATA_DIR),
                    done_ids)
        vq.append_written(DATA_DIR, [rec for rec in todo if str(rec.get("id")) in done_ids])
    if fail_ids:
        vq.drop_ids(DATA_DIR, vq.embedded_paths(DATA_DIR) + vq.failed_paths(DATA_DIR),
                    fail_ids)
        vq.append_failed(DATA_DIR, [{
            "id": str(rec.get("id")), "vector": rec.get("vector"),
            "kind": str(rec.get("kind") or ""), "name": str(rec.get("name") or ""),
            "error": errors.get(str(rec.get("id")), "unknown")} for rec in todo
            if str(rec.get("id")) in fail_ids])

    duration_ms = int((time.monotonic() - t0) * 1000)
    _log_line(key, {"event": "embed_write_done", "batch_id": batch_id,
                    "picked": len(todo), "done": len(done_ids), "failed": len(fail_ids),
                    "duration_ms": duration_ms})
    return {"ok": True, "key": key, "stage": "write", "batch_id": batch_id,
            "picked": len(todo), "done": len(done_ids), "failed": len(fail_ids),
            "duration_ms": duration_ms,
            "written_file": str(vq.queue_dir(DATA_DIR) / f"written-{datetime.now().strftime('%Y%m%d')}.jsonl")
            if done_ids else None,
            "failed_file": str(vq.queue_dir(DATA_DIR) / f"failed-{datetime.now().strftime('%Y%m%d')}.jsonl")
            if fail_ids else None}


def run_batch(key: str, limit: int | None = None, stage: str = "run") -> dict[str, Any]:
    """单批触发核心。enabled=false → 不取任务，返回未启用。

    embed 两段（t-20261208-227903）：stage="embed" 只识别落队列；stage="write" 只写库；
    stage="run"（默认）= 识别。写库单独触发：run(key, limit, stage="write")。
    """
    cfg = _config(key)
    if not cfg["enabled"]:
        return {"ok": False, "enabled": False,
                "error": "pipeline 未启用（enabled=false）——先打开开关再跑"}
    if key == KEY_SUMMARIZE:
        if stage not in ("run", "summarize"):
            raise ValueError(f"未知 stage：{stage}（summarize 只支持 run/summarize）")
        return _run_summarize(cfg, limit)
    if stage not in ("run",) + EMBED_STAGES:
        raise ValueError(f"未知 stage：{stage}（embed 支持 run/embed/write）")
    if stage == "write":
        return _run_embed_write(cfg, limit)
    return _run_embed_produce(cfg, limit)


# ── 常驻执行器（仿 app/collab.py:1360 start_timeout_sweep_loop） ──────────────

PIPELINE_LOOP_INTERVAL_SEC = max(10, int(os.getenv("PIPELINE_LOOP_INTERVAL_SEC") or "60"))
_loop_thread: threading.Thread | None = None


def start_pipeline_loop() -> threading.Thread | None:
    """摘要/向量流水线常驻执行器：daemon 线程，60s 一轮。

    每条流水线 enabled=false 时不取任务；embed 两段式（t-20261208-227903）：
    每轮先识别落队列再写库（run_batch stage="embed"/"write" 可单独触发）；
    本地/远端单槽（concurrency 强制 1，put_config 已收口）。
    开关：PIPELINE_LOOP=0 整体关闭（默认开）；单轮异常只记日志，不下线线程。
    """
    global _loop_thread
    if os.getenv("PIPELINE_LOOP", "1").strip() == "0":
        log.info("pipeline loop disabled by PIPELINE_LOOP=0")
        return None
    if _loop_thread is not None and _loop_thread.is_alive():
        return _loop_thread

    def loop() -> None:
        time.sleep(5)
        while True:
            for key in PIPELINE_KEYS:
                try:
                    cfg = _config(key)
                    if not cfg["enabled"]:
                        continue  # 关着的流水线不取任务
                    if key == KEY_EMBED:
                        # 两段式（t-20261208-227903）：先识别落队列，再写库；各段独立可跑
                        res_p = run_batch(key, None, stage="embed")
                        res_w = run_batch(key, None, stage="write")
                        log.info("pipeline round %s produce picked=%s done=%s failed=%s | "
                                 "write picked=%s done=%s failed=%s",
                                 key, res_p.get("picked"), res_p.get("done"), res_p.get("failed"),
                                 res_w.get("picked"), res_w.get("done"), res_w.get("failed"))
                        continue
                    res = run_batch(key, None)
                    log.info("pipeline round %s picked=%s done=%s failed=%s",
                             key, res.get("picked"), res.get("done"), res.get("failed"))
                except Exception:  # noqa: BLE001 —— 单轮失败不许拖垮线程
                    log.exception("pipeline round failed key=%s", key)
            time.sleep(PIPELINE_LOOP_INTERVAL_SEC)

    _loop_thread = threading.Thread(target=loop, name="pipeline-loop", daemon=True)
    _loop_thread.start()
    log.info("pipeline loop started (interval %ss)", PIPELINE_LOOP_INTERVAL_SEC)
    return _loop_thread


# ── 路由（/console/api/pipeline*，ConsoleAuthMiddleware 统一鉴权） ─────────────

def register_pipeline(mcp) -> None:  # noqa: ANN001
    async def list_view(_: Any) -> JSONResponse:
        return JSONResponse(config_list())

    async def get_view(request: Any) -> JSONResponse:
        key = str(request.path_params.get("key") or "")
        try:
            return JSONResponse(_config(key))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=404)

    async def put_view(request: Any) -> JSONResponse:
        key = str(request.path_params.get("key") or "")
        try:
            body = await request.json()
        except Exception:
            body = {}
        try:
            return JSONResponse(put_config(key, body or {}))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def stats_view(request: Any) -> JSONResponse:
        key = str(request.path_params.get("key") or "")
        try:
            return JSONResponse(stats(key))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=404)

    async def logs_view(request: Any) -> JSONResponse:
        key = str(request.path_params.get("key") or "")
        try:
            tail = int(request.query_params.get("tail") or 200)
        except (TypeError, ValueError):
            tail = 200
        try:
            return JSONResponse(logs(key, tail))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=404)

    async def run_view(request: Any) -> JSONResponse:
        key = str(request.path_params.get("key") or "")
        try:
            body = await request.json()
        except Exception:
            body = {}
        try:
            limit = body.get("limit")
            limit = int(limit) if limit is not None else None
        except (TypeError, ValueError):
            limit = None
        stage = str(body.get("stage") or "run").strip() or "run"
        try:
            return JSONResponse(run_batch(key, limit, stage))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def pause_view(request: Any) -> JSONResponse:
        key = str(request.path_params.get("key") or "")
        try:
            return JSONResponse(pause(key))
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=404)

    mcp.custom_route("/console/api/pipeline", methods=["GET"])(list_view)
    mcp.custom_route("/console/api/pipeline/{key}", methods=["GET"])(get_view)
    mcp.custom_route("/console/api/pipeline/{key}", methods=["PUT"])(put_view)
    mcp.custom_route("/console/api/pipeline/{key}/stats", methods=["GET"])(stats_view)
    mcp.custom_route("/console/api/pipeline/{key}/logs", methods=["GET"])(logs_view)
    mcp.custom_route("/console/api/pipeline/{key}/run", methods=["POST"])(run_view)
    mcp.custom_route("/console/api/pipeline/{key}/pause", methods=["POST"])(pause_view)
