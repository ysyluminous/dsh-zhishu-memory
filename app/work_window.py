"""用户的时段口径（2026-11-29 用户原话定的看板规则）。

优先级档位（看板与请示共用一套）：
    卡点 11 / 阻塞 11 / 紧急 30 / 高 20 / 中 15 / 低 10
时段（Asia/Shanghai，无夏令时）：
    上午 09:00–11:30 / 下午 14:30–17:30 / 晚上 19:00–22:00

为什么进代码：请示「10 分钟没人回就挂起」这件事，只有在他真正在线的时段里催才有意义；
凌晨三点把卡推到「需要关注」，等于在他不看的屏幕上刷屏。所以超时复提与到期时间都
对齐到下一个时段起点，时段外不打扰。

纯日期算术，不碰库，单测在 tests/test_asks.py。
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

TZ_LABEL = "Asia/Shanghai"
TZ_OFFSET = timedelta(hours=8)

# 看板优先级档位（用户给的口径，不要自己加档）
PRIORITY_BANDS = {
    "卡点": 11,
    "阻塞": 11,
    "紧急": 30,
    "高": 20,
    "中": 15,
    "低": 10,
}
DEFAULT_PRIORITY = PRIORITY_BANDS["中"]

# 时段：名称 + 起止
WINDOWS = (
    ("上午", time(9, 0), time(11, 30)),
    ("下午", time(14, 30), time(17, 30)),
    ("晚上", time(19, 0), time(22, 0)),
)


def to_local(dt: datetime) -> datetime:
    """带时区的 DB now / UTC → 本地墙钟（固定 +8）。"""
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt + TZ_OFFSET


def _at(day: date, t: time) -> datetime:
    return datetime.combine(day, t)


def window_of(local_dt: datetime) -> str | None:
    """此刻在哪个时段内（含端点），不在任何时段返回 None。"""
    for name, start, end in WINDOWS:
        if start <= local_dt.time() <= end:
            return name
    return None


def in_window(local_dt: datetime) -> bool:
    return window_of(local_dt) is not None


def next_window_start(local_dt: datetime) -> tuple[str, datetime]:
    """下一个（含今天剩下的）时段起点。跨过午夜就顺延到明天上午。"""
    for name, start, end in WINDOWS:
        s = _at(local_dt.date(), start)
        if local_dt < s:
            return name, s
        e = _at(local_dt.date(), end)
        if local_dt <= e:  # 还在时段内：起点就是当前时段
            return name, s
    name, start, _ = WINDOWS[0]
    return name, _at(local_dt.date() + timedelta(days=1), start)


def snap_into_window(local_dt: datetime) -> tuple[datetime, bool, str]:
    """把「到期 / 复提」时刻挪进时段：
    - 已在时段内 → 原样
    - 今天还有没开始的时段 → 挪到最近那个起点（如 11:40 → 下午 14:30）
    - 今天三段都过了 → 明天上午 09:00
    """
    if in_window(local_dt):
        return local_dt, False, ""
    for name, start, _end in WINDOWS:
        st = _at(local_dt.date(), start)
        if local_dt < st:
            return st, True, f"{name} {st.strftime('%H:%M')}"
    st = _at(local_dt.date() + timedelta(days=1), WINDOWS[0][1])
    return st, True, "次日上午 09:00"


def next_window_after(local_dt: datetime) -> tuple[str, datetime]:
    """严格在「现在之后」的下一个时段起点（在时段内也给出下一段，不说当前段）。"""
    for name, start, _end in WINDOWS:
        st = _at(local_dt.date(), start)
        if local_dt < st:
            return name, st
    return WINDOWS[0][0], _at(local_dt.date() + timedelta(days=1), WINDOWS[0][1])


def window_status(now_utc: datetime) -> dict:
    """给 AI / automation 看的一行时段状态：现在在不在时段、下一段什么时候。"""
    local = to_local(now_utc)
    name = window_of(local)
    next_name, start = next_window_after(local)
    return {
        "tz": TZ_LABEL,
        "now_local": local.strftime("%Y-%m-%d %H:%M"),
        "in_window": bool(name),
        "window": name,
        "windows": [f"{n} {s:%H:%M}–{e:%H:%M}" for n, s, e in WINDOWS],
        "next_window": next_name,
        "next_start": start.strftime("%Y-%m-%d %H:%M"),
    }
