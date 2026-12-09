from __future__ import annotations

import atexit
import contextlib
import hashlib
import json
import math
import os
import pathlib
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

import psycopg

from . import history as _history
from . import quality as _quality
from . import core as _core
from . import supersede as _supersede
# 2026-11-18：Observation 写入模型 + 项目开工必读清单（用户点名，参照 hindsight Observation）
from . import observation as _observation
from . import projects as _projects
from . import rules as _rules
# 事项实体（2026-11-18）：事后聚类，挂在 remember 之后自己跑
from . import issues as _issues
# 统一可见性出口：谁被 supersede 只在这里算一次，查文档的地方统一带 hidden_param()
from . import visibility as _visibility
# 版本管理 B 档（2026-11-29 用户定）：命中项标「是否当前版 / 后面还有更新的」
from . import doc_version as _doc_version
from .config import DATA_DIR, DEFAULT_USER, MEM_DSN, REQUIRE_KEY, ZHISHU_DSN
from . import jsonl as _jsonl
from . import query_clean as _query_clean


# ---- 连接池（2026-12-09 P0-C L6） ------------------------------------------
# 病根（审计 L6）：原来 _conn 每次 psycopg.connect，gate 一次建 4 条连接；
# 并发上来 pg_stat_activity 连接数=请求数。新方案：进程内 ConnectionPool 复用，
# max_size=8、timeout=3s，启动时建池、进程退出关闭；`with _conn(dsn) as c`
# 用法不变（借出 → 用 → 归还）。psycopg_pool 缺失或建池失败时回退直连——
# 池化不许把可用性改坏，回退就是旧行为。
_POOL_MAX_SIZE = 8
_POOL_TIMEOUT_S = 3.0
_POOLS: dict[str, Any] = {}
_POOLS_LOCK = threading.Lock()


def _build_pool(dsn: str):
    """建池；psycopg_pool 缺失/建池失败返回 None（调用方回退直连）。"""
    try:
        from psycopg_pool import ConnectionPool
    except ImportError:
        return None
    try:
        return ConnectionPool(dsn, min_size=1, max_size=_POOL_MAX_SIZE,
                              timeout=_POOL_TIMEOUT_S)
    except Exception:
        return None


def _get_pool(dsn: str):
    with _POOLS_LOCK:
        pool = _POOLS.get(dsn)
        if pool is None:
            pool = _build_pool(dsn)
            if pool is not None:
                _POOLS[dsn] = pool
        return pool


def init_conn_pool(dsn: str | None = None) -> int:
    """启动时建池（run.py 调；幂等）。返回新建池数；psycopg_pool 缺失返回 0。"""
    before = set(_POOLS)
    for d in ([dsn] if dsn else [MEM_DSN, ZHISHU_DSN]):
        if d:
            _get_pool(d)
    return len(set(_POOLS) - before)


def close_conn_pool() -> None:
    """进程退出关闭所有池（atexit 注册；幂等）。"""
    with _POOLS_LOCK:
        pools = _POOLS
        _POOLS.clear()
    for p in pools.values():
        try:
            p.close()
        except Exception:
            pass


atexit.register(close_conn_pool)


@contextlib.contextmanager
def _conn(dsn: str):
    # 连接池（2026-12-09 P0-C L6）：池化复用（max_size=8、timeout=3s），
    # with 用法不变：借出 → 用 → 归还。psycopg_pool 缺失/建池失败回退直连。
    pool = _get_pool(dsn)
    if pool is not None:
        with pool.connection() as c:
            yield c
    else:
        with psycopg.connect(dsn, connect_timeout=3) as c:
            yield c


# ---- 鉴权可审计性（2026-11-26 审计副总要求）--------------------------------
# 两个缺口：①/whoami 看不出是哪把 key ②没有任何「谁带 key / 谁不带 key」的数据源。
# 这里落一条最小事件日志（只记 key 的 name 与 id 前缀，永不记值）+ 当天内存计数。
_AUTH_LOG = pathlib.Path(__file__).resolve().parents[1] / "logs" / "auth-events.jsonl"
_AUTH_COUNTS: dict[str, int] = {}
_AUTH_EVIDENCE_COUNTS: dict[str, int] = {}
_AUTH_DAY = ""

# 鉴权证据只许这三个值（2026-11-26 定）：自由串一进来，统计就得靠人肉对。
#   key     = 带了有效 key，认得出是哪一个调用方
#   off     = 服务端开关关着（MEM_REQUIRE_KEY=0），请求按默认用户放行
#   unknown = 认不出（没带 key 但开关开着被拒 / 带错了 key）
AUTH_EVIDENCE = ("key", "off", "unknown")


def _auth_today() -> str:
    return time.strftime("%Y-%m-%d")


def _auth_bump(kind: str, key_id: str = "", key_name: str = "", evidence: str = "unknown",
               client: str = "") -> None:
    global _AUTH_DAY
    # 写入端直接 FAIL：非枚举值不是「记个 warning 继续」能糊过去的事，
    # 一旦落进 jsonl，以后所有按证据口径的统计都会悄悄错。
    if evidence not in AUTH_EVIDENCE:
        raise ValueError(
            f"[auth] auth_evidence 必须是 {AUTH_EVIDENCE} 之一，收到 {evidence!r}"
        )
    day = _auth_today()
    if day != _AUTH_DAY:
        _AUTH_DAY = day
        _AUTH_COUNTS.clear()
        _AUTH_EVIDENCE_COUNTS.clear()
    _AUTH_COUNTS[kind] = _AUTH_COUNTS.get(kind, 0) + 1
    _AUTH_EVIDENCE_COUNTS[evidence] = _AUTH_EVIDENCE_COUNTS.get(evidence, 0) + 1
    try:
        _AUTH_LOG.parent.mkdir(parents=True, exist_ok=True)
        with _AUTH_LOG.open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "kind": kind,
                     "auth_evidence": evidence,
                     # client = 调用方自报的 x-client（2026-11-26 要的「来源」栏）；
                     # 没带就是空串，读的人不许拿空串反推「是某个人」。
                     "client": client,
                     "key_id": key_id, "key_name": key_name},
                    ensure_ascii=False,
                )
                + "\n"
            )
    except OSError:
        pass  # 日志写不动绝不能影响业务请求


def _auth_counts_from_log(day: str) -> tuple[dict[str, int], dict[str, int], int] | None:
    """从 auth-events.jsonl 聚合当天计数与证据口径（append-only，进程重启不丢）。

    2026-11-26 复盘手查出的设计缺陷：内存计数是「本进程启动以来」，41012 一天重启多次
    （09:02:17 / 09:03:44 / 09:20:16），拿它当「当天 no_key 数」必然低估，会得出
    「今天没人绕过 key」的假结论。文件是真源，内存只作兜底。
    """
    try:
        if not _AUTH_LOG.exists():
            return None
        counts: dict[str, int] = {}
        evidence: dict[str, int] = {}
        rows = 0
        with _AUTH_LOG.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if f'"{day}T' not in line:   # ts 是唯一含「YYYY-MM-DDT」的字段，先快筛
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue                  # 半行（正在追加）跳过，不抛
                rows += 1
                kind = rec.get("kind")
                if kind:
                    counts[kind] = counts.get(kind, 0) + 1
                # 老行没有 auth_evidence（改动上线前的），归 legacy，别把数悄悄加起来
                ev = rec.get("auth_evidence") or "legacy"
                evidence[ev] = evidence.get(ev, 0) + 1
        return counts, evidence, rows
    except OSError:
        return None


def auth_counts() -> dict[str, Any]:
    """当天三类计数，供 /health 回显（>0 的 no_key 就是有人绕过 key）。

    source=log 时数字来自 auth-events.jsonl（跨重启可复算、可回溯）；
    source=memory 表示文件读不到、退回本进程内存计数——那种数字只是下限，
    报告里必须标明，不能当当天总量。
    """
    day = _auth_today()
    agg = _auth_counts_from_log(day)
    if agg is None:
        return {"day": day, "counts": dict(_AUTH_COUNTS),
                "evidence": dict(_AUTH_EVIDENCE_COUNTS), "source": "memory", "rows": 0}
    counts, evidence, rows = agg
    return {"day": day, "counts": counts, "evidence": evidence,
            "source": "log", "rows": rows}


def resolve_user(api_key: str | None, client: str = "") -> dict[str, str] | None:
    """Return {id,name,key_id,key_name} for a key, or the default local user when keys are off.

    client = 调用方自报的 x-client（可空）。只进审计，不参与鉴权判定。
    """
    key = (api_key or "").strip()
    if key:
        digest = hashlib.sha256(key.encode()).hexdigest()
        with _conn(MEM_DSN) as c:
            with c.cursor() as cur:
                cur.execute(
                    """select u.id, u.name, k.name from mem.api_key k
                       join mem.app_user u on u.id = k.user_id
                       where k.key_hash = %s""",
                    (digest,),
                )
                row = cur.fetchone()
                if not row:
                    _auth_bump("bad_key", digest[:8], evidence="unknown", client=client)
                    return None
                cur.execute("update mem.api_key set last_used_at = now() where key_hash = %s", (digest,))
            c.commit()
        _auth_bump("with_key", digest[:8], row[2] or "", evidence="key", client=client)
        return {"id": row[0], "name": row[1] or row[0], "key_id": digest[:8], "key_name": row[2] or ""}
    if REQUIRE_KEY:
        _auth_bump("no_key", evidence="unknown", client=client)
        return None
    _auth_bump("no_key", evidence="off", client=client)
    return {"id": DEFAULT_USER, "name": DEFAULT_USER, "key_id": "", "key_name": ""}


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _snippet(text: str, size: int = 320) -> str:
    clean = re.sub(r"<[^>]+>", " ", text or "")
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean[:size]


# 元笔记降权（2026-11-19 WorkBuddy 首次接入复盘）：
# 查「伤寒论三家合参笔记.pdf」时，命中最多的是「关于 omnihist/记忆库本身」的技术笔记，
# 正文里恰好引用了这个词；真正的业务会话反被压下去。
# 只对 mem.doc 标题做降权，不动 mem.conv；MEM_META_PENALTY=1 可一键关掉。
_META_TITLE_RE = re.compile(
    r"(omnihist|记忆库|记忆服务|检索底座|检索层|mcp|workbuddy|会话采集|上下文编排|工作台)",
    re.I,
)
_META_PENALTY = 0.55
try:
    _META_PENALTY = max(0.05, min(1.0, float(os.getenv("MEM_META_PENALTY", "0.55") or 0.55)))
except (TypeError, ValueError):
    pass


def _is_meta_note(title: str, path: str = "") -> bool:
    return bool(_META_TITLE_RE.search(f"{title or ''} {path or ''}"))


def _match_info(terms: list[str], title: str, body: str, snippet: str) -> dict[str, Any]:
    """回答「为什么这条被召回」：命中了哪些词、落在标题还是正文。"""
    low_t = (title or "").lower()
    low_b = (body or "").lower()
    low_s = (snippet or "").lower()
    title_hits = [t for t in terms if t and t.lower() in low_t]
    body_hits = [t for t in terms if t and (t.lower() in low_b or t.lower() in low_s)]
    return {
        "matched_terms": list(dict.fromkeys(title_hits + body_hits))[:12],
        "title_hits": list(dict.fromkeys(title_hits))[:8],
        "body_hits": list(dict.fromkeys(body_hits))[:8],
    }


def _snippet_around(text: str, keyword: str, width: int = 160) -> str:
    """关键词附近的片段，而不是从头截 320 字（会话消息常把关键词埋在中间）。"""
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return ""
    low = clean.lower()
    key = (keyword or "").split()[0].lower() if (keyword or "").split() else ""
    pos = low.find(key) if key else -1
    if pos < 0:
        return clean[:width * 2]
    start = max(0, pos - width)
    end = min(len(clean), pos + len(key) + width)
    return ("…" if start else "") + clean[start:end] + ("…" if end < len(clean) else "")


def _anchor(kind: str, ident: str, seq: int | None = None, at: str | None = None) -> str:
    """可回溯锚点：doc 用路径；会话用 session + seq + 时间。"""
    base = f"{kind}:{ident}"
    if seq is not None:
        base += f"#seq={seq}"
    if at:
        base += f"@{at}"
    return base


# 来源权重（2026-11-16 内容副总/幕后大佬定，只上这一条）：
# mem.doc 得分 ×1.2 —— 不改数据、不删内容、不引入时间假设，只在两张表的分数合并处生效。
# 明确不上：兜底制、过滤 doubao:*、时间衰减（各有副作用，仅留条目备查）。
_DOC_SCORE_WEIGHT = 1.2
_TERM_SPLIT = re.compile(r"[\s,，。;；、/|]+")
_MAX_TERMS = 8
_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_GRAM_LIMIT = 12
# 虚词 2-gram 先滤掉：它们几乎每篇都有，留着只会把候选池冲淡。
_GRAM_STOP = frozenset(
    """这个 那个 我们 你们 他们 什么 怎么 为什 是不 不是 可以 需要 应该 一个 一下
    现在 然后 因为 所以 但是 如果 或者 以及 这样 那样 就是 还是 已经 没有 多少
    时候 如何 哪些 是否 有没 有什""".split()
)

# 引用惩罚：正文含「整条 query 原文」的文档打 0.3 折。
# 为什么：记录「某条查询查不到」时把 query 原句抄进正文，trigram 相似度天然最高，
# 真答案反被压下去（检索自污染）。引用不等于回答，故降权。只罚 mem.doc，不罚 mem.conv。
_QUOTE_PENALTY = 0.3


def _legacy_terms(q: str) -> list[str]:
    return [t for t in _TERM_SPLIT.split(q.strip()) if t.strip()][:_MAX_TERMS]


def _is_noise_digit_term(t: str) -> bool:
    """1-2 位纯数字 gram：长 query 里「P1 / 23:30 / 11-14」切出来的碎片。

    它们 idf 低、几乎每篇都命中（日期、编号），在 cover 分子分母里都是纯噪声——
    #01 实测：错误文档靠 1/2/3/30/23 五个数字 gram 把 dw 堆到 1.38 就过了门槛。
    """
    return t.isdigit() and len(t) <= 2


def _is_code_query(q: str) -> bool:
    """query 本身是编号/日期查询时，数字必须保留。

    判据：去掉数字与标点后剩下的字符 < 6 个。例如 `41012`、`11-14`、`P1`、`2026-11-14 17:20`。
    审计和复盘天天搜日期编号，一刀切过滤会把精确命中打掉——这条例外写进 runbook。
    """
    rest = re.sub(r"[0-9\s\-_/.:：,，。;；、|()（）\[\]【】]+", "", q or "")
    return len(rest) < 6


def _gram_terms(q: str) -> list[str]:
    """中文按 2-gram 切（2026-11-16 P1）：旧行为把整句当一个 term 做 ilike，必 0 条。"""
    terms: list[str] = []
    seen: set[str] = set()
    for run in _CJK_RUN.findall(q or ""):
        grams = [run] if len(run) == 1 else [run[i : i + 2] for i in range(len(run) - 1)]
        for g in grams:
            if g in _GRAM_STOP or g in seen:
                continue
            seen.add(g)
            terms.append(g)
    for word in _TERM_SPLIT.split(q or ""):
        w = word.strip()
        if not w or _CJK_RUN.fullmatch(w):
            continue
        if w.lower() in seen:
            continue
        seen.add(w.lower())
        terms.append(w)
    # 数字碎片先过滤再截 12，让有效词占满预算（不是先截再滤，否则白截）
    if not _is_code_query(q):
        cleaned = [t for t in terms if not _is_noise_digit_term(t)]
        if cleaned:  # 滤完不能为空，否则回退
            terms = cleaned
    return terms[:_GRAM_LIMIT]


def _terms(q: str) -> list[str]:
    """检索词。MEM_RETRIEVAL=legacy 一键回退到整句/分词旧行为。"""
    if os.environ.get("MEM_RETRIEVAL", "gram").strip().lower() == "legacy":
        return _legacy_terms(q)
    return _gram_terms(q) or _legacy_terms(q)


_DF_CACHE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache", "term_df.json")
_DF_TTL = 600.0  # 词频变化慢；过期后按需重算，不建表、不进库
_DF_LOADED = False
_DF: dict[str, dict[str, float]] = {}


def _df_cache_load() -> None:
    global _DF_LOADED
    if _DF_LOADED:
        return
    _DF_LOADED = True
    try:
        with open(_DF_CACHE_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            _DF.update({str(k): v for k, v in data.items() if isinstance(v, dict)})
    except Exception:
        pass


def _df_cache_save() -> None:
    try:
        os.makedirs(os.path.dirname(_DF_CACHE_PATH), exist_ok=True)
        tmp = _DF_CACHE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_DF, f, ensure_ascii=False)
        os.replace(tmp, _DF_CACHE_PATH)
    except Exception:
        pass  # 缓存写不进去不影响检索，只是下次仍慢


def _safe_df(value: Any) -> float:
    """把文档频率折成一个安全值。

    2026-11-16 事故：英文/编号类查询（如 zz-probe-20261116-2227）的 gram 在 mem.doc 里
    df=0 → 权重全是 1e-6 → 权重和 3e-6 → 拼进 SQL 时被格式化成 0.0000 → PG 抛
    `division by zero`，整条 search 直接返错。所以 0 / NaN / inf / 负数 / 非数字 一律当 1。
    """
    try:
        df = float(value)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(df) or df < 1.0:
        return 1.0
    return df


def _weight_sum(weights: list[float]) -> float:
    """权重和 → SQL 里的除数：非有限/非正的值一律剔除，结果下限 1e-6（绝不能是 0）。"""
    total = 0.0
    for w in weights:
        try:
            v = float(w)
        except (TypeError, ValueError):
            continue
        if math.isfinite(v) and v > 0:
            total += v
    return max(total, 1e-6)


def _idf_weights(
    cur, user_id: str, n_terms: int, params: dict[str, Any]
) -> list[float]:
    """按 mem.doc 文档频率算 IDF 权重（落盘缓存，不建表）。

    为什么需要它：覆盖度门槛若按 gram「个数」算，多出来的虚词 gram 会把覆盖率拉低，
    只命中真词的正确答案反而被门槛挡在外面——漏召回比排错更严重。
    为什么落盘：2 字 gram 用不上 trgm 索引，全表统计一次约 1.5s；词频变化很慢，
    结果写到 app/.cache/term_df.json，冷启动慢一次，之后毫秒级。
    """
    _df_cache_load()
    now = time.time()
    weights: list[float] = [0.0] * n_terms
    missing: list[int] = []
    for i in range(n_terms):
        key = f"{user_id}:{params[f't{i}']}"
        hit = _DF.get(key)
        if hit and now - float(hit.get("ts", 0)) <= _DF_TTL:
            df = _safe_df(hit.get("df", 1))
            weights[i] = _df_weight(df)
        else:
            missing.append(i)
    if missing:
        exprs = ", ".join(
            f"count(*) filter (where (title ilike %(p{i})s or body ilike %(p{i})s))"
            for i in missing
        )
        cur.execute(f"select {exprs} from mem.doc where user_id = %(uid)s", params)
        for i, df in zip(missing, cur.fetchone()):
            df = _safe_df(df)
            weights[i] = _df_weight(df)
            _DF[f"{user_id}:{params[f't{i}']}"] = {"df": df, "ts": now}
        _df_cache_save()
    return weights


def _personal_score_and_match(
    body_expr: str,
    n_terms: int,
    op: str,
    quote_penalty: bool = False,
    weights: list[float] | None = None,
) -> tuple[str, str]:
    """生成 mem.doc / mem.conv 共用的排序表达式与过滤条件。

    过滤：op='cover' 按 IDF 加权覆盖度（>= 总权重的 30%）进候选；op='and' 全词命中；
    op='or' 任一命中（兜底放宽）。
    排序：标题命中（乘性加权） > 词覆盖度 > 命中密度 > 整串相似度，再乘按表降权与引用惩罚。
    """
    w = weights if weights and len(weights) == n_terms else [1.0] * n_terms
    # 除数绝不为 0：全部权重都是 1e-6 时（英文/编号查询常见），旧写法会格式化成 0.0000 → PG 除零。
    wsum = _weight_sum(w)
    in_title = [f"title ilike %(p{i})s" for i in range(n_terms)]
    hit = [f"(title ilike %(p{i})s or {body_expr} ilike %(p{i})s)" for i in range(n_terms)]
    cover = " + ".join(f"(case when {h} then {x:.6f} else 0 end)" for h, x in zip(hit, w))
    if op == "cover":
        match = f"({cover}) >= {0.30 * wsum:.6f}"
    elif op == "and":
        match = " and ".join(hit)
    else:
        match = " or ".join(hit)
    w_title = [
        f"word_similarity(lower(%(t{i})s), lower(title)) * {x:.4f}" for i, x in enumerate(w)
    ]
    w_body = [
        f"word_similarity(lower(%(t{i})s), lower({body_expr})) * {x:.4f}"
        for i, x in enumerate(w)
    ]
    density = [
        f"((length(lower({body_expr}))"
        f" - length(replace(lower({body_expr}), lower(%(t{i})s), '')))::float"
        f" / greatest(length(%(t{i})s), 1) / greatest(length({body_expr}), 1)) * {x:.4f}"
        for i, x in enumerate(w)
    ]
    title_hits = (
        f"({' + '.join(f'(case when title ilike %(p{i})s then 1 else 0 end)' for i in range(n_terms))})"
    )
    base = (
        f"(case when {' and '.join(in_title)} then 0.6 else 0 end)"
        f" + ({' + '.join(w_title)}) / {wsum:.6f}"
        f" + ({' + '.join(w_body)}) / {wsum:.6f} * 0.5"
        f" + ({' + '.join(density)}) / {wsum:.6f} * 100.0"
        " + similarity(lower(title), lower(%(q)s)) * 0.3"
    )
    # 标题命中每词 +50%（乘性）：人工结论标题短、词少，命中一个就该重排上来。
    base = f"({base}) * (1.0 + 0.5 * ({title_hits}))"
    # 按表降权 0.5：插件每轮自动生成的记录（title 形如 session-xxxxxxxx-…）不是人工结论。
    penalty = "case when title ~ '^session-[0-9a-f]{{8}}-' then 0.5 else 1.0 end"
    score = f"({base}) * ({penalty})"
    # 引用惩罚：正文含整条 query 原文的文档打 0.3 折（引用不等于回答）。
    if quote_penalty:
        score = (
            f"({score}) * (case when {body_expr} like %(qpat)s"
            f" then {_QUOTE_PENALTY} else 1.0 end)"
        )
    return score, match


def _personal_rows(
    cur,
    params: dict[str, Any],
    n_terms: int,
    limit: int,
    op: str,
    weights: list[float] | None = None,
    include_pending: bool = False,
    include_history: bool = False,
    kind: str = "",
) -> list[dict[str, Any]]:
    # 版本管理 B 档（2026-11-29 用户定）：默认只出最新——被接替的旧条照旧不出现；
    # 显式 include_history=true 才把旧条放回来（历史要查得到，口径见 app/doc_version.py）。
    sup_filter = "" if include_history else _visibility.hidden_param()
    score_doc, match_doc = _personal_score_and_match(
        "body", n_terms, op, quote_penalty=True, weights=weights
    )
    score_conv, match_conv = _personal_score_and_match(
        "coalesce(snippet, '')", n_terms, op, weights=weights
    )
    params = _visibility.with_hidden({
        **params,
        "incl_pending": bool(include_pending),
        "meta_re": _META_TITLE_RE.pattern,
        "meta_pen": _META_PENALTY,
    })
    # 标题是元笔记（讲记忆库/检索/MCP 本身）→ 排序时降权，但不删除结果。
    score_doc = (
        f"({score_doc}) * (case when title ~* %(meta_re)s then %(meta_pen)s else 1.0 end)"
    )
    # path/id trigram 权重（t-20261202-4beec3②）：path 与 query 的相似度入分——
    # 用 id 串/路径片段搜时相关 doc 靠它浮上来；中文 query 与 ascii path 的 trigram≈0，不扰常规排序。
    score_doc = f"({score_doc}) + similarity(lower(path), lower(%(q)s)) * 1.0"
    # kind 过滤（t-20261202-34da4e）：只在 personal 文档侧生效，空=不过滤（向后兼容）。
    kind_sql = " and kind = %(kind)s" if kind else ""
    terms = [str(params.get(f"t{i}", "")) for i in range(n_terms)]
    rows: list[dict[str, Any]] = []
    cur.execute(
        f"""select path, kind, title, body, updated_at, {score_doc} as score
            from mem.doc
            where user_id = %(uid)s and ({match_doc})
              and (%(incl_pending)s or path not like '%%/pending/%%')
              and path not like '%%/rejected/%%'
              {sup_filter}{kind_sql}
            order by score desc, updated_at desc limit %(lim)s""",
        params,
    )
    for row in cur.fetchall():
        at = row[4].isoformat() if row[4] else None
        info = _match_info(terms, row[2] or "", row[3] or "", _snippet(row[3]))
        rows.append({
            "scope": "personal",
            "type": "doc",
            "source": "mem.doc",
            "kind": row[1],
            "id": row[0],
            "title": row[2] or "",
            "snippet": _snippet(row[3]),
            "date": at,
            "at": at,
            "last_synced_at": at,
            "anchor": _anchor("mem.doc", row[0], at=at),
            "meta": _is_meta_note(row[2] or "", row[0] or ""),
            "match": info,
            "score": round(float(row[5]) * _DOC_SCORE_WEIGHT, 4),
        })
    cur.execute(
        f"""select id, source, title, snippet, updated_at, message_count, {score_conv} as score
            from mem.conv
            where user_id = %(uid)s and ({match_conv})
              {'' if include_history else 'and id <> all(%(sup)s)'}
            order by score desc, updated_at desc limit %(lim)s""",
        params,
    )
    for row in cur.fetchall():
        at = row[4].isoformat() if row[4] else None
        info = _match_info(terms, row[2] or "", row[3] or "", _snippet(row[3]))
        rows.append({
            "scope": "personal",
            "type": "conversation",
            "source": "mem.conv",
            "kind": "conversation",
            "id": row[0],
            "session": row[0],
            "title": row[2] or row[1],
            "snippet": _snippet(row[3] or ""),
            "date": at,
            "at": at,
            "last_synced_at": at,
            "message_count": row[5],
            "anchor": _anchor("mem.conv", row[0], at=at),
            "match": info,
            "score": round(float(row[6]), 4),
        })
    rows.sort(key=lambda x: (x.get("score") or 0.0, x.get("date") or ""), reverse=True)
    return rows[:limit]


# ---------------------------------------------------------------------------
# exact-id / path 精确检索（t-20261202-4beec3 · idea dc3ef6b0）
# 实测反例（2026-11-21 技术副总与审计双口径）：cloud/owner/20261119-b5b48495.md
# 按主题能召回（排第 6），但用 id 串 b5b48495 搜 → 命中里没有它。
# 缺的是「按 id/path 精确检索」通道，而非文档未入检索。做法：
#   ① 预过滤：query 里的 path 片段 / id 串（≥8 位且含数字的 hex，纯字母 hex 词
#      如 decade/deface 不算 id）→ mem.doc.path ILIKE 直查，命中即置顶；
#   ② 索引加权：mem.doc.path 建 gin_trgm_ops 索引 + 排序层加 similarity(path, query)
#      权重——path/id 类 query 即便没走预过滤也能浮上来（中文 query 的 trigram≈0，不扰常规排序）。
# 约束：只加检索通道、不动写入链路；失败吞异常（精确通道是增强，不拖死主检索）。
# ---------------------------------------------------------------------------
_EXACT_PATH_TOKEN_RE = re.compile(r"[\w\-./]*\.(?:md|json|py|sql)|[\w\-]+/[\w\-./]+")
_EXACT_HEX_RE = re.compile(r"\b[0-9a-f]{8,40}\b")


def _exact_tokens(q: str) -> list[str]:
    """从 query 里取 id 串 / path 片段候选（去重、封顶 4 个）。"""
    tokens: list[str] = []
    for m in _EXACT_PATH_TOKEN_RE.finditer(q):
        t = m.group(0)
        if len(t) >= 6:
            tokens.append(t)
    for m in _EXACT_HEX_RE.finditer(q):
        t = m.group(0)
        if any(ch.isdigit() for ch in t):
            tokens.append(t)
    return list(dict.fromkeys(tokens))[:4]


def _exact_id_path_hits(query: str, user_id: str, limit: int = 3,
                        include_pending: bool = False,
                        include_history: bool = False) -> list[dict[str, Any]]:
    """query 里的 id 串/path 片段 → path ILIKE 预过滤，命中置顶（exact_path > exact_id）。"""
    q = (query or "").strip()
    tokens = _exact_tokens(q)
    if not tokens:
        return []
    sup_filter = "" if include_history else _visibility.hidden_param()
    out: list[dict[str, Any]] = []
    try:
        with _conn(MEM_DSN) as c:
            with c.cursor() as cur:
                for t in tokens:
                    pat = "%" + t.replace("_", r"\_").replace("%", r"\%") + "%"
                    mode = "exact_path" if ("/" in t or t.lower().endswith((".md", ".json", ".py", ".sql"))) else "exact_id"
                    cur.execute(
                        f"""select path, kind, title, body, updated_at,
                                   similarity(lower(path), lower(%(tok)s)) as sim
                            from mem.doc
                            where user_id = %(uid)s and path ilike %(pat)s
                              and (%(incl_pending)s or path not like '%%/pending/%%')
                              and path not like '%%/rejected/%%'
                              {sup_filter}
                            order by sim desc, updated_at desc
                            limit %(lim)s""",
                        _visibility.with_hidden({
                            "uid": user_id, "tok": t, "pat": pat,
                            "incl_pending": bool(include_pending), "lim": limit,
                        }),
                    )
                    for row in cur.fetchall():
                        at = row[4].isoformat() if row[4] else None
                        out.append({
                            "scope": "personal", "type": "doc", "source": "mem.doc",
                            "kind": row[1], "id": row[0], "title": row[2] or "",
                            "snippet": _snippet(row[3]), "date": at, "at": at,
                            "last_synced_at": at,
                            "anchor": _anchor("mem.doc", row[0], at=at),
                            "meta": _is_meta_note(row[2] or "", row[0] or ""),
                            "match": {"via": mode, "token": t, "path_sim": round(float(row[5]), 4)},
                            "score": 99999.0, "exact": True, "recall_mode": mode,
                        })
    except Exception:
        return []
    # 多 token 命中同一条时去重（保第一个=最高 sim），再按 exact_path 优先稳定排序
    seen: set[str] = set()
    dedup = []
    for r in sorted(out, key=lambda x: (0 if x["recall_mode"] == "exact_path" else 1,
                                        -(x["match"]["path_sim"])), ):
        if r["id"] not in seen:
            seen.add(r["id"])
            dedup.append(r)
    return dedup[:limit]


def search_personal(query: str, user_id: str, limit: int = 10, include_pending: bool = False,
                    include_history: bool = False, kind: str = "") -> list[dict[str, Any]]:
    """个人检索：gram 模式按 IDF 加权覆盖度召回 + 加权排序；legacy 模式保持原行为。

    user_id 过滤是 SQL 硬条件，检索结果不会跨用户（隔离用例见 tests/test_search_isolation.py）。
    include_history=false（默认）时被接替的旧条不出现，只看得到当前版。
    """
    q = (query or "").strip()
    if not q:
        return []
    limit = max(1, min(limit, 50))
    terms = _digit_variants(_expand_synonyms(_terms(q) or [q]), q)
    params: dict[str, Any] = {
        "uid": user_id,
        "lim": limit,
        "q": q,
        "qpat": _like(q),  # 整条 query 的转义 like 模式，供引用惩罚使用
        "kind": (kind or "").strip(),
    }
    for i, term in enumerate(terms):
        params[f"p{i}"] = _like(term)
        params[f"t{i}"] = term
    gram_mode = os.environ.get("MEM_RETRIEVAL", "gram").strip().lower() != "legacy"
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            weights = _idf_weights(cur, user_id, len(terms), params) if gram_mode else None
            first_op = "cover" if gram_mode else "and"
            out = _personal_rows(cur, params, len(terms), limit, first_op, weights, include_pending,
                                 include_history, kind)
            if gram_mode and len(out) < 3 and len(terms) > 1:
                # 召回不足时补一轮 OR 并合并（漏召回比排错更严重，宁可多给候选再精排）
                extra = _personal_rows(cur, params, len(terms), limit, "or", weights, include_pending,
                                       include_history, kind)
                seen = {r.get("id") for r in out}
                out += [r for r in extra if r.get("id") not in seen]
                out.sort(key=lambda x: (x.get("score") or 0.0, x.get("date") or ""), reverse=True)
                out = out[:limit]
            if not out and len(terms) > 1:
                out = _personal_rows(cur, params, len(terms), limit, "or", weights, include_pending,
                                     include_history, kind)
    return out


def search_public(query: str, limit: int = 10) -> list[dict[str, Any]]:
    q = (query or "").strip()
    if not q:
        return []
    limit = max(1, min(limit, 50))
    pat = _like(q)
    with _conn(ZHISHU_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                """select id, source, title, body, updated_at
                   from cms.search_docs
                   where title ilike %s or body ilike %s
                   order by updated_at desc nulls last
                   limit %s""",
                (pat, pat, limit),
            )
            rows = cur.fetchall()
    return [
        {
            "scope": "public",
            "type": "public_doc",
            "source": row[1],
            "id": row[0],
            "title": row[2] or "",
            "snippet": _snippet(row[3]),
            "date": row[4].isoformat() if row[4] else None,
        }
        for row in rows
    ]


def _search_rule_results(user_id: str, query: str,
                         results: list[dict[str, Any]],
                         include_history: bool = False) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """把已批准规则插到 search 结果最前面（pinned 无条件，其他按 query 命中）。

    include_history=true 时把已软作废的规则也纳进来（显式看历史才返回）。
    """
    recs = [r for r in _rules.active(user_id, include_voided=include_history)
            if r.get("kind") == "rule" or r.get("priority", 50) > 50]
    if not recs:
        return results, []
    by_id = {str(r.get("id")): r for r in results}
    items: list[dict[str, Any]] = []
    # WO-F2：先按 query 命中筛，再按置顶/优先级取前 8。
    # 以前是 `recs[:8]` 先截断再匹配，规则一多（实测 active 200 条、命中排 53 位）
    # 关键词命中的规则会被静默挤掉，search 就返回不到规则。
    matched = [rec for rec in recs if _rule_hit(rec, query)]
    matched.sort(key=lambda r: (bool(r.get("pinned")), int(r.get("priority") or 0)), reverse=True)
    for rec in matched[:8]:
        path = rec.get("path") or ""
        if not path:
            continue
        matched_hit = _rule_hit(rec, query)
        # gate 无条件注入；search 只在 query 命中规则标题/摘要/项目/主题时置顶。
        if not matched_hit:
            continue
        kind = rec.get("kind") or "rule"
        item = {
            "scope": "personal",
            "type": "redline" if kind == "redline" else ("rule" if kind == "rule" else "doc"),
            "source": "mem.doc", "kind": kind,
            "id": path, "title": rec.get("title") or "",
            "snippet": _snippet(rec.get("summary") or "", 320),
            "score": round(10.0 + (int(rec.get("priority") or 0) / 100.0), 4),
            "priority": int(rec.get("priority") or 0),
            "pinned": bool(rec.get("pinned")), "project": rec.get("project") or "",
            "topics": rec.get("topics") or [], "rule": kind == "rule", "match": matched_hit,
        }
        old = by_id.get(path)
        if old is not None:
            old.update(item)
            old["score"] = max(float(old.get("score") or 0), item["score"])
            item = old
        else:
            try:
                with _conn(MEM_DSN) as c:
                    with c.cursor() as cur:
                        cur.execute(
                            "select body, updated_at from mem.doc where user_id=%s and path=%s",
                            (user_id, path),
                        )
                        row = cur.fetchone()
                if row:
                    at = row[1].isoformat() if row[1] else None
                    item["snippet"] = _snippet(row[0] or "", 320)
                    item["date"] = at
                    item["at"] = at
                    item["anchor"] = _anchor("mem.doc", path, at=at)
                    results.append(item)
            except Exception:
                continue
        items.append(item)
    # 命中的规则置顶（契约：search 命中规则标题/主题时规则排最前，WO-F2）。
    # 以前按 score 全局排序，PG 文档分数（可达 12+）会把 10.x 分的规则挤到后面。
    results.sort(key=lambda r: (not r.get("rule"), -float(r.get("score") or 0)))
    return results, items


def search(query: str, user_id: str, limit: int = 10, scope: str = "auto", include_pending: bool = False,
           include_conversations: bool = True, include_history: bool = False,
           kind: str = "") -> dict[str, Any]:
    # 2026-11-30：与 gate 同一套查询清洗（只洗查询，不洗正文；剥前剥后留证）。
    _strip_info = _query_clean.strip(query or "")
    _query_clean.log_strip(_strip_info, "search", "", None)
    query = _strip_info["clean"]
    scope = (scope or "auto").lower()
    limit = max(1, min(limit, 50))
    kf = (kind or "").strip()
    if scope == "personal":
        results = search_personal(query, user_id, limit, include_pending, include_history, kf)
    elif scope == "public":
        results = search_public(query, limit)
    else:
        personal = search_personal(query, user_id, limit, include_pending, include_history, kf)
        public = search_public(query, limit)
        results = (personal + public)[:limit]

    # 规则层：已批准规则优先于普通文档；query 命中时置顶。
    rule_items: list[dict[str, Any]] = []
    if scope != "public":
        try:
            results, rule_items = _search_rule_results(user_id, query, results, include_history)
        except Exception:
            rule_items = []

    # exact-id / path 精确通道（t-20261202-4beec3）：命中即置顶——
    # 拼在规则层之后（规则契约 WO-F2 只保证规则在普通文档前，不与精确命中抢首位），
    # 并从常规结果里去掉同 id 重复项。失败吞异常，不影响主检索。
    if scope != "public":
        try:
            _exact = _exact_id_path_hits(query, user_id, limit=3,
                                         include_pending=include_pending,
                                         include_history=include_history)
            if _exact:
                _seen = {h["id"] for h in _exact}
                results = [*_exact, *(r for r in results if r.get("id") not in _seen)]
        except Exception:
            pass

    # P0（2026-11-19）：文档/会话元数据常常只沾到 query 里的一两个词，
    # 真正「聊过这件事」的会话在 13 万条消息里。单独给一栏会话命中，
    # 不挤占 results 的排序，客户端也不会再被迫跳出 MCP 去 grep。
    conversation_hits: list[dict[str, Any]] = []
    if include_conversations and scope != "public" and len((query or "").strip()) >= 2:
        try:
            conversation_hits = conv_search(
                query, user_id=user_id, limit=5, context=0
            ).get("matches", [])
        except Exception:
            conversation_hits = []
    # 版本管理 B 档（2026-11-29 用户定）：命中项就地标「是否当前版 / 后面还有更新的」。
    # 标注失败不影响检索出结果——版本层是附加信息，不能把主链路拖挂。
    if scope != "public":
        try:
            with _conn(MEM_DSN) as vc:
                _doc_version.annotate(vc, user_id, results + rule_items)
        except Exception:
            pass

    # B1（t-20261207-2d7a0f）：检索面统一兜底过滤。
    # 被软作废的条目 is_current=false（mem.doc_current 视图按 supersede 登记算），
    # 默认不许出现在 results/rules 里；include_history=true 才保留（历史要查得到）。
    # 判定用与 visibility 同一事实源的 hidden 集（supersede.jsonl，revive-aware），
    # 而不是只看 is_current：投影（mem.supersede）可能滞后于 JSONL，
    # 不能让投影滞后把已 recover 的条目继续藏住。
    if scope != "public" and not include_history:
        _hidden = set(_visibility.hidden_ids())
        if _hidden:
            results = [r for r in results
                       if str(r.get("id") or "") not in _hidden]
            rule_items = [r for r in rule_items
                          if str(r.get("id") or "") not in _hidden]

    return {
        "query": query,
        "scope": scope,
        "kind_filter": kf,
        "include_history": bool(include_history),
        "results": results,
        "count": len(results),
        "rules": rule_items,
        "conversation_hits": conversation_hits,
        "hints": [
            "results 里 type=doc 的用 id（path）按需取正文；type=conversation 的用 conv_search 在会话内定位。",
            "conversation_hits 是消息级命中，带 session/seq/at/anchor，可直接用 conv_get 取上下文。",
            "只想要某一条会话的全文时用 conv_get(compact=True)；不要整段导出再本地 grep。",
            "默认只出最新一版（被接替的旧条不出现）：is_current=false 表示这条已被新版接替，"
            "新版在 superseded_by；newer 表示同标题后面还有更新的；versions 是同标题条数。"
            "要看历史旧条用 include_history=true。",
        ],
    }


def doc_list(user_id: str, kind: str = "", path_prefix: str = "", limit: int = 50,
             include_pending: bool = False) -> dict[str, Any]:
    """按 kind / path 前缀列文档（t-20261202-34da4e）：补 search 之外的确定性列举。

    空条件=全部（按 updated_at desc）；path_prefix 用 like，% 由 _like 转义。
    待审区默认不含，要显式 include_pending=True。
    """
    where = ["user_id=%s"]
    args: list[Any] = [user_id]
    k = (kind or "").strip()
    if k:
        where.append("kind=%s")
        args.append(k)
    p = (path_prefix or "").strip()
    if p:
        # 前缀语义：转义通配符后只补尾 %（_like 会再包一层，这里直接拼）。
        esc = p.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where.append("path like %s")
        args.append(esc + "%")
    if not include_pending:
        where.append("path not like '%%/pending/%%'")
    lim = max(1, min(int(limit), 200))
    sql = ("select path,kind,title,left(body,200) as snippet,updated_at "
           "from mem.doc where " + " and ".join(where) +
           " order by updated_at desc limit %s")
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(sql, (*args, lim))
            rows = [dict(zip([d.name for d in cur.description], r)) for r in cur.fetchall()]
    return {"ok": True, "kind": k, "path_prefix": p, "count": len(rows), "docs": rows}


def doc_get(user_id: str, doc_id: str, max_chars: int = 20000) -> dict[str, Any]:
    """按 path 读一条记忆正文（search 只回 snippet；这里给全文/截断全文）。"""
    path = (doc_id or "").strip()
    if not path:
        raise ValueError("doc_id 不能为空")
    max_chars = max(200, min(int(max_chars), 100000))
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                "select path, kind, title, body, updated_at from mem.doc "
                "where user_id=%s and path=%s",
                (user_id, path),
            )
            row = cur.fetchone()
    if not row:
        return {"ok": False, "error": "not found", "id": path}
    body = row[3] or ""
    at = row[4].isoformat() if row[4] else None
    return {
        "ok": True, "id": row[0], "kind": row[1], "title": row[2] or "",
        "updated_at": at, "anchor": _anchor("mem.doc", row[0], at=at),
        "chars": len(body), "body": body[:max_chars],
        "truncated": len(body) > max_chars, "max_chars": max_chars,
    }


def rule_set(user_id: str, doc_id: str, priority: int | None = None,
             pinned: bool | None = None, project: str | None = None,
             topics: str | None = None, note: str = "") -> dict[str, Any]:
    """AI 把一条已存在的记忆提权为规则/调整权重（自审，写 rules.jsonl）。"""
    doc_id = (doc_id or "").strip()
    if not doc_id:
        raise ValueError("doc_id 不能为空")
    if "/pending/" in doc_id:
        return {"ok": False, "error": "pending 文档先 review 通过，再 rule_set"}
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                "select path, kind, title, body from mem.doc where user_id=%s and path=%s",
                (user_id, doc_id),
            )
            row = cur.fetchone()
    if not row:
        return {"ok": False, "error": "找不到这条记忆"}
    rec = _rules.get(doc_id) or {}
    summary = rec.get("summary") or ""
    if len(summary) < 400:
        summary = _snippet(row[3] or "", 1200)
    doc_kind = (row[1] or "").strip()
    kind = doc_kind if doc_kind in ("rule", "redline") else "rule"
    updated = _rules.set_rule(
        doc_id, uid=user_id, kind=kind, title=row[2] or rec.get("title") or "",
        summary=summary,
        priority=(priority if priority is not None else rec.get("priority", 100)),
        pinned=(pinned if pinned is not None else rec.get("pinned", True)),
        project=(project if project is not None else rec.get("project", "")),
        topics=(topics if topics is not None else rec.get("topics", [])),
        approved=True, source=rec.get("source", "rule_set"),
        anchor=rec.get("anchor", f"mem.doc:{doc_id}"), by="ai",
    )
    return {"ok": True, "rule": updated, "note": note or "规则已提权，gate 下一次请求即生效"}


def rule_list(user_id: str, include_all: bool = False) -> dict[str, Any]:
    rows = _rules.active(user_id)
    if include_all:
        # B1（t-20261207-2d7a0f）：include_all 只放开 approved 过滤，不能把已软作废的规则
        # 又放回来——它此前直接读 _fold()，绕过了 active() 的 supersede 过滤，是漏点之一。
        voided = _rules.voided_ids()
        rows = [r for r in _rules._fold().values()
                if r.get("uid") == user_id and r.get("path") not in voided]
        rows.sort(key=lambda r: (bool(r.get("pinned")), int(r.get("priority") or 0)),
                  reverse=True)
    return {"ok": True, "count": len(rows), "rules": rows, "stats": _rules.stats(user_id)}


_HELP_GUIDE: dict[str, Any] = {
    "purpose": "跨 AI 协作的记忆检索底座：先选对工具，再取最小够用的上下文。",
    "tools": {
        "search": {
            "when": "不知道在哪，先做全局检索；返回文档/会话元数据 + conversation_hits（消息级命中）。",
            "example": 'search(query="伤寒论三家合参笔记.pdf", limit=10)',
            "notes": "results[].type=doc|conversation；conversation_hits[] 带 session/seq/at/anchor。",
        },
        "conv_search": {
            "when": "已知大概在某条会话，或 search 的 conversation_hits 命中了，做会话内关键词定位。",
            "example": 'conv_search(keyword="三家合参", conv_id="dsh:session-...", limit=20, context=1)',
            "notes": "返回 seq/role/at/snippet/context/anchor；不跨 user_id。默认只扫主表（recent）；要 12-05 之前的历史段传 scope=history。",
        },
        "conv_list": {
            "when": "先按时间窗/source 找会话，不知道关键词时用。",
            "example": 'conv_list(since="7d", source="workbuddy", limit=20)',
        },
        "conv_get": {
            "when": "已知 conv_id，要读原文；先 compact=True 看轮廓，再按 seq 取局部。",
            "example": 'conv_get(conv_id="...", compact=True, limit=100)',
            "notes": "keyword 可在会话内过滤；返回 last_synced_at / sync_status / anchor。",
        },
        "doc_get": {
            "when": "search 只回了 snippet，需要读某条记忆/规则的完整正文时。",
            "example": 'doc_get(doc_id="cloud/owner/20261119-xxx.md", max_chars=20000)',
        },
        "gate": {
            "when": "回答前强制取回相关上下文；DSH 插件每轮自动调用。",
            "example": 'gate(query="...", source="dsh", conversation_id="...")',
        },
        "remember": {
            "when": "写入结论/决策/规则/红线/复盘；带 anchor（文件:行号 / session / 命令原文）便于以后溯源。",
            "example": 'remember(text="建表前先盘点老库", kind="rule", priority=100, pin=True, anchor="docs/xxx.md:12")',
            "notes": "kind=rule 是流程铁律；kind=redline 是硬边界；kind=postmortem 是事故复盘；rule/redline 默认 AI 自审并 gate 无条件注入。",
        },
        "rule_set": {
            "when": "AI 检索/编码后认为某条记忆应成为铁律：提权、pin、补 project/topics。",
            "example": 'rule_set(doc_id="cloud/owner/xxx.md", priority=100, pinned=True, project="cms")',
        },
        "rule_list": {
            "when": "看当前生效规则和权重，确认下一次 gate 会注入什么。",
        },
        "review": {
            "when": "AI 自审：把 pending 的规则/结论转正或打回（actor=ai，写 review_log）。",
            "example": 'review(doc_id="cloud/owner/pending/xxx.md", decision="pass", reason="有出处且无冲突")',
        },
        "pending": {
            "when": "看待审积压有多少条、最老一条多久。",
        },
        "doc_history": {
            "when": "查某条记忆的变更时间线（append-only + hash chain）。",
        },
        "feedback": {
            "when": "记录这条记忆是否有用；可选 0-5 分项评分。",
        },
        "collab_task_list": {
            "when": "开工前看派给我的协作任务；state 过滤；sort=roi（默认 roi_score 降序）或 deadline；quadrant=Q1..Q4 过滤。",
            "example": 'collab_task_list(state="pending", sort="roi", quadrant="Q1", limit=20)',
            "notes": "只读；四象限口径 cloud/owner/roi-model-20261202.md（roi_score=imp*2+urg*1.5）。",
        },
        "collab_task_claim": {
            "when": "开工前立刻认领任务（原子防重：已被认领/进行中会被拒，不覆盖；depends-on 前置非 done 会被拒）。",
            "example": 'collab_task_claim(task_id="t-...", ai_id="catpaw", via="mcp", model="longcat-2.5")',
            "notes": "写操作；传 via/model/vendor/tool 让 run_log 回答「哪个模型/哪个AI/什么时间/执行方式」。前置未 done 时返回「前置未完成：<tid>」并记 blocked 行；force=true 应急旁路（记 claim_forced）。",
        },
        "rel_link": {
            "when": "建实体关系边（写）：src --relation--> dst；重复建边只更新 weight/时间，不新增行。",
            "example": 'rel_link(relation="plan", src="doc:projects/task-card-template-v1.md", dst="task:t-20261202-xxxx")',
            "notes": "relation 词表：derives/plan/splits-to/governed-by/depends-on/refs/references/"
                     "related/evidence/implements/executed-by/part-of/blocks。"
                     "节点写法：type: 前缀（task/doc/rule/idea/agent/ask/run/board_card）或 doc 路径直写；"
                     "topic 用 '<user_id>:topic:<主题>'。校验：relation 必须在词表、两端库内存在（禁悬空）、"
                     "depends-on 两端必须都是 task。",
        },
        "rel_update": {
            "when": "改实体关系边（写）：只改 relation / weight，端点不可变（换端点请 unlink+link）。",
            "example": 'rel_update(src="task:t-a", dst="task:t-b", relation="related", new_relation="depends-on")',
            "notes": "relation 用于定位（留空=取最近一条）；new_relation 会重跑 depends-on/悬空校验；weight 0..10。",
        },
        "rel_unlink": {
            "when": "删实体关系边（写）：relation 留空=删这对节点间所有 relation。",
            "example": 'rel_unlink(src="doc:x.md", dst="task:t-xxx", relation="plan")',
        },
        "rel_list": {
            "when": "列实体关系边（只读）：按 node/src/dst/relation 过滤，可组合。",
            "example": 'rel_list(node_id="task:t-xxx", relation="derives", limit=50)',
            "notes": "limit 上限 500。",
        },
        "mem_doc_list": {
            "when": "按 kind / path 前缀列文档（只读）：补 search 之外的确定性列举。",
            "example": 'mem_doc_list(kind="note", path_prefix="projects/idea-", limit=20)',
            "notes": "待审区默认不含；path_prefix 是前缀语义（自动转义 %/_）。",
        },
        "search": {
            "when": "不知道在哪先全局检索；kind 可选按 doc.kind 过滤（rule/redline/note/...）。",
            "example": 'search(query="表治理", kind="rule")',
            "notes": "kind 只在 personal 侧生效；留空=不过滤（向后兼容）；返回含 kind_filter 回显。",
        },
        "collab_task_update": {
            "when": "改任务 importance/urgency（写）：改完立即重算 roi_score/quadrant 并刷 updated_at，两列表顺序即时反映。",
            "example": 'collab_task_update(task_id="t-...", importance=5, urgency=4)',
            "notes": "0/空=不改该项；importance/urgency 必须 1..5；可同时改 deadline/title。",
        },
        "collab_tasks_detail": {
            "when": "任务列表+最近执行摘要（只读）：sort=roi（默认）/updated/deadline，口径同 task_list。",
            "example": 'collab_tasks_detail(limit=50, sort="roi")',
        },
        "collab_task_get": {
            "when": "单卡详情一步取回（只读，t-20261202-22a75d）：新开会话不用人复述任务。",
            "example": 'collab_task_get(task_id="t-20261202-xxxx")',
            "notes": "返回整行（含 brief 交底包/acceptance/writeback）+ 岗位画像 + 最近 8 条 run_log + 依赖；不展开文档正文。",
        },
        "task_context": {
            "when": "任务详情 + 关联文档展开（只读，t-20261202-22a75d）：一次拿全执行要读的东西。",
            "example": 'task_context(task_id="t-20261202-xxxx", body_chars=1200, max_docs=8)',
            "notes": "mem.edge 关联节点解析成实体，命中的 mem.doc 取标题+正文摘要；每篇最多 body_chars（默认1200/封顶8000）、最多 max_docs 篇（默认8/封顶20），超出只给 path 且 truncated=true。",
        },
        "task_deps": {
            "when": "开工前看依赖：前置（depends-on，全部 done 才可认领）与后续（blocks）及状态。",
            "example": 'task_deps(task_id="t-20261202-xxxx")',
            "notes": "只读；blocked=true 表示前置未解除；口径 t-20261202-7169f3（done 才算解除）。",
        },
        "collab_task_heartbeat": {
            "when": "每完成一个阶段性动作续心跳（归属校验：非本 AI 被拒）。",
            "example": 'collab_task_heartbeat(task_id="t-...", ai_id="catpaw", note="建表完成")',
            "notes": "写操作；任务不在 claimed/running 也会拒；心跳超时由 timeout_sweep 处理。",
        },
        "collab_task_finish": {
            "when": "收口：ok=true 置 done 并记 anchor + 验收结构；ok=false 走失败改派/升级。",
            "example": 'collab_task_finish(task_id="t-...", ok=True, anchor="app/collab.py:480", done_items="[\"建表\"]", acceptance_result="{\"passed\":true}")',
            "notes": "写操作；非本 AI 收口被拒；done_items/undone_items/acceptance_result 传 JSON 字符串。",
        },
        "collab_task_progress": {
            "when": "过程进度上报（写，归属校验）：追加 run_log progress 行，done_items/undone_items 传 JSON 字符串。",
            "example": 'collab_task_progress(task_id="t-...", ai_id="catpaw", done_items="[\\"建表\\"]", note="建表完成")',
        },
        "agent_post_list": {
            "when": "岗位列表（只读）：全部岗位全量字段（岗位名/职责/规则引用/上下文/交接包/互斥标记）。",
            "example": 'agent_post_list(enabled_only=True)',
        },
        "agent_post_get": {
            "when": "单岗位详情（只读）：岗位档案全文。",
            "example": 'agent_post_get(post_id="catpaw")',
        },
        "agent_post_save": {
            "when": "新建/保存岗位（写，upsert）：exclusive+enabled 同 role 至多一个（服务层预检+DB 双保险，冲突拒并指出现任主）。",
            "example": 'agent_post_save(post_id="catpaw", role="arbiter", post_title="", duties="拆解/派单/验收", exclusive=True)',
            "notes": "rules_refs 传 JSON 数组字符串；互斥冲突直接拒绝。",
        },
        "agent_post_update": {
            "when": "更新岗位档案（写，只改传入字段；exclusive/enabled 传 None=不改）。",
            "example": 'agent_post_update(post_id="catpaw", health_note="今日巡检正常")',
        },
        "agent_post_disable": {
            "when": "停用岗位（enabled=false；互斥岗位停用后可让位给继任者）。",
            "example": 'agent_post_disable(post_id="catpaw")',
        },
        "handover_get": {
            "when": "读最新交接包（只读）：handover/<date>-<post>.md；无包提示 refresh。",
            "example": 'handover_get(post="catpaw")',
        },
        "flow_list": {
            "when": "流程列表（只读）：全部流程含节点/边计数与岗位绑定。",
            "example": 'flow_list(active_only=True)',
        },
        "flow_get": {
            "when": "单流程详情（只读）：流程+节点序列+流转边。",
            "example": 'flow_get(flow_id="flow:multi-ai-nightly")',
        },
        "flow_nodes": {
            "when": "节点序列（只读）：按序步骤含执行者/门禁/状态/出处（source）。",
            "example": 'flow_nodes(flow_id="flow:multi-ai-nightly")',
        },
        "test_report_save": {
            "when": "保存测试报告（写）：cases/issues 传 JSON 数组；rebuild_required=true 需附 rebuild_reason。",
            "example": 'test_report_save(task_id="t-...", kind="unit", cases="[{\\"name\\":\\"用例1\\",\\"verdict\\":\\"pass\\"}]")',
        },
        "test_report_get": {
            "when": "读测试报告全文（只读）：按 task_id。",
            "example": 'test_report_get(task_id="t-...")',
        },
        "test_report_list": {
            "when": "列测试报告（只读）：按 task_id/verdict/manual_review 过滤。",
            "example": 'test_report_list(manual_review="pending")',
        },
        "handover_refresh": {
            "when": "生成/刷新交接包（写）：按岗位聚合（岗位档案/未结任务/待审/决策/时间线/来源圈定）写 mem.doc handover/<date>-<post>.md。",
            "example": 'handover_refresh(post="catpaw")',
        },
        "run_log_list": {
            "when": "查任务执行日志时间线（只读）：时间/AI/模型/工具/完成项/未完成项/验收结果。",
            "example": 'run_log_list(task_id="t-...", limit=100)',
        },
        "collab_task_register": {
            "when": "登记一条 0 上下文可执行的协作任务（写）：brief_json 交底包，deadline 可选；importance/urgency（1-5）成对传则直接算分，缺省走启发式（回 heuristics=true 提示复核）。回执附角色前提块（协议 v1：身份声明→清场→重载→自检）。",
            "example": 'collab_task_register(title="冷热分层联调", capability="code", importance=5, urgency=4)',
            "notes": "复用 collab.task_create；只登记不派单；删除任务不走这里；缺参成对或都不传。",
        },
        "archive_move": {
            "when": "聊天原文冷热分层：>14 天原文原子搬进 back schema（dry_run=True 只报数不写库）。",
            "example": 'archive_move(before_days=14, batch=5000, dry_run=False)',
            "notes": "复用 tools/archive_conv_message.py：原子 CTE、分批对账、hash 抽样；恒等式不成立即停。幂等。",
        },
        "archive_rollback": {
            "when": "冷→热回退：back 里 N 天前的行原子搬回热表（防 omni_id 冲突前置检查）。",
            "example": 'archive_rollback(days=1)',
        },
        "archive_status": {
            "when": "冷热现状：热/冷计数、视图总数、冷库时间范围、最近搬运批次。",
        },
        "archive_log": {
            "when": "读归档审计 data/audit/move-log.jsonl 尾部（默认 20 条）。",
        },
        "content_void": {
            "when": "作废一条记忆/文档：软作废默认（检索面隐藏+留痕）；hard=true 才物理删（需 reason 含「确认物理删除」）。",
            "example": 'content_void(target="cloud/owner/xxx.md", reason="结论过期")',
            "notes": "target 给 doc path；软作废后 doc_get 原文仍可取，content_recover 可恢复。",
        },
        "content_recover": {
            "when": "恢复软作废的内容（沿 supersede 登记反查；物理删的恢复不了）。",
            "example": 'content_recover(target="cloud/owner/xxx.md")',
        },
        "ask_register": {
            "when": "登记一条请示（同 ask 五段式，options 传 JSON 字符串）：建台账+看板开卡。",
            "example": 'ask_register(title="...", body="...", options_json="[{\\"key\\":\\"A\\",\\"label\\":\\"...\\",\\"pros\\":\\"...\\",\\"cons\\":\\"...\\"}]", recommend="推荐 A")',
        },
        "ask_list": {
            "when": "请示台账列表（只读）：status 过滤 pending/answered/deferred/expired。",
            "example": 'ask_list(status="pending", limit=20)',
        },
        "ask_detail": {
            "when": "单条请示全文（只读）：ask_key 或 ask_id 给一个。",
            "example": 'ask_detail(ask_key="ask-xxxx")',
        },
        "work_mode_get": {
            "when": "读当前工作模式（只读）：free=能做的直接做、决策点登记即走；decision=决策点阻塞等回复。含 reason/changed_by/until/expired，until 到期自动回落 decision。",
            "example": 'work_mode_get()',
            "notes": "单一真源 mem.item_state(subject_type='work_mode', subject_id='owner')；库读不到时 fail-safe 返回 decision。",
        },
        "work_mode_set": {
            "when": "切换工作模式（写）：state=free|decision；until 可给 ISO8601（如 2026-12-08T08:00:00+08:00），到点自动回落 decision；每次切换写 collab_event(type='note') 留痕。",
            "example": 'work_mode_set(state="free", reason="夜间无人值守", until="2026-12-08T08:00:00+08:00", by="opencode")',
            "notes": "state 非 free/decision、until 非法直接拒；只加字段不改 ask 既有字段。",
        },
        "idea_list": {
            "when": "开工先查挂着的思路：有匹配就沿用，不新开重复卡。status 过滤 open/executing/planned/done。",
            "example": 'idea_list(status="open", limit=50)',
            "notes": "只读；返回 id/status/decision，decision 里写已定口径。",
        },
        "idea_update": {
            "when": "收尾把思路状态写回：拆分完标 executing、做完标 done，不攒到归档。",
            "example": 'idea_update(idea_id="xxx", status="done")',
            "notes": "写操作；status 用库里已有值，不乱造状态。",
        },
        "todo_list": {
            "when": "开工先查挂着的待办：有匹配就沿用，不新开重复条目。status 过滤 pending/doing/done。",
            "example": 'todo_list(status="pending", limit=100)',
            "notes": "只读；owner 区分 ai/human。",
        },
        "todo_update": {
            "when": "收尾把待办状态写回：做完标 done、拆出步骤标 doing，不攒到归档。",
            "example": 'todo_update(todo_id="33", status="done")',
            "notes": "写操作；title/detail/due_at/priority/project 只传要改的字段。",
        },
    },
    "order": ["规则层（gate 无条件注入）", "search → conversation_hits",
              "conv_search (定位)", "conv_get (compact → 局部)",
              "思路与待办（idea_list/todo_list 查在挂的 → 沿用不新开 → 收尾 idea_update/todo_update 写回）",
              "协作任务（collab_task_list → claim → heartbeat → finish）",
              "归档（archive_status → archive_move → archive_log）",
              "请示（ask_list → ask_detail → ask_answer）"],
}


def help_text(topic: str = "") -> dict[str, Any]:
    """工具选型引导；topic 可传 search / conversation / write / review，留空给全量。"""
    key = (topic or "").strip().lower()
    if not key:
        return {"ok": True, **_HELP_GUIDE}
    aliases = {
        "search": ["search", "conv_search", "conv_list", "conv_get", "doc_get"],
        "conversation": ["search", "conv_search", "conv_list", "conv_get", "doc_get"],
        "write": ["remember", "pending",
                  # 任务卡模板 v1（t-20261202-34da4e）：写卡时按此模板必填
                  "rel_link", "rel_update", "rel_unlink", "rel_list", "mem_doc_list",
                  "task_deps", "collab_task_register"],
        "review": ["pending", "doc_history", "feedback", "review"],
        "rule": ["remember", "rule_set", "rule_list", "review"],
        "rules": ["remember", "rule_set", "rule_list", "review"],
        "collab": ["collab_task_list", "collab_task_get", "task_context",
                   "collab_task_claim", "collab_task_heartbeat",
                   "collab_task_progress", "collab_task_finish", "collab_task_register",
                   "collab_task_update", "collab_tasks_detail",
                   "run_log_list"],
        "archive": ["archive_move", "archive_rollback", "archive_status", "archive_log",
                    "content_void", "content_recover"],
        "post": ["agent_post_list", "agent_post_get", "agent_post_save",
                 "agent_post_update", "agent_post_disable"],
        "handover": ["handover_get", "handover_refresh"],
        "flow": ["flow_list", "flow_get", "flow_nodes"],
        "test_report": ["test_report_save", "test_report_get", "test_report_list"],
        "ask": ["ask_register", "ask_list", "ask_detail", "ask", "ask_pending",
                "ask_answers", "ask_answer", "ask_ack", "ask_defer", "ask_window",
                "work_mode_get", "work_mode_set"],
        "work_mode": ["work_mode_get", "work_mode_set", "ask_pending", "ask_register"],
        "mode": ["work_mode_get", "work_mode_set"],
        "state": ["idea_list", "idea_update", "todo_list", "todo_update"],
        "idea": ["idea_list", "idea_update"],
        "todo": ["todo_list", "todo_update"],
    }
    names = aliases.get(key)
    if not names:
        return {"ok": False, "error": f"未知 topic：{topic}", "topics": sorted(aliases)}
    out = {
        "ok": True,
        "topic": key,
        "tools": {name: _HELP_GUIDE["tools"].get(name, {}) for name in names},
        "order": _HELP_GUIDE["order"],
    }
    # 任务卡模板 v1（t-20261202-34da4e）：help(topic=write) 附模板必填与写回四件套口径。
    if key == "write":
        out["card_template_v1"] = {
            "doc": "projects/task-card-template-v1.md",
            "required": ["task_id", "type", "priority", "references",
                         "handoff_brief", "acceptance"],
            "rule": "cloud/owner/20261202-9de436bf.md",
            "delivery_rule": "cloud/owner/20261202-43feaef7.md",
            "write_back_4": ["执行日志≥3条", "产出入库+references边", "决策请示入mem.ask", "DDL同步install/init.sql"],
        }
    return out


def capabilities() -> dict[str, Any]:
    """给客户端做工具选型用的能力清单（不依赖库，永远可用）。"""
    return {
        "ok": True,
        "server": "dsh-zhishu-memory",
        "transport": "MCP streamable HTTP + REST mirror",
        "tools": sorted(_HELP_GUIDE["tools"]),
        "retrieval": {
            "search": "docs + conversation metadata + conversation_hits; approved rules rank first",
            "conv_search": "keyword search inside one/all conversations, returns anchors",
            "conv_get": "transcript with compact/keyword/last_synced_at/reconcile",
            "doc_get": "read a memory/rule body by path after search",
            "rules": "remember(kind=rule|redline, priority, pin, project) → auto-review → gate injects unprompted",
        },
        "identity": "x-api-key；未开 REQUIRE_KEY 时落到 MEM_DEFAULT_USER",
        "help": "help(topic='search'|'conversation'|'write'|'review'|'rule'|'collab'|'state'|'idea'|'todo'|'ask'|'work_mode')",
    }

# ---------------- 写入幂等键（2026-11-18 定） ----------------
# 为什么必须有：客户端超时会重试（今早实测一次 30s 超时重试，`书页优点对表` 落了两条 event），
# 重复 event 会直接污染退化检查（duplicate_facts 误报）、让同一事项挂出一堆重复 links——
# 正是我们在防的「越用越烂」。所以：同一个键 30 分钟内视为重复，直接返回已存 id，不再写行。
_IDEM_PATH = pathlib.Path(__file__).resolve().parents[2] / "data" / "audit" / "idem.jsonl"
IDEM_TTL_SECONDS = 30 * 60


def _idem_key(idem_key: str, source: str, conversation_id: str, body: str) -> str:
    """显式键优先；没给就按 (source, conversation_id, 文本 hash) 算——客户端不用改也能幂等。"""
    explicit = (idem_key or "").strip()
    if explicit:
        return explicit[:200]
    raw = f"{source or 'session'}|{conversation_id or ''}|{body or ''}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _idem_lookup(key: str) -> dict[str, Any] | None:
    """查 30 分钟内的同键命中；返回 {doc_id, age_seconds} 或 None。event 流水也走这条。"""
    if not _IDEM_PATH.exists() or not key:
        return None
    now = time.time()
    hit = None
    for line in _jsonl.lines(_IDEM_PATH):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except Exception:
            continue
        if rec.get("key") != key:
            continue
        try:
            age = now - datetime.fromisoformat(str(rec.get("ts")).replace("Z", "+00:00")).timestamp()
        except Exception:
            continue
        if 0 <= age <= IDEM_TTL_SECONDS:
            hit = {"doc_id": rec.get("doc_id"), "age_seconds": round(age, 1),
                   "first_ts": rec.get("ts")}
    return hit


def _idem_record(key: str, doc_id: str) -> None:
    try:
        _IDEM_PATH.parent.mkdir(parents=True, exist_ok=True)
        with _IDEM_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(),
                                 "key": key, "doc_id": doc_id}, ensure_ascii=False) + "\n")
    except Exception:
        pass          # 幂等登记失败不能连累写入本身


def remember(user_id: str, text: str, kind: str = "event", title: str = "", topics: str = "",
             source: str = "", anchor: str = "", supersedes: str = "",
             force_new: bool = False, idem_key: str = "",
             conversation_id: str = "", priority: int | None = None,
             pin: bool | None = None, project: str = "",
             mandatory: bool | None = None, review_on: str = "") -> dict[str, Any]:
    body = (text or "").strip()
    if not body:
        raise ValueError("内容不能为空")
    # 幂等：同键 30 分钟内重复请求 → 直接返回已存 id，不写文档、不写 Observation、不挂事项。
    idem = _idem_key(idem_key, source, conversation_id, body)
    hit = _idem_lookup(idem)
    if hit:
        return {"ok": True, "id": hit["doc_id"], "idem": "hit", "idem_key": idem,
                "age_seconds": hit["age_seconds"], "deduped": True,
                "observation": {}, "issue": {},
                "note": f"同键 {IDEM_TTL_SECONDS // 60} 分钟内已写过，直接命中已存记录"}
    kind = (kind or "event").strip().lower()
    # v1 review-gated：不再静默把未知 kind 降级成 event（今天踩过「新造类型被悄悄改掉」），
    # 原样保留，交给 review 的白名单去拦。
    first = body.splitlines()[0].strip().lstrip("#").strip()
    title = (title or first)[:120]
    topic_list = [t.strip() for t in (topics or "").split(",") if t.strip()]
    rule_mode = kind in ("rule", "redline")
    # 规则/红线默认最高权重并常驻 gate；普通文档显式传 priority/pin 才进入权重层。
    boost_requested = rule_mode or priority is not None or pin is not None or bool(project)
    try:
        priority = 100 if rule_mode and priority is None else max(
            1, min(100, int(priority if priority is not None else 50)))
    except (TypeError, ValueError):
        priority = 100 if rule_mode else 50
    pinned = True if rule_mode and pin is None else bool(pin)
    # 强制规则（2026-11-26）：只有 rule/redline 才有意义——它表达「这条必须出现在每轮上下文里」。
    is_mandatory = bool(mandatory) if rule_mode else False
    project = (project or "").strip()
    body_core = body
    if rule_mode:
        label = "redline" if kind == "redline" else "rule"
        bits = [f"priority={priority}", f"pin={'true' if pinned else 'false'}"]
        if is_mandatory:
            bits.append("mandatory=true")
        if project:
            bits.append(f"project={project}")
        if topic_list:
            bits.append("topics=" + ",".join(topic_list))
        body = body_core + f"\n\n[{label}] " + " ".join(bits)
    digest = hashlib.sha256(body.encode()).hexdigest()
    day = datetime.now().strftime("%Y%m%d")
    # v1 review-gated：path 就是状态（零 DDL）。
    #
    # v1.6 豁免（2026-11-17 幕后大佬定）：**所有 kind=event 一律直接入库，不进 pending**。
    # 2026-11-19：kind=rule 走 AI 自审快车道（默认开，MEM_RULE_AUTOREVIEW=0 可关）：
    #   规则是「该怎么做」，必须让下一次 CREATE TABLE 前看得到；埋在 90 条 pending 里等于没有。
    #   入口处仍写 review_log(auto_pass) + rules.jsonl，保留可追溯/可撤销。
    rule_auto = bool(
        rule_mode
        and os.getenv("MEM_RULE_AUTOREVIEW", "1").strip().lower() not in ("0", "off", "false", "no")
        and len(body_core) >= 40
    )
    auto_writeback = kind in ("event", "postmortem") or rule_auto
    path_dir = f"cloud/{user_id}" if auto_writeback else f"cloud/{user_id}/pending"
    path = f"{path_dir}/{day}-{digest[:8]}.md"

    # Observation 写入前判定（2026-11-18，用户指定语义）：
    # 先决定「新建 / 补证据 / 更正 / 不动」，再决定要不要落 mem.doc。
    # 判定在写入前做，不是写进去再合并——同一条事实写第二次不应该多出一行。
    statement = (title or first)[:200]
    # Observation 只接「结论类」写入（decision/artifact/belief/metric/entity）。
    # 为什么 event 不走：event 是「发生了什么」的流水，标题常是同一句开场（「收到」「补写」），
    # 按相似度判重会把两条不同的事静默折成一条——那是比遗忘更严重的丢历史。
    # 结论类才会出现「同一条事实反复写」和「旧结论被推翻」，正是这次要治的病。
    obs_kinds = {"decision", "artifact", "belief", "metric", "entity"}
    decision = None
    if kind in obs_kinds:
        # 接替一条「Observation 模型之前」写的老文档：先按 mem.doc 现状懒回填一行，
        # 否则 supersedes 会指向不存在的 Observation（线上 3065 条历史文档都是这种）。
        if supersedes and supersedes not in _observation.load(user_id):
            legacy = _doc_meta(supersedes, user_id)
            if legacy:
                _observation.backfill(supersedes, legacy["title"], legacy["kind"], user_id,
                                      ts=legacy["updated_at"])
        decision = _observation.decide(
            statement=statement, kind=kind, user_id=user_id, obs_id=path,
            evidence=[{
                "source": source or "session",
                "anchor": anchor,
                "note": body[:160],
                "ts": datetime.now(timezone.utc).isoformat(),
            }],
            supersedes=supersedes, force_new=force_new,
        )
    obs_out = {k: decision.get(k) for k in
               ("action", "status", "statement", "evidence_count", "similarity",
                "supersedes", "reason") if decision and decision.get(k) is not None}
    if decision is not None and not decision.get("doc_should_write"):
        # evidence / noop：已有 Observation 吸收这次信息，不新增文档行（行数不变）。
        _idem_record(idem, decision["obs_id"])
        return {"ok": True, "id": decision["obs_id"], "kind": decision["kind"],
                "title": title, "topics": topic_list, "observation": obs_out,
                "idem": "miss", "idem_key": idem,
                "deduped": True, "auto_approved": False}

    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            # P4 词法去重（零 DDL）：先跟正式区最近 200 条比 3-gram Jaccard，>=0.62 判重不写。
            # 默认关闭（MEM_DEDUPE=on 才启用）：今晚只交付 P3，P4 等明早评审后再开闸。
            dedupe_on = os.environ.get("MEM_DEDUPE", "off").strip().lower() in ("1", "on", "true", "yes")
            cur.execute(
                f"select path, body from mem.doc where user_id=%(uid)s "
                f"and path not like '%%/pending/%%' and path not like '%%/rejected/%%' "
                f"{_visibility.hidden_param()} order by updated_at desc limit 200",
                _visibility.with_hidden({"uid": user_id}),
            )
            best_id, best_score = None, 0.0
            for cand_path, cand_body in (cur.fetchall() if dedupe_on else []):
                s = _quality.jaccard(body, cand_body or "")
                if s > best_score:
                    best_id, best_score = cand_path, s
            if best_id and best_score >= 0.62:
                return {"ok": True, "deduped": True, "similar_to": best_id,
                        "score": round(best_score, 4), "id": best_id}
            cur.execute("select hash, length(body) from mem.doc where path=%s", (path,))
            prev_row = cur.fetchone()
            cur.execute(
                """insert into mem.doc (path, kind, title, body, hash, updated_at, user_id)
                   values (%s,%s,%s,%s,%s,now(),%s)
                   on conflict (path) do update
                     set title=excluded.title, body=excluded.body, hash=excluded.hash,
                         kind=excluded.kind, updated_at=now()""",
                (path, kind, title, body, digest, user_id),
            )
            for topic in topic_list:
                tid = f"{user_id}:topic:{topic}"
                cur.execute(
                    """insert into mem.entity (id, kind, name, updated_at, user_id)
                       values (%s,'topic',%s,now(),%s)
                       on conflict (id) do update set updated_at=now()""",
                    (tid, topic, user_id),
                )
                cur.execute(
                    """insert into mem.edge (src,dst,relation,weight,updated_at,user_id)
                       values (%s,%s,'topic',1,now(),%s)
                       on conflict (src,dst,relation) do update set updated_at=now()""",
                    (path, tid, user_id),
                )
        c.commit()
    _history.add(path, "update" if prev_row else "create",
                 "auto" if auto_writeback else "user",
                 old_hash=(prev_row[0] if prev_row else ""), new_hash=digest,
                 old_len=(prev_row[1] if prev_row else None), new_len=len(body),
                 reason=(("rule auto-review" if rule_auto else
                          ("write-back 摘要豁免" if auto_writeback else ""))))
    # 版本管理 B 档（2026-11-29 用户定）：每条写入登记进版本层，带「到期复审日」。
    # 登记失败绝不连累写入；老底账不自动判旧，所以「像更正却没传 supersedes」只回一句告警。
    version_info: dict[str, Any] = {}
    try:
        with _conn(MEM_DSN) as vc:
            version_info = _doc_version.register(
                vc, user_id=user_id, new_id=path, old_id=(supersedes or "").strip(),
                event="supersede" if (supersedes or "").strip() else "register",
                title=title, kind=kind, review_on=review_on,
                actor="ai", source=(source or "remember")[:120],
            )
        warn = _doc_version.correction_warning(body_core, supersedes)
        if warn:
            version_info["warning"] = warn
    except Exception as exc:
        version_info = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    rule_rec = None
    if boost_requested:
        rule_rec = _rules.set_rule(
            path, uid=user_id, kind=kind, title=title, summary=_snippet(body_core, 1200),
            priority=priority, pinned=pinned, mandatory=is_mandatory,
            project=project, topics=topic_list,
            approved=auto_writeback, source=source, anchor=anchor,
            by="auto" if auto_writeback else "ai",
        )
    if auto_writeback:
        # 豁免必须留痕：每天早上要能数出「昨天自动通过了几条」，否则这条豁免就是法外之地。
        _review_log({
            "ts": datetime.now(timezone.utc).isoformat(),
            "id": path,
            "kind": kind,
            "title": title,
            "decision": "auto_pass",
            "auto": True,
            "reason": ("规则类 AI 自审快车道（MEM_RULE_AUTOREVIEW）；入口即写 rules.jsonl"
                       if rule_auto else
                       "write-back 摘要豁免（kind=event）：v1.5 临时方案，v2 改显式 auto_approved 参数"),
        })
    # 事后聚类（2026-11-18）：写完就自己找事项，挂不上记 orphan，绝不打断写入、绝不反问。
    # 归位飞轮（2026-11-20 P4）：这一轮如果导航过某个事项，结论优先归到那里——
    # 「问什么就归什么」，不再散建碎片事项。问过但判定本可以新建的，也回到问过的那个。
    assign: dict[str, Any] = {}
    try:
        hint = ""
        if conversation_id and kind in ("decision", "rule", "postmortem", "artifact", "fact"):
            hint = _issues.recent_nav_issue(conversation_id)
        if hint:
            _issues.link(hint, path, "belongs", "nav-return", 0.7)
            assign = {"decision": "reuse", "issue_id": hint, "method": "nav-return",
                      "reason": "本会话最近导航过该事项，结论归位"}
        else:
            assign = _issues.auto_assign(path, title, body, kind)
    except Exception as exc:
        assign = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    _idem_record(idem, path)
    return {"ok": True, "id": path, "kind": kind, "title": title, "topics": topic_list,
            "observation": obs_out, "issue": assign, "idem": "miss", "idem_key": idem,
            "auto_approved": auto_writeback,
            "priority": priority, "pinned": bool(pinned), "project": project,
            "rule": rule_rec, "version": version_info}


def _doc_meta(path: str, user_id: str) -> dict[str, str] | None:
    """取一条老文档的标题/类型/更新时间，用于 Observation 懒回填。"""
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                "select title, kind, updated_at from mem.doc where user_id=%s and path=%s",
                (user_id, path),
            )
            row = cur.fetchone()
    if not row:
        return None
    return {"title": row[0] or "", "kind": row[1] or "event",
            "updated_at": row[2].isoformat() if row[2] else ""}


def whoami(user_id: str) -> dict[str, Any]:
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute("select id, name, created_at from mem.app_user where id = %s", (user_id,))
            row = cur.fetchone()
    return {"user_id": user_id, "name": row[1] if row else user_id, "created_at": row[2].isoformat() if row else None}


def stats(user_id: str) -> dict[str, Any]:
    out = _stats_core(user_id)
    out["feedback_7d"] = _quality.feedback_stats(7)
    return out


def _stats_core(user_id: str) -> dict[str, Any]:
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute("select count(*) from mem.doc where user_id = %s", (user_id,))
            docs = cur.fetchone()[0]
            cur.execute("select count(*) from mem.conv where user_id = %s", (user_id,))
            convs = cur.fetchone()[0]
            cur.execute("select kind, count(*) from mem.doc where user_id = %s group by 1 order by 2 desc", (user_id,))
            kinds = {r[0]: r[1] for r in cur.fetchall()}
            cur.execute(
                """select source, count(*), max(updated_at) from mem.conv
                   where user_id = %s group by 1 order by 2 desc""",
                (user_id,),
            )
            tools = [
                {"tool": r[0], "sessions": r[1], "last": r[2].isoformat() if r[2] else None}
                for r in cur.fetchall()
            ]
    return {
        "user_id": user_id,
        "documents": docs,
        "conversations": convs,
        "tools_used": len(tools),
        "tools": tools,
        "by_kind": kinds,
        "images_generated": None,
        "note": "images_generated 暂无采集表；先返回 null，不编数字。",
    }


# ---------------- ideas / todos / ledger ----------------

def _new_id() -> str:
    return uuid.uuid4().hex[:20]


def _parse_dt(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def idea_add(user_id: str, title: str, body: str = "", priority: int = 2, parent_id: str = "",
             source_ai: str = "", task_id: str = "", run_log_ref: str = "") -> dict:
    title = (title or "").strip()
    if not title:
        raise ValueError("思路标题不能为空")
    if len(body or "") > 200:
        raise ValueError("单条思路 body ≤200 字（防噪音口径）")
    iid = _new_id()
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                """insert into mem.idea (id,user_id,title,body,status,priority,parent_id,
                     source_ai,task_id,run_log_ref)
                   values (%s,%s,%s,%s,'open',%s,nullif(%s,''),
                     nullif(%s,''),nullif(%s,''),nullif(%s,''))""",
                (iid, user_id, title, body or "", max(1, min(int(priority), 5)),
                 parent_id or "", source_ai or "", task_id or "", run_log_ref or ""),
            )
            # 重复提示（trgm 相似度，只提示不硬拦）
            cur.execute(
                """select title from mem.idea
                   where user_id=%s and body %% %s and similarity(body,%s) > 0.5
                   order by similarity(body,%s) desc limit 3""",
                (user_id, body or "", body or "", body or ""),
            )
            dup = [r[0] for r in cur.fetchall()]
        c.commit()
    out = {"ok": True, "id": iid, "title": title, "status": "open"}
    if dup:
        out["dup_hint"] = f"相似既有思路（仅提示不拦）：{dup}"
    return out


def idea_list(user_id: str, status: str = "", limit: int = 50,
              task_id: str = "", source_ai: str = "") -> dict:
    limit = max(1, min(limit, 100))
    sql = """select id,title,status,priority,decision,created_at,updated_at,
                    source_ai,task_id,run_log_ref
             from mem.idea where user_id = %s"""
    args = [user_id]
    if status:
        sql += " and status = %s"
        args.append(status)
    if task_id:
        sql += " and task_id = %s"
        args.append(task_id)
    if source_ai:
        sql += " and source_ai = %s"
        args.append(source_ai)
    sql += " order by updated_at desc limit %s"
    args.append(limit)
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(sql, args)
            rows = cur.fetchall()
    return {"count": len(rows), "ideas": [
        {"id": r[0], "title": r[1], "status": r[2], "priority": r[3],
         "decision": r[4], "created_at": r[5].isoformat() if r[5] else None,
         "updated_at": r[6].isoformat() if r[6] else None,
         "source_ai": r[7] or "", "task_id": r[8] or "", "run_log_ref": r[9] or ""}
        for r in rows
    ]}


def idea_breakdown(user_id: str, idea_id: str, steps: list[str]) -> dict:
    clean = [s.strip() for s in steps if str(s).strip()]
    if not clean:
        raise ValueError("至少给一个拆分步骤")
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute("select coalesce(max(seq),0) from mem.idea_step where idea_id = %s and user_id = %s", (idea_id, user_id))
            seq = cur.fetchone()[0]
            created = []
            for i, title in enumerate(clean, start=1):
                sid = _new_id()
                cur.execute(
                    """insert into mem.idea_step (id,idea_id,user_id,seq,title,status)
                       values (%s,%s,%s,%s,%s,'pending')""",
                    (sid, idea_id, user_id, seq + i, title),
                )
                created.append({"id": sid, "seq": seq + i, "title": title, "status": "pending"})
            cur.execute("update mem.idea set status = case when status='open' then 'planned' else status end, updated_at = now() where id=%s and user_id=%s", (idea_id, user_id))
        c.commit()
    return {"ok": True, "idea_id": idea_id, "steps": created}


def idea_decide(user_id: str, idea_id: str, decision: str, status: str = "planned") -> dict:
    if status not in {"planned", "executing", "review", "done"}:
        status = "planned"
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                """update mem.idea set decision=%s, decision_at=now(), status=%s, updated_at=now()
                   where id=%s and user_id=%s""",
                (decision or "", status, idea_id, user_id),
            )
            if cur.rowcount == 0:
                raise ValueError("思路不存在")
        c.commit()
    return {"ok": True, "idea_id": idea_id, "decision": decision, "status": status}


def idea_update(user_id: str, idea_id: str, status: str) -> dict:
    if status not in {"open", "planning", "planned", "executing", "review", "done"}:
        raise ValueError("非法状态")
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute("update mem.idea set status=%s, updated_at=now() where id=%s and user_id=%s", (status, idea_id, user_id))
            if cur.rowcount == 0:
                raise ValueError("思路不存在")
        c.commit()
    return {"ok": True, "idea_id": idea_id, "status": status}


def idea_steps(user_id: str, idea_id: str) -> dict:
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                """select id,seq,title,status from mem.idea_step
                   where idea_id=%s and user_id=%s order by seq""",
                (idea_id, user_id),
            )
            rows = cur.fetchall()
    return {"idea_id": idea_id, "steps": [
        {"id": r[0], "seq": r[1], "title": r[2], "status": r[3]} for r in rows
    ]}


def idea_to_todos(user_id: str, idea_id: str) -> dict:
    """思路步骤转待办：**统一写 growth.time_entry（经 todo_store）**，不再写 mem.todo。

    2026-11-18 定：mem.todo 是遗留表，第三个"待办"会造成数据分裂——
    MCP todo 工具早就改到 growth.time_entry 了，这里单独写 mem.todo 等于再开一个源。
    """
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                """select id,title from mem.idea_step
                   where idea_id=%s and user_id=%s and status='pending' order by seq""",
                (idea_id, user_id),
            )
            rows = cur.fetchall()
    created = []
    for step_id, title in rows:
        res = _todo_store.todo_add(
            user_id,
            title=title,
            detail="来自思路 " + str(idea_id) + " 的步骤 " + str(step_id),
            priority=2,
            source="idea:" + str(idea_id) + ":" + str(step_id),
            owner="ai",
        )
        created.append(res.get("id"))
    return {"ok": True, "created": len(created), "todo_ids": created}


from . import todo_store as _todo_store


def todo_add(user_id: str, title: str, detail: str = "", due_at: str = "",
             priority: int = 2, project: str = "", source: str = "",
             owner: str = "human") -> dict:
    return _todo_store.todo_add(user_id, title, detail, due_at, priority, project, source, owner)


def todo_list(user_id: str, status: str = "", limit: int = 50) -> dict:
    return _todo_store.todo_list(user_id, status, limit)


def todo_query(user_id: str, status: str = "", owner: str = "", priority: int | None = None,
               project: str = "", limit: int = 100) -> dict:
    return _todo_store.todo_query(user_id, status, owner, priority, project, limit)


def todo_update(user_id: str, todo_id: str, status: str = "", title: str = "",
                detail: str = "", due_at: str = "", priority: int | None = None,
                project: str = "") -> dict:
    return _todo_store.todo_update(user_id, todo_id, status, title, detail, due_at, priority, project)


def ledger_add(user_id: str, amount: float, note: str = "", category: str = "",
               occurred_at: str = "", merchant: str = "", currency: str = "CNY", source: str = "") -> dict:
    try:
        value = float(amount)
    except (TypeError, ValueError):
        raise ValueError("金额必须是数字")
    if value == 0:
        raise ValueError("金额不能为 0")
    lid = _new_id()
    when = _parse_dt(occurred_at) or datetime.now(timezone.utc)
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                """insert into mem.ledger (id,user_id,occurred_at,amount,currency,category,merchant,note,source)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (lid, user_id, when, value, currency or "CNY", category or "", merchant or "", note or "", source or ""),
            )
        c.commit()
    return {"ok": True, "id": lid, "amount": value, "currency": currency or "CNY",
            "occurred_at": when.isoformat(), "note": note}


def ledger_list(user_id: str, since: str = "", until: str = "", limit: int = 50) -> dict:
    limit = max(1, min(limit, 200))
    sql = """select id,occurred_at,amount,currency,category,merchant,note
             from mem.ledger where user_id = %s"""
    args = [user_id]
    if since:
        sql += " and occurred_at >= %s"; args.append(_parse_dt(since))
    if until:
        sql += " and occurred_at <= %s"; args.append(_parse_dt(until))
    sql += " order by occurred_at desc limit %s"; args.append(limit)
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(sql, args)
            rows = cur.fetchall()
    return {"count": len(rows), "entries": [
        {"id": r[0], "occurred_at": r[1].isoformat() if r[1] else None,
         "amount": float(r[2]), "currency": r[3], "category": r[4],
         "merchant": r[5], "note": r[6]}
        for r in rows
    ]}


def ledger_summary(user_id: str, period: str = "today") -> dict:
    period = (period or "today").lower()
    if period == "month":
        start = "date_trunc('month', now())"
    elif period == "all":
        start = "'1970-01-01'::timestamptz"
    else:
        start = "date_trunc('day', now())"
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                f"""select coalesce(sum(amount),0), count(*) from mem.ledger
                    where user_id=%s and occurred_at >= {start}""",
                (user_id,),
            )
            total, count = cur.fetchone()
            cur.execute(
                f"""select coalesce(nullif(category,''),'(未分类)'), sum(amount), count(*)
                    from mem.ledger where user_id=%s and occurred_at >= {start}
                    group by 1 order by 2 desc""",
                (user_id,),
            )
            by_cat = [{"category": r[0], "amount": float(r[1]), "count": r[2]} for r in cur.fetchall()]
    return {"period": period, "total": float(total), "count": count, "by_category": by_cat}


def related(user_id: str, node_id: str, depth: int = 1, limit: int = 20) -> dict:
    """Permission-aware neighbours in the public graph and the user's personal graph."""
    node_id = (node_id or "").strip()
    if not node_id:
        raise ValueError("node_id 不能为空")
    depth = max(1, min(int(depth), 2))
    limit = max(1, min(int(limit), 50))
    seen = {node_id}
    frontier = [node_id]
    found: list[dict] = []

    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            for level in range(1, depth + 1):
                if not frontier or len(found) >= limit:
                    break
                cur.execute(
                    """select src,dst,relation from mem.graph_edge
                       where visibility='public' and (src = any(%s) or dst = any(%s))""",
                    (frontier, frontier),
                )
                edges = cur.fetchall()
                cur.execute(
                    """select src,dst,relation from mem.edge
                       where user_id=%s and (src = any(%s) or dst = any(%s))""",
                    (user_id, frontier, frontier),
                )
                edges += cur.fetchall()
                nxt = []
                for src, dst, rel in edges:
                    other = dst if src in frontier else src
                    if not other or other in seen:
                        continue
                    seen.add(other)
                    nxt.append(other)
                    found.append({"id": other, "relation": rel, "depth": level,
                                  "scope": "personal" if other.startswith(("inbox/", "decisions/", "cloud/", "state/", "artifacts/")) else "public"})
                    if len(found) >= limit:
                        break
                frontier = nxt

            ids = [x["id"] for x in found]
            titles: dict[str, str] = {}
            kinds: dict[str, str] = {}
            if ids:
                cur.execute("select id,title,kind from mem.graph_node where id = any(%s)", (ids,))
                for nid, title, kind in cur.fetchall():
                    titles[nid] = title or ""
                    kinds[nid] = kind or ""
                cur.execute("select path,title from mem.doc where user_id=%s and path = any(%s)", (user_id, ids))
                for path, title in cur.fetchall():
                    titles[path] = title or ""
                    kinds[path] = "doc"
            for item in found:
                item["title"] = titles.get(item["id"], "")
                item["kind"] = kinds.get(item["id"], "")
    # 统一可见性：被 supersede 的旧条不许以「相关记忆」的身份回来（改口径后还在推旧口径）。
    found = [f for f in found if _visibility.is_visible(str(f.get("id") or ""))]
    return {"node_id": node_id, "depth": depth, "count": len(found), "related": found}


# ---------------- entitlements / access / quotas ----------------

ADMIN_USERS = {u.strip() for u in (os.getenv("MEM_ADMIN_USERS", "owner") or "").split(",") if u.strip()}


def _period_key(period: str) -> str:
    now = datetime.now()
    if period == "month":
        return now.strftime("%Y-%m")
    if period == "total":
        return "all"
    return now.strftime("%Y-%m-%d")


def _plan_of(cur, user_id: str) -> tuple[str, str | None]:
    cur.execute(
        """select plan, period_end from mem.subscription
           where user_id=%s and status='active'
             and (period_end is null or period_end > now())
           order by period_end desc nulls first limit 1""",
        (user_id,),
    )
    row = cur.fetchone()
    if row:
        return row[0], row[1].isoformat() if row[1] else None
    return "free", None


def entitlements(user_id: str) -> dict:
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            plan, expires = _plan_of(cur, user_id)
            cur.execute("select capability, limit_value, period from mem.plan_entitlement where plan=%s", (plan,))
            caps: dict[str, object] = {}
            for capability, limit, period in cur.fetchall():
                if limit is None:
                    caps[capability] = {"allowed": True, "limit": None, "used": None, "period": period}
                    continue
                pk = _period_key(period)
                cur.execute(
                    "select used from mem.usage_counter where user_id=%s and metric=%s and period=%s",
                    (user_id, capability, pk),
                )
                used = cur.fetchone()
                caps[capability] = {"allowed": (used[0] if used else 0) < limit,
                                    "limit": limit, "used": used[0] if used else 0, "period": period}
    return {"user_id": user_id, "plan": plan, "expires_at": expires, "capabilities": caps}


def check_access(user_id: str, content_type: str, content_id: str, region: str = "") -> dict:
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            plan, expires = _plan_of(cur, user_id)
            cur.execute(
                """select visibility, region, paywall, teaser, owner_user_id
                   from mem.content_policy where content_type=%s and content_id=%s""",
                (content_type, content_id),
            )
            row = cur.fetchone()
            policy = {
                "visibility": row[0] if row else "public",
                "region": (region or (row[1] if row else "cn")),
                "paywall": row[2] if row else "free",
                "teaser": row[3] if row else "title",
                "owner_user_id": row[4] if row else None,
            }
            cur.execute(
                """select grant_type from mem.content_grant
                   where user_id=%s and content_type=%s and content_id=%s
                     and (expires_at is null or expires_at > now())""",
                (user_id, content_type, content_id),
            )
            grant = cur.fetchone()
            cur.execute("select capability, limit_value from mem.plan_entitlement where plan=%s", (plan,))
            caps = {r[0]: r[1] for r in cur.fetchall()}

    if user_id in ADMIN_USERS:
        return {"allowed": True, "reason": "admin", "plan": plan, "policy": policy}
    if grant:
        if grant[0] == "deny":
            return {"allowed": False, "reason": "denied", "plan": plan, "policy": policy}
        return {"allowed": True, "reason": "grant", "plan": plan, "policy": policy}
    if policy["owner_user_id"] and policy["owner_user_id"] == user_id:
        return {"allowed": True, "reason": "owner", "plan": plan, "policy": policy}
    if policy["visibility"] == "denied":
        return {"allowed": False, "reason": "denied", "plan": plan, "policy": policy}
    if policy["visibility"] == "login" and user_id:
        return {"allowed": True, "reason": "login", "plan": plan, "policy": policy}
    if policy["visibility"] == "vip" and plan not in {"vip", "team"}:
        return {"allowed": False, "reason": "vip_required", "plan": plan, "policy": policy,
                "upgrade": {"plan": "vip"}}
    if policy["region"] == "overseas" and not caps.get("read_overseas"):
        return {"allowed": False, "reason": "vip_required", "plan": plan, "policy": policy,
                "upgrade": {"plan": "vip"}}
    if policy["paywall"] == "vip" and plan not in {"vip", "team"}:
        return {"allowed": False, "reason": "vip_required", "plan": plan, "policy": policy,
                "upgrade": {"plan": "vip"}}
    needs_vip = policy["visibility"] == "vip" or policy["paywall"] == "vip" or policy["region"] == "overseas"
    return {"allowed": True, "reason": "vip" if needs_vip else "public", "plan": plan, "policy": policy}


def consume(user_id: str, metric: str, amount: int = 1) -> dict:
    amount = max(1, min(int(amount), 100))
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            plan, _ = _plan_of(cur, user_id)
            cur.execute(
                "select limit_value, period from mem.plan_entitlement where plan=%s and capability=%s",
                (plan, metric),
            )
            row = cur.fetchone()
            if not row:
                return {"allowed": True, "metric": metric, "plan": plan, "limit": None, "used": None}
            limit, period = row
            pk = _period_key(period)
            if limit is None:
                cur.execute(
                    """insert into mem.usage_counter (user_id,metric,period,used) values (%s,%s,%s,%s)
                       on conflict (user_id,metric,period) do update set used=mem.usage_counter.used+%s
                       returning used""",
                    (user_id, metric, pk, amount, amount),
                )
                used = cur.fetchone()[0]
                c.commit()
                return {"allowed": True, "metric": metric, "plan": plan, "limit": None, "used": used}
            cur.execute(
                """insert into mem.usage_counter (user_id,metric,period,used) values (%s,%s,%s,%s)
                   on conflict (user_id,metric,period) do update set used=mem.usage_counter.used+%s
                   returning used""",
                (user_id, metric, pk, amount, amount),
            )
            used = cur.fetchone()[0]
            if used > limit:
                cur.execute(
                    "update mem.usage_counter set used=used-%s where user_id=%s and metric=%s and period=%s",
                    (amount, user_id, metric, pk),
                )
                c.commit()
                return {"allowed": False, "reason": "quota_exceeded", "metric": metric,
                        "plan": plan, "limit": limit, "used": used - amount, "period": pk,
                        "upgrade": {"plan": "vip"}}
            c.commit()
            return {"allowed": True, "metric": metric, "plan": plan, "limit": limit,
                    "used": used, "remaining": limit - used, "period": pk}


# ---------------- unified queue ----------------

QUEUE_STATUS = {"pending", "processing", "ready", "failed", "skipped", "canceled"}


def queue_add(user_id: str, source_type: str, source_id: str, title: str,
              summary: str = "", priority: int = 2, tags: list[str] | None = None) -> dict:
    source_type = (source_type or "").strip()
    source_id = (source_id or "").strip()
    if not source_type or not source_id:
        raise ValueError("source_type 和 source_id 不能为空")
    iid = _new_id()
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                """insert into mem.queue_item
                   (id,user_id,source_type,source_id,title,summary,status,priority,score,tags,meta)
                   values (%s,%s,%s,%s,%s,%s,'pending',%s,50,%s,'{}')
                   on conflict (user_id,source_type,source_id) do update
                     set title=excluded.title, summary=excluded.summary,
                         priority=excluded.priority, tags=excluded.tags, updated_at=now()
                   returning id""",
                (iid, user_id, source_type, source_id, title or "", summary or "",
                 max(1, min(int(priority), 5)), tags or []),
            )
            rid = cur.fetchone()[0]
        c.commit()
    # 事件驱动管线（A2）：queue_item 入队即生成 agent_job；失败不影响入队本身。
    try:
        from . import agent_pipeline
        agent_pipeline.enqueue_from_queue_item(
            {"user_id": user_id, "source_type": source_type, "source_id": source_id,
             "title": title or "", "summary": summary or "", "priority": priority},
            user_id)
    except Exception:
        pass
    return {"ok": True, "id": rid}


def queue_list(user_id: str, status: str = "", source_type: str = "", limit: int = 50) -> dict:
    limit = max(1, min(limit, 200))
    sql = """select id,source_type,source_id,title,status,priority,score,summary,created_at
             from mem.queue_item where user_id=%s"""
    args = [user_id]
    if status:
        sql += " and status=%s"; args.append(status)
    if source_type:
        sql += " and source_type=%s"; args.append(source_type)
    sql += " order by priority asc, score desc nulls last, created_at asc limit %s"
    args.append(limit)
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(sql, args)
            rows = cur.fetchall()
    return {"count": len(rows), "items": [
        {"id": r[0], "source_type": r[1], "source_id": r[2], "title": r[3],
         "status": r[4], "priority": r[5], "score": float(r[6]) if r[6] is not None else None,
         "summary": r[7], "created_at": r[8].isoformat() if r[8] else None}
        for r in rows
    ]}


def queue_update(user_id: str, item_id: str, status: str = "", priority: int | None = None) -> dict:
    fields, args = [], []
    if status:
        if status not in QUEUE_STATUS:
            raise ValueError("非法状态")
        fields.append("status=%s"); args.append(status)
        if status in {"ready", "failed", "skipped", "canceled"}:
            fields.append("processed_at=now()")
    if priority is not None:
        fields.append("priority=%s"); args.append(max(1, min(int(priority), 5)))
    if not fields:
        raise ValueError("没有要更新的字段")
    fields.append("updated_at=now()")
    args += [item_id, user_id]
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(f"update mem.queue_item set {', '.join(fields)} where id=%s and user_id=%s", args)
            if cur.rowcount == 0:
                raise ValueError("队列项不存在")
        c.commit()
    return {"ok": True, "id": item_id}


def queue_stats(user_id: str) -> dict:
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute("select status,count(*) from mem.queue_item where user_id=%s group by 1", (user_id,))
            by_status = {r[0]: r[1] for r in cur.fetchall()}
            cur.execute("select source_type,count(*) from mem.queue_item where user_id=%s group by 1", (user_id,))
            by_source = {r[0]: r[1] for r in cur.fetchall()}
    return {"user_id": user_id, "total": sum(by_status.values()),
            "by_status": by_status, "by_source": by_source}


# ---------------- prompt templates ----------------

def prompt_list(source_type: str = "") -> dict:
    sql = "select key,version,source_type,title,description,enabled from mem.prompt_template"
    args = []
    if source_type:
        sql += " where source_type=%s"; args.append(source_type)
    sql += " order by source_type,key,version desc"
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(sql, args)
            rows = cur.fetchall()
    return {"count": len(rows), "prompts": [
        {"key": r[0], "version": r[1], "source_type": r[2], "title": r[3],
         "description": r[4], "enabled": r[5]} for r in rows
    ]}


def prompt_get(key: str, version: int | None = None) -> dict:
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            if version:
                cur.execute("select key,version,source_type,title,description,template,output_schema,model,temperature from mem.prompt_template where key=%s and version=%s", (key, version))
            else:
                cur.execute("select key,version,source_type,title,description,template,output_schema,model,temperature from mem.prompt_template where key=%s order by version desc limit 1", (key,))
            row = cur.fetchone()
    if not row:
        raise ValueError("内容不能为空")
    return {"key": row[0], "version": row[1], "source_type": row[2], "title": row[3],
            "description": row[4], "template": row[5], "output_schema": row[6],
            "model": row[7], "temperature": float(row[8]) if row[8] is not None else None}


def prompt_upsert(key: str, source_type: str, title: str, description: str, template: str,
                  output_schema: dict | None = None, model: str = "", temperature: float = 0.2,
                  enabled: bool = True) -> dict:
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute("select coalesce(max(version),0) from mem.prompt_template where key=%s", (key,))
            version = int(cur.fetchone()[0]) + 1
            if enabled:
                cur.execute("update mem.prompt_template set enabled=false where key=%s", (key,))
            cur.execute(
                """insert into mem.prompt_template
                   (key,version,source_type,title,description,template,output_schema,model,temperature,enabled)
                   values (%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s)""",
                (key, version, source_type, title, description, template,
                 json.dumps(output_schema or {}, ensure_ascii=False), model or "",
                 temperature, enabled),
            )
        c.commit()
    return prompt_get(key, version)


# ---------------- conversation transcript ----------------

def _ms(value: str, default: int | None = None) -> int | None:
    text = (value or "").strip().lower()
    if not text:
        return default
    if text.isdigit():
        return int(text)
    now = datetime.now().astimezone()
    if text in {"today", "??"}:
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return int(start.timestamp() * 1000)
    if text in {"yesterday", "??"}:
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return int((start.timestamp() - 86400) * 1000)
    m = re.fullmatch(r"(\d+)\s*([hdm])", text)
    if m:
        n = int(m.group(1))
        unit = {"h": 3600, "d": 86400, "m": 60}[m.group(2)]
        return int((now.timestamp() - n * unit) * 1000)
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return int(dt.timestamp() * 1000)
    except ValueError:
        return default


def conv_list(since: str = "24h", until: str = "", source: str = "", limit: int = 50) -> dict:
    start = _ms(since, 0) or 0
    end = _ms(until, None)
    limit = max(1, min(int(limit), 200))
    sql = """select c.id,c.source,c.title,c.updated_at,
                    c.message_count + (select count(*) from mem.live_event l
                       where l.conversation_id=c.id and l.reconciled_at is null) mc,
                    (select count(*) from mem.live_event l
                       where l.conversation_id=c.id and l.reconciled_at is null) unrec,
                    coalesce((select l.text from mem.live_event l
                       where l.conversation_id=c.id and l.reconciled_at is null and l.role='user'
                       order by l.created_at desc limit 1), c.snippet) last_user
             from mem.conv c where c.updated_at >= to_timestamp(%s)"""
    args: list = [start / 1000.0]
    if end:
        sql += " and c.updated_at <= to_timestamp(%s)"
        args.append(end / 1000.0)
    if source:
        sql += " and c.source=%s"
        args.append(source)
    sql += " order by c.updated_at desc limit %s"
    args.append(limit)
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(sql, args)
            rows = cur.fetchall()
    out = []
    for r in rows:
        updated = r[3].astimezone().isoformat() if r[3] else None
        out.append({"id": r[0], "source": r[1], "title": r[2] or "",
                    "updated_at": updated,
                    "last_synced_at": updated,
                    "message_count": r[4],
                    "unreconciled": r[5],
                    "sync_status": "live" if r[5] else "reconciled",
                    "last_user": (r[6] or "")[:300]})
    return {"count": len(out), "conversations": out,
            "reconcile_note": "unreconciled 是 live_event 里尚未回填到 conv_message 的增量消息；"
                              "message_count 只统计已对账部分，可能为 0 或偏小，读取/检索不丢。"}


def conv_get(conv_id: str, since: str = "", until: str = "", limit: int = 100,
             offset: int = 0, compact: bool = False, keyword: str = "",
             max_chars: int = 20000) -> dict:
    start = _ms(since, None)
    end = _ms(until, None)
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))
    max_chars = max(200, min(int(max_chars), 100000))
    kw = (keyword or "").strip()
    conds = []
    args: list = [conv_id]
    if start:
        conds.append("created_at >= to_timestamp(%s)")
        args.append(start / 1000.0)
    if end:
        conds.append("created_at <= to_timestamp(%s)")
        args.append(end / 1000.0)
    if kw:
        conds.append("text ilike %s")
        args.append(_like(kw))
    extra = (" and " + " and ".join(conds)) if conds else ""
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute("select id,source,title,updated_at,message_count from mem.conv where id=%s", (conv_id,))
            meta = cur.fetchone()
            if not meta:
                raise ValueError("参数不合法")
            cur.execute(
                f"""select
                      (select count(*) from mem.conv_message_all where conversation_id=%s{extra})
                    + (select count(*) from mem.live_event
                       where conversation_id=%s and reconciled_at is null{extra})""",
                [conv_id, *args[1:], conv_id, *args[1:]],
            )
            total = int(cur.fetchone()[0])
            cur.execute(
                f"""select seq,role,created_at,text,synced_at from (
                      select seq,role,created_at,text,synced_at,omni_id ord
                      from mem.conv_message_all where conversation_id=%s{extra}
                      union all
                      select seq,role,created_at,text,received_at as synced_at,id ord
                      from mem.live_event
                      where conversation_id=%s and reconciled_at is null{extra}
                    ) u order by seq asc, created_at asc, ord asc limit %s offset %s""",
                [conv_id, *args[1:], conv_id, *args[1:], limit, offset],
            )
            rows = cur.fetchall()
            cur.execute(
                """select
                     (select max(synced_at) from mem.conv_message where conversation_id=%s),
                     (select max(received_at) from mem.live_event
                        where conversation_id=%s and reconciled_at is null),
                     (select count(*) from mem.live_event
                        where conversation_id=%s and reconciled_at is null)""",
                (conv_id, conv_id, conv_id),
            )
            synced_seen, live_seen, unreconciled = cur.fetchone()
    stamps = [s for s in (synced_seen, live_seen, meta[3]) if s]
    last_synced = max(stamps).astimezone().isoformat() if stamps else None
    messages = []
    for r in rows:
        text = r[3] or ""
        at = r[2].astimezone().isoformat() if r[2] else None
        chars = len(text)
        shown = text
        if compact:
            shown = _snippet_around(text, kw, 140) if kw else _snippet(text, 320)
        else:
            shown = text[:max_chars]
        messages.append({
            "seq": r[0],
            "role": r[1],
            "at": at,
            "text": shown,
            "chars": chars,
            "truncated": chars > len(shown),
            "synced_at": r[4].astimezone().isoformat() if r[4] else None,
            "anchor": _anchor("mem.conv", conv_id, r[0], at),
        })
    return {"id": meta[0], "source": meta[1], "title": meta[2] or "",
            "updated_at": meta[3].astimezone().isoformat() if meta[3] else None,
            "last_synced_at": last_synced,
            "sync_status": "live" if unreconciled else "reconciled",
            "unreconciled": unreconciled,
            "message_count": meta[4] or 0,
            "reconcile": {
                "status": "live" if unreconciled else "reconciled",
                "unreconciled": unreconciled,
                "reconciled_message_count": meta[4] or 0,
                "note": ("unreconciled=%d 是 live_event 里尚未回填到 conv_message 的增量消息；"
                         "它们已计入 total/messages，读取和检索不丢。mem.conv.message_count "
                         "只统计已对账部分，所以可能为 0 或偏小，不代表会话是空的。"
                         % unreconciled),
            },
            "keyword": kw, "compact": bool(compact), "max_chars": max_chars,
            "total": total, "offset": offset, "returned": len(messages),
            "backend": "pg", "messages": messages}


def _conv_terms(keyword: str, cap: int = 12) -> list[str]:
    """会话内检索词：整串优先，再补 4-gram。

    为什么不是 2-gram：pg_trgm 的 GIN 索引至少要 3 个字符才能抽 trigram；
    2 字词只能全表扫（实测「三家」7s、「合参」11s）。4-gram 既能吃索引，
    又能覆盖「伤寒论三家合参笔记」里真正的「三家合参」。
    """
    raw = (keyword or "").strip()
    if not raw:
        return []
    out: list[str] = []
    for candidate in (raw, re.sub(r"\.(?:pdf|md|docx?|xlsx?|pptx?|txt)$", "", raw, flags=re.I)):
        if candidate and len(candidate) >= 2 and candidate not in out:
            out.append(candidate)
    for part in _TERM_SPLIT.split(raw):
        if len(part) >= 3 and part not in out:
            out.append(part)
    for run in _CJK_RUN.findall(raw):
        if len(run) <= 3:
            if len(run) == 3 and run not in out:
                out.append(run)
            continue
        for i in range(len(run) - 3):
            gram = run[i:i + 4]
            if gram not in out:
                out.append(gram)
    return out[:cap]


_SEMANTIC_GROUPS = (
    ("改成", "改为", "换成", "切换", "调整为", "改到", "改成"),
    ("决定", "拍板", "定了", "定稿", "结论", "采用", "选择", "最终"),
    ("停用", "废弃", "撤掉", "不要", "下线", "删除"),
    ("上线", "发布", "部署", "落地", "生效"),
    ("问题", "报错", "失败", "超时", "修复", "修好"),
)
_DECISION_RE = re.compile(r"(决定|拍板|定了|定稿|最终|结论|采用|就按|改成|改为|切换|调整为)")
_CODE_MARKERS = ("```", "select ", "insert ", "update ", "create table", "| ---",
                 "cms_", "curl ", "python ", "git ")


def _looks_like_code(low: str) -> bool:
    return sum(1 for marker in _CODE_MARKERS if marker in low) >= 2


def _char_cosine(a: str, b: str) -> float:
    """字符 2-gram 余弦：中文短查询的模糊相似，比纯词命中多一点「像不像」。"""
    def grams(text: str) -> dict[str, int]:
        t = re.sub(r"\s+", "", (text or "").lower())
        if len(t) < 2:
            return {t: 1} if t else {}
        out: dict[str, int] = {}
        for i in range(len(t) - 1):
            g = t[i:i + 2]
            out[g] = out.get(g, 0) + 1
        return out
    ga, gb = grams(a), grams(b)
    if not ga or not gb:
        return 0.0
    dot = sum(v * gb.get(k, 0) for k, v in ga.items())
    na = math.sqrt(sum(v * v for v in ga.values()))
    nb = math.sqrt(sum(v * v for v in gb.values()))
    return dot / (na * nb) if na and nb else 0.0


def _semantic_profile(query: str) -> dict[str, Any]:
    q = (query or "").lower()
    groups = [g for g in _SEMANTIC_GROUPS if any(w.lower() in q for w in g)]
    entities = [e for e in re.findall(r"[A-Za-z][A-Za-z0-9_.\-]{2,}", query or "")]
    expanded = _expand_synonyms([query] if query else [])
    return {"groups": groups, "entities": list(dict.fromkeys(entities))[:8],
            "expanded": [t for t in expanded if t != query][:12],
            "decision_intent": any(g in groups for g in (_SEMANTIC_GROUPS[0], _SEMANTIC_GROUPS[1], _SEMANTIC_GROUPS[2])),
            "query_text": query}


def _semantic_score(text: str, profile: dict[str, Any], role: str = "") -> float:
    if os.getenv("MEM_SEMANTIC", "1").strip().lower() in ("0", "off", "false", "no"):
        return 0.0
    low = (text or "").lower()
    if not low:
        return 0.0
    score = 0.0
    for group in profile.get("groups") or []:
        if any(w.lower() in low for w in group):
            score += 0.30
    hits = sum(1 for t in profile.get("expanded") or [] if t.lower() in low)
    score += min(0.25, 0.06 * hits)
    score += 0.20 * _char_cosine(profile.get("query_text") or "", low)
    if profile.get("entities") and any(e.lower() in low for e in profile["entities"]):
        score += 0.25
    # 决策/变更意图：有「决定/改成/拍板」等结论句的优先；代码块降权。
    if profile.get("decision_intent"):
        if _DECISION_RE.search(low):
            score += 0.30
        # 关键：决策词要离实体近（「改成 cms_book」），别让一篇长表结构里
        # 恰好同时出现「改成」和 cms_book 就抢到语义分。
        for entity in profile.get("entities") or []:
            pos = low.find(entity.lower())
            if pos >= 0 and _DECISION_RE.search(
                    low[max(0, pos - 120):pos + len(entity) + 120]):
                score += 0.25
                break
        if _looks_like_code(low):
            score -= 0.25
        if role == "user" and any(w in low for w in ("改成", "改为", "切换", "决定")):
            score += 0.08
    return max(0.0, min(1.0, score))


_CONV_SEARCH_SCOPES = ("recent", "history", "all")


def _conv_scope_source(scope: str) -> str:
    """conv_search 的消息源表（审计 L4 / P1-1，2026-12-09）。

    recent（默认）只查主表 mem.conv_message：默认检索不再扫 back.conv_message
    （137,756 行 / 286MB，与主表 omni_id 交集 0），conv_search 扫描量 -74.5%。
    history/all 走 mem.conv_message_all（含 back 历史段），需要 12-05 之前的
    历史时显式传 scope='history'。返回值经白名单校验后插值，不接受裸用户串。
    """
    s = (scope or "recent").strip().lower()
    if s not in _CONV_SEARCH_SCOPES:
        raise ValueError(f"scope 只能是 {'/'.join(_CONV_SEARCH_SCOPES)}，收到 {scope!r}")
    return "mem.conv_message_all" if s in ("history", "all") else "mem.conv_message"


def conv_search(keyword: str, conv_id: str = "", since: str = "", until: str = "",
                limit: int = 20, context: int = 1, user_id: str = "owner",
                max_chars: int = 400, max_total_chars: int = 24000,
                scope: str = "recent") -> dict:
    """会话内关键词检索：返回 seq/role/at/上下文/片段，可直接定位到某条消息。

    P0（2026-11-19 WorkBuddy 首次接入）：之前只能 conv_get 整段翻页，5157 条消息
    找关键决策要导出 3MB+ 再本地 grep。这里按 user_id 隔离，不跨用户。

    scope（审计 L4 / P1-1）：recent=默认，只扫主表 mem.conv_message（不碰 back
    历史段）；history=显式查 12-05 之前的历史（走 mem.conv_message_all，含
    back.conv_message）；all 是 history 的别名。
    """
    kw = (keyword or "").strip()
    if not kw:
        raise ValueError("keyword 不能为空")
    limit = max(1, min(int(limit), 50))
    context = max(0, min(int(context), 3))
    max_chars = max(80, min(int(max_chars), 2000))
    max_total_chars = max(4000, min(int(max_total_chars), 60000))
    start = _ms(since, None)
    end = _ms(until, None)
    terms = _conv_terms(kw)
    if not terms:
        return {"keyword": kw, "count": 0, "matches": [], "conversations": [], "hint": "keyword 不能为空"}
    msg_source = _conv_scope_source(scope)

    base_where = ["c.user_id = %s"]
    base_args: list[Any] = [user_id]
    if conv_id:
        base_where.append("m.conversation_id = %s")
        base_args.append(conv_id)
    if start:
        base_where.append("m.created_at >= to_timestamp(%s)")
        base_args.append(start / 1000.0)
    if end:
        base_where.append("m.created_at <= to_timestamp(%s)")
        base_args.append(end / 1000.0)

    # 每个词单独查（单 pattern 才能吃到 trgm GIN 索引；OR 多词会让 PG 退化成 seq scan，
    # 实测 26s → 单 pattern 0.1s）。合并去重后在 Python 里按命中词数精排。
    seen: dict[tuple[Any, ...], dict[str, Any]] = {}
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            for term in terms:
                where = [*base_where, "m.text ilike %s"]
                args = [*base_args, _like(term), 200]
                cur.execute(
                    f"""
                    select m.conversation_id, m.seq, m.role, m.created_at, m.text,
                           m.synced_at, c.source, c.title, c.updated_at, c.message_count
                      from (
                            select conversation_id, seq, role, created_at, text, synced_at
                              from {msg_source}
                            union all
                            select conversation_id, seq, role, created_at, text, received_at as synced_at
                              from mem.live_event where reconciled_at is null
                           ) m
                      join mem.conv c on c.id = m.conversation_id
                     where {' and '.join(where)}
                     order by m.created_at desc
                     limit %s
                    """,
                    args,
                )
                for row in cur.fetchall():
                    key = (row[0], row[1], row[3], (row[4] or "")[:80])
                    seen.setdefault(key, {"row": row, "terms": set()})["terms"].add(term)
                # 够用了就停：长 query 会生成多个 4-gram，没必要每个都远程扫一遍。
                if len(seen) >= max(limit * 4, 24):
                    break

    part_terms = {p for p in _TERM_SPLIT.split(kw) if p}
    profile = _semantic_profile(kw)
    matches: list[dict[str, Any]] = []
    for hit in seen.values():
        row, matched = hit["row"], sorted(hit["terms"])
        text = row[4] or ""
        low = text.lower()
        matched = [t for t in matched if t.lower() in low]
        if not matched:
            continue
        at = row[3].astimezone().isoformat() if row[3] else None
        conv = row[0]
        weight = sum(3 if t == kw else (2 if t in part_terms else 1) for t in matched)
        literal = min(1.0, weight / max(1.0, 3.0 * len(matched)))
        semantic = _semantic_score(text, profile, role=row[2])
        score = 0.6 * literal + 0.4 * semantic
        matches.append({
            "scope": "personal",
            "type": "message",
            "conversation_id": conv,
            "source": row[6],
            "title": row[7] or "",
            "updated_at": row[8].astimezone().isoformat() if row[8] else None,
            "last_synced_at": row[8].astimezone().isoformat() if row[8] else None,
            "message_count": row[9],
            "seq": row[1],
            "role": row[2],
            "at": at,
            "anchor": _anchor("mem.conv", conv, row[1], at),
            "snippet": _snippet_around(text, kw if kw.lower() in low else matched[0],
                                       max(40, max_chars // 2))[:max_chars],
            "matched_terms": matched[:8],
            "literal_score": round(literal, 4),
            "semantic_score": round(semantic, 4),
            "score": round(score, 4),
            "synced_at": row[5].astimezone().isoformat() if row[5] else None,
        })
    matches.sort(key=lambda m: (m["score"], m["updated_at"] or "", m["seq"]), reverse=True)

    # 两段式：先取 2 倍候选，补上下文后用「邻近消息」再算一次语义分，再定最终 limit。
    candidates = matches[:max(limit * 2, limit)]
    if context > 0:
        _attach_contexts(candidates, context, max_chars=max_chars, scope=scope)
        for match in candidates:
            ctx_text = " ".join(c.get("text", "") for c in match.get("context") or [])
            if ctx_text:
                ctx_sem = _semantic_score(ctx_text, profile)
                match["semantic_score"] = round(
                    min(1.0, match["semantic_score"] * 0.8 + ctx_sem * 0.2), 4
                )
                match["score"] = round(
                    0.6 * match["literal_score"] + 0.4 * match["semantic_score"], 4
                )
        candidates.sort(key=lambda m: (m["score"], m["updated_at"] or "", m["seq"]), reverse=True)
    matches = candidates[:limit]

    # 输出预算：context[] 和 snippet 都按 max_chars 截，总字符超 max_total_chars 时
    # 从后往前丢上下文（保留命中本身和 anchor），并显式标记 truncated。
    used = 0
    output_truncated = False
    for match in matches:
        keep = []
        for item in match.get("context") or []:
            if used + len(item.get("text", "")) > max_total_chars:
                output_truncated = True
                break
            keep.append(item)
            used += len(item.get("text", ""))
        if len(keep) < len(match.get("context") or []):
            output_truncated = True
        match["context"] = keep
        used += len(match.get("snippet", ""))
    output_chars = used

    conversations: dict[str, dict[str, Any]] = {}
    for match in matches:
        item = conversations.setdefault(match["conversation_id"], {
            "id": match["conversation_id"],
            "source": match["source"],
            "title": match["title"],
            "updated_at": match["updated_at"],
            "last_synced_at": match["last_synced_at"],
            "message_count": match["message_count"],
            "hits": 0,
            "best_score": 0.0,
        })
        item["hits"] += 1
        item["best_score"] = max(item["best_score"], match["score"])
    return {
        "keyword": kw,
        "scope": (scope or "recent").strip().lower(),
        "count": len(matches),
        "matches": matches,
        "conversations": list(conversations.values()),
        "max_chars": max_chars,
        "max_total_chars": max_total_chars,
        "output_chars": output_chars,
        "truncated": output_truncated,
        "scoring": {
            "mode": "literal+semantic",
            "literal_weight": 0.6,
            "semantic_weight": 0.4,
            "semantic_mode": "intent + synonym + char-ngram + neighbor-context (no embedding channel)",
            "switch": "MEM_SEMANTIC=0 回退纯字面",
        },
        "hint": "拿 match.anchor / conversation_id+seq 就能回溯；要更多上下文用 conv_get(conv_id, compact=True)。",
    }


def _attach_contexts(matches: list[dict[str, Any]], radius: int = 1,
                     max_chars: int = 400, scope: str = "recent") -> None:
    """一次把同一会话的多个命中窗口查完，避免 5 条命中发 5 次远程查询。

    scope 与 conv_search 对齐：recent 只查主表，history 查含 back 的全量视图，
    否则历史段命中的上下文会丢。
    """
    msg_source = _conv_scope_source(scope)
    groups: dict[str, set[int]] = {}
    for match in matches:
        seq = int(match.get("seq") or 0)
        if seq <= 0:
            continue
        groups.setdefault(match["conversation_id"], set()).update(
            range(seq - radius, seq + radius + 1)
        )
    buckets: dict[str, dict[int, list[dict[str, Any]]]] = {}
    for conv_id, seqs in groups.items():
        wanted = sorted(s for s in seqs if s > 0)
        if not wanted:
            continue
        with _conn(MEM_DSN) as c:
            with c.cursor() as cur:
                cur.execute(
                    f"""select seq, role, created_at, text, synced_at from (
                          select seq, role, created_at, text, synced_at from {msg_source}
                           where conversation_id=%s and seq = any(%s)
                          union all
                          select seq, role, created_at, text, received_at as synced_at
                            from mem.live_event
                           where conversation_id=%s and reconciled_at is null and seq = any(%s)
                        ) u order by seq asc, created_at asc limit 60""",
                    (conv_id, wanted, conv_id, wanted),
                )
                rows = cur.fetchall()
        bucket: dict[int, list[dict[str, Any]]] = {}
        seen: set[tuple[int, str, str]] = set()
        for row in rows:
            # live_event 与 conv_message 可能有同一条消息的两份副本；按 seq+role+正文去重。
            key = (row[0], row[1], (row[3] or "")[:120])
            if key in seen:
                continue
            seen.add(key)
            at = row[2].astimezone().isoformat() if row[2] else None
            bucket.setdefault(row[0], []).append({
                "seq": row[0], "role": row[1], "at": at,
                "text": _snippet(row[3], max_chars),
                "anchor": _anchor("mem.conv", conv_id, row[0], at),
                "synced_at": row[4].astimezone().isoformat() if row[4] else None,
            })
        buckets[conv_id] = bucket
    for match in matches:
        seq = int(match.get("seq") or 0)
        bucket = buckets.get(match["conversation_id"], {})
        context = [
            item
            for s in range(seq - radius, seq + radius + 1)
            for item in bucket.get(s, [])
        ]
        # 同一 seq 可能有多角色副本；只保留前后 2*radius+1 条，避免输出膨胀。
        match["context"] = context[: 2 * radius + 1]



# ---------------- live turn capture ----------------

def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest()


def ingest_event(source: str, conversation_id: str, role: str, text: str,
                 title: str = "", seq: int | None = None, created_at: str = "",
                 event_id: str = "", meta: dict | None = None) -> dict:
    """Insert one turn boundary event immediately; safe to call on every prompt/answer."""
    source = (source or "unknown").strip()[:64]
    conversation_id = (conversation_id or "").strip()
    if not conversation_id:
        raise ValueError("conversation_id 不能为空")
    role = (role or "user").strip().lower()
    if role not in {"user", "assistant", "system", "tool"}:
        raise ValueError("role ??? user/assistant/system/tool")
    text = (text or "").replace("\x00", "")
    if not text.strip():
        raise ValueError("text 不能为空")
    stamp = _ms(created_at, None)
    created = datetime.fromtimestamp(stamp / 1000, tz=timezone.utc) if stamp else datetime.now(timezone.utc)
    event_id = (event_id or "").strip() or _digest(
        f"{source}|{conversation_id}|{role}|{created.isoformat()}|{text}"
    )
    content_hash = _digest(text)
    snippet = text.strip().replace("\n", " ")[:300]
    conv_hash = _digest(f"{title}|{role}|{snippet}")

    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute("select id from mem.live_event where event_id=%s", (event_id,))
            if cur.fetchone():
                cur.execute(
                    """select coalesce(c.message_count,0) +
                              (select count(*) from mem.live_event l
                               where l.conversation_id=c.id and l.reconciled_at is null)
                       from mem.conv c where c.id=%s""",
                    (conversation_id,),
                )
                row = cur.fetchone()
                return {"ok": True, "duplicate": True, "event_id": event_id,
                        "conversation_id": conversation_id,
                        "message_count": row[0] if row else 0}

            if seq is None:
                cur.execute(
                    """select greatest(
                         coalesce((select max(seq) from mem.conv_message where conversation_id=%s),0),
                         coalesce((select max(seq) from mem.live_event where conversation_id=%s),0)
                       ) + 1""",
                    (conversation_id, conversation_id),
                )
                seq = int(cur.fetchone()[0])
            else:
                seq = int(seq)

            cur.execute(
                """insert into mem.live_event
                   (event_id,source,conversation_id,seq,role,text,content_hash,created_at,meta)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)""",
                (event_id, source, conversation_id, seq, role, text, content_hash,
                 created, json.dumps(meta or {}, ensure_ascii=False)),
            )
            cur.execute(
                """insert into mem.conv
                   (id,source,external_id,title,project,cwd,model,created_at,updated_at,
                    message_count,snippet,hash)
                   values (%s,%s,%s,%s,'','','',%s,%s,0,%s,%s)
                   on conflict (id) do update
                     set source=excluded.source,
                         title=coalesce(nullif(excluded.title,''), mem.conv.title),
                         updated_at=greatest(coalesce(mem.conv.updated_at, excluded.updated_at), excluded.updated_at),
                         snippet=case when %s='user' then excluded.snippet else mem.conv.snippet end,
                         hash=excluded.hash""",
                (conversation_id, source, conversation_id, title, created, created,
                 snippet, conv_hash, role),
            )
            cur.execute(
                """select coalesce(c.message_count,0) +
                          (select count(*) from mem.live_event l
                           where l.conversation_id=c.id and l.reconciled_at is null)
                   from mem.conv c where c.id=%s""",
                (conversation_id,),
            )
            count = int(cur.fetchone()[0])
        c.commit()
    return {"ok": True, "duplicate": False, "event_id": event_id,
            "conversation_id": conversation_id, "seq": seq,
            "source": source, "role": role, "message_count": count,
            "received_at": datetime.now(timezone.utc).astimezone().isoformat()}


def _gate_elapsed_ms(t0: float) -> int:
    return int(round((time.monotonic() - t0) * 1000))


# ---- gate 召回：分层 / 配额 / 权重（2026-11-15） ----
# 问题：state/* 全量状态文件与两个会话摘要吃掉 52% 的注入位，
#       新写的 cloud/owner 摘要进不了 top3。
# 做法：① 分层——state/* 默认不进 gate 召回，query 明确命中其标题词才放 1 条；
#       ② 配额——每轮注入 doc ≤2、conv ≤1；
#       ③ 权重——排序 = trigram 分 × kind 权重（decision/artifact > event）× 时间衰减。

_STATE_PATH_PREFIXES = ("state/", "INDEX.md")
_KIND_WEIGHT = {
    "redline": 2.20,
    "rule": 2.00,
    "decision": 1.40,
    "postmortem": 1.20,
    "artifact": 1.25,
    "metric": 1.15,
    "entity": 1.05,
    "event": 1.00,
    "conversation": 0.90,
}
_RECALL_DECAY_HALF_LIFE_DAYS = 14.0
_RECALL_DECAY_FLOOR = 0.6
_GATE_DOC_QUOTA = 2
_GATE_CONV_QUOTA = 1
_GATE_CANDIDATES_PER_TERM = 12


def _is_state_doc(r: dict) -> bool:
    return r.get("source") == "mem.doc" and str(r.get("id") or "").startswith(_STATE_PATH_PREFIXES)


def _title_hit(r: dict, query: str) -> bool:
    """标题的 3 字窗口出现在 query 里，才算「query 明确命中标题词」。"""
    title = (r.get("title") or "").strip().lower()
    ql = (query or "").lower()
    if not title or not ql:
        return False
    if title in ql:
        return True
    return any(title[i:i + 3] in ql for i in range(max(0, len(title) - 2)))


def _recall_decay(r: dict, now: datetime) -> float:
    raw = r.get("date") or ""
    try:
        ts = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        age_days = max(0.0, (now - ts).total_seconds() / 86400.0)
    except Exception:
        return _RECALL_DECAY_FLOOR
    return _RECALL_DECAY_FLOOR + (1.0 - _RECALL_DECAY_FLOOR) * (
        0.5 ** (age_days / _RECALL_DECAY_HALF_LIFE_DAYS)
    )


def _df_weight(df: float) -> float:
    """IDF 权重：df 越小越重，但**不再把稀有词清零**。

    旧写法对 df<3 给 1e-6：本意是丢掉「么解/决的」这类切词噪声，实际却把
    **最有区分度的词**（路径、标识符、插件名、错误串）一起清零了——2026-11-19
    排查「自动注入完全没关系」时实测：查询里 `df=1` 的词权重 1e-6，只剩
    「内容/自动/注入」这类高频词在决定召回，于是召回的全是无关会话/文档。
    现在按标准 IDF 平滑：df=1 → 1.0，df=2 → 0.59，df=100 → 0.18。
    """
    return 1.0 / (1.0 + math.log(max(1.0, float(df))))


def _recall_score(r: dict, now: datetime) -> float:
    base = float(r.get("score") or 0.0)
    return base * _KIND_WEIGHT.get(str(r.get("kind") or ""), 1.0) * _recall_decay(r, now)


def select_recall(query: str, user_id: str, limit: int = 5,
                  conversation_id: str = "", include_pending: bool = False) -> list[dict]:
    """gate 的召回选择：宽召回（每个检索词各查一次）→ 分层 → 加权 → 配额。"""
    q = (query or "").strip()
    if not q:
        return []
    # 太短/太泛的输入（「继续」「好的」）没有检索价值：以前它会命中一条高分长文，
    # 然后被塞进注入 → 用户看到的就是一条毫不相干的记录。宁可这轮不注入。
    if len(re.sub(r"\s+", "", q)) < 6:
        return []
    limit = max(1, min(int(limit), 10))
    terms = [t for t in re.split(r"[\s,，。；;；、/|]+", q) if len(t) >= 2][:4]
    probes = [q, *terms]
    # 这几次探测彼此独立，串行跑等于把延迟乘上探测词数（实测单次召回 ~1.6s，
    # 5 个词就是一次 gate 的几乎全部耗时）。并行后总延迟约等于最慢的那一次。
    # 结果与串行**完全等价**：下面按 (source, id) 去重只保留最高分，与到达顺序无关。
    # （2026-11-20：先试过「裁候选池」的两阶段，2x 但会换掉 3/20 条 top1，已弃用。）
    collected: list[dict] = []
    # MEM_RECALL_WORKERS=1 可强制回退串行（对拍基线用）。
    workers = min(4, len(probes))
    _w_env = os.environ.get("MEM_RECALL_WORKERS")
    if _w_env and _w_env.strip().isdigit():
        workers = max(1, int(_w_env))
    if len(probes) == 1 or workers <= 1:
        for term in probes:
            collected.extend(
                search_personal(term, user_id, _GATE_CANDIDATES_PER_TERM, include_pending)
            )
    else:
        with ThreadPoolExecutor(max_workers=workers) as probe_pool:
            futures = [
                probe_pool.submit(
                    search_personal, term, user_id, _GATE_CANDIDATES_PER_TERM, include_pending
                )
                for term in probes
            ]
            for future in futures:
                try:
                    collected.extend(future.result())
                except Exception:
                    # 单个探测词查挂了不该拖垮整次召回，其余词的结果照用。
                    continue
    seen: dict[tuple, dict] = {}
    for r in collected:
        key = (r.get("source"), r.get("id"))
        if conversation_id and r.get("id") == conversation_id:
            continue
        snippet = (r.get("snippet") or "").lstrip()
        if snippet.startswith("You are the ") or snippet.startswith("You are a "):
            continue
        prev = seen.get(key)
        if prev is None or float(r.get("score") or 0) > float(prev.get("score") or 0):
            seen[key] = r

    now = datetime.now(timezone.utc)
    ranked: list[dict] = []
    for r in seen.values():
        item = dict(r)
        item["recall_score"] = round(_recall_score(item, now), 6)
        ranked.append(item)
    ranked.sort(key=lambda r: r["recall_score"], reverse=True)

    # 相关度下限按来源分别算：会话分数常常远高于文档，用同一个 best 会把
    # 结构化文档全部挤掉。文档 0.35/30%，会话 0.8/25%，各管各的。
    def _floor(rows: list[dict], absolute: float, ratio: float) -> list[dict]:
        if not rows:
            return []
        best = float(rows[0]["recall_score"])
        return [r for r in rows if float(r["recall_score"]) >= max(absolute, best * ratio)]

    state_hits = [r for r in ranked if _is_state_doc(r) and _title_hit(r, q)]
    doc_ranked = [r for r in ranked
                  if r.get("source") == "mem.doc"
                  and str(r.get("kind") or "") not in ("rule", "redline")
                  and not _is_state_doc(r)]
    conv_ranked = [r for r in ranked if r.get("source") == "mem.conv"]
    docs = _floor(doc_ranked, 0.35, 0.30)
    convs = _floor(conv_ranked, 0.80, 0.25)

    picked: list[dict] = []
    for r in docs:
        if len(picked) >= limit:
            break
        item = dict(r)
        item["recall_mode"] = "structured"
        picked.append(item)

    # 文档不足 2 条才降级到会话；会话只补缺口，不再和文档抢配额。
    # 2026-11-25 用户定：自动注入不再查会话（会话只走显式 conv_search）。
    # MEM_CONV_RECALL=0 关闭；默认仍为 1，老部署行为不变。
    conv_recall = os.environ.get("MEM_CONV_RECALL", "1").strip().lower() not in (
        "0", "off", "false", "no")
    if conv_recall and len(picked) < min(2, limit):
        for r in convs:
            if len(picked) >= limit:
                break
            item = dict(r)
            item["recall_mode"] = "conversation_fallback"
            picked.append(item)

    if state_hits and len(picked) < limit:
        item = dict(state_hits[0])
        item["recall_mode"] = "state"
        picked.append(item)
    # exact-id / path 精确命中置顶（t-20261202-4beec3）：gate 召回与 search 同口径；
    # 失败吞异常，不影响 gate 主路径。
    try:
        _exact = _exact_id_path_hits(q, user_id, limit=3, include_pending=include_pending)
        if _exact:
            _seen = {h["id"] for h in _exact}
            picked = [*_exact, *(r for r in picked if r.get("id") not in _seen)]
    except Exception:
        pass
    return picked


def _gate_log(user_id: str, source: str, conversation_id: str, turn: int | None,
              query: str, merged: list[dict], injected_chars: int, latency_ms: int,
              ok: bool = True, error: str = "", stage_ms: dict | None = None,
              slow: bool = False, recall_mode: str = "") -> int:
    """Best-effort recall log row; never raise into the gate path.

    2026-11-18：新增 stage_ms（阶段耗时）与 slow（>=9500ms 危险区），并返回行 id——
    端点层拿到 id 后可以补一条「客户端已断开」（client_gone），把
    「服务端跑完了但客户端早走了」这种同一次调用两边口径不一致的情况记清楚。
    2026-11-20：新增 recall_mode（structured / conversation_fallback / rules_only / empty，
    与 gate 返回体同名同义）——回写闸门 _stale_writeback 靠它找「用了会话兜底但没沉淀」的轮次。
    """
    hit_ids = [str(r.get("id")) for r in merged if r.get("id")]
    hit_scores = [round(float(r["score"]), 6) for r in merged
                  if isinstance(r.get("score"), (int, float))]
    log_id = 0
    try:
        with _conn(MEM_DSN) as c:
            with c.cursor() as cur:
                cur.execute(
                    """insert into mem.gate_log
                       (user_id,source,conversation_id,turn,query,query_hash,hit_ids,
                        hit_scores,count,injected_chars,latency_ms,ok,error,stage_ms,slow,recall_mode)
                       values (%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s,%s,%s,%s,%s::jsonb,%s,%s)
                       returning id""",
                    (user_id, (source or "gate")[:64], conversation_id or "", turn,
                     (query or "")[:4000], _digest(query or ""),
                     json.dumps(hit_ids, ensure_ascii=False),
                     json.dumps(hit_scores),
                     len(merged), int(injected_chars), int(latency_ms),
                     bool(ok), (error or "")[:500],
                     json.dumps(stage_ms or {}, ensure_ascii=False), bool(slow),
                     (recall_mode or "")[:32]),
                )
                row = cur.fetchone()
            c.commit()
        log_id = int(row[0]) if row else 0
    except Exception:
        log_id = 0
    # 上下文遥测 v1（t-20261202-f1701c）：turn/end 订阅点。只读观测、零干预：
    # record_turn 内部全量吞异常，失败不影响 gate 主路径；MEM_FLY_TELEMETRY=0 可停。
    try:
        from . import fly_telemetry as _fly
        _fly.record_turn(user_id, source, conversation_id, turn, query,
                         hit_count=len(merged), injected_chars=int(injected_chars),
                         latency_ms=int(latency_ms), ok=bool(ok), error=(error or ""),
                         stage_ms=stage_ms, slow=bool(slow),
                         recall_mode=(recall_mode or ""), gate_log_id=log_id)
    except Exception:
        pass
    return log_id


def mark_gate_client_gone(log_id: int) -> bool:
    """把一行 gate_log 标成「客户端在服务端跑完前已断开」。

    客户端视角这是失败（模型没拿到上下文），服务端视角 ok 仍为 true（它确实跑完了）。
    """
    if not log_id:
        return False
    try:
        with _conn(MEM_DSN) as c:
            with c.cursor() as cur:
                cur.execute("update mem.gate_log set client_gone = true where id = %s", (log_id,))
            c.commit()
        return True
    except Exception:
        return False


# 客户端 10s 超时的危险区阈值：>= 这个值的请求单独标 slow，便于看趋势。
GATE_SLOW_MS = 9500

# ---------------------------------------------------------------------------
# 回写闸门（2026-11-20，MEMORY-FLYWHEEL.md「下一轮」第 2 条落地）：
#   某轮 gate 用了历史会话兜底（recall_mode='conversation_fallback'）之后，
#   如果直到现在都没有任何 decision/rule/redline/postmortem 写回（mem.doc），
#   下一轮 gate 就在 extract_hint 里点名催沉淀——L3 抽取回写不靠自觉，靠闸门提醒。
#   判定细节：
#   - 只看最近 _FB_STALE_HOURS 小时内的兜底轮，更老的说明对话已经翻篇，不再催；
#   - 「有回写」= 该兜底轮 created_at 之后 mem.doc 里有 kind∈沉淀类的 update/insert；
#   - 排除该轮 hit_ids：core 注入会对命中文档 touch updated_at，不排除会把
#     「touch 了一下」误判成「写了结论」；
#   - 任何查询异常一律吞掉返回 None——闸门永不拖死 gate 主路径。
# ---------------------------------------------------------------------------
_FB_STALE_HOURS = 36
_SETTLE_KINDS = ("decision", "rule", "redline", "postmortem")


def _stale_writeback(user_id: str) -> dict | None:
    """最近一次「用了会话兜底但至今没沉淀」的 gate 轮。

    返回 {"log_id": int, "at": iso, "query": 截断原文}；没有未沉淀的兜底轮返回 None。
    """
    try:
        with _conn(MEM_DSN) as c:
            with c.cursor() as cur:
                cur.execute(
                    f"""select id, created_at, hit_ids, query from mem.gate_log
                       where user_id = %s and ok
                         and recall_mode = 'conversation_fallback'
                         and created_at > now() - interval '{_FB_STALE_HOURS} hours'
                       order by created_at desc limit 1""",
                    (user_id,),
                )
                row = cur.fetchone()
                if not row:
                    return None
                log_id, fb_at, hit_ids, fb_query = row
                settle_ids = [h for h in (hit_ids or []) if isinstance(h, str)]
                cur.execute(
                    """select count(*) from mem.doc
                       where user_id = %s
                         and kind = any(%s)
                         and updated_at > %s
                         and path not like '%%/rejected/%%'
                         and path <> all(%s)""",
                    (user_id, list(_SETTLE_KINDS), fb_at, settle_ids),
                )
                if cur.fetchone()[0]:
                    return None  # 兜底之后已经有沉淀，飞轮在转，不打扰
                return {
                    "log_id": int(log_id),
                    "at": fb_at.isoformat() if fb_at else "",
                    "query": (fb_query or "")[:80],
                }
    except Exception:
        return None


def gate_stats(hours: int = 24) -> dict:
    """gate 健康聚合（POST /gate/stats）：服务端与客户端两个视角都给。

    - ok/failed：服务端视角（failed = 抛异常的）
    - timeout：**客户端视角**失败 = client_gone（服务端跑完了但客户端早走了）
    - slow_ge_9500：latency_ms >= 9500 的危险区条数（含成功与失败）
    - stage：各阶段耗时的 p50/p95（毫秒），用于定位 5.5s 花在哪
    """
    hours = max(1, min(int(hours or 24), 24 * 7))
    out: dict[str, Any] = {"window_hours": hours, "total": 0, "ok": 0, "failed": 0,
                           "timeout": 0, "slow_ge_9500": 0,
                           "p50_ms": None, "p95_ms": None, "p99_ms": None, "max_ms": None,
                           "stage": {}}
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                """select count(*),
                          count(*) filter (where ok),
                          count(*) filter (where not ok),
                          count(*) filter (where client_gone),
                          count(*) filter (where latency_ms >= %(slow)s),
                          percentile_cont(0.5) within group (order by latency_ms),
                          percentile_cont(0.95) within group (order by latency_ms),
                          percentile_cont(0.99) within group (order by latency_ms),
                          max(latency_ms)
                   from mem.gate_log
                   where created_at >= now() - (%(h)s || ' hours')::interval""",
                {"slow": GATE_SLOW_MS, "h": hours},
            )
            row = cur.fetchone()
            out.update({
                "total": int(row[0]), "ok": int(row[1]), "failed": int(row[2]),
                "timeout": int(row[3]), "slow_ge_9500": int(row[4]),
                "p50_ms": round(float(row[5])) if row[5] is not None else None,
                "p95_ms": round(float(row[6])) if row[6] is not None else None,
                "p99_ms": round(float(row[7])) if row[7] is not None else None,
                "max_ms": int(row[8]) if row[8] is not None else None,
            })
            # 阶段耗时：jsonb 展开后按 key 聚合
            cur.execute(
                """select kv.key,
                          count(*),
                          percentile_cont(0.5) within group (order by (kv.value #>> '{}')::int),
                          percentile_cont(0.95) within group (order by (kv.value #>> '{}')::int)
                   from mem.gate_log g, jsonb_each(g.stage_ms) kv
                   where g.created_at >= now() - (%(h)s || ' hours')::interval
                     and g.stage_ms is not null
                   group by kv.key order by kv.key""",
                {"h": hours},
            )
            for key, n, p50, p95 in cur.fetchall():
                out["stage"][key] = {"n": int(n), "p50_ms": round(float(p50)),
                                     "p95_ms": round(float(p95))}
    return out


_CONTEXT_MAX = 4000          # gate 上下文总预算（原 `[:4000]` 硬截断的那个数）
_TRUNC_MARK = "…（截断）"


def _render_block(idx: int, r: dict) -> str:
    title = (r.get("title") or "").strip()
    snippet = (r.get("snippet") or "").strip().replace("\n", " ")[:300]
    kind = r.get("kind") or r.get("scope") or ""
    return f"{idx}. [{kind}] {title}\n   {snippet}"


def _build_context(merged: list[dict]) -> str:
    """按配额拼 gate 上下文（2026-11-17）：core 先占，召回在剩余预算里**按条目边界**取。

    为什么不能再用 `[:4000]` 从头硬截断：core 是 `merged.insert(0, …)` 插在队首的，
    硬截断会把召回段最后一条切成半句话——一条被砍断的记忆是废的，还会误导判断。
    宁可少给一条完整记忆，也不给一条断句。

    边界：① 配额按**渲染后**字符算（含标题与缩进，否则会虚超）；
         ② 连一条完整召回都放不下时，至少保留 1 条（截断它，并标 `…（截断）`），
            与 core 的「首条必留」同一个原则：不允许只剩 core。
    """
    head = ("## 相关记忆（供参考，未审不入）\n"
            "以下为检索到的历史结论，判断以当前事实为准。\n")
    cores = [r for r in merged if r.get("core")]
    recalls = [r for r in merged if not r.get("core")]
    used = len(head)
    blocks: list[str] = []
    idx = 1
    for r in cores:
        blk = _render_block(idx, r)
        if blocks and used + len(blk) + 1 > _CONTEXT_MAX:
            break
        blocks.append(blk)
        used += len(blk) + 1
        idx += 1
    recall_added = False
    for r in recalls:
        blk = _render_block(idx, r)
        if used + len(blk) + 1 <= _CONTEXT_MAX:
            blocks.append(blk)
            used += len(blk) + 1
            idx += 1
            recall_added = True
            continue
        if not recall_added:
            room = _CONTEXT_MAX - used - 1
            if room > len(_TRUNC_MARK) + 20:
                blocks.append(_render_block(idx, r)[: room - len(_TRUNC_MARK)] + _TRUNC_MARK)
        break
    return head + "\n".join(blocks)


def _rule_hit(rec: dict[str, Any], query: str, project: str = "") -> bool:
    q = (query or "").lower()
    blob = " ".join([
        str(rec.get("title") or ""), str(rec.get("summary") or ""),
        str(rec.get("project") or ""), " ".join(rec.get("topics") or []),
    ]).lower()
    if project and str(rec.get("project") or "").lower() == project.lower():
        return True
    terms = [t for t in re.split(r"[\s,，。;；、/|]+", q) if len(t) >= 2]
    if any(t in blob for t in terms):
        return True
    # 中文兜底（2026-11-20）：中文 query 没有空格/标点时上面按分隔符切词会切出
    # 「整句」一个 term，`整句 in blob` 恒 False——topics 匹配在中文下形同虚设。
    # topics 是规则作者显式声明的检索词，整词出现在 query 里即算命中，误报可控。
    return any(str(t).lower() in q and len(str(t)) >= 2 for t in (rec.get("topics") or []))


# gate 规则注入上限（2026-11-20 由 5 扩到 8；2026-11-26 再扩到 12）：规则层已有 6 条 pinned，5 条上限会把
# 后写的规则静默截掉（新规则写了却不生效，比不写还糟）。命中优先见 _gate_rule_items。
# 2026-11-26 新增 mandatory 字段（用户要求「强制规则，不算个数，不会被淹没掉」）：
# mandatory=True 的规则**独立占席，完全不参与 _GATE_RULE_MAX 计数**，也不按时间被后浪挤掉。
# 与旧的 _META_RULE_TITLES 白名单相比，mandatory 是数据字段而不是标题硬编码——
# 白名单靠猜标题关键字，改个标题就失效；字段写在库里，改不动、跑不掉。
_GATE_RULE_MAX = 12
# 兼容保留：老记录没有 mandatory 字段时，仍按标题关键词兜底认定元规则。
_META_RULE_TITLES = ("RSI", "做事顺序", "先体检再执行", "未决策先提示")


def _is_mandatory(rec: dict) -> bool:
    """强制规则判定：优先认库里的 mandatory 字段，老记录回退到标题关键词。

    2026-11-26：用户明确要「一个字段」，不再靠标题猜。字段是权威来源；
    白名单只用于兼容此前用 remember(kind=rule) 写入、还没补字段的三条元规则。
    """
    if rec.get("mandatory"):
        return True
    return any(kw in (rec.get("title") or "") for kw in _META_RULE_TITLES)


def _gate_rule_items(user_id: str, query: str, project: str = "") -> list[dict[str, Any]]:
    """已批准的规则注入；mandatory 强制规则独立占席 + 命中规则优先 + 其余按排序填充。

    排序口径：mandatory > pinned > redline > 命中 > priority > 时间。
    入选口径（2026-11-26 改动）：
      1) mandatory 规则全量入选，**不占 _GATE_RULE_MAX 名额**——不被任何上限淹没；
      2) 剩余名额里，命中规则最多占一半，其余按全局排序填；
    这样「规则一多就把元规则挤到第 40 名」的问题从结构上不再可能发生。
    """
    rows = [r for r in _rules.active(user_id) if r.get("kind") in ("rule", "redline")]
    if not rows:
        return []
    for rec in rows:
        rec["_match"] = _rule_hit(rec, query, project)
    rows.sort(key=lambda r: (bool(r.get("mandatory")), bool(r.get("pinned")),
                             r.get("kind") == "redline",
                             bool(r.get("_match")),
                             int(r.get("priority") or 0), str(r.get("ts") or "")),
              reverse=True)

    mandatory = [r for r in rows if _is_mandatory(r)]
    rest_all = [r for r in rows if not _is_mandatory(r)]
    matched = [r for r in rest_all if r.get("_match")]
    rest = [r for r in rest_all if not r.get("_match")]

    # 命中规则占普通名额的一半，其余按全局排序填充（名额不含 mandatory）
    picked = matched[:_GATE_RULE_MAX // 2]
    picked += rest[:_GATE_RULE_MAX - len(picked)]
    picked += mandatory  # 强制规则无条件入选，独立于名额之外
    picked.sort(key=lambda r: (bool(r.get("mandatory")), bool(r.get("pinned")),
                               r.get("kind") == "redline",
                               bool(r.get("_match")),
                               int(r.get("priority") or 0), str(r.get("ts") or "")),
                reverse=True)
    items = []
    for rec in picked:
        kind = rec.get("kind") or "rule"
        items.append({
            "scope": "personal", "type": kind, "source": "mem.doc", "kind": kind,
            "id": rec.get("path"), "title": rec.get("title") or "",
            "snippet": _snippet(rec.get("summary") or "", 900),
            "score": 100.0 + float(rec.get("priority") or 0),
            "priority": int(rec.get("priority") or 0),
            "pinned": bool(rec.get("pinned")),
            "mandatory": _is_mandatory(rec),
            "project": rec.get("project") or "",
            "topics": rec.get("topics") or [],
            "match": bool(rec.get("_match")),
        })
    return items


def _render_rule_block(items: list[dict[str, Any]]) -> str:
    if not items:
        return ""
    lines = ["## 规则/红线（最高优先级，先于检索结果；已由 AI 自审/人工批准）"]
    used = len(lines[0])
    for i, item in enumerate(items, 1):
        tag = " 强制" if item.get("mandatory") else (" pin" if item.get("pinned") else "")
        kind = item.get("kind") or "rule"
        line = (f"{i}. [{kind}/{item.get('priority')}{tag}] {item.get('title')}\n"
                f"   {_snippet(item.get('snippet') or '', 800)}")
        if used + len(line) > 3600 and i > 1:
            break
        lines.append(line)
        used += len(line) + 1
    return "\n".join(lines)


def _nav_context(issue: dict, user_id: str, query: str, limit: int = 5) -> list[dict]:
    """L1 命中后取料：在该事项挂着的文档里按相关度挑，不扫全库。

    两段查询：
      1) 只取 path+title 做相关性排序（轻）；
      2) 只取前 limit 条取正文（重）。
    2026-11-20：首版直接取 links 里最后 5 条，等于「顺藤摸瓜」摸到藤的任意一段——
    主题下挂 262 篇，随机取 5 篇当然不相关。必须按 query 挑。
    """
    iid = issue.get("issue_id")
    ids: list[str] = []
    for rec in _issues.folded_links():
        if rec.get("issue_id") != iid:
            continue
        if (rec.get("status") or "active") != "active":
            continue
        eid = rec.get("entity_id")
        if eid and eid not in ids:
            ids.append(eid)
    if not ids:
        return []

    q_grams = _issues._text_grams(query)
    with _conn(MEM_DSN) as cc:
        with cc.cursor() as cur:
            cur.execute(
                "select path, coalesce(title,''), kind, updated_at from mem.doc "
                "where path = any(%(ids)s) and user_id = %(uid)s "
                "  and path not like '%%/pending/%%' and path not like '%%/rejected/%%'",
                {"ids": ids, "uid": user_id},
            )
            head_rows = cur.fetchall()

        if not head_rows:
            return []
        scored = []
        for row in head_rows:
            cov = _issues._coverage(q_grams, _issues._text_grams(row[1]))
            scored.append((cov, row))
        scored.sort(key=lambda x: (x[0], str(x[1][3] or "")), reverse=True)
        picked = [row for cov, row in scored[:limit] if cov > 0] or \
                 [row for _, row in scored[:limit]]

        out: list[dict] = []
        with cc.cursor() as cur:
            cur.execute(
                "select path, kind, title, body, updated_at from mem.doc "
                "where path = any(%(ids)s) and user_id = %(uid)s",
                {"ids": [r[0] for r in picked], "uid": user_id},
            )
            by_path = {r[0]: r for r in cur.fetchall()}
        for row in picked:
            full = by_path.get(row[0])
            if not full:
                continue
            at = full[4].isoformat() if full[4] else None
            out.append({
                "scope": "personal", "source": "mem.doc", "kind": full[1],
                "id": full[0], "title": full[2] or "",
                "snippet": _snippet(full[3]), "date": at, "at": at,
                "score": 1.0, "recall_mode": "navigated", "issue": iid,
            })
    return out


def gate(query: str, user_id: str, source: str = "gate", conversation_id: str = "",
         role: str = "user", limit: int = 5, turn: int | None = None,
         include_pending: bool = False, log_sink: dict | None = None,
         mode: str = "") -> dict:
    """Blocking pre-answer gate: log the prompt, retrieve context, return it.

    2026-11-18：按阶段计时（ingest / recall / core / assemble / log）写进 gate_log.stage_ms，
    端点层可据此补 client_gone；log_sink 用于把 gate_log 行 id 传回端点（不改进 HTTP 响应体）。
    2026-11-27：mode="fast" 走 L1 索引快车道（只出 规则/事项/文档 的标题+描述+路径，
    不扫正文，目标 <1s）；默认空串仍走原来的全文召回，老客户端行为不变。
    """
    # 2026-11-30（定）：检索前剥掉会话前缀（[Message from …] 这类）。
    # 只洗查询、不洗写回正文；白名单规则见 app/query_clean.py；剥前剥后进 logs/gate-strip.jsonl。
    _strip_info = _query_clean.strip(query or "")
    _query_clean.log_strip(_strip_info, source, conversation_id, turn)
    query = _strip_info["clean"]
    if (mode or "").strip().lower() in ("fast", "l1", "index"):
        _fast = gate_fast(query, user_id, source, conversation_id, role, limit,
                          include_pending, log_sink)
        _fast["query_strip"] = _query_clean.summary(_strip_info)
        return _fast
    t0 = time.monotonic()
    stages: dict[str, int] = {}

    def _lap(name: str, since: float) -> float:
        stages[name] = _gate_elapsed_ms(since)
        return time.monotonic()

    # 2026-12-07（老大定 B）：本次请求内 issues/links 只读一次文件。
    # 容器读 bind mount 单次 600-800ms，gate 里 load_issues() 原本跑 2-3 次。
    _issues.begin_request()
    _rules.begin_request()
    q = (query or "").strip()
    merged: list[dict] = []
    context = ""
    lap = t0
    try:
        if not q:
            raise ValueError("query 不能为空")
        limit = max(1, min(int(limit), 10))
        trace = None
        if conversation_id:
            event = ingest_event(source, conversation_id, role, q, title="", meta={"gate": True})
            trace = event.get("event_id")
        lap = _lap("ingest", lap)
        # ── L1 事项导航（2026-11-20）─────────────────────────────────────
        # 先认事项，命中且卡里料够（≥2 条关联）就按 path 精确取料，不再全库召回。
        # 用户的选择是「命中就跳过全文」；卡不满时自动下探，宁可慢也绝不甩空卡。
        # MEM_NAV=0 可一键退回纯全文召回（导航层出问题时的回退开关）。
        nav_issue: dict[str, Any] | None = None
        if os.environ.get("MEM_NAV", "1").strip() != "0":
            try:
                _nav = _issues.navigate(q, limit=1, include_cards=True)
                if _nav.get("matched") and _nav.get("issues"):
                    _cand = _nav["issues"][0]
                    if sum((_cand.get("counts") or {}).values()) >= 2:
                        _nav_items = _nav_context(_cand, user_id, q, limit)
                        if _nav_items:
                            nav_issue = _cand
                            merged = _nav_items
                            # 归位飞轮的入口：记住这一轮在问哪个事项。
                            try:
                                _issues.note_nav_hit(
                                    conversation_id, _cand.get("issue_id") or "", q)
                            except Exception:
                                pass
            except Exception:
                nav_issue = None  # 导航层出任何问题都退回原召回路径
        if not merged:
            merged = select_recall(q, user_id, limit, conversation_id, include_pending)
        lap = _lap("recall", lap)
        # P5 core 常驻（零 DDL）：不管检索有没有命中，core 条目无条件进上下文。
        # 2026-11-17 加字符预算：先按 last_hit 倒序（最新的优先占预算）→ budget() 截断
        # （单条 300 字、累计 2000 字、首条必留）→ **只对真正进了上下文的 id 做 touch()**。
        # 没进上下文却记命中，会让 LRU 淘汰失真，等于给没被用过的记忆续命。
        try:
            active, _hits = _core._load()
            if active and os.environ.get("MEM_CORE", "off").strip().lower() in (
                    "1", "on", "true", "yes"):
                ordered = sorted(active, key=lambda d: _hits.get(d) or active.get(d) or "",
                                 reverse=True)[:_core.MAX_CORE]
                with _conn(MEM_DSN) as cc:
                    with cc.cursor() as cur2:
                        cur2.execute(
                            "select path, kind, title, body, updated_at from mem.doc "
                            "where user_id=%(uid)s and path = any(%(ids)s) "
                            "and path <> all(%(sup)s) limit %(lim)s",
                            _visibility.with_hidden(
                                {"uid": user_id, "ids": ordered, "lim": _core.MAX_CORE}),
                        )
                        core_rows = cur2.fetchall()
                by_id = {row[0]: row for row in core_rows}
                cands = [
                    {
                        "id": d,
                        "kind": by_id[d][1],
                        "title": by_id[d][2] or "",
                        "snippet": _snippet(by_id[d][3]),
                        "date": by_id[d][4].isoformat() if by_id[d][4] else None,
                        "text": (by_id[d][2] or "") + "\n" + _snippet(by_id[d][3]),
                    }
                    for d in ordered if d in by_id
                ]
                picked = _core.budget(cands)
                for r in reversed(picked):
                    merged.insert(0, {
                        "scope": "personal", "source": "mem.doc", "kind": r["kind"],
                        "id": r["id"], "title": r["title"], "snippet": r["snippet"],
                        "date": r["date"], "score": 1.0, "core": True,
                    })
                if picked:
                    _core.touch([r["id"] for r in picked])
        except Exception:
            pass  # core 注入失败不能把 gate 拖死
        lap = _lap("core", lap)
        # 项目开工必读 + 规则层：规则先于检索结果，pinned/priority 决定顺序。
        proj: dict[str, Any] = {"matched": False, "project": "", "reads": [], "block": ""}
        try:
            proj = _projects.match(q)
        except Exception:
            pass
        rule_items: list[dict[str, Any]] = []
        try:
            rule_items = _gate_rule_items(user_id, q, proj.get("project") or "")
            if rule_items:
                rule_ids = {item.get("id") for item in rule_items}
                merged = [r for r in merged if r.get("id") not in rule_ids]
        except Exception:
            rule_items = []
        # 规则已命中时，历史会话不再是「没事实可查」的兜底，不再塞会话。
        if any(r.get("match") for r in rule_items):
            merged = [r for r in merged if r.get("recall_mode") != "conversation_fallback"]
        context = _build_context(merged)
        nav_block = ""
        if nav_issue:
            nav_block = ("## 事项导航（L1 · 已按事项取料，本轮未全库扫描）\n"
                         + str(nav_issue.get("card") or ""))
            # 继承父级（2026-11-20）：命中叶子节点时把祖先链带进来，
            # 这才是「顺藤摸瓜」——先知道自己在哪一支，再看这一支下的料。
            try:
                anc = _issues.render_ancestor_block(nav_issue.get("path") or "")
                if anc:
                    nav_block += "\n\n" + anc
            except Exception:
                pass
            context = nav_block + "\n\n" + context
        rule_block = _render_rule_block(rule_items)
        if rule_block:
            context = rule_block + "\n\n" + context
        if proj.get("matched"):
            context = proj["block"] + "\n\n" + context
        # 待审区可见性（2026-11-26 用户定）：
        # 原来待审条目对 gate 完全不可见（include_pending 默认 False），等于「写进去了但没人看得见」，
        # 卡在待审区 33 小时的结论对后续所有 AI 都是黑洞。这里改成「即使未审核也列出来」：
        # 不把正文塞进上下文（未审核内容不该当事实用），但**必须让 AI 知道自己漏了什么**，
        # 并在有积压时明确提示「这批还没决策，需要用户拍板或自审转正」。
        try:
            _pend = pending_summary(user_id)
            _pc = int(_pend.get("count") or 0)
            if _pc > 0:
                _age = _pend.get("oldest_age_hours")
                _plines = ["", "## 待审区未决策条目（尚未审核，不可当作既定事实）",
                           f"当前 {_pc} 条待审" + (f"，最老一条已积压 {_age} 小时" if _age else "")
                           + "。这些结论**对所有 AI 可见但未经审核**——引用前必须说明「未审核」，"
                             "不要当成已确认的事实。"]
                for _s in (_pend.get("samples") or [])[:5]:
                    _plines.append(f" · [{_s.get('kind') or '?'}] {(_s.get('title') or '')[:70]}")
                if _pc > len(_pend.get("samples") or []):
                    _plines.append(f" · …另有 {_pc - len(_pend.get('samples') or [])} 条")
                if _age and float(_age) >= 24:
                    _plines.append("积压已超 24 小时：**先提醒用户做决策**（有未决策项先提示，"
                                   "别自己替他拍板），需要转正的走 review(pass)，"
                                   "需要人拍的明确列出来问。")
                context = context + "\n".join(_plines)
        except Exception:
            pass  # 待审提示失败不能拖死本轮检索
        # 维护欠账提示（2026-11-20，用户定）：维护不靠后台定时，也不靠面板按钮，
        # 而是由对话里的 AI 在合适时机主动做。这句话就是「该做了」的信号。
        # 放在上下文末尾（最低优先级），短、可忽略，但有欠账时一定看得见。
        try:
            _debt = _issues.pending_maintenance()
            _bits = []
            if _debt.get("fragments"):
                _bits.append(f"{_debt['fragments']} 条碎片事项没有归到树里")
            if _debt.get("bad_nodes"):
                _bits.append(f"{_debt['bad_nodes']} 个树节点 path 不合法")
            # 会话归档欠账（2026-12-09）：妙手会话没进记忆库、或进去了还没 AI 摘要时提示。
            # 口径与面板/工具同源（conv_tools.backlog），不另立一套数字。
            try:
                from .conv_tools import backlog as _conv_backlog
                with _conn(MEM_DSN) as _cc:
                    with _cc.cursor() as _cur:
                        _cb = _conv_backlog(_cur, user_id)
                if _cb.get("need_summary"):
                    _bits.append(f"{_cb['need_summary']} 条妙手会话还没生成 AI 摘要"
                                 "（用 conv_summarize_next 逐条补，别批处理）")
                if _cb.get("not_imported"):
                    _bits.append(f"本地还有 {_cb['not_imported']} 条妙手会话没采集"
                                 "（用 conv_sync_catpaw）")
            except Exception:
                pass
            # 复盘欠账（2026-11-20）：定时任务在电脑没开时不会触发，
            # 所以「≥2 天没复盘」要在打开时就提示，别让间隔越拖越长。
            try:
                from . import actions as _act
                _gap = _act.days_since("review")
                if _gap is None:
                    _bits.append("还没做过记忆复盘")
                elif _gap >= 2:
                    _bits.append(f"已经 {_gap:.0f} 天没做记忆复盘")
            except Exception:
                pass
            if _bits:
                _lines = ["", "## 记忆维护欠账（做完当前任务后顺手处理，别中途打断）",
                          "检测到 " + "、".join(_bits) + "。"]
                _frags = []
                try:
                    _frags = _issues.fragment_titles(5)
                except Exception:
                    _frags = []
                if _frags:
                    _lines.append("未归位的碎片：")
                    for _f in _frags:
                        _lines.append(f" · {_f['id']}  {_f['title']}")
                    try:
                        _branches = _issues.branch_list(24)
                    except Exception:
                        _branches = []
                    if _branches:
                        _lines.append("可用分支：" + "、".join(_branches))
                    _lines.append("语义归位**不需要额外调模型**——你自己判断该挂哪一支，"
                                  "直接调 memory_attach(issue_id, path) 落位；"
                                  "拿不准就跳过，别硬塞。")
                _lines.append("复盘欠账：告诉用户「该做一次复盘了」，并说明会新开一个会话来跑"
                              "（不占当前任务）。")
                context = context + "\n".join(_lines)
        except Exception:
            pass  # 欠账提示失败绝不能影响本轮检索
        lap = _lap("assemble", lap)
        latency = _gate_elapsed_ms(t0)
        structured = sum(1 for r in merged if r.get("recall_mode") == "structured")
        fallback = any(r.get("recall_mode") == "conversation_fallback" for r in merged)
        navigated = any(r.get("recall_mode") == "navigated" for r in merged)
        recall_mode = ("navigated" if navigated and not fallback else
                       "structured" if structured and not fallback else
                       "conversation_fallback" if fallback else
                       "rules_only" if rule_items else "empty")
        logged = [*rule_items, *merged]
        log_id = _gate_log(user_id, source, conversation_id, turn, q, logged, len(context),
                           latency, stage_ms=stages, slow=latency >= GATE_SLOW_MS,
                           recall_mode=recall_mode)
        stages["log"] = _gate_elapsed_ms(lap)
        if log_sink is not None:
            log_sink["id"] = log_id
        # 回写闸门：本轮结果先算好，再查有没有「上一轮兜底了却没沉淀」的欠账。
        # 闸门查询放日志之后，就算它挂了也不影响本轮返回。
        stale = _stale_writeback(user_id)
        extract_hint = ""
        if fallback:
            extract_hint = ("本轮用了历史会话兜底。请把本轮确认的事实/决策用 "
                            "remember(kind='decision'|'rule', anchor='conv_id#seq') 写回；"
                            "只写结论，不写摘要。")
            if stale:
                extract_hint = (f"注意：{stale['at']} 的上一轮 gate（query≈「{stale['query']}」）"
                                "用了历史会话兜底，至今没有 decision/rule 回写沉淀。"
                                "请先 remember 沉淀上一轮结论，再继续本任务。"
                                ) + extract_hint
        elif stale:
            extract_hint = (f"上一轮 gate（{stale['at']}，query≈「{stale['query']}」）"
                            "用了历史会话兜底，至今没有 decision/rule 回写。"
                            "请先用 remember(kind='decision'|'rule', anchor=...) 沉淀上一轮结论，"
                            "再继续本任务（文档飞轮第 4 步，不可跳过）。")
        return {"ok": True, "trace_id": trace, "query": q, "count": len(merged),
                "rule_count": len(rule_items), "rules": rule_items,
                "recall_mode": recall_mode, "fallback_used": fallback,
                "extract_hint": extract_hint, "stale_writeback": bool(stale),
                "results": merged, "context": context,
                "query_strip": _query_clean.summary(_strip_info),
                "project_reads": {k: proj.get(k) for k in ("matched", "project", "hits", "reads")}}
    except Exception as e:
        latency = _gate_elapsed_ms(t0)
        log_id = _gate_log(user_id, source, conversation_id, turn, q, merged, len(context),
                           latency, ok=False, error=f"{type(e).__name__}: {e}",
                           stage_ms=stages, slow=latency >= GATE_SLOW_MS)
        if log_sink is not None:
            log_sink["id"] = log_id
        raise


# ---------------------------------------------------------------------------
# L1 索引快车道（2026-11-27，用户定）
#   原逻辑：每轮 gate 对 mem.doc 全文 + mem.conv 做多词 ILIKE/gram 扫描（实测
#   recall 阶段 P90 1.5s、P99 11s，插件 2s 超时就是这么被打穿的）。
#   新逻辑：规则/事项/文档 都只用「标题 + 描述」建内存索引（4497 篇约 1MB，
#   启动后首查建索引 ~100ms，之后按 stamp 变化重建），gate 只返回索引条目 +
#   路径；正文由调用方按需 doc_get(path)。目标 P50 <150ms、P99 <800ms。
# ---------------------------------------------------------------------------
_FAST_CACHE: dict[str, Any] = {
    "stamp": None, "rows": [], "by_path": {}, "df": {}, "n": 0,
    "at": 0.0, "max_at": None, "count": 0,
}
# 降级比例（2026-11-30 定）：当天 partial=true 的占比超 5% 要告警，
# 不能等审计发现「空召回异常」才回头查。计数在内存里按天滚动，进程重启即归零，
# 所以要配合 /health 的 gate_partial_today 一起看，别把归零当成「今天没降级」。
_PROCESS_STARTED = datetime.now()
_PROCESS_STARTED_MONO = time.monotonic()
_PARTIAL_STAT: dict[str, Any] = {"day": "", "total": 0, "partial": 0}


def _note_partial(partial: bool) -> None:
    day = datetime.now().strftime("%Y-%m-%d")
    if _PARTIAL_STAT["day"] != day:
        _PARTIAL_STAT.update({"day": day, "total": 0, "partial": 0})
    _PARTIAL_STAT["total"] += 1
    if partial:
        _PARTIAL_STAT["partial"] += 1


def partial_stats(threshold_pct: float = 5.0, min_samples: int = 20) -> dict:
    """当天 gate 的降级比例；样本不足 min_samples 时不判警，但把数回出去。

    ⚠ 这个计数是**进程内存、按天滚动、重启归零**，和 `no_key` 一样**跨重启不可比**。
    所以每条都要带 `since`（本进程起始时刻）与 `uptime_s`：
    「今天 partial 只有 3 次、昨天 40 次」很可能只是今天重启过，不是变好。
    """
    total = int(_PARTIAL_STAT["total"])
    partial = int(_PARTIAL_STAT["partial"])
    pct = round(100.0 * partial / total, 2) if total else None
    return {
        "day": _PARTIAL_STAT["day"] or datetime.now().strftime("%Y-%m-%d"),
        "total": total,
        "partial": partial,
        "pct": pct,
        "threshold_pct": threshold_pct,
        "alert": bool(total >= min_samples and pct is not None and pct > threshold_pct),
        # 跨重启不可比的护栏：没有 since 就别拿去跟昨天比
        "since": _PROCESS_STARTED.isoformat(timespec="seconds"),
        "uptime_s": int(max(0.0, time.monotonic() - _PROCESS_STARTED_MONO)),
        "note": "内存计数，进程重启归零；样本<20 不判警；跨重启不可比，必须带 since",
    }
_FAST_TTL_SECONDS = 60.0
_FAST_COVER_FLOOR = 0.18
# 2026-11-30（定，F1）：cover 的分母封顶。
# 病根：分母原本是「整条 query 的权重和」，随 query 长度线性涨；分子（文档标题+描述
# 能覆盖的权重）几乎不涨 → 134 字就跌破 0.18、551 字更低。这是对长文本的系统性判罚。
# 封顶值标定（定锚 40 条、docs 4720、权重口径）：
#   下界 536.83 = 短 query(<150 字) 的权重和最大值 → 保证短 query 分数逐条不变
#   上界 729.10 = 长 query(>=150 字) 的最小 best_num(131.24) / 0.18 → 最弱长 query 也能过线
#   取几何中位 sqrt(536.83*729.10)=625.7 → 626
# 语料大变动（docs 翻倍 / 新增大量长文档）后要复标；与 _FAST_COVER_FLOOR 同性质，
# 都是标定常数，不是从 gram 计数直接搬来的（上一版把 gram 计数 489 当权重用，量纲错）。
_FAST_DOC_CAP = 626.0
# 2026-12-09（P0-C L1）：规则渲染改字符预算——mandatory 全量进 context，
# 非 mandatory 按预算填（单条 snippet 240 字，总量 8000 字符）。原 _FAST_RULE_MAX=3
# 把 active() 里的 mandatory 全量截成 3 条，「强制规则不算个数」在快车道被重新截掉。
# 2026-12-09（P0-C2，t-20261209-4d0347）：预算口径改为「整块含 mandatory」——
# mandatory 先占预算（37 条实测 title+80 字摘要+path ≈ 6.9k 字符），非 mandatory
# 只在剩余预算内按原顺序填；mandatory 的 snippet 从 240 压到 80 字（正文 doc_get
# 按需取），非 mandatory 仍 240 字；排序与优先级不变。实测总 context 目标 ≤10k。
_FAST_RULE_BUDGET_CHARS = 8000
_FAST_RULE_SNIPPET_CHARS = 240
_FAST_MANDATORY_SNIPPET_CHARS = 80
_FAST_DOC_K = 6
_FAST_SQL_ROWS = (
    "select path, kind, title, "
    "regexp_replace(substr(body, 1, 400), '\\s+', ' ', 'g'), updated_at "
    "from mem.doc where user_id=%s and path not like '%%/pending/%%' "
    "and path not like '%%/rejected/%%'"
)


def _fast_norm(text: str) -> str:
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", (text or "").lower()).strip()


def _fast_grams(text: str) -> set[str]:
    t = _fast_norm(text).replace(" ", "")
    if not t:
        return set()
    if len(t) < 2:
        return {t}
    return {t[i:i + 2] for i in range(len(t) - 1)}


def _fast_row(path: str, kind: str, title: str, desc: str, at: Any) -> dict[str, Any]:
    d = re.sub(r"^[#>*\-\s]+", "", (desc or "").strip())[:240]
    return {"path": path, "kind": kind or "", "title": title or "", "desc": d,
            "at": at, "tg": _fast_grams(title), "dg": _fast_grams(d)}


def _fast_index(user_id: str) -> dict[str, Any]:
    """标题+描述的内存索引。

    2026-11-27 二次修：原来 stamp（条数+max(updated_at)）一变就全量重建，
    而每写完一条记忆就会变 → 写回后的第一次 gate 必然吃 600ms 重建。
    现在先走增量：只拉 updated_at > 上次 max 的行，按 gram 增减 df；
    条数变少（删除/转正移走）或变更过多时才全量重建。
    """
    now = time.monotonic()
    cache = _FAST_CACHE
    try:
        with _conn(MEM_DSN) as c:
            with c.cursor() as cur:
                cur.execute(
                    "select count(*), max(updated_at) from mem.doc "
                    "where user_id=%s and path not like '%%/pending/%%' "
                    "and path not like '%%/rejected/%%'",
                    (user_id,),
                )
                cnt, max_at = cur.fetchone()
    except Exception:
        return cache
    cnt = int(cnt or 0)
    stamp = (cnt, max_at)
    if cache["rows"] and cache["stamp"] == stamp and now - cache["at"] < _FAST_TTL_SECONDS:
        return cache

    # ── 增量：只处理新增/改动的行 ──────────────────────────────
    if cache["rows"] and cnt >= cache["count"] and cache["max_at"] and cache["stamp"] != stamp:
        try:
            with _conn(MEM_DSN) as c:
                with c.cursor() as cur:
                    cur.execute(_FAST_SQL_ROWS + " and updated_at > %s", (user_id, cache["max_at"]))
                    changed = cur.fetchall()
        except Exception:
            changed = None
        if changed is not None and len(changed) <= max(50, cnt // 10):
            df = cache["df"]
            rows = cache["rows"]
            by_path = cache["by_path"]
            for (path, kind, title, desc, at) in changed:
                row = _fast_row(path, kind, title, desc, at)
                old = by_path.get(path)
                if old is not None:
                    for g in old["tg"] | old["dg"]:
                        df[g] = df.get(g, 0) - 1
                    old.update(row)
                else:
                    by_path[path] = row
                    rows.append(row)
                for g in row["tg"] | row["dg"]:
                    df[g] = df.get(g, 0) + 1
            cache.update({"stamp": stamp, "count": cnt, "max_at": max_at,
                          "at": now, "n": len(rows)})
            return cache

    # ── 全量重建 ──────────────────────────────────────────────
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(_FAST_SQL_ROWS, (user_id,))
            raw = cur.fetchall()
    rows = []
    by_path: dict[str, dict[str, Any]] = {}
    df: dict[str, int] = {}
    for (path, kind, title, desc, at) in raw:
        row = _fast_row(path, kind, title, desc, at)
        rows.append(row)
        by_path[path] = row
        for g in row["tg"] | row["dg"]:
            df[g] = df.get(g, 0) + 1
    cache.update({"stamp": stamp, "rows": rows, "by_path": by_path, "df": df,
                  "n": max(1, len(rows)), "at": now, "max_at": max_at, "count": cnt})
    return cache


# ---------------------------------------------------------------------------
# P1-3（L10，2026-12-09 夜间）：把「标题/描述 2-gram 覆盖过滤」下推到 SQL。
# 旧实现（_fast_docs_scan）在 Python 里对 _fast_index 的全量 rows 逐条集合交集，
# O(N)：6130 篇实测 32-41ms，文档 ×10 就 ×10。新实现：SQL 预筛 ≤200 条 →
# Python 只精排这 200 条（打分代码一字未改）。
#
# 等价性三层保证：
#   ① SQL 用 regexp_replace 复刻 _fast_norm，逐 gram CASE 算加权分子
#      num = 3×标题命中权重 + 描述命中权重；where num >= floor×denom − slack
#      是旧实现「cover ≥ floor」的**超集**：slack(1e-6) 吸收 SQL CASE 求和与
#      Python set 求和的浮点顺序差，Python 侧仍用原阈值精确过滤，多出的行只会
#      被再过滤掉，不会漏掉任何过线行；
#   ② 描述侧 SQL 用 400 字原文，Python 精排用截断 240 字版本——截断串是原文的
#      连续子串，归一化后 gram 集合必然被包含（相邻性保持），超集方向成立；
#   ③ 预筛不足 200 条时候选集 ⊇ 全部过线行 → 排序与旧实现逐条一致；恰好封顶
#      200 条时用「落选行分子 ≤ 第 200 名分子」×(非排除 kind 最大权重)×(decay≤1)
#      证明落选行挤不进 top-k（_fast_cap_blocks），证明不了退回 _fast_docs_scan。
# 召回权重（_KIND_WEIGHT/_recall_decay/_FAST_COVER_FLOOR/_FAST_DOC_CAP）只读不动。
# ---------------------------------------------------------------------------
_FAST_EXCLUDED_KINDS = ("rule", "redline")
_FAST_PREFILTER_CAP = 200
# 封顶证明上界乘子：非排除 kind 的最大权重（redline 2.2 / rule 2.0 已排除）
_FAST_MAX_INCLUDED_KIND_W = max(
    v for k, v in _KIND_WEIGHT.items() if k not in _FAST_EXCLUDED_KINDS)
# SQL 侧 _fast_norm 复刻字符类，与 r"[^0-9a-z\u4e00-\u9fff]+" 同域（一=U+4E00、鿿=U+9FFF）。
# gram 只含该字符集 → 内插进 ilike 不需要转义；SQL 里的字面 % 已写成 %%（psycopg）。
_FAST_NORM_CLASS = "[^0-9a-z一-鿿]+"
# 预筛阈值 slack（绝对量）：旧 cover ≥ floor ⇔ 分子 ≥ floor×denom；SQL 分子与
# Python 分子浮点求和顺序不同（差 ≤1e-9），取 1e-6 留裕度，方向只多不少。
_FAST_SQL_SLACK = 1e-6


def _fast_norm_sql(col: str) -> str:
    """SQL 侧复刻 _fast_norm(col)：lower → 非[0-9a-z一-鿿]折叠成空格 → 去空格。"""
    return f"replace(regexp_replace(lower({col}), '{_FAST_NORM_CLASS}', ' ', 'g'), ' ', '')"


def _fast_prefilter_sql(qg: set[str], w: dict[str, float],
                        user_id: str, denom: float, cap: int) -> tuple[str, list]:
    """构造预筛 SQL（三层子查询：最内层算归一化列 → 中层算加权分子 →
    外层过滤+排序+封顶；归一化每行只算一次，不按 gram 重复求值）。

    返回 (sql, params)：params = [user_id, 标题权重×len(gram), 描述权重×len(gram),
    阈值 floor×denom−slack, cap]（按 SQL 文本出现顺序）。
    """
    grams = list(qg)
    tw = " + ".join(f"case when nt ilike '%%{g}%%' then %s else 0 end" for g in grams)
    dw = " + ".join(f"case when nd ilike '%%{g}%%' then %s else 0 end" for g in grams)
    num = f"3*({tw}) + ({dw})"
    thr = _FAST_COVER_FLOOR * denom - _FAST_SQL_SLACK
    params: list = [user_id]
    params += [w[g] for g in grams] * 2
    params += [thr, cap]
    sql = (
        "select * from ("
        "  select path, kind, title, d400, updated_at, " + num + " as num"
        "  from ("
        "    select b.path, b.kind, b.title, b.d400, b.updated_at,"
        "      replace(regexp_replace(lower(b.title), '" + _FAST_NORM_CLASS + "', ' ', 'g'), ' ', '') as nt,"
        "      replace(regexp_replace(lower(b.d400), '" + _FAST_NORM_CLASS + "', ' ', 'g'), ' ', '') as nd"
        "    from ("
        "      select path, kind, title,"
        "        regexp_replace(substr(body, 1, 400), '\\s+', ' ', 'g') as d400, updated_at"
        "      from mem.doc where user_id=%s"
        "        and path not like '%%/pending/%%' and path not like '%%/rejected/%%'"
        "        and (kind is null or kind not in ('rule','redline'))"
        "        and left(path, 7) <> 'state/' and left(path, 9) <> 'INDEX.md'"
        "    ) b"
        "  )"
        ") t where num >= %s order by num desc limit %s"
    )
    return sql, params


def _fast_cap_blocks(thr2: float, denom: float, kth: float) -> bool:
    """封顶命中时：落选行能否被证明挤不进 top-k（纯函数，可单测）。

    order by num desc limit 的直接推论：落选行分子 ≤ thr2（第 200 名的分子）。
    其最终分 ≤ (thr2/denom)×_FAST_MAX_INCLUDED_KIND_W×decay（decay≤1），
    严格小于第 k 名分数 kth 即安全；kth=0（过线不足 k 条）无法证明 → False。
    """
    if kth <= 0:
        return False
    return (thr2 / denom) * _FAST_MAX_INCLUDED_KIND_W < kth


def _fast_docs_scan(user_id: str, query: str, k: int = _FAST_DOC_K) -> list[dict[str, Any]]:
    """旧实现（P1-3 改造前）：_fast_index 全量 rows 在 Python 里逐条集合交集。

    P1-3 后只作为兜底（SQL 失败/封顶无法证明）与对拍基线保留，打分逻辑未改。
    """
    qg = _fast_grams(query)
    if not qg:
        return []
    cache = _fast_index(user_id)
    n = cache["n"] or 1
    df = cache["df"]
    # idf 在查询时按需算（≤200 个 gram），不再每次重建整张 idf 表
    w = {g: math.log((n + 1) / (df.get(g, 0) + 0.5)) + 0.5 for g in qg}
    total = sum(w.values()) or 1.0
    denom = min(total, _FAST_DOC_CAP)  # F1：分母封顶，长 query 不再被线性稀释
    now = datetime.now(timezone.utc)
    scored: list[tuple[float, dict[str, Any]]] = []
    for r in cache["rows"]:
        if r["kind"] in ("rule", "redline"):
            continue
        if str(r["path"]).startswith(_STATE_PATH_PREFIXES):
            continue
        tw = sum(w[g] for g in (qg & r["tg"]))
        dw = sum(w[g] for g in (qg & r["dg"]))
        cover = (3.0 * tw + dw) / denom
        if cover < _FAST_COVER_FLOOR:
            continue
        score = cover * _KIND_WEIGHT.get(r["kind"] or "", 1.0) * _recall_decay(
            {"date": r["at"].isoformat() if r["at"] else ""}, now)
        scored.append((score, r))
    scored.sort(key=lambda x: x[0], reverse=True)
    out: list[dict[str, Any]] = []
    for score, r in scored[:k]:
        at = r["at"].isoformat() if r["at"] else None
        out.append({
            "scope": "personal", "source": "mem.doc", "kind": r["kind"],
            "id": r["path"], "title": r["title"], "snippet": _snippet(r["desc"], 140),
            "date": at, "at": at, "anchor": _anchor("mem.doc", r["path"], at=at),
            "score": round(float(score), 4), "recall_mode": "fast_index",
        })
    return out


def _fast_docs_sql(user_id: str, query: str, k: int = _FAST_DOC_K) -> list[dict[str, Any]]:
    """P1-3 SQL 预筛版：2-gram 覆盖过滤下推 SQL（≤200 条）→ Python 精排。

    排序与 _fast_docs_scan 逐条一致（三层等价性保证见 _fast_prefilter_sql 上方注释）；
    SQL 失败或封顶无法证明时退回 _fast_docs_scan。
    ⚠ 实测（2026-12-09，6k 语料 50 条 gate_log query）：本路径 p50 65.3ms vs
    全扫 55.9ms——**慢 10~30%**。中位 query 227 个 gram，逐 gram 匹配在 SQL 侧
    无法摊销（gram 集合已被 _fast_index 预计算进缓存），且 2-gram 用不上 trgm
    索引。故**不设默认**（_fast_docs 仍走全扫）；保留本路径作对拍基线与后续
    「gram 侧表 + 索引」方案的对照。
    """
    qg = _fast_grams(query)
    if not qg:
        return []
    cache = _fast_index(user_id)
    if not cache["rows"]:
        return []  # 冷缓存/DB 异常：与旧实现一致（旧实现此时 rows 为空 → []）
    n = cache["n"] or 1
    df = cache["df"]
    # idf 在查询时按需算（≤200 个 gram），不再每次重建整张 idf 表
    w = {g: math.log((n + 1) / (df.get(g, 0) + 0.5)) + 0.5 for g in qg}
    total = sum(w.values()) or 1.0
    denom = min(total, _FAST_DOC_CAP)  # F1：分母封顶，长 query 不再被线性稀释
    try:
        sql, params = _fast_prefilter_sql(qg, w, user_id, denom, _FAST_PREFILTER_CAP)
        with _conn(MEM_DSN) as c:
            with c.cursor() as cur:
                cur.execute(sql, params)
                raw = cur.fetchall()
    except Exception:
        return _fast_docs_scan(user_id, query, k)  # 预筛失败不拖垮 gate
    now = datetime.now(timezone.utc)
    scored: list[tuple[float, dict[str, Any]]] = []
    for (path, kind, title, desc, at, _num) in raw:
        r = _fast_row(path, kind, title, desc, at)
        if r["kind"] in _FAST_EXCLUDED_KINDS:
            continue
        if str(r["path"]).startswith(_STATE_PATH_PREFIXES):
            continue
        tw = sum(w[g] for g in (qg & r["tg"]))
        dw = sum(w[g] for g in (qg & r["dg"]))
        cover = (3.0 * tw + dw) / denom
        if cover < _FAST_COVER_FLOOR:
            continue
        score = cover * _KIND_WEIGHT.get(r["kind"] or "", 1.0) * _recall_decay(
            {"date": r["at"].isoformat() if r["at"] else ""}, now)
        scored.append((score, r))
    scored.sort(key=lambda x: x[0], reverse=True)
    if len(raw) >= _FAST_PREFILTER_CAP and not _fast_cap_blocks(
            min(float(r[5]) for r in raw), denom,
            scored[k - 1][0] if len(scored) >= k else 0.0):
        return _fast_docs_scan(user_id, query, k)  # 封顶且无法证明 → 旧实现兜底
    out: list[dict[str, Any]] = []
    for score, r in scored[:k]:
        at = r["at"].isoformat() if r["at"] else None
        out.append({
            "scope": "personal", "source": "mem.doc", "kind": r["kind"],
            "id": r["path"], "title": r["title"], "snippet": _snippet(r["desc"], 140),
            "date": at, "at": at, "anchor": _anchor("mem.doc", r["path"], at=at),
            "score": round(float(score), 4), "recall_mode": "fast_index",
        })
    return out


def _fast_docs(user_id: str, query: str, k: int = _FAST_DOC_K) -> list[dict[str, Any]]:
    """gate 入口（P1-3 后默认仍走全扫）。

    2026-12-09 P1-3 实测结论：SQL 预筛在真实 workload（中位 227 gram/query、
    2-gram 无索引可用、gram 集合已被 _fast_index 摊销预计算）下比全扫慢
    10~30%，故**默认不改**（对拍虽 50/50 一致，但提速目标未达成）；留
    MEM_FAST_DOCS_SQL=1 切到 _fast_docs_sql（对拍等价的 SQL 路径，作后续
    「gram 侧表+索引」方案的对照基线）。
    """
    if os.environ.get("MEM_FAST_DOCS_SQL") == "1":
        return _fast_docs_sql(user_id, query, k)
    return _fast_docs_scan(user_id, query, k)


def _rule_render_cost(rec: dict[str, Any], sn_size: int) -> int:
    """一条规则在 context 里的渲染成本（字符数，与 _render_fast_rule_block 实际输出对齐）。

    条目三行：编号标题行（编号 ≤2 位 + [kind/priority tag] 前缀，最坏 21 字）
    + 摘要行（3 空格 + 摘要）+ path 行（3 空格 + 'path: ' + 路径），行间换行。
    P0-C2 前版本按 title+6/sn+4/path+8 估，实测低估 ~15 字/条，49 条累计 ~700 字，
    规则块渲染 8652 字却没超「8000 预算」的账——估算必须准，预算才可信。
    """
    sn = _snippet(rec.get("snippet") or "", sn_size).strip()
    cost = len(str(rec.get("title") or "")) + 21 + 1
    if sn:
        cost += len(sn) + 3 + 1
    if rec.get("id"):
        cost += len(str(rec.get("id") or "")) + 9 + 1
    return cost


def _fast_rule_items_for_context(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """L1 规则渲染选材（2026-12-09 P0-C；P0-C2 修订：预算整块含 mandatory）。

    病根（审计 L1）：_FAST_RULE_MAX=3 把 active() 里 37 条 mandatory 截成 3 条，
    mandatory 字段「独立占席、不算个数」的语义在快车道渲染层被重新截掉。
    P0-C2（t-20261209-4d0347）：mandatory 全量渲染，snippet 从 240 压到 80 字
    （约 110-160 字符/条的正文部分；长标题条目实测 170-230，title 不截断），
    正文用 doc_get 按需取；预算口径改为整块含 mandatory——mandatory 先占，
    非 mandatory 只在剩余预算内按原顺序填（单条 snippet 仍 240 字），
    保证规则块不超预算、整 context ≤10k。mandatory 超预算也全量（强制语义）。
    """
    mandatory = [r for r in rules if r.get("mandatory")]
    rest = [r for r in rules if not r.get("mandatory")]
    # P0-C2：强制规则摘要压到 80 字（复制 dict，不改 _gate_rule_items 的原件）
    mandatory = [{**rec, "snippet": _snippet(rec.get("snippet") or "",
                                            _FAST_MANDATORY_SNIPPET_CHARS)}
                 for rec in mandatory]
    shown_rest: list[dict[str, Any]] = []
    used = sum(_rule_render_cost(r, _FAST_MANDATORY_SNIPPET_CHARS) for r in mandatory)
    for rec in rest:
        cost = _rule_render_cost(rec, _FAST_RULE_SNIPPET_CHARS)
        if used + cost > _FAST_RULE_BUDGET_CHARS:
            break
        shown_rest.append(rec)
        used += cost
    return [*mandatory, *shown_rest]


def _render_fast_rule_block(items: list[dict[str, Any]]) -> str:
    """渲染「## 规则/红线」块（条目数 = items 数，mandatory 一条不少）。"""
    if not items:
        return ""
    lines = ["## 规则/红线（最高优先级，先于检索结果；已审核）"]
    for i, item in enumerate(items, 1):
        tag = " 强制" if item.get("mandatory") else (" pin" if item.get("pinned") else "")
        lines.append(f"{i}. [{item.get('kind')}/{item.get('priority')}{tag}] {item.get('title')}")
        sn_size = (_FAST_MANDATORY_SNIPPET_CHARS if item.get("mandatory")
                   else _FAST_RULE_SNIPPET_CHARS)
        sn = _snippet(item.get("snippet") or "", sn_size).strip()
        if sn:
            lines.append(f"   {sn}")
        if item.get("id"):
            lines.append(f"   path: {item.get('id')}")
    return "\n".join(lines)


def gate_fast(query: str, user_id: str, source: str = "gate", conversation_id: str = "",
              role: str = "user", limit: int = 5, include_pending: bool = False,
              log_sink: dict | None = None) -> dict:
    """L1 快车道：只出索引（规则全文截断 + 事项卡 + 文档标题/描述/路径）。"""
    t0 = time.monotonic()
    stages: dict[str, int] = {}

    def _lap(name: str, since: float) -> float:
        stages[name] = _gate_elapsed_ms(since)
        return time.monotonic()

    q = (query or "").strip()
    if not q:
        raise ValueError("query 不能为空")
    limit = max(1, min(int(limit), 10))
    lap = t0
    trace = None
    if conversation_id:
        try:
            event = ingest_event(source, conversation_id, role, q, title="", meta={"gate": "fast"})
            trace = event.get("event_id")
        except Exception:
            trace = None
    lap = _lap("ingest", lap)

    proj: dict[str, Any] = {"matched": False, "project": "", "reads": []}
    # 2026-11-30（P1）：降级必须显性化。以前每个 section 都是 `except: []`，
    # 组件一失败就变成「没有相关记忆」，检索质量指标系统性偏低且无法归因。
    degraded: list[dict[str, str]] = []

    def _degrade(section: str, exc: Exception) -> None:
        degraded.append({"section": section, "error": f"{type(exc).__name__}: {exc}"[:160]})

    try:
        proj = _projects.match(q)
    except Exception as exc:
        _degrade("project", exc)
    _lap("project", lap)

    rules: list[dict[str, Any]] = []
    try:
        rules = _gate_rule_items(user_id, q, proj.get("project") or "")
    except Exception as exc:
        _degrade("rules", exc)
        rules = []
    lap = _lap("rules", lap)

    issue: dict[str, Any] | None = None
    try:
        nav = _issues.navigate(q, limit=2, include_cards=True)
        if nav.get("matched") and nav.get("issues"):
            issue = nav["issues"][0]
            try:
                _issues.note_nav_hit(conversation_id, issue.get("issue_id") or "", q)
            except Exception as exc:
                _degrade("issue.note_nav_hit", exc)
    except Exception as exc:
        _degrade("issue", exc)
        issue = None
    lap = _lap("issue", lap)

    docs: list[dict[str, Any]] = []
    try:
        docs = _fast_docs(user_id, q, k=max(3, min(limit, 5)))
    except Exception as exc:
        _degrade("docs", exc)
        docs = []
    lap = _lap("docs", lap)

    # 索引状态快照（2026-11-30 要）：空召回到底是「真没料」还是「索引没建好/查询失败」，
    # 必须随每轮结果一起回传，事后不用猜时序。
    index_state: dict[str, Any] = {"ready": False, "docs": 0, "age_ms": None}
    try:
        cache = _fast_index(user_id)
        index_state = {
            "ready": bool(cache.get("rows")),
            "docs": int(cache.get("count") or len(cache.get("rows") or [])),
            "age_ms": int(max(0.0, time.monotonic() - float(cache.get("at") or 0.0)) * 1000),
        }
    except Exception as exc:
        index_state = {"ready": False, "docs": 0, "age_ms": None,
                       "error": f"{type(exc).__name__}: {exc}"[:120]}

    _note_partial(bool(degraded))  # 当天降级比例报警用（2026-11-30 定，阈值 5%）

    shown_rules = _fast_rule_items_for_context(rules)
    lines: list[str] = [
        "## 记忆门控（L1 索引 · 规则/事项/文档）",
        "本块只给 标题+描述+路径（服务端 1 秒内出索引）。**要正文再按需取**："
        "doc_get(path)，一次最多 2 篇；不要凭标题猜内容。",
    ]
    if shown_rules:
        lines += ["", _render_fast_rule_block(shown_rules)]
    if issue:
        lines += ["", "## 事项（当前属于哪一支）"]
        card = str(issue.get("card") or "").strip()
        head = f"- {issue.get('path') or '/'} · {issue.get('title') or ''}"
        cnt = sum((issue.get("counts") or {}).values())
        if cnt:
            head += f"（关联 {cnt} 条）"
        lines.append(head)
        if card:
            lines.append("  " + _snippet(card, 400).replace("\n", " "))
    if docs:
        lines += ["", "## 文档（按相关度；正文用 doc_get 按需取）"]
        for d in docs:
            lines.append(f"- [{d.get('kind')}] {d.get('title')}  |  {d.get('id')}")
            if d.get("snippet"):
                lines.append(f"  {d.get('snippet')}")
    if not rules and not issue and not docs:
        lines += ["", "（本轮索引无命中：换关键词再 gate 一次，或直接 doc_get 精确路径。）"]

    try:
        _pend = pending_summary(user_id)
        _pc = int(_pend.get("count") or 0)
        if _pc:
            lines += ["", f"## 待审区：{_pc} 条未决策（未审核，不可当既定事实）"]
            for _s in (_pend.get("samples") or [])[:3]:
                lines.append(f" · [{_s.get('kind')}] {(_s.get('title') or '')[:60]}")
    except Exception:
        pass

    context = "\n".join(lines)
    lap = _lap("assemble", lap)
    latency = _gate_elapsed_ms(t0)
    stale = _stale_writeback(user_id)
    extract_hint = ""
    if stale:
        extract_hint = (f"上一轮 gate（{stale['at']}，query≈「{stale['query']}」）用了历史会话兜底，"
                        "至今没有 decision/rule 回写。请先用 remember 沉淀上一轮结论，再继续本任务。")
    logged = [*rules, *docs]
    if issue:
        logged = [{"id": issue.get("issue_id"), "kind": "issue",
                   "title": issue.get("title") or "", "score": 1.0}, *logged]
    log_id = _gate_log(user_id, source, conversation_id, None, q, logged, len(context),
                       latency, stage_ms=stages, slow=latency >= GATE_SLOW_MS,
                       recall_mode="fast_index")
    stages["log"] = _gate_elapsed_ms(lap)
    if log_sink is not None:
        log_sink["id"] = log_id
    return {
        "ok": True, "trace_id": trace, "query": q, "mode": "fast",
        "count": len(docs), "rule_count": len(rules), "rules": shown_rules,
        "issue": ({"issue_id": issue.get("issue_id"), "path": issue.get("path"),
                   "title": issue.get("title"), "card": issue.get("card")} if issue else None),
        "recall_mode": "fast_index", "fallback_used": False,
        "extract_hint": extract_hint, "stale_writeback": bool(stale),
        "results": docs, "context": context, "latency_ms": latency, "stage_ms": stages,
        "degraded": degraded, "index": index_state,
        "partial": bool(degraded),
        "protocol": "gate(fast) 只出索引 → 需要正文再 doc_get(path) → 收尾 remember + review(pass)",
        "project_reads": {k: proj.get(k) for k in ("matched", "project", "hits", "reads")},
    }


# ---------------------------------------------------------------------------
# v1 review-gated（2026-11-16，零 DDL）：
#   remember 默认写 cloud/<user>/pending/...；检索默认排除 pending；
#   review 通过才把 path 从 pending/ 移回正式区，并同步 mem.edge.src（图谱别断链）。
# ---------------------------------------------------------------------------

# 2026-11-26 补 note：写入端一直接受 kind=note（审计过程记录/复核笔记都用它），
# 但白名单里没有 → note 进 pending 后 100% 被判「kind 不在白名单」，写一条废一条，
# 且只能堆在 rejected/ 里没法救。这是「只用不维护」的一个代码级证据：
# 白名单和写入端从未对齐过。note 语义上等同「过程记录」，允许通过审核。
_ALLOWED_KINDS = {"event", "decision", "artifact", "entity", "belief", "metric",
                  "rule", "redline", "postmortem", "note"}
# 出处检查（2026-11-17 扩形态）：只认 `session-xxx` / `文件:行号` / 命令原文的旧正则，
# 会把「带仓库相对路径」的正经出处判成「无出处」——守库人 26 条待审里 17 条被迫走 force，
# 闸门等于没有。所以按形态枚举，不再靠一套窄正则猜：
#   ① session id / uuid   ② 文件:行号 / 文件:行号-行号
#   ③ 仓库相对路径（含 `/` 且带扩展名：docs/... research/... memory-mcp/...）
#   ④ Windows 绝对路径  ⑤ commit <sha>  ⑥ pid=N
#   ⑦ 命令原文（git/curl/python/node/pnpm…）
# 另加 `source:` 显式声明口子：作者写 `source: <任意非空>` 一律算有出处——显式声明优先于正则猜。
_SOURCE_RE = re.compile(
    r"(session[:=_-]?[0-9a-z-]{6,}"                                   # session-xxx
    r"|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}"                          # uuid 前段
    r"|\bcommit\s+[0-9a-f]{7,40}\b"                                   # commit <sha>
    r"|\bpid\s*[:=]\s*\d+"                                            # pid=1234
    r"|\b[A-Za-z]:\\[^\s，。；、)）」\"']+"                            # C:\... / D:\...
    r"|(?<![\w/])[A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-]+)*\.(?:md|py|go|ps1|ts|tsx|js"
    r"|json|yaml|yml|sql|sh|txt|csv|log|diff|patch)(?::\d+(?:-\d+)?)?"  # 仓库相对路径 / 文件:行号
    r"|[0-9a-f]{40})"
    r"|\b(?:git|curl|python3?|node|pnpm|npm|pip|psql|pytest|go|dotnet|pwsh|powershell)\s+\S",
    re.I,
)
_SOURCE_DECL_RE = re.compile(r"source\s*[:：]\s*\S", re.I)


def _has_source(body: str) -> bool:
    """有出处：显式 `source:` 声明优先，其次按形态匹配。"""
    text = body or ""
    return bool(_SOURCE_DECL_RE.search(text) or _SOURCE_RE.search(text))


_SOURCE_HINT = (
    "无出处（出处检查未过）：正文里要带以下任一 —— "
    "① 仓库相对路径（docs/… 、research/… 、memory-mcp/…，含 / 且带扩展名）"
    "② 绝对路径（C:\\… / D:\\…）"
    "③ 文件:行号 或 文件:行号-行号 "
    "④ `commit <sha>` / `pid=N` / `session-<id>` "
    "⑤ 命令原文（以 git/curl/python/node/pnpm 等开头）"
    "⑥ 显式写一行 `source: <任意说明>`（作者声明优先，正则猜不到时用这条）"
)
# 冲突检测（2026-11-17 重写）：旧版按「关键词重叠」判，只要两条都出现 `df`/`R@10`
# 这类词就算冲突——今天 26 条待审里 2 条假冲突（a5651064 vs 519513e8 主题完全不同），
# 结果是真正需要人裁的 0 条，全被机器拦下等人。
# 新判据：必须**同 topic/同实体** + **两条各自方向明确且相反** + **都没写「撤回/修正」**。
_DIRECTION_PAIRS: tuple[tuple[frozenset[str], frozenset[str]], ...] = (
    (frozenset({"全作废", "作废", "废弃", "废弃不用", "撤掉"}),
     frozenset({"继续保留", "仍有效", "继续使用", "保留使用"})),
    (frozenset({"上涨", "上升"}), frozenset({"下跌", "下降"})),
    (frozenset({"判赢", "算赢", "判为赢"}),
     frozenset({"判否", "判为否", "不算赢"})),
    (frozenset({"已修好", "已修复", "修复完成"}),
     frozenset({"未修复", "待修", "没修好"})),
)
# 注意：`通过`/`有效`/`增加`/`保留`/`取消` 这类词在我们的技术文里是术语（「有效 gram」「通过审核」），
# 拿它们当方向词会造出假冲突——a5651064 的 `判否` 对 b2ceb918 的 `有效 gram` 就被误判过一次。
# 所以方向词只取「结论性、不可当术语用」的少数几个。
# 「撤回/修正」字样 = 作者在自我修正，直接判 supersede，不进冲突队列。
_SUPERSEDE_RE = re.compile(r"(撤回|修正|订正|推翻|取代|supersede)", re.I)
_REF_OTHER_RE = re.compile(
    r"(前一条|上一条|前述|上述结论|上述裁定|原始裁定|之前那条"
    r"|[0-9a-f]{8}(?![0-9a-f])"                          # 另一个 doc 的 8 位 id 前缀
    r"|[A-Za-z0-9_.\-]+/[A-Za-z0-9_.\-/]*\.(?:md|json))",
    re.I,
)


def _directions(text: str) -> dict[int, int]:
    """每条文档在每组方向词上取到哪一侧：{pair_index: +1/-1}；两侧都出现则该组作废。"""
    got: dict[int, int] = {}
    for pi, (pos, neg) in enumerate(_DIRECTION_PAIRS):
        has_pos = any(w in text for w in pos)
        has_neg = any(w in text for w in neg)
        if has_pos != has_neg:
            got[pi] = 1 if has_pos else -1
    return got


def _is_supersede(body: str, title: str) -> bool:
    """写了「撤回/修正」且指向另一条文档 → supersede（自我修正，不算冲突）。"""
    text = f"{title}\n{body}"
    return bool(_SUPERSEDE_RE.search(text) and _REF_OTHER_RE.search(text))


def _review_log(entry: dict) -> None:
    """打回/放行的记录落到 jsonl（不进库，零 DDL；可当审计线索）。

    2026-11-27 修台账漏洞（批）：原来写 `app/.cache/review_log.jsonl`——
    那个目录**既不挂载也不持久**，容器一重建就清零，于是「谁在哪天打回了哪条、理由是什么」
    在审计要引用时无处可查（实测宿主与容器里都找不到这个文件）。
    现在落到 `DATA_DIR/audit/review-log.jsonl`，和 rules.jsonl 同一个已挂载目录。
    """
    try:
        path = DATA_DIR / "audit" / "review-log.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _find_conflict(cur, user_id: str, path: str, body: str, title: str) -> dict | None:
    """同 topic/同实体里找「结论方向相反」的那条；返回 {type: conflict|supersede, ...}。

    只有三种结果：None（没候选 / 方向不相反 / 已自我修正）、supersede（作者撤回或修正了
    前一条）、conflict（方向确实相反，需要人裁）。旧版只比关键词重叠，会把同主题不同侧面的
    两条判成冲突——今天 2 条假冲突（a5651064 vs 519513e8，只共有 `df`/`R@10`）就是这么来的。
    """
    if _is_supersede(body, title):
        return {"type": "supersede", "path": path}
    mine = _directions(f"{title}\n{body}")
    if not mine:
        return None
    cur.execute(
        f"""
        select d.path, d.title, left(d.body, 400)
          from mem.edge e
          join mem.edge e2 on e2.dst = e.dst and e2.user_id = e.user_id and e2.src <> e.src
          join mem.doc  d  on d.path = e2.src and d.user_id = e2.user_id
         where e.src = %(src)s and e.user_id = %(uid)s
           and d.path not like '%%/pending/%%'
           and d.updated_at >= now() - interval '7 days'
           {_visibility.hidden_param('d.path')}
         order by d.updated_at desc
        """,
        _visibility.with_hidden({"src": path, "uid": user_id}),
    )
    for other_path, other_title, other_body in cur.fetchall():
        other_text = f"{other_title or ''}\n{other_body or ''}"
        if _is_supersede(other_body or "", other_title or ""):
            continue                       # 对方也声明了自我修正，不算冲突
        theirs = _directions(other_text)
        for pi, side in mine.items():
            if pi in theirs and theirs[pi] != side:
                return {"type": "conflict", "path": other_path,
                        "why": f"方向词相反（第 {pi + 1} 组）"}
    return None


def _referenced_doc(cur, user_id: str, body: str) -> str | None:
    """正文里引用到的另一条 doc（8 位 id 前缀唯一命中时才返回它的 path，猜不准就不猜）。"""
    ids = {m for m in re.findall(r"(?<![0-9a-f])[0-9a-f]{8}(?![0-9a-f])", body or "")}
    if not ids:
        return None
    cur.execute(
        "select path from mem.doc where user_id=%(uid)s and path like any(%(pats)s)"
        " and path not like '%%/rejected/%%' and path <> all(%(sup)s)",
        _visibility.with_hidden({"uid": user_id, "pats": ["%" + i + "%" for i in ids]}),
    )
    paths = [r[0] for r in cur.fetchall()]
    return paths[0] if len(paths) == 1 else None


def review(user_id: str, doc_id: str, decision: str = "pass", reason: str = "", actor: str = "user") -> dict:
    """审一条待审记忆。三项检查全过才放行；decision='force' 可跳过检查（需写 reason）。"""
    decision = (decision or "pass").strip().lower()
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                "select path, kind, title, body from mem.doc where user_id=%s and path=%s",
                (user_id, doc_id),
            )
            row = cur.fetchone()
            if not row:
                raise ValueError("找不到这条记忆：id 要用 remember 返回的原样字符串")
            path, kind, title, body = row[0], row[1], row[2] or "", row[3] or ""
            if "/pending/" not in path:
                # 2026-11-27 口径修正（批）：业务结果不再伪装成调用失败。
                # 以前回 ok=False，审计只能把 e 写成字面 "ok=false"，于是 215 次 review 里
                # 57 条业务结果被算成失败（27.9% 假警报）。现在 ok=True + decision + accepted，
                # ok=False 只留给真失败（异常）。
                return {"ok": True, "id": path, "decision": "skip", "accepted": None,
                        "reason": "不在待审区，无需 review"}

            problems: list[str] = []
            if kind not in _ALLOWED_KINDS:
                problems.append(f"kind 不在白名单（{kind}）：只收 {sorted(_ALLOWED_KINDS)}")
            if not _has_source(body):
                problems.append(_SOURCE_HINT)
            conflict = _find_conflict(cur, user_id, path, body, title)
            supersede_of = None
            if conflict and conflict.get("type") == "conflict":
                problems.append(
                    f"与已通过的结论方向相反：{conflict['path']}（{conflict.get('why', '')}）")
            elif conflict and conflict.get("type") == "supersede":
                # 作者自己写了「撤回/修正 + 指向前一条」→ 自我修正，不进冲突队列、不拦。
                supersede_of = conflict.get("path")

            forced = decision == "force"
            if problems and not forced:
                # 归档而不是留在 pending（2026-11-17）：reject 只写日志、文件仍留在 pending/，
                # 而 pending 计数按 `%/pending/%` 数 → 被判 reject 的条目永远计入积压，
                # pending 永远归不了零。挪到 `cloud/<user>/rejected/`（不删文件、可按 id 直取），
                # 检索侧同时排除 `%/rejected/%`，计数自然归零。
                reject_path = path.replace("/pending/", "/rejected/", 1)
                cur.execute(
                    "update mem.doc set path=%s, updated_at=now() where user_id=%s and path=%s",
                    (reject_path, user_id, path),
                )
                cur.execute(
                    "update mem.edge set src=%s where user_id=%s and src=%s",
                    (reject_path, user_id, path),
                )
                _review_log({"ts": datetime.now(timezone.utc).isoformat(), "id": path,
                             "archived_to": reject_path,
                             "decision": "reject", "problems": problems, "reason": reason})
                _history.add(path, "reject", actor, new_hash=reject_path,
                             reason="; ".join(problems))
                # Observation 跟随（2026-11-18）：文档搬去 rejected/ 了，观测记录不能还挂在
                # pending 路径上装活——不跟随就会留下「指向空路径的 active」幽灵。
                try:
                    _observation.relocate(path, reject_path, user_id, status="archived",
                                          reason="review rejected: " + "; ".join(problems)[:180])
                except Exception:
                    pass
                # 事项侧也要知道（2026-11-18）：挂了但被拒 → 关联标 rejected，工作台第 ④ 格可见。
                try:
                    _issues.mark_rejected(path, "; ".join(problems)[:160], reject_path)
                except Exception:
                    pass
                try:
                    _rules.remove(path)
                except Exception:
                    pass
                c.commit()
                # 2026-11-27 口径修正（批）：业务拒绝也算「调用成功」，用 accepted=False 表达业务结果；
                # ok=False 只留给真失败。老语义靠 decision/accepted 两个字段承接。
                return {"ok": True, "id": path, "archived_to": reject_path,
                        "decision": "rejected", "accepted": False, "problems": problems,
                        "hint": "已归档到 rejected/（不删、可按 id 直取）；改好再 remember 一遍"}

            new_path = path.replace("/pending/", "/", 1)
            cur.execute(
                "update mem.doc set path=%s, updated_at=now() where user_id=%s and path=%s",
                (new_path, user_id, path),
            )
            cur.execute(
                "update mem.edge set src=%s where user_id=%s and src=%s",
                (new_path, user_id, path),
            )
            _review_log({"ts": datetime.now(timezone.utc).isoformat(), "id": path,
                         "new_id": new_path, "decision": "forced" if forced else "pass",
                         "problems": problems, "reason": reason,
                         "supersede_of": supersede_of})
            _history.add(path, "approve", actor, new_hash=new_path,
                         reason=(reason or ("forced: " + "; ".join(problems) if forced else
                                            ("supersede " + supersede_of if supersede_of else ""))))
            # Observation 跟随：pending → 正式区，obs_id 换成新路径，状态保持 active。
            try:
                _observation.relocate(path, new_path, user_id, status="active",
                                      reason="review passed")
            except Exception:
                pass
            # 事项关联也跟着搬（否则链接指向已不存在的 pending 路径）。
            try:
                _issues.mark_moved(path, new_path)
            except Exception:
                pass
            try:
                _rules.approve(path, new_path)
            except Exception:
                pass
            if supersede_of:
                # 自我修正：把被撤回的那条登记进 supersede（检索时隐藏，不删数据）。
                target = _referenced_doc(cur, user_id, body)
                if target:
                    try:
                        _supersede.add(target, new_path, reason=(title or "")[:160], actor=actor)
                    except Exception:
                        pass
        c.commit()
    return {"ok": True, "id": new_path, "decision": "forced" if forced else "pass",
            "problems_skipped": problems}


def pending_summary(user_id: str) -> dict:
    """待审积压：多少条、最老一条多久了。"""
    with _conn(MEM_DSN) as c:
        with c.cursor() as cur:
            cur.execute(
                "select count(*), min(updated_at), max(updated_at) from mem.doc "
                "where user_id=%s and path like '%%/pending/%%'",
                (user_id,),
            )
            n, oldest, newest = cur.fetchone()
            cur.execute(
                "select path, kind, title, updated_at from mem.doc "
                "where user_id=%s and path like '%%/pending/%%' order by updated_at limit 5",
                (user_id,),
            )
            samples = [
                {"id": r[0], "kind": r[1], "title": r[2], "date": r[3].isoformat() if r[3] else None}
                for r in cur.fetchall()
            ]
    age_h = None
    if oldest:
        age_h = round((datetime.now(timezone.utc) - oldest).total_seconds() / 3600, 1)
    return {"count": n, "oldest_age_hours": age_h,
            "oldest_at": oldest.isoformat() if oldest else None,
            "newest_at": newest.isoformat() if newest else None, "samples": samples}
# P1 同义短语扩展（2026-11-16，最小词表，不搞同义词库）：
# 目标是填掉「写回失败了怎么办」这类同义鸿沟——query 用一个词、文档用另一个词，gram 永远撞不上。
# 开关 MEM_SYNONYMS=off 可一键关掉（对照实验用），默认 on。
_SYNONYM_GROUPS = (
    ("失败", "重试", "报错", "错误"),
    ("写回", "回填", "落库", "入库"),
    ("超时", "卡住", "慢", "阻塞"),
    ("删除", "清理", "回收", "清除"),
    ("检索", "搜索", "查找", "召回"),
)


def _expand_synonyms(terms: list[str]) -> list[str]:
    if os.environ.get("MEM_SYNONYMS", "on").strip().lower() in ("0", "off", "false", "no"):
        return terms
    extra: list[str] = []
    for group in _SYNONYM_GROUPS:
        if any(any(w in term for w in group) for term in terms):
            extra.extend(group)
    if not extra:
        return terms
    return list(dict.fromkeys([*terms, *extra]))[:12]

# 第二步（2026-11-17）：数字归一化（查询期补裸形/千分位形，不动索引、0 DDL）。
# 病根：11 条 T2 是纯数字题（query 写 20494、doc 里是 20,494），df=0 → 换任何打分公式都是 0 分。
# 做法：抽 query 里所有数字形态，同时补「去分隔符的裸形」和「加千分位的形态」，两个方向都覆盖。
_NUM_RE = re.compile(r"\d[\d,\uFF0C. ]*\d|\d")


_DIGIT_MAX = 8  # 数字变体自身也要有界：多数字 query（版本号、多组编号）不能让 SQL 项数失控


def _digit_variants(terms: list[str], query: str) -> list[str]:
    """数字形态变体。**不占用实词的 16 槽上限**（2026-11-17）。

    为什么单独占额度：数字变体只是同一个数字的另一种写法（`2026-11-16` → `2026/2,026/11/16`），
    跟中文实词不该抢位置。实测 V2-006 一条 query 里日期就产生 4 个变体，挤进同一个 16 槽列表
    等于用「重复的同一件事」占掉实词额度。
    为什么仍要 _DIGIT_MAX：变体数量与 query 里的数字组数成正比，不设上界时
    「v1.2.3 到 v1.2.10 的 20 处改动」这类 query 会拼出几十个 ilike，SQL 直接变慢。
    """
    extra: list[str] = []
    for raw in _NUM_RE.findall(query or ""):
        bare = re.sub(r"[,，. ]", "", raw)
        if not bare:
            continue
        extra.append(bare)
        if len(bare) >= 4:
            grouped = bare
            for i in range(len(bare) - 3, 0, -3):
                grouped = grouped[:i] + "," + grouped[i:]
            extra.append(grouped)
    if not extra:
        return terms
    out = list(dict.fromkeys(terms))[:16]
    seen = set(out)
    added = 0
    for e in dict.fromkeys(extra):
        if e in seen:
            continue
        if added >= _DIGIT_MAX:
            break
        seen.add(e)
        out.append(e)
        added += 1
    return out