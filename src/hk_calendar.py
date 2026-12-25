"""HKEX trading calendar (2025-2028), half-day detection, lunch-break-aware elapsed minutes, and session resolver."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

HKT_TZ = ZoneInfo("Asia/Hong_Kong")

ScanMode = Literal["intraday", "close"]

# Official Hong Kong Public Holidays (HKEX full-day market closures) for 2025-2028
HKEX_HOLIDAYS: set[date] = {
    # 2025
    date(2025, 1, 1),
    date(2025, 1, 29),
    date(2025, 1, 30),
    date(2025, 1, 31),
    date(2025, 4, 4),
    date(2025, 4, 18),
    date(2025, 4, 21),
    date(2025, 5, 1),
    date(2025, 5, 5),
    date(2025, 7, 1),
    date(2025, 10, 1),
    date(2025, 10, 7),
    date(2025, 10, 29),
    date(2025, 12, 25),
    date(2025, 12, 26),
    # 2026
    date(2026, 1, 1),
    date(2026, 2, 17),
    date(2026, 2, 18),
    date(2026, 2, 19),
    date(2026, 4, 3),
    date(2026, 4, 6),
    date(2026, 4, 7),
    date(2026, 5, 1),
    date(2026, 5, 25),
    date(2026, 6, 19),
    date(2026, 7, 1),
    date(2026, 9, 26),
    date(2026, 10, 1),
    date(2026, 10, 19),
    date(2026, 12, 25),
    # 2027
    date(2027, 1, 1),
    date(2027, 2, 8),
    date(2027, 2, 9),
    date(2027, 3, 26),
    date(2027, 3, 29),
    date(2027, 4, 5),
    date(2027, 5, 1),
    date(2027, 5, 13),
    date(2027, 6, 9),
    date(2027, 7, 1),
    date(2027, 9, 16),
    date(2027, 10, 1),
    date(2027, 10, 8),
    date(2027, 12, 27),
    # 2028
    date(2028, 1, 1),
    date(2028, 1, 26),
    date(2028, 1, 27),
    date(2028, 1, 28),
    date(2028, 4, 4),
    date(2028, 4, 14),
    date(2028, 4, 17),
    date(2028, 5, 1),
    date(2028, 5, 2),
    date(2028, 5, 29),
    date(2028, 7, 1),
    date(2028, 10, 2),
    date(2028, 10, 4),
    date(2028, 10, 26),
    date(2028, 12, 25),
    date(2028, 12, 26),
}

# Known HKEX half-day trading sessions (09:30-12:00 HKT, no afternoon session)
HKEX_HALF_DAYS: set[date] = {
    date(2025, 1, 28),
    date(2025, 12, 24),
    date(2025, 12, 31),
    date(2026, 2, 16),
    date(2026, 12, 24),
    date(2026, 12, 31),
    date(2027, 2, 5),
    date(2027, 12, 24),
    date(2027, 12, 31),
    date(2028, 1, 25),
    date(2028, 12, 22),
    date(2028, 12, 29),
}


def is_hkex_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in HKEX_HOLIDAYS


def is_hkex_half_day(d: date) -> bool:
    return is_hkex_trading_day(d) and d in HKEX_HALF_DAYS


def hk_session_total_minutes(d: date) -> int:
    """Total continuous trading minutes: 150 on half-day (09:30-12:00), 330 on full day (ex-lunch)."""
    return 150 if is_hkex_half_day(d) else 330


def calc_hk_elapsed_minutes(hkt_now: datetime, *, is_half_day: bool = False) -> int:
    """Calculate elapsed HKEX trading minutes, pausing during the 12:00-13:00 HKT lunch break."""
    cur_min = hkt_now.hour * 60 + hkt_now.minute
    am_open = 9 * 60 + 30   # 09:30
    am_close = 12 * 60      # 12:00 (150 min)
    pm_open = 13 * 60       # 13:00
    pm_close = 16 * 60      # 16:00 (180 min)

    if cur_min <= am_open:
        return 0
    if cur_min <= am_close:
        return cur_min - am_open
    if is_half_day or cur_min <= pm_open:
        return 150
    if cur_min < pm_close:
        return 150 + (cur_min - pm_open)
    return 330


@dataclass(frozen=True)
class HKSessionInfo:
    hk_now: datetime
    hk_date: str
    is_trading_day: bool
    is_half_day: bool
    elapsed_minutes: int
    total_minutes: int
    mode: ScanMode


def resolve_hk_session(mode_arg: str = "auto", now: datetime | None = None) -> HKSessionInfo:
    """Resolve current HKT time, HKEX trading-day status, lunch-adjusted elapsed minutes, and mode."""
    base = now or datetime.now(HKT_TZ)
    hk_now = base.astimezone(HKT_TZ)
    today = hk_now.date()

    trading = is_hkex_trading_day(today)
    half_day = is_hkex_half_day(today)
    total_min = hk_session_total_minutes(today)
    elapsed = calc_hk_elapsed_minutes(hk_now, is_half_day=half_day)

    close_cutoff = (12 * 60) if half_day else (16 * 60)
    cur_min = hk_now.hour * 60 + hk_now.minute

    norm_mode = (mode_arg or "auto").strip().lower()
    if norm_mode in ("intraday", "close"):
        mode: ScanMode = norm_mode  # type: ignore[assignment]
    else:
        mode = "close" if cur_min >= close_cutoff else "intraday"

    return HKSessionInfo(
        hk_now=hk_now,
        hk_date=today.isoformat(),
        is_trading_day=trading,
        is_half_day=half_day,
        elapsed_minutes=elapsed,
        total_minutes=total_min,
        mode=mode,
    )
