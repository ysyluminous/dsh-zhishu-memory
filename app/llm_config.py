"""LLM 端点统一收口：三个调用点只许从这里取配置。

背景（2026-12-01）：`growth_llm.py:21-23`、`curator.py:64,151-152`、
`tools/process_queue.py:26-28` 三处各自 `os.getenv` 读同一组环境变量，
改一处漏两处，且都没有 `max_tokens` 与截断兜底——实测 1.5B 模型把 705/1200
token 花在 reasoning 上，输出被截断成非法 JSON。

解析顺序（先具体后通用，都不命中就返回 None，调用方必须能退回规则档）：
    1. 显式传参（脚本 --base/--model）
    2. 环境变量 LLM_BASE_URL / LLM_MODEL / LLM_API_KEY
    3. 面板默认端点（mem.llm_vendor / mem.llm_model 里 is_default 的那条，A1）
    4. `data/models/registry.json` 里 role=default 的那条（旧「模型服务台」路径，保留兼容）
    5. 调用方自行退回本地 Strata（`local_strata_endpoint()`）

硬约束（都是踩过的坑，写死在代码里不给出错的余地）：
    - `max_tokens` 默认 3000。小模型 reasoning 会吃掉大半预算，给 1200 必截断。
    - 非法 JSON 自动降半重试一次（1200 → 600），仍失败就抛，由调用方走规则档。
    - 密钥只允许留「引用名」，真值在 `C:\\Users\\<user>\\.workbuddy\\secrets\\`，
      registry.json 里绝不出现明文 key。
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REGISTRY_PATH = REPO / "data" / "models" / "registry.json"

DEFAULT_MAX_TOKENS = 3000
RETRY_MIN_MAX_TOKENS = 600
DEFAULT_TIMEOUT = 120.0


@dataclass
class Endpoint:
    base: str
    model: str = ""
    key: str = ""
    max_tokens: int = DEFAULT_MAX_TOKENS
    timeout: float = DEFAULT_TIMEOUT
    source: str = ""  # 配置来源，排障用：env / registry / explicit
    extra: dict = field(default_factory=dict)

    @property
    def configured(self) -> bool:
        return bool(self.base and self.model)

    def chat_url(self) -> str:
        return f"{self.base.rstrip('/')}/chat/completions"

    def masked(self) -> str:
        """给日志/面板用，绝不回显 key 本体。"""
        return f"{self.base} model={self.model or '-'} key={'set' if self.key else 'none'}"


def _read_registry() -> dict:
    try:
        return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _pick_from_registry(role: str = "default") -> dict:
    data = _read_registry()
    rows = data.get("models") or []
    if not isinstance(rows, list):
        return {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        if row.get("role") == role and row.get("enabled", True):
            return row
    return {}


def _resolve_key(value: str) -> str:
    """允许写明文（临时用）或写 `secret://name` 引用加密库。

    加密库取值的动作交给调用方/外部脚本，这里只做透传，
    避免本模块依赖 subprocess 与主密钥文件的位置。
    """
    if not value:
        return ""
    if value.startswith("env:"):
        return os.getenv(value[4:], "")
    if value.startswith("secret://"):
        return value  # 由 llm_http.fetch_secret() 解开
    return value


def get_endpoint(base: str = "", model: str = "", key: str = "",
                 role: str = "default") -> Endpoint | None:
    """取一个可用端点；一条路都不通就返回 None（不是抛异常）。"""
    # 1. 显式传参
    if base and model:
        return Endpoint(base=base, model=model, key=_resolve_key(key), source="explicit")

    # 2. 环境变量
    e_base = (os.getenv("LLM_BASE_URL") or "").rstrip("/")
    e_model = os.getenv("LLM_MODEL") or ""
    if e_base and e_model:
        return Endpoint(
            base=e_base,
            model=e_model,
            key=_resolve_key(os.getenv("LLM_API_KEY") or ""),
            max_tokens=int(os.getenv("LLM_MAX_TOKENS") or DEFAULT_MAX_TOKENS),
            timeout=float(os.getenv("LLM_TIMEOUT") or DEFAULT_TIMEOUT),
            source="env",
        )

    # 3. 面板默认端点（mem.llm_vendor / mem.llm_model，A1）
    try:
        from . import llm_panel_source
        ep = llm_panel_source.panel_endpoint()
        if ep is not None and ep.configured:
            return ep
    except Exception:
        pass  # 面板源不可用不阻塞旧路径

    # 4. 注册表（旧路径，兼容保留）
    row = _pick_from_registry(role)
    if row.get("baseUrl") and row.get("model"):
        return Endpoint(
            base=str(row["baseUrl"]).rstrip("/"),
            model=str(row["model"]),
            key=_resolve_key(str(row.get("apiKeyRef") or row.get("apiKey") or "")),
            max_tokens=int(row.get("maxTokens") or DEFAULT_MAX_TOKENS),
            timeout=float(row.get("timeout") or DEFAULT_TIMEOUT),
            source="registry",
            extra={"id": row.get("id", ""), "role": row.get("role", role)},
        )

    return None


def local_strata_endpoint() -> Endpoint | None:
    """本地 Strata 兜底：从 `~/.pi/agent/models.json` 反查，不在代码里写死 key。

    这是「不配远端也能跑」的物理基础——pi 已经把 key 存在这里，
    本函数只是复用，不复制、不落库、不进 git。
    """
    pi_models = Path(os.path.expanduser("~")) / ".pi" / "agent" / "models.json"
    try:
        data = json.loads(pi_models.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    providers = data.get("providers") or {}
    for name, prov in providers.items():
        if not isinstance(prov, dict):
            continue
        models = prov.get("models") or []
        if not models:
            continue
        first = models[0] if isinstance(models[0], dict) else {}
        base = str(prov.get("baseUrl") or "").rstrip("/")
        mid = str(first.get("id") or "")
        if base and mid:
            return Endpoint(
                base=base,
                model=mid,
                key=str(prov.get("apiKey") or ""),
                max_tokens=min(int(first.get("maxTokens") or DEFAULT_MAX_TOKENS), 8192),
                source=f"pi:{name}",
            )
    return None


# ---------------------------------------------------------------- 调用与兜底
_JSON_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.M)


def strip_json_fence(text: str) -> str:
    return _JSON_FENCE.sub("", (text or "").strip()).strip()


def parse_json_loose(text: str) -> dict:
    """从小模型输出里尽量抠出 JSON 对象。

    小模型常见破坏形态（都实测遇到过）：外面套 ```json 围栏、前后带解释、
    尾逗号、被截断。前三种能救，截断救不了——截断必须靠 max_tokens 与重试解决。
    """
    body = strip_json_fence(text)
    try:
        obj = json.loads(body)
        return obj if isinstance(obj, dict) else {}
    except ValueError:
        pass
    start = body.find("{")
    end = body.rfind("}")
    if start >= 0 and end > start:
        chunk = body[start:end + 1]
        chunk = re.sub(r",\s*([}\]])", r"\1", chunk)  # 尾逗号
        try:
            obj = json.loads(chunk)
            return obj if isinstance(obj, dict) else {}
        except ValueError:
            return {}
    return {}


def call_json(endpoint: Endpoint, system: str, user: str,
              max_tokens: int | None = None) -> tuple[dict, dict]:
    """调一次并解析 JSON；非法就降半 max_tokens 重试一次。

    返回 (payload, meta)。meta 里带 used_max_tokens / attempt / elapsed，
    调用方据此判断这次结果可不可信（截断过就降 confidence）。
    """
    import time
    import urllib.error
    import urllib.request

    first = max(200, int(max_tokens or endpoint.max_tokens or DEFAULT_MAX_TOKENS))
    attempts = [first, max(RETRY_MIN_MAX_TOKENS, first // 2)]
    last_err = ""
    # 个别供应商（实测星辰 MaaS）要求 messages 里出现 'json' 字样才允许
    # response_format=json_object，否则 400。首次 400 就补一句提示重发同一档。
    hint_added = False
    for i, mt in enumerate(attempts, 1):
        this_user = user
        if hint_added:
            this_user = user + "\n\n重要：只输出一个 JSON 对象。"
        body = {
            "model": endpoint.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": this_user},
            ],
            "temperature": 0.2,
            "max_tokens": mt,
            "response_format": {"type": "json_object"},
        }
        # 供应商级附加体（如 Strata 的 chat_template_kwargs.enable_thinking=false）
        extra_body = (endpoint.extra or {}).get("body")
        if isinstance(extra_body, dict) and extra_body:
            body.update(extra_body)
        headers = {"Content-Type": "application/json"}
        if endpoint.key:
            headers["Authorization"] = f"Bearer {endpoint.key}"
        req = urllib.request.Request(
            endpoint.chat_url(), data=json.dumps(body).encode(),
            headers=headers, method="POST",
        )
        t0 = time.time()

        def _send():
            with urllib.request.urlopen(req, timeout=endpoint.timeout) as r:
                payload = json.loads(r.read().decode())
            msg = ((payload.get("choices") or [{}])[0].get("message") or {})
            finish = ((payload.get("choices") or [{}])[0] or {}).get("finish_reason")
            return msg.get("content") or "", finish

        try:
            text, finish = _send()
        except (urllib.error.URLError, ValueError, OSError) as e:
            last_err = f"{type(e).__name__}: {str(e)[:120]}"
            detail = ""
            if hasattr(e, "read"):
                try:
                    detail = e.read().decode("utf-8", "replace")[:300]
                except Exception:  # noqa: BLE001 - 读不到响应体不影响主流程
                    pass
            if "must contain the word 'json'" in detail and not hint_added:
                hint_added = True           # 同一档补一句提示重发
                body["messages"][1]["content"] = this_user + "\n\n重要：只输出一个 JSON 对象。"
                req = urllib.request.Request(
                    endpoint.chat_url(), data=json.dumps(body).encode(),
                    headers=headers, method="POST",
                )
                try:
                    text, finish = _send()
                except (urllib.error.URLError, ValueError, OSError) as e2:
                    last_err = f"{type(e2).__name__}: {str(e2)[:120]}"
                    continue
            else:
                continue
        elapsed = time.time() - t0
        obj = parse_json_loose(text)
        if obj:
            return obj, {"attempt": i, "used_max_tokens": mt, "elapsed": round(elapsed, 1),
                         "truncated": False}
        last_err = "非法 JSON（疑似被 max_tokens 截断）"
        # 截断是幂等的坏结果，把 finish_reason 也带出去便于排障
        if finish:
            last_err += f"，finish_reason={finish}"
    raise RuntimeError(f"模型调用失败：{last_err}")


def status() -> dict:
    """给面板「模型服务台」与排障用：三档各自可用性，一眼看清。"""
    env_ep = get_endpoint()
    local = local_strata_endpoint()
    reg = _pick_from_registry("default")
    try:
        from . import llm_panel_source
        panel_row = llm_panel_source.find_default_model()
    except Exception:
        panel_row = None
    return {
        "env": env_ep.masked() if env_ep else None,
        "panel": (f"{panel_row.get('vendor_key')}/{panel_row.get('model_id')}"
                  if panel_row else None),
        "registry": reg.get("id") if reg else None,
        "local": local.masked() if local else None,
        "env_keys": [k for k in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY") if os.getenv(k)],
        "registry_path": str(REGISTRY_PATH),
        "registry_exists": REGISTRY_PATH.exists(),
        "apikey_key": apikey_key_status(),
    }


def apikey_key_status() -> dict:
    """加密主密钥状态（排障用；不含任何密钥本体）。"""
    try:
        from . import apikey_crypto
        return apikey_crypto.key_status()
    except Exception as exc:  # noqa: BLE001
        return {"source": "error", "error": type(exc).__name__}
