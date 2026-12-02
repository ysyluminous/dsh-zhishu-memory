"""上下文遥测 v1（t-20261202-f1701c · idea df527cb2）——只读观测，零干预。

订阅点：app/service.py::_gate_log() 尾部（gate / gate_fast / 异常路径的
共同落点）。每轮 gate 收口 = 一个 turn/end 事件，写一行 mem.fly_ctx_turn。

字段口径：
  prompt_chars      本轮用户输入（查询清洗后）的字符数（token 的字符代理，v1 不估 token）
  injected_chars    gate 实际注入上下文的字符数（水位代理，与 mem.gate_log.injected_chars 同源）
  hit_count         注入条数（与 mem.gate_log.count 同口径，fast 模式含规则条）
  compress_ratio    注入/输入比 = injected_chars / max(prompt_chars,1)——衡量「每 1 字输入背了多少记忆」
  peak_prompt_chars 本会话此前 prompt_chars 峰值（压缩观测基线）
  compaction_suspected  prompt 较会话峰值腰斩（<50%）→ 疑似宿主发生上下文压缩
  compression_ratio 疑似压缩时 压后/峰前 比值（越小压得越狠）
  latency_ms/stage_ms/slow/ok/error/gate_log_id 与 mem.gate_log 同源同义

红线（t-20261202-f1701c brief）：
  - 只读遥测：record_turn() 全量 try/except 包裹，任何异常吞掉、返回 None，
    绝不影响 gate 主路径行为；
  - MEM_FLY_TELEMETRY=0 一键停（停了也是零干预）；
  - 禁脚本批量回填：本模块只做「每轮一行」的真实事件写入，不做历史造数。
"""

from __future__ import annotations

import json
import os

import psycopg

from .config import MEM_DSN

# 压缩疑似判定阈值：本会话内 prompt 跌破峰值的一半 → 疑似发生压缩（v1 启发式，只观测不干预）。
# 峰值下限：峰值 < 300 字不判定（实测教训：基线轮「继续」只有 2 字，下一轮任意短输入
# 都会被误报成压缩——峰值太小时没有观测意义）。
_COMPACTION_DROP = 0.5
_COMPACTION_MIN_PEAK = 300


def _enabled() -> bool:
    return os.environ.get("MEM_FLY_TELEMETRY", "1").strip().lower() not in (
        "0", "off", "false", "no")


def record_turn(user_id: str, source: str, conversation_id: str, turn,
                query: str, hit_count: int, injected_chars: int, latency_ms: int,
                ok: bool, error: str, stage_ms: dict | None, slow: bool,
                recall_mode: str, gate_log_id: int) -> None:
    """一行遥测，best-effort：不抛、不重试、不改主流程。"""
    if not _enabled():
        return
    try:
        prompt_chars = len((query or "").strip())
        injected_chars = max(0, int(injected_chars or 0))
        compress_ratio = round(injected_chars / max(prompt_chars, 1), 3)

        peak = 0
        suspected = False
        compression_ratio = None
        if conversation_id:
            # 压缩观测基线：同会话此前的 prompt 峰值（不含本行，本行写入前先查）
            with psycopg.connect(MEM_DSN, connect_timeout=3) as c:
                with c.cursor() as cur:
                    cur.execute(
                        """select coalesce(max(prompt_chars), 0) from mem.fly_ctx_turn
                           where user_id = %s and conversation_id = %s""",
                        (user_id, conversation_id),
                    )
                    row = cur.fetchone()
                    peak = int(row[0]) if row and row[0] else 0
            if peak >= _COMPACTION_MIN_PEAK and prompt_chars < _COMPACTION_DROP * peak:
                suspected = True
                compression_ratio = round(prompt_chars / peak, 3)

        with psycopg.connect(MEM_DSN, connect_timeout=3) as c:
            with c.cursor() as cur:
                cur.execute(
                    """insert into mem.fly_ctx_turn
                       (user_id, source, conversation_id, turn, prompt_chars,
                        injected_chars, hit_count, compress_ratio, peak_prompt_chars,
                        compaction_suspected, compression_ratio, latency_ms, stage_ms,
                        recall_mode, slow, ok, error, gate_log_id)
                       values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s)""",
                    (user_id, (source or "gate")[:64], conversation_id or "", turn,
                     prompt_chars, injected_chars, int(hit_count or 0), compress_ratio,
                     peak, suspected, compression_ratio, int(latency_ms or 0),
                     json.dumps(stage_ms or {}, ensure_ascii=False),
                     (recall_mode or "")[:32], bool(slow), bool(ok), (error or "")[:500],
                     int(gate_log_id or 0) or None),
                )
            c.commit()
    except Exception:
        # 遥测失败静默：观测挂了不能拖死主流程（红线：不得因遥测改变主流程行为）
        return
