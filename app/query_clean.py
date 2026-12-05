"""query_clean.py — 检索前的查询清洗（2026-11-30 定）。

起因：审计归因实测，5 条空召回里 3 条是 `[Message from …]` 这类会话前缀造成的——
把前缀去掉重打，同一句 query 能召回 2~3 条。也就是说前缀把检索输入污染了。

三条约束（原话，越界即错）：
1. **只洗查询，不洗写回正文**。历史原文必须能原样检索，那是证据。所以本模块只在
   `gate()` / `gate_fast()` / `search()` 的入口调用，绝不在 remember/ingest 路径上调用。
2. **白名单式**：只能剥「明确列出的几种前缀形态」，且**只剥出现在开头的那一段**；
   正文中间、行内的方括号一律不动。不用通用正则乱切。
3. 剥前剥后都留证：`strip()` 返回 raw/clean 与命中的规则名，由调用方写进
   `logs/gate-strip.jsonl`（不改 mem.gate_log 表结构，加列属生产库结构变更，要走批红）。

剥完为空怎么办：**回退成原文**（宁可带着前缀检索，也不能拿空串去搜），并把
`empty_after_strip=True` 记进日志——那说明这条消息整条都是头部，值得人看一眼。

扩展方式：往 RULES 里加一条 (名字, 正则, 说明)，正则必须 `^` 开头锚定 + 只匹配一个方括号段。
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

# 白名单：只在字符串开头匹配「一个方括号段」。顺序即优先级。
RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("message-from",
     re.compile(r"^\s*\[\s*Message\s+from\b[^\]]*\]", re.IGNORECASE),
     "[Message from X] / [Message from X · 说明] —— Bot 间消息头"),
    ("reply-from",
     re.compile(r"^\s*\[\s*Reply\s+from\b[^\]]*\]", re.IGNORECASE),
     "[Reply from X] / [Reply from X · the user sees your reply here] —— Bot 回复头"),
    ("group-chat",
     re.compile(r"^\s*\[\s*Group\s+chat\b[^\]]*\]", re.IGNORECASE),
     "[Group chat 群名] —— 群聊上下文头"),
    ("bot-team-setup",
     re.compile(r"^\s*\[\s*Bot\s+team\s+setup\b[^\]]*\]", re.IGNORECASE),
     "[Bot team setup] —— 团队初始化头"),
]

MAX_STRIPS = 3          # 最多连续剥 3 段，防止畸形输入把正文吃光
SEPARATORS = " \t\r\n·:：—-"  # 剥完可能剩下的分隔符，只从头部去掉

LOG_PATH = Path(__file__).resolve().parents[1] / "logs" / "gate-strip.jsonl"


def strip(query: str, max_strips: int = MAX_STRIPS) -> dict:
    """返回 {raw, clean, applied[], changed, empty_after_strip}。纯函数，不写盘。"""
    raw = query or ""
    work = raw
    applied: list[str] = []
    for _ in range(max_strips):
        hit = None
        for name, pattern, _desc in RULES:
            m = pattern.match(work)
            if m:
                hit = (name, m.end())
                break
        if not hit:
            break
        applied.append(hit[0])
        work = work[hit[1]:]
        # 只从头部吃掉分隔符，别动正文
        stripped = work.lstrip(SEPARATORS)
        work = stripped
    clean = work.strip()
    empty_after_strip = bool(raw.strip()) and not clean
    if empty_after_strip:
        clean = raw.strip()  # 回退原文，绝不拿空串去检索
    return {
        "raw": raw,
        "clean": clean,
        "applied": applied,
        "changed": bool(applied) and clean != raw.strip(),
        "empty_after_strip": empty_after_strip,
    }


def log_strip(info: dict, source: str = "", conversation_id: str = "",
              turn: int | None = None, extra: dict | None = None) -> None:
    """把剥前剥后写进 logs/gate-strip.jsonl。

    记录口径（2026-12-01 定，两次修订）：
    - 剥过的（changed）要记；
    - 剥空回退原文的（empty_after_strip）要记；
    - **只要 raw 以 '[' 开头、但没有任何规则命中（applied=[]），也必须记**，
      标 `reason="no_rule_matched"`。否则「该剥没剥」的请求静默漏过，
      「①类空召回必须为 0」这条红线就没有判据——白名单没覆盖的新前缀形态会一直藏在这里。
    其余普通 query 不记，避免刷屏。
    """
    raw = info.get("raw") or ""
    applied = info.get("applied") or []
    looks_prefixed = raw.startswith("[")
    if not info.get("changed") and not info.get("empty_after_strip") and not looks_prefixed:
        return
    rec = {
        "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": (source or "")[:64],
        "conversation_id": (conversation_id or "")[:80],
        "turn": turn,
        "applied": applied,
        # 2026-12-01：'[' 开头但没命中任何白名单规则 = 可能的新前缀形态，必须可见
        "reason": "no_rule_matched" if (looks_prefixed and not applied) else "",
        "empty_after_strip": bool(info.get("empty_after_strip")),
        "raw_len": len(raw),
        "clean_len": len(info.get("clean") or ""),
        "query_raw": raw[:500],
        "query_clean": (info.get("clean") or "")[:500],
    }
    if extra:
        rec.update(extra)
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


def summary(info: dict) -> dict:
    """给 gate 响应用的短字段：不塞原文，只给规则名与长度，够复盘即可。"""
    return {
        "applied": info.get("applied") or [],
        "raw_len": len(info.get("raw") or ""),
        "clean_len": len(info.get("clean") or ""),
        "empty_after_strip": bool(info.get("empty_after_strip")),
    }


if __name__ == "__main__":  # 自检：python -m app.query_clean
    cases = [
        ("[Message from ]\n【四条批复】临时目录批准删", "【四条批复】临时目录批准删"),
        ("[Reply from  · for the work X asked you for]\n事实优先", "事实优先"),
        ("[Group chat 中枢联席会]\n技术副总：我这边好了", "技术副总：我这边好了"),
        ("[Message from A][Reply from B]\n正文在这", "正文在这"),
        ("正文里的 [方括号] 不许动", "正文里的 [方括号] 不许动"),
        ("[Message from ]", "[Message from ]"),
        ("普通 query 没有前缀", "普通 query 没有前缀"),
    ]
    ok = True
    for raw, expect in cases:
        info = strip(raw)
        got = info["clean"]
        flag = "OK " if got == expect else "FAIL"
        if got != expect:
            ok = False
        print(f"{flag} raw={raw[:40]!r} -> clean={got[:40]!r} applied={info['applied']}"
              f"{' empty_after_strip' if info['empty_after_strip'] else ''}")
    print("all_pass=", ok)
