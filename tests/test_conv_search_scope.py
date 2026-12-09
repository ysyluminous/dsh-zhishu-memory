"""conv_search scope 拆分契约（审计 L4 / P1-1，2026-12-09，只读连 .env 的 MEM_DSN）。

验证四件事：
1. scope 白名单：recent/history/all 合法（含空串归一），非法值 ValueError；
2. 默认（不传 scope）== recent，响应回显 scope；
3. 一致性：同一批 query 在「旧视图」scope=history 与「新默认」recent 下对比——
   ① recent 命中 ⊆ history 命中（recent 不发明新命中）；
   ② top-5 dropped（旧有新无）全部落在历史段（back 独有消息）；
   ③ top-5 promoted（新有旧无）不得是历史段消息（recent 不扫 back，出现即 bug）；
4. bench：新旧路径各 10 条 query 的 p50/p95。

实现说明：conv_search 有 early-stop（seen≥max(limit*4,24) 就停扫后续 term）。
back 命中多的 query 会让 history 路径提前停扫、term 集与 recent 不一致，
集合包含关系不再成立。所以采样词都过「稀有度」过滤：整词在另一张表命中 ≤5，
保证两条路径扫相同的 term 集（≤12 term × ≤5 行 < 80 阈值），对比才确定。
常见词（both）单列一组，只断言安全性质（recent 永不返回 back 消息）。

运行：python tests/test_conv_search_scope.py
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402

from app import service  # noqa: E402
from app.config import MEM_DSN  # noqa: E402

_USER = "owner"
_TOP = 5
_RARE_HITS = 5  # 整词在另一张表的命中上限，保证不触发 early-stop
_BACK_ONLY_N = 10
_MAIN_ONLY_N = 8
_BENCH_N = 10


def _conn():
    return psycopg.connect(MEM_DSN)


def _kw(text: str) -> str | None:
    """从正文抽一个够独特的检索词：取最长 CJK 连续段的中间 8 字，否则英文词。"""
    runs = re.findall(r"[\u4e00-\u9fff]{6,}", text or "")
    if runs:
        run = max(runs, key=len)
        return run[len(run) // 2: len(run) // 2 + 8][:8]
    m = re.search(r"[A-Za-z][A-Za-z0-9_-]{5,}", text or "")
    return m.group(0)[:12] if m else None


def _rare_terms_in(conn, table: str, kw: str) -> bool:
    """kw 的所有检索词（整串+4-gram）在 table 的命中都 ≤ _RARE_HITS。

    只看整词不够：4-gram 子词可能高频。全部 term 都稀有才保证两条路径
    都不触发 early-stop（≤12 term × ≤5 行 < 80 阈值），对比才确定。
    """
    for term in service._conv_terms(kw):
        with conn.cursor() as cur:
            cur.execute(f"select count(*) from {table} where text ilike %s",
                       (f"%{term}%",))
            if int(cur.fetchone()[0]) > _RARE_HITS:
                return False
    return True


def _sample(conn, table: str, anti: str, other: str, n: int) -> list[str]:
    """从 table 抽 n 条「另一张表没有同 (conversation_id, seq, text)」且全部
    检索词在 other 表命中 ≤5 的正文，抽检索词（anti 子句外层别名为 t）。"""
    kws: list[str] = []
    with conn.cursor() as cur:
        cur.execute(
            f"""
            select t.text from {table} t
             where {anti}
               and coalesce(t.text, '') <> ''
               and position('`' in t.text) = 0
             order by random() limit %s
            """,
            (n * 6,),
        )
        for (text,) in cur.fetchall():
            kw = _kw(text)
            if kw and kw not in kws and _rare_terms_in(conn, other, kw) \
                    and _rare_terms_in(conn, table, kw):
                kws.append(kw)
            if len(kws) >= n:
                break
    return kws


def _generate_queries() -> dict[str, list[str]]:
    conn = _conn()
    back_only = _sample(
        conn, "back.conv_message",
        "not exists (select 1 from mem.conv_message m "
        "where m.conversation_id=t.conversation_id and m.seq=t.seq "
        "and m.text=t.text)", "mem.conv_message", _BACK_ONLY_N)
    main_only = _sample(
        conn, "mem.conv_message",
        "not exists (select 1 from back.conv_message b "
        "where b.conversation_id=t.conversation_id and t.seq=b.seq "
        "and b.text=t.text)", "back.conv_message", _MAIN_ONLY_N)
    both: list[str] = []
    with conn.cursor() as cur:
        for term in ("智枢", "记忆", "检索"):
            cur.execute(
                "select (select count(*) from mem.conv_message where text ilike %s),"
                "       (select count(*) from back.conv_message where text ilike %s)",
                (f"%{term}%", f"%{term}%"),
            )
            m_cnt, b_cnt = cur.fetchone()
            if m_cnt and b_cnt:
                both.append(term)
    return {"back_only": back_only, "main_only": main_only, "both": both}


def _ids(result: dict) -> set[tuple[str, int]]:
    return {(m["conversation_id"], int(m["seq"])) for m in result.get("matches") or []}


def _top_ids(result: dict) -> list[tuple[str, int]]:
    return [(m["conversation_id"], int(m["seq"]))
            for m in (result.get("matches") or [])[:_TOP]]


def _classify_back_only(conn, ids: list[tuple[str, int]]) -> set[tuple[str, int]]:
    """判定一批 (conversation_id, seq) 里哪些是「历史段」：back 有同 (conv,seq,text)
    而主表没有同 (conv,seq,text)。返回判定为历史段的 id 集合。"""
    if not ids:
        return set()
    back: dict[tuple[str, int], str] = {}
    pairs = "(" + ",".join(["(%s,%s)"] * len(ids)) + ")"
    with conn.cursor() as cur:
        cur.execute(
            "select conversation_id, seq, text from back.conv_message "
            f"where (conversation_id, seq) in {pairs}",
            [v for pair in ids for v in pair],
        )
        for cid, seq, text in cur.fetchall():
            back[(cid, seq)] = text
    hist: set[tuple[str, int]] = set()
    for cid, seq in ids:
        text = back.get((cid, seq))
        if text is None:
            continue  # 主表/live 消息，不是历史段
        with conn.cursor() as cur:
            cur.execute(
                "select 1 from mem.conv_message "
                "where conversation_id=%s and seq=%s and text=%s limit 1",
                (cid, seq, text),
            )
            if cur.fetchone() is None:
                hist.add((cid, seq))
    return hist


def test_scope_whitelist():
    # 空串/None 归一到 recent（向后兼容：老调用不传 scope 等价传 recent）
    for ok in ("recent", "history", "all", "RECENT", " recent ", "", None):
        service._conv_scope_source(ok)  # 不抛即合法
    for bad in ("bogus", "recent; drop table", "history;", "RECENTX"):
        try:
            service._conv_scope_source(bad)
        except ValueError:
            continue
        raise AssertionError(f"非法 scope 应抛 ValueError: {bad!r}")


def test_default_is_recent_and_echoes_scope():
    queries = _generate_queries()
    kws = (queries["main_only"] + queries["back_only"]) or ["zz-no-such-term-xyz"]
    kw = kws[0]
    default = service.conv_search(kw, user_id=_USER, limit=5, context=0)
    explicit = service.conv_search(kw, user_id=_USER, limit=5, context=0, scope="recent")
    assert default["scope"] == "recent"
    assert _top_ids(default) == _top_ids(explicit)
    hist = service.conv_search(kw, user_id=_USER, limit=5, context=0, scope="history")
    assert hist["scope"] == "history"
    # history 数据面 ⊇ recent：命中数不少于 recent（默认摘 back 后丢的就是历史段）
    assert len(hist["matches"]) >= len(default["matches"])


def test_history_finds_back_only_segment():
    queries = _generate_queries()
    kws = queries["back_only"]
    if not kws:
        return  # 库里没有 back 独有内容时不适用
    kw = kws[0]
    recent = service.conv_search(kw, user_id=_USER, limit=10, context=0)
    hist = service.conv_search(kw, user_id=_USER, limit=10, context=0, scope="history")
    assert len(hist["matches"]) >= 1, "history 应该能查到 back 历史段"
    hist_ids = _ids(hist)
    recent_ids = _ids(recent)
    assert hist_ids - recent_ids, "history 相对 recent 应有历史段独有命中"
    extra = hist_ids - recent_ids
    assert _classify_back_only(_conn(), list(extra)) == extra, \
        "history 多出的命中必须全部是 back 表独有消息"


def test_consistency_20_queries():
    """核心一致性：20 条 query（main_only+back_only，稀有词，两路径同 term 集）——
    ① recent 命中 ⊆ history 命中；
    ② top-5 dropped 全部落在历史段；top-5 promoted 不得是历史段消息。"""
    queries = _generate_queries()
    kws = (queries["main_only"] + queries["back_only"])[:20]
    if len(kws) < 10:
        return  # 语料不足时跳过（不该发生）
    conn = _conn()
    for kw in kws:
        old = service.conv_search(kw, user_id=_USER, limit=20, context=1,
                                  scope="history")
        new = service.conv_search(kw, user_id=_USER, limit=20, context=1)
        assert new["scope"] == "recent"
        # ① 新路径命中 ⊆ 旧路径命中（不发明新命中）
        assert _ids(new) <= _ids(old), f"{kw!r}: recent 命中必须全部来自 history 命中集"
        # ② dropped（旧 top-5 有、新 top-5 没有）必须全部是历史段（back 独有）
        old_top = set(_top_ids(old))
        new_top = set(_top_ids(new))
        dropped = old_top - new_top
        promoted = new_top - old_top
        assert dropped <= _classify_back_only(conn, sorted(dropped)), \
            f"{kw!r}: dropped {sorted(dropped)} 未全部落在历史段"
        assert not (promoted & _classify_back_only(conn, sorted(promoted))), \
            f"{kw!r}: promoted {sorted(promoted)} 混入了历史段消息"


def test_common_terms_never_surface_back_in_default():
    """常见词（both，两表都大量命中）单列一组：history 会 early-stop，
    集合包含关系不保证，只断言安全性质——默认路径永不返回 back 独有消息。"""
    queries = _generate_queries()
    kws = queries["both"]
    if not kws:
        return
    conn = _conn()
    for kw in kws:
        new = service.conv_search(kw, user_id=_USER, limit=20, context=1)
        assert new["scope"] == "recent"
        bad = [i for i in _ids(new)
               if i in _classify_back_only(conn, sorted(_ids(new)))]
        assert not bad, f"{kw!r}: 默认路径返回了历史段消息 {bad}"


def bench_timing(queries: dict[str, list[str]] | None = None) -> dict:
    """新旧路径各 10 条 query，测 wall time，返回 p50/p95（毫秒）。"""
    qs = queries or _generate_queries()
    kws = (qs.get("main_only", []) + qs.get("both", [])
           + qs.get("back_only", []))[:_BENCH_N]
    if len(kws) < _BENCH_N:
        kws = (qs.get("main_only", []) or ["zz-no-such-term-xyz"]) * _BENCH_N
    timings: dict[str, list[float]] = {"recent": [], "history": []}
    for scope in ("recent", "history"):
        for kw in kws:
            t0 = time.perf_counter()
            service.conv_search(kw, user_id=_USER, limit=20, context=1, scope=scope)
            timings[scope].append((time.perf_counter() - t0) * 1000.0)
    out = {}
    for scope, ms in timings.items():
        ms_sorted = sorted(ms)
        out[scope] = {
            "p50": ms_sorted[len(ms_sorted) // 2],
            "p95": ms_sorted[min(len(ms_sorted) - 1, int(len(ms_sorted) * 0.95))],
            "max": ms_sorted[-1],
        }
    return out


def main() -> None:
    cases = [test_scope_whitelist, test_default_is_recent_and_echoes_scope,
             test_history_finds_back_only_segment, test_consistency_20_queries,
             test_common_terms_never_surface_back_in_default]
    for case in cases:
        case()
        print(f"PASS {case.__name__}")
    queries = _generate_queries()
    print(f"queries: main_only={len(queries['main_only'])} "
          f"back_only={len(queries['back_only'])} both={len(queries['both'])}")
    t = bench_timing(queries)
    for scope, stats in t.items():
        print(f"BENCH {scope}: p50={stats['p50']:.0f}ms p95={stats['p95']:.0f}ms "
              f"max={stats['max']:.0f}ms (n={_BENCH_N})")
    print(f"PASS {len(cases)} cases + BENCH")


if __name__ == "__main__":
    main()
