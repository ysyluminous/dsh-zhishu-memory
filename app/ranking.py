# -*- coding: utf-8 -*-
"""排序层（t-20261201-256712）：召回层不动，候选池内重排。

方案（mem.doc: cloud/owner/pending/20261202-929e6221.md）：T2 类查询加权，
权重序：精确串 > 标题 > 正文片段。基线（docs/ops/retrieval-bench-baseline-20261201.md）
失分点：候选召回后按 updated_at desc 裸排序，没有任何相关性打分 → 最新文档抢 Top1。

打分模型（纯文本函数，无随机、无外部状态，连跑两次必然一致）：
  1) 池内 IDF 加权：单元在候选池里越稀有越值钱（高频词如「任务卡」「strata」
     不再压过稀有词如「写回」「夜间批处理」）；数字串 df 低 → 天然高权重（T2 数字档）；
  2) 位置加权：标题整单元 ×2、正文整单元 ×1；CJK 仅 2-gram 散命中算弱证据
     （×0.5 / ×0.25，防"字都在但词不在"的假命中）；
  3) 整句精确串：compact(query) 命中标题 +idf_sum、命中正文 +0.5×idf_sum；
  4) 覆盖完整性奖励：整单元全覆盖（cov==单元数≥2）+0.5×idf_sum——
     防"单点稀有词高分"压过"全面相关"；
  5) 路径弱加分 ×0.1（数字不参与，路径里全是日期）；
  6) 自引用元文档降权：docs/ops / review 目录是系统自身的运维/巡检/基线报告，
     正文常整段引用 query 原文，词面必然全中 → 分数 ×SELFREF_PENALTY；
     MEM_RANK_SELFREF_PENALTY=1 可一键关闭。
排序键：score 降 → updated_at 降 → path 升（全确定性）。
"""
from __future__ import annotations

import math
import os
import re

_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
# 非 CJK 词切分：数字/空白/常见标点都当分隔符
_NON_WORD_SPLIT = re.compile(r"[0-9\s\-_/.:：,，。;；、|()（）\[\]【】\"']+")
_NUM_RE = re.compile(r"\d[\d,，.]*\d|\d")
_DIGIT_BOUND = r"(?<![0-9]){}(?![0-9])"
_WORD_BOUND = r"(?<![0-9a-z]){}(?![0-9a-z])"
_CODE_QUERY_REST = re.compile(r"[0-9\s\-_/.:：,，。;；、|()（）\[\]【】]+")

# 1-2 位纯数字是日期/编号碎片，几乎每篇都有（见 service._is_noise_digit_term）；
# 整条 query 本身是编号/日期查询时才保留。
_MIN_DIGIT_LEN = 3

_W_TITLE = 2.0        # 标题整单元权重（×idf）
_W_BODY = 1.0         # 正文整单元权重（×idf）
_W_TITLE_GRAM = 0.5   # 仅 2-gram 散命中标题（弱证据）
_W_BODY_GRAM = 0.25   # 仅 2-gram 散命中正文（弱证据）
_W_PATH = 0.1         # 路径弱加分（数字不参与）
_W_PHRASE_TITLE = 1.0  # 整句精确命中标题（×idf_sum）
_W_PHRASE_BODY = 0.5   # 整句精确命中正文（×idf_sum）
_W_COMPLETE = 0.5      # 全覆盖完整性奖励（×idf_sum）


def _compact(text: str) -> str:
    """整句精确匹配用：去所有空白、转小写。"""
    return re.sub(r"\s+", "", (text or "").lower())


def _is_code_query(q: str) -> bool:
    """query 本身是编号/日期查询时，短数字必须保留（口径同 service._is_code_query）。"""
    rest = _CODE_QUERY_REST.sub("", q or "")
    return len(rest) < 6


def parse_units(query: str) -> list[dict]:
    """query → 语义单元列表（kind: cjk / word / digit）。确定性纯函数。"""
    q = query or ""
    units: list[dict] = []
    seen: set[str] = set()
    keep_short_digit = _is_code_query(q)
    # 按原文顺序扫：CJK 串、数字串、其余词
    pos = 0
    for m in re.finditer(r"[\u4e00-\u9fff]+|\d[\d,，.]*\d|\d+", q):
        seg = m.group(0)
        start = m.start()
        # 两段之间的非 CJK 非数字残段切词
        gap = q[pos:start]
        for w in _NON_WORD_SPLIT.split(gap):
            w = w.strip().lower()
            if len(w) >= 2 and w not in seen and re.search(r"[a-z]", w):
                seen.add(w)
                units.append({"kind": "word", "text": w})
        pos = m.end()
        if _CJK_RUN.fullmatch(seg):
            if seg not in seen:
                seen.add(seg)
                units.append({"kind": "cjk", "text": seg})
        else:
            digits = re.sub(r"[,，.]", "", seg)
            if not digits:
                continue
            if len(digits) < _MIN_DIGIT_LEN and not keep_short_digit:
                continue  # 日期/编号碎片，纯噪声
            variants = [digits]
            if len(digits) >= 4:  # 千分位形态
                grouped = digits
                for i in range(len(digits) - 3, 0, -3):
                    grouped = grouped[:i] + "," + grouped[i:]
                variants.append(grouped)
            units.append({"kind": "digit", "text": digits, "variants": variants})
    # 尾部残段
    for w in _NON_WORD_SPLIT.split(q[pos:]):
        w = w.strip().lower()
        if len(w) >= 2 and w not in seen and re.search(r"[a-z]", w):
            seen.add(w)
            units.append({"kind": "word", "text": w})
    return units


def _grams_all_in(unit_text: str, hay: str) -> bool:
    """CJK 单元的 2-gram 是否全部出现（散命中，弱证据）。"""
    if len(unit_text) < 2:
        return unit_text in hay
    return all(unit_text[i : i + 2] in hay for i in range(len(unit_text) - 1))


def _unit_hit(u: dict, hay: str) -> bool:
    """整单元命中判定（df 与打分共用同一判定，口径一致）。"""
    kind, text = u["kind"], u["text"]
    if kind == "digit":
        for v in u["variants"]:
            if re.search(_DIGIT_BOUND.format(re.escape(v)), hay):
                return True
        return False
    if kind == "cjk":
        return text in hay
    return bool(re.search(_WORD_BOUND.format(re.escape(text)), hay))


def compute_idf(units: list[dict], rows: list[dict]) -> dict[str, float]:
    """池内 IDF：单元在候选池的整单元文档频率 → 权重。

    idf = ln((N+1)/(df+0.5))，df 用与打分同一套整单元判定（数字走词边界，防 401 吸 14015）。
    纯池内统计：不查库、无缓存、无随机。
    """
    n = max(1, len(rows))
    lowered = [((r.get("title") or "") + "\n" + (r.get("body") or "")).lower() for r in rows]
    df = {u["text"]: 0 for u in units}
    for hay in lowered:
        for u in units:
            if _unit_hit(u, hay):
                df[u["text"]] += 1
    return {u["text"]: math.log((n + 1) / (df[u["text"]] + 0.5)) for u in units}


def score_row(query: str, units: list[dict], qcompact: str, row: dict,
              idf: dict[str, float]) -> tuple[float, int]:
    """单条候选打分。返回 (score, cov)。"""
    title = (row.get("title") or "").lower()
    body = (row.get("body") or "").lower()
    path = (row.get("path") or "").lower()
    score = 0.0
    cov = 0
    idf_sum = sum(idf.get(u["text"], 1.0) for u in units)
    # 1) 整句精确串
    if len(qcompact) >= 4:
        if qcompact in _compact(row.get("title") or ""):
            score += _W_PHRASE_TITLE * idf_sum
        elif qcompact in _compact(row.get("body") or ""):
            score += _W_PHRASE_BODY * idf_sum
    # 2) 语义单元 × IDF
    for u in units:
        w = idf.get(u["text"], 1.0)
        t_full = _unit_hit(u, title)
        b_full = _unit_hit(u, body)
        if t_full:
            score += _W_TITLE * w
            cov += 1
        elif u["kind"] == "cjk" and _grams_all_in(u["text"], title):
            score += _W_TITLE_GRAM * w
        if b_full:
            score += _W_BODY * w
            if not t_full:
                cov += 1
        elif u["kind"] == "cjk" and _grams_all_in(u["text"], body):
            score += _W_BODY_GRAM * w
        if t_full or b_full:
            pass  # cov 已计
        elif u["kind"] == "word" and (u["text"] in title or u["text"] in body):
            score += _W_TITLE_GRAM * w  # 子串弱证据（如复数/连写变体）
        # 路径弱加分：数字不参与（路径里全是日期）
        if u["kind"] != "digit" and u["text"] in path:
            score += _W_PATH * w
    # 3) 覆盖完整性奖励
    if len(units) >= 2 and cov == len(units):
        score += _W_COMPLETE * idf_sum
    return score, cov


def rank(query: str, rows: list[dict], topk: int = 10) -> list[dict]:
    """候选池重排。rows: [{path,title,body,updated_at,...}]，副本返回（附 rank_* 解释字段）。"""
    try:
        selfref_penalty = max(0.05, min(1.0, float(os.getenv("MEM_RANK_SELFREF_PENALTY", "0.3"))))
    except (TypeError, ValueError):
        selfref_penalty = 0.3
    units = parse_units(query)
    qcompact = _compact(query)
    idf = compute_idf(units, rows)
    scored: list[tuple] = []
    for r in rows:
        s, cov = score_row(query, units, qcompact, r, idf)
        path_l = (r.get("path") or "").lower()
        if path_l.startswith("docs/ops/") or path_l.startswith("review/"):
            s *= selfref_penalty
        updated = r.get("updated_at")
        # updated_at 可能是 datetime/str/None → 统一转可比较键（None 最旧）
        if hasattr(updated, "timestamp"):
            ts = updated.timestamp()
        else:
            ts = 0.0  # 池子排序已在 SQL 层做，这里不再依赖字符串时间
        scored.append((-s, -ts, str(r.get("path") or ""), r, s, cov))
    scored.sort(key=lambda t: (t[0], t[1], t[2]))
    out = []
    for _, _, _, row, s, cov in scored[: max(1, topk)]:
        row = dict(row)
        row["rank_score"] = round(s, 2)
        row["rank_cov"] = cov
        row["rank_units"] = len(units)
        out.append(row)
    return out
