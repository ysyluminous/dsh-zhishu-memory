"""P1-3（L10）：`_fast_docs` SQL 预筛的纯逻辑回归——不连库。

锁住四件事：
① 预筛 SQL 的形状（gram 全内插、参数个数与 %s 对齐、字面 % 已转义、阈值/封顶参数）；
② 封顶证明函数 _fast_cap_blocks 的判定边界；
③ 冷缓存/空 query 时 _fast_docs 与旧实现一致（直接返回 []）；
④ 非排除 kind 的最大权重上界（封顶证明乘子）正确。

DB 侧等价性（50 条 query top-5 逐条对拍）不在此处，走 review/p0-20261209/bench/。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import service  # noqa: E402


def _sample(qg, w=None):
    w = w or {g: 1.5 for g in qg}
    return service._fast_prefilter_sql(qg, w, "owner", 300.0, 200)


def test_prefilter_sql_shape():
    qg = {"规则", "红线", "ab12"}
    sql, params = _sample(qg)
    for g in qg:
        assert f"ilike '%%{g}%%'" in sql, f"gram {g} 未内插: {sql}"
    # psycopg 参数与占位符严格对齐（个数一致）
    assert sql.count("%s") == len(params), (sql.count("%s"), len(params))
    assert params[0] == "owner"
    assert params[-1] == 200
    # 字面 % 已转义（psycopg 传参时 %% → %）
    assert "%%/pending/%%" in sql and "%%/rejected/%%" in sql
    # 归一化列只在内层算一次（nt/nd），不按 gram 重复求值
    assert sql.count("regexp_replace(lower(b.title)") == 1
    assert sql.count("regexp_replace(lower(b.d400)") == 1
    # 阈值 = floor×denom − slack（超集方向：只多不少）
    thr = service._FAST_COVER_FLOOR * 300.0 - service._FAST_SQL_SLACK
    assert abs(params[-2] - thr) < 1e-12


def test_prefilter_sql_param_order():
    qg = {"甲", "乙"}
    w = {"甲": 2.0, "乙": 0.5}
    sql, params = service._fast_prefilter_sql(qg, w, "u1", 100.0, 200)
    # 文本出现顺序：user_id → 标题权重×2 → 描述权重×2 → 阈值 → cap
    #（gram 来自 set，顺序不定 → 权重段按多重集比较）
    assert params[0] == "u1" and params[-1] == 200
    assert sorted(params[1:3]) == [0.5, 2.0] and sorted(params[3:5]) == [0.5, 2.0]
    assert abs(params[-2] - (service._FAST_COVER_FLOOR * 100.0
                            - service._FAST_SQL_SLACK)) < 1e-12


def test_cap_blocks_provable():
    # 落选行上界 (thr2/denom)×1.4 < kth → 可证明安全
    assert service._fast_cap_blocks(10.0, 100.0, 0.5) is True
    # 边界：上界 == kth → 不证明（并列时排序可能变）→ False
    bound = (10.0 / 100.0) * service._FAST_MAX_INCLUDED_KIND_W
    assert service._fast_cap_blocks(10.0, 100.0, bound) is False
    assert service._fast_cap_blocks(10.0, 100.0, bound + 1e-9) is True
    # 过线不足 k 条（kth=0）→ 无法证明 → False（触发全扫兜底）
    assert service._fast_cap_blocks(10.0, 100.0, 0.0) is False


def test_max_included_kind_weight():
    # redline 2.2 / rule 2.0 已排除；剩余最大 = decision 1.4
    assert service._FAST_MAX_INCLUDED_KIND_W == 1.4
    assert service._FAST_EXCLUDED_KINDS == ("rule", "redline")


def test_fast_norm_sql_format():
    out = service._fast_norm_sql("title")
    assert out == ("replace(regexp_replace(lower(title), "
                   "'[^0-9a-z一-鿿]+', ' ', 'g'), ' ', '')")


def test_fast_docs_no_query_returns_empty():
    # 空 query 不碰 DB（gram 为空直接返回），与旧实现一致
    assert service._fast_docs("owner", "   ") == []
    assert service._fast_docs("owner", "!!!") == []


def test_fast_docs_cold_cache_returns_empty(monkeypatch):
    # 冷缓存/DB 异常（rows 为空）→ 与旧实现一致返回 []
    cache = {"rows": [], "n": 0, "df": {}, "stamp": None}
    monkeypatch.setattr(service, "_fast_index", lambda uid: cache)
    assert service._fast_docs("owner", "规则层 200 条上限") == []
    assert service._fast_docs_scan("owner", "规则层 200 条上限") == []


def test_fast_docs_routes_to_scan_by_default(monkeypatch):
    # 默认路由：全扫（P1-3 实测 SQL 版更慢，不改默认）
    monkeypatch.setattr(service, "_fast_docs_scan",
                        lambda uid, q, k: [("scan", q, k)])
    monkeypatch.setattr(service, "_fast_docs_sql",
                        lambda uid, q, k: [("sql", q, k)])
    assert service._fast_docs("owner", "q", 5) == [("scan", "q", 5)]


def test_fast_docs_routes_to_sql_when_enabled(monkeypatch):
    # MEM_FAST_DOCS_SQL=1 才切 SQL 路径
    monkeypatch.setattr(service, "_fast_docs_scan",
                        lambda uid, q, k: [("scan", q, k)])
    monkeypatch.setattr(service, "_fast_docs_sql",
                        lambda uid, q, k: [("sql", q, k)])
    monkeypatch.setattr("os.environ", {"MEM_FAST_DOCS_SQL": "1"})
    assert service._fast_docs("owner", "q", 5) == [("sql", "q", 5)]
